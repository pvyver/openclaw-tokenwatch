# Architecture — How Token Watch Works

This document is the full technical deep-dive. If you want to understand every moving part, port this to a different system, or debug a problem, start here.

---

## 1. Data Source: Trajectory JSONL Files

Every OpenClaw session writes a `*.trajectory.jsonl` file containing every event that happened during the session. These live under the agent's sessions directory:

```
/home/clawbox/.openclaw/agents/main/sessions/
  ├── abc12345-xxxx-xxxx-xxxx-xxxxxxxxxxxx.trajectory.jsonl
  ├── def67890-yyyy-yyyy-yyyy-yyyyyyyyyyyy.trajectory.jsonl
  └── ...
```

Each line is a JSON event with a `type` field. Token Watch only cares about one type:

```json
{
  "type": "model.completed",
  "modelId": "deepseek/deepseek-v4-flash",
  "data": {
    "usage": {
      "input": 28432,
      "output": 412,
      "cacheRead": 15000,
      "reasoningTokens": 0,
      "total": 43844
    }
  }
}
```

Key insight: **every LLM call** produces exactly one `model.completed` event. No duplicates, no gaps. This makes it a perfect audit trail.

**Where these files come from:**
OpenClaw's agent runtime writes trajectory events to a rolling JSONL file per session. When a session ends, the file stays. Old files are pruned by OpenClaw after some time (configurable via `agents.sessions.maxAgeDays`). Token Watch reads all files on every scan; the cursor ensures it only processes new lines.

---

## 2. Incremental Scanning (The Cursor)

The cursor file (`data/token-watch/cursor.json`) stores the last-processed line number for each trajectory file:

```json
{
  "abc12345-xxxx-xxxx-xxxx-xxxxxxxxxxxx.trajectory.jsonl": 42,
  "def67890-yyyy-yyyy-yyyy-yyyyyyyyyyyy.trajectory.jsonl": 13
}
```

On each scan:
1. List all `*.trajectory.jsonl` files (newest first — important for recent-activity bias)
2. For each file, read lines after `cursor[filename]`
3. Only parse `model.completed` events
4. After processing, update `cursor[filename]` to the last line read

This means:
- **Idempotent** — can run 100 times, never double-counts
- **Self-healing** — if a scan is interrupted mid-file, the cursor isn't saved, so the next scan retries
- **Zero-catchup** — if you stop for a week and come back, the next scan catches up on everything at once

---

## 3. Daily Accumulation

Each day gets its own tracker file:

```
data/token-watch/daily-2026-06-16.json
```

```json
{
  "date": "2026-06-16",
  "totalTokens": 15805476,
  "inputTokens": 6197908,
  "outputTokens": 80528,
  "cacheRead": 9527040,
  "reasoningTokens": 28422,
  "calls": 67,
  "freshTokens": 6278436,
  "models": {
    "llama3.2:3b": {
      "calls": 55,
      "tokens": 2055114
    },
    "deepseek-v4-flash": {
      "calls": 12,
      "tokens": 13750362
    }
  },
  "lastUpdated": "2026-06-16T20:41:51.284572+00:00"
}
```

**Accumulation logic:**
- On first scan of the day, an empty tracker is created with that date
- Each scan's new data is ADDED to the existing tracker
- `freshTokens` is computed as `inputTokens + outputTokens` (always reflects current total, not incremental)
- Per-model breakdown is accumulated separately

**Why not compute freshTokens incrementally?**
Because freshTokens = input + output is analytically convenient as a computed field. The actual incremental fields stored are input/output/cacheRead separately, so the budget metric can be recalculated at any time.

---

## 4. Budget Check & Alert System

### The Dual-Threshold System

```python
thresholds = {"warning": 0.8, "critical": 0.9}
#                  80%             90% of daily limit
```

- **Warning (80%)** — you're getting close, here's a heads-up
- **Critical (90%)** — you're almost at the cap, start conserving

### Cooldown Logic

Without cooldown, a session that's crossing the threshold would fire an alert every 30 minutes, which is spammy. The cooldown:

1. Writes `last-alert.json` every time an alert fires
2. Before firing a new alert, checks: has the SAME level fired within the cooldown window (default: 30 min)?
3. If yes → suppress
4. **Escalation bypasses cooldown** — If a warning was sent 5 min ago but usage just hit critical, the critical alert fires immediately

```json
// last-alert.json example
{"level": "warning", "timestamp": "2026-06-16T14:30:00.123456+00:00"}
```

### Per-Model Limits

The system also checks individual model limits. This lets you set:
- A global daily token budget (e.g., 250M for the ClawBox plan)
- A per-model budget for your expensive cloud model (e.g., 60M for DeepSeek Flash)

If any individual model crosses its threshold but the global budget hasn't, a combined alert is created that includes both global + per-model info.

### Alert File

When an alert fires, `data/token-watch/alert.json` is written:

```json
{
  "level": "warning",
  "timestamp": "2026-06-16T14:30:00.123456+00:00",
  "used": 200000000,
  "limit": 250000000,
  "ratio": 0.8,
  "remaining": 50000000,
  "calls": 67,
  "date": "2026-06-16",
  "models": { ... },
  "modelAlerts": {
    "deepseek-v4-flash": {
      "level": "critical",
      "used": 57000000,
      "limit": 60000000,
      "ratio": 0.95,
      "remaining": 3000000
    }
  }
}
```

---

## 5. Alert Delivery Pipeline

```
token-watch.py
        │
        ▼ (writes alert.json)
token-watch-check.sh  (cron, isolated session, every 30 min)
        │
        ▼ (reads alert.json, pipes to format call)
telegram-send.py
        │
        ▼
Telegram Bot API ────► Your Telegram DM
```

The key design choice: **the Python script only writes the alert flag. A separate shell script reads it and sends it.** This separation means:

1. The Python script is pure data processing — no network calls, no side effects
2. The shell script is the delivery agent — can be swapped for email, Slack, Signal
3. The cron job (isolated OpenClaw session) is the orchestrator — runs the shell, checks exit codes

### Telegram-send.py

This utility script:
- Reads the bot token from OpenClaw's own config (`channels.telegram.botToken`)
- Splits messages >4096 chars (Telegram limit)
- Handles `can't parse entities` errors (retries without markdown)
- Supports `--silent` for quiet notifications

```bash
python3 scripts/telegram-send.py /tmp/alert.txt --silent
python3 scripts/telegram-send.py /tmp/report.txt --parse-mode markdown
```

---

## 6. Daily Report System

The report (`token-watch-report.py`) generates a compact Telegram-optimized view:

**Report features:**
- **7-day history** — last 7 days with per-day bars
- **Stacked bars** — cloud (░) vs local (▓) usage visualization
- **Trend arrows** — ↑ (up >5%), ↓ (down >5%), → (stable)
- **Sparkline** — 7-day mini chart (▁▂▃▄▅▆▇█) for total trend
- **Per-model breakdown** — 7-day totals with cloud/local icons
- **30-day summary** — average, total calls
- **Budget projection** — "at this rate you'll run out in N days" with color coding

**Projection logic:**
```python
days_remaining = (daily_limit - grand_total) / avg  # using 7-day average
if days_remaining > 30:  "✅ N days"
if days_remaining > 14:  "👍 N days"
if days_remaining > 7:   "⚠️ N days"
if days_remaining > 3:   "🔶 N days"
else:                     "🚨 N days"
```

---

## 7. OpenClaw Cron Integration

The cron jobs use **isolated sessions** with `lightContext: true` and a local model (Llama 3.2 3B). This is critical because:

- **Isolated sessions** keep the cron's resource usage separate from your conversation
- **Local model** costs nothing — Ollama runs on your Jetson GPU
- **lightContext** reduces the prompt overhead to minimum
- **toolsAllow: ["exec"]** restricts the cron to only running shell commands

The cron job fires every 30 minutes via `token-watch-check.sh`. That script:
1. Runs `token-watch.py` (which scans, accumulates, and potentially writes alert.json)
2. Then reads `alert.json` and sends it to Telegram if it exists

The daily report runs at 22:00 via `token-watch-daily-check.sh`.

---

## 8. The Token Budget Trade-off

**The irony:** Running Token Watch costs tokens too. But it uses the local Llama 3.2 3B model which is completely free. The cron jobs are minimal shell wrappers with `lightContext: true` — the OpenClaw overhead is about 300-500 input tokens per run on Llama 3.2, which on the free Jetson model costs nothing.

The DeepSeek Flash cloud model is the expensive one — and that's what we're tracking.

---

## 9. Data Flow Diagram

```
                          ┌──────────────────────────────┐
                          │  OpenClaw Session Activity   │
                          │  (your conversations, cron   │
                          │   jobs, background agents)   │
                          └──────────┬───────────────────┘
                                     │ writes
                                     ▼
                          ┌──────────────────────────────┐
                          │  *.trajectory.jsonl files    │
                          │  ~/agents/main/sessions/     │
                          └──────────┬───────────────────┘
                                     │ reads
                                     ▼
  ┌───────────────────────────────────────────────────────────┐
  │                   token-watch.py                          │
  │                                                           │
  │  1. Read cursor.json → know where we left off            │
  │  2. Scan new trajectory lines → parse model.completed    │
  │  3. Accumulate into daily-YYYY-MM-DD.json                │
  │  4. Check budget → write alert.json if threshold hit     │
  │  5. Update cursor.json                                   │
  └───────────────────────────────────────────────────────────┘
                 │                               │
                 ▼                               ▼
  ┌─────────────────────────┐      ┌──────────────────────────┐
  │  Per-day tracker files  │      │      alert.json          │
  │  data/token-watch/      │      │  (written on threshold)  │
  │  daily-2026-06-*.json   │      └──────────┬───────────────┘
  └─────────────────────────┘                 │
                                              ▼
                                    ┌──────────────────────────┐
                                    │ token-watch-check.sh     │
                                    │ (cron: every 30 min)     │
                                    └──────────┬───────────────┘
                                               │
                                    ┌──────────▼───────────────┐
                                    │    telegram-send.py      │
                                    └──────────┬───────────────┘
                                               │
                                    ┌──────────▼───────────────┐
                                    │    Telegram Bot API      │
                                    └──────────┬───────────────┘
                                               │
                                          ┌────▼────┐
                                          │  Your   │
                                          │  Phone  │
                                          └─────────┘
```

---

## 10. Filesystem Layout

```
data/token-watch/
├── config.json               # User-editable configuration
├── cursor.json               # Last processed line per trajectory file
├── daily-YYYY-MM-DD.json     # Per-day accumulated usage
├── alert.json                # Active alert (deleted when below threshold)
└── last-alert.json           # Cooldown tracker (last alert level + timestamp)
```

The workspace layout is:
```
workspace/
├── scripts/
│   ├── token-watch.py
│   ├── token-watch-report.py
│   ├── token-watch-check.sh
│   ├── token-watch-daily-check.sh
│   ├── token-bar.py
│   └── telegram-send.py
├── data/
│   └── token-watch/
│       ├── config.json
│       ├── cursor.json
│       ├── daily-*.json
│       ├── alert.json
│       └── last-alert.json
└── token-watch/
    └── SKILL.md
```

# OpenClaw Token Watch 🦞📊

Track daily AI token spending from OpenClaw trajectory logs, compare against budget limits, and get alerts before you burn through your daily cap.

Every LLM call in OpenClaw is logged as a `model.completed` event in per-session trajectory JSONL files. This system reads those logs, accumulates usage into per-day trackers, compares against configurable thresholds, and fires alerts when you're approaching your limit.

**Works with any OpenClaw.** Zero external dependencies. Pure Python 3 + a shell script. Deploy it as an OpenClaw skill and two cron jobs.

---

## Quick Start

```bash
# 1. Copy scripts + config to your workspace
cp -r scripts/ /home/clawbox/.openclaw/workspace/scripts/
mkdir -p /home/clawbox/.openclaw/workspace/data/token-watch/
cp config/config.json /home/clawbox/.openclaw/workspace/data/token-watch/config.json

# 2. Test it
python3 /home/clawbox/.openclaw/workspace/scripts/token-watch.py

# 3. Register the skill with OpenClaw
#    Add to your AGENTS.md or as an OpenClaw skill entry

# 4. Add two cron jobs (see SETUP.md for full details)
```

---

## What It Does

| Feature | Detail |
|---------|--------|
| **Parse trajectory logs** | Reads `*.trajectory.jsonl` from your OpenClaw sessions directory |
| **Incremental scanning** | Tracks which lines it has processed via a cursor file — never double-counts |
| **Daily accumulation** | Writes per-day JSON files with total, input, output, cache, reasoning, and per-model breakdown |
| **Budget checking** | Compares against your daily token limit (default: 250M ClawBox tokens for the free plan) |
| **Two-tier alerts** | Warning (80%) and critical (90%) thresholds with 30-min cooldown |
| **Per-model limits** | Set separate limits for specific models (e.g., 60M/day for DeepSeek Flash) |
| **Telegram delivery** | Auto-sends alert messages to your Telegram DM |
| **Daily report** | Full 7-day history with ASCII bar charts, trend arrows, per-model breakdown, and budget projection |
| **Budget metric** | Configurable: `total` (all bytes including cache) or `fresh` (input+output only) |

---

## Files

| Path | Purpose |
|------|---------|
| `scripts/token-watch.py` | **Core monitor** — scans trajectory logs, accumulates, checks budget |
| `scripts/token-watch-report.py` | **7-day report** — stacked bar charts, trends, per-model breakdown |
| `scripts/token-bar.py` | **Quick bar** — one-line budget progress bar for dashboards |
| `scripts/token-watch-check.sh` | **Alert checker** — reads `alert.json` and sends via Telegram |
| `scripts/token-watch-daily-check.sh` | **Daily report sender** — generates report and pushes to Telegram |
| `scripts/telegram-send.py` | **Telegram delivery** — reads bot token from OpenClaw config |
| `config/config.json` | **Configuration** — limits, thresholds, paths |
| `SKILL.md` | **OpenClaw skill definition** — can be installed as a skill |
| `SETUP.md` | **Step-by-step setup guide** — with cron job JSON examples |
| `ARCHITECTURE.md` | **Deep documentation** — how it all fits together |

---

## Architecture (30-second summary)

```
Trajectory JSONL files
  (every OpenClaw session writes one)
        │
        ▼
  token-watch.py ──────────► cursor.json (line tracker)
  (incremental parser)       daily-YYYY-MM-DD.json (accumulated totals)
        │
        ▼
  Budget check ─────────────► alert.json (written when threshold hit)
        │                      last-alert.json (cooldown tracker)
        ▼
  token-watch-check.sh ─────► telegram-send.py ──► Your Telegram DM
  (cron, every 30 min)
```

---

## Config

Edit `config/config.json` in your data directory:

```json
{
  "dailyTokenLimit": 250000000,
  "budgetMetric": "total",
  "alertThresholds": { "warning": 0.8, "critical": 0.9 },
  "alertCooldownMinutes": 30,
  "modelLimits": {
    "deepseek-v4-flash": {
      "dailyLimit": 60000000,
      "warning": 0.8,
      "critical": 0.9
    }
  },
  "trackedSessionsDir": "/home/clawbox/.openclaw/agents/main/sessions"
}
```

**Budget metric options:**
- `"total"` — counts all tokens (input + output + cacheRead). Matches the ClawBox byte-counting proxy. Use this if you're on a metered plan.
- `"fresh"` — counts input + output only. Ignores cache reads. Use if you only pay for non-cached tokens.

---

## CLI Usage

```bash
# Human-readable scan report
python3 scripts/token-watch.py

# JSON output (for scripting / OpenClaw cron)
python3 scripts/token-watch.py --json

# One-line budget status bar (yesterday by default)
python3 scripts/token-bar.py
python3 scripts/token-bar.py --today
python3 scripts/token-bar.py --date 2026-06-16

# Full 7-day report
python3 scripts/token-watch-report.py

# Reset today's tracker (start fresh)
python3 scripts/token-watch.py --reset-daily

# Check if alert is active (exit code 1 = yes)
python3 scripts/token-watch.py --check-alert
```

---

## Sample Output

**Daily scan:**
```
📊 Token Watch — 2026-06-16 (metric: total)
   New this scan:  3 calls, 45,231 tokens
   Fresh tokens:   6,278,436
   Daily total:    15,805,476 / 250,000,000 tokens (6.3%)
   deepseek-v4-flash: 13,750,362 tokens (12 calls)
   llama3.2:3b: 2,055,114 tokens (55 calls)
   ✅ Within budget
```

**7-day summary (via Telegram):**
```
🦞 Token Watch — 7d
`▁▃▅▃▄▄▃`  250M/d cap

06-10 Mon ↑ `░░░░▓▓▓▓··` 14.5M  76c   6%
06-11 Tue ↓ `░░░▓▓▓▓▓▓░░` 21.0M 108c   8%
06-12 Wed ↑ `░░░▓▓▓▓▓▓▓░` 24.2M  95c  10%
06-13 Thu ↓ `░░▓▓▓▓▓▓░░░░` 16.8M  73c   7%
06-14 Fri ↑ `░░░▓▓▓▓▓▓░░` 18.3M  82c   7%
06-15 Sat ↓ `░░▓▓▓▓░░░░░░` 12.1M  59c   5%
06-16 Sun ↑ `░░░▓▓▓▓▓░░░` 15.8M  67c   6%

7d tot: 122.7M · avg 17.5M/d · ☁️ 87% 💻 13%
Budget: 127.3M left → ✅ 7d

30d: 527.4M · 17.6M/d · 2,134 calls

☁️ ds:deepseek-v4-flash — 107.5M (876c, 88%)
💻 llama3.2:3b — 15.2M (1,258c, 12%)

🦞 Tue 16 Jun 22:00
```

> ☁️ = cloud model (counts toward budget) — 💻 = local model (free)

---

## When Alerts Fire

```
🔴 Token Watch ALERT — CRITICAL
   Date: 2026-06-16
   Usage: 92.0% (remaining: 20,000,000 tokens)
   Calls: 67
   🔴 deepseek-v4-flash: CRITICAL — 95.3% (remaining: 2,800,000)
```

**Alert lifecycle:**
1. Script detects you've crossed the warning/critical threshold
2. Writes `alert.json` with level, ratio, remaining, model breakdown
3. Cron job (every 30 min) detects the file and sends to Telegram
4. Cooldown prevents re-alerting at the same level within 30 min
5. If you escalate (warning → critical), the cooldown is bypassed
6. Next scan cycle clears the alert if usage drops below threshold (reset at midnight)

---

## Integration with OpenClaw Cron

This is where it gets good. The system runs entirely via OpenClaw cron — no external services, no daemons, no systemd timers.

**Two cron jobs:**
1. `token-watch-check` — runs every 30 min on local Llama 3.2, scans logs, fires alerts
2. `token-watch-daily-report` — runs at 22:00 daily, sends 7-day summary

Both use isolated OpenClaw sessions with `lightContext: true` so they cost nearly nothing. See `SETUP.md` for the full JSON to paste into `openclaw cron add`.

---

## Why This Exists

OpenClaw runs inside ClawBox, which meters traffic through a proxy. The free plan is about 1 GB/day (~250M ClawBox tokens). DeepSeek V4 Flash burns through that cap fast if you have active conversations. Before this system, there was no visibility into daily spend — you'd just hit the cap and get cut off mid-conversation.

Token Watch gives you:
- **Visibility** — exactly what you spent, per model, per day
- **Budget** — set limits and get warned before you hit them
- **History** — 30-day trend data for capacity planning
- **Control** — per-model limits surface which conversations are costing you

---

## License

MIT — do whatever you want with it. Pull requests welcome.

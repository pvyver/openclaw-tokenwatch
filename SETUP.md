# Setup Guide

How to install Token Watch on any OpenClaw from scratch.

---

## Prerequisites

- An OpenClaw instance (any version, any platform)
- Python 3 (comes with OpenClaw)
- Your sessions directory: default is `~/.openclaw/agents/main/sessions/`
- (Optional) A Telegram bot configured in OpenClaw for alerts

---

## Step 1: Create Directories

```bash
cd /home/clawbox/.openclaw/workspace
mkdir -p scripts/
mkdir -p data/token-watch/
```

---

## Step 2: Copy Scripts

Copy all files from this repo's `scripts/` directory to your workspace:

```bash
# Option A: Clone this repo
git clone https://github.com/pvyver/openclaw-tokenwatch.git /tmp/openclaw-tokenwatch
cp /tmp/openclaw-tokenwatch/scripts/*.py /home/clawbox/.openclaw/workspace/scripts/
cp /tmp/openclaw-tokenwatch/scripts/*.sh /home/clawbox/.openclaw/workspace/scripts/
chmod +x /home/clawbox/.openclaw/workspace/scripts/*.sh

# Option B: Download individual files
curl -o scripts/token-watch.py \
  https://raw.githubusercontent.com/pvyver/openclaw-tokenwatch/main/scripts/token-watch.py
# ... repeat for each script
```

---

## Step 3: Create Config

```bash
cat > /home/clawbox/.openclaw/workspace/data/token-watch/config.json << 'EOF'
{
  "dailyTokenLimit": 250000000,
  "budgetMetric": "total",
  "alertThresholds": {
    "warning": 0.8,
    "critical": 0.9
  },
  "alertCooldownMinutes": 30,
  "modelLimits": {
    "deepseek-v4-flash": {
      "dailyLimit": 60000000,
      "warning": 0.8,
      "critical": 0.9
    }
  },
  "trackedSessionsDir": "/home/clawbox/.openclaw/agents/main/sessions",
  "dataDir": "/home/clawbox/.openclaw/workspace/data/token-watch"
}
EOF
```

**Important:** Adjust these values for your setup:

| Setting | What to put |
|---------|-------------|
| `dailyTokenLimit` | Your daily cap. ClawBox free plan = 250,000,000. If self-hosted, set to something reasonable like 10,000,000. |
| `trackedSessionsDir` | Must point to your OpenClaw agent's session directory. If you run a different agent, use that agent's path. |
| `budgetMetric` | `"total"` if you pay for all bytes (ClawBox). `"fresh"` if cache is free for you. |
| `modelLimits` | Optional. Set per-model caps if you have one expensive cloud model. The key is the model ID as it appears in your trajectory logs (without the provider prefix). |

---

## Step 4: Test It

```bash
cd /home/clawbox/.openclaw/workspace

# Run the scanner
python3 scripts/token-watch.py

# Check the bar
python3 scripts/token-bar.py --today
```

You should see output like:
```
📊 Token Watch — 2026-06-18 (metric: total)
   New this scan:  0 calls, 0 tokens
   Fresh tokens:   0
   Daily total:    0 / 250,000,000 tokens (0.0%)
   ✅ Within budget
```

If you get errors about session directory not found, double-check `trackedSessionsDir` in the config.

---

## Step 5: Register as an OpenClaw Skill (Optional)

Copy the `SKILL.md` to your skills directory, or add the skill via OpenClaw's skill system. This makes Token Watch discoverable by your agent and installable by other users.

```bash
mkdir -p /home/clawbox/.openclaw/workspace/token-watch
cp SKILL.md /home/clawbox/.openclaw/workspace/token-watch/SKILL.md
```

---

## Step 6: Add Cron Jobs

### Job 1: 30-Minute Budget Check

This runs every 30 minutes on the local model. It scans new trajectory data, accumulates, checks budget, and sends alerts if any thresholds are crossed.

```bash
openclaw cron add '{
  "name": "token-watch-check",
  "description": "Check daily token budget every 30 min via Ollama. Silent unless alert file has content.",
  "schedule": {
    "kind": "every",
    "everyMs": 1800000,
    "anchorMs": 600000
  },
  "sessionTarget": "isolated",
  "wakeMode": "now",
  "payload": {
    "kind": "agentTurn",
    "message": "Run: bash /home/clawbox/.openclaw/workspace/scripts/token-watch-check.sh",
    "model": "ollama/llama3.2:3b",
    "timeoutSeconds": 30,
    "lightContext": true,
    "toolsAllow": ["exec"]
  },
  "delivery": { "mode": "none" },
  "failureAlert": {
    "after": 2,
    "channel": "telegram",
    "mode": "announce",
    "cooldownMs": 3600000
  }
}'
```

**Design notes:**
- `"model": "ollama/llama3.2:3b"` — runs on local free model
- `"lightContext": true` — minimal prompt overhead
- `"toolsAllow": ["exec"]` — only needs to run a shell command
- `"delivery": { "mode": "none" }` — the shell script handles its own delivery
- The `anchorMs: 600000` means it runs at :10 and :40 past each hour (staggered from :00)

### Job 2: Daily Report at 22:00

This sends a beautiful 7-day summary every evening.

```bash
openclaw cron add '{
  "name": "token-watch-daily-report",
  "description": "Daily token usage report at 22h: 7-day history with bars, trends, and budget projection",
  "schedule": {
    "kind": "cron",
    "expr": "0 22 * * *",
    "tz": "Europe/Brussels"
  },
  "sessionTarget": "isolated",
  "wakeMode": "now",
  "payload": {
    "kind": "agentTurn",
    "message": "Run: bash /home/clawbox/.openclaw/workspace/scripts/token-watch-daily-check.sh",
    "model": "ollama/llama3.2:3b",
    "timeoutSeconds": 30,
    "lightContext": true,
    "toolsAllow": ["exec"]
  },
  "delivery": { "mode": "none" },
  "failureAlert": {
    "after": 2,
    "channel": "telegram",
    "mode": "announce",
    "cooldownMs": 3600000
  }
}'
```

---

## Step 7: Optional — Add a Heartbeat Check

If you use OpenClaw heartbeats, you can also check for pending alerts in your heartbeat. Add this to your `HEARTBEAT.md`:

```
## Token Watch
- Check `data/token-watch/alert.json` — if it exists and is non-empty, notify the user
- Read `data/token-watch/config.json` for daily limit info
```

---

## Step 8: Understanding The Trajectory Format

If your OpenClaw uses a different trajectory format, here's what `token-watch.py` expects:

```python
entry.get("type") == "model.completed"   # The event type
entry.get("data", {}).get("usage")        # Must have a usage dict
usage.get("input", 0)                     # Input tokens
usage.get("output", 0)                    # Output tokens
usage.get("total", input + output)        # Total or computed
entry.get("modelId", "unknown")           # Model identifier
```

If your trajectory JSONL uses different field names, edit the `scan_new_usage()` function in `token-watch.py`.

---

## Configuration Options Reference

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `dailyTokenLimit` | int | 250000000 | Maximum tokens allowed per day |
| `budgetMetric` | string | "total" | `"total"` = all bytes, `"fresh"` = input+output only |
| `alertThresholds.warning` | float | 0.8 | Trigger warning at this fraction of daily limit |
| `alertThresholds.critical` | float | 0.9 | Trigger critical at this fraction |
| `alertCooldownMinutes` | int | 30 | Minutes before re-alerting at the same level |
| `modelLimits` | object | {} | Per-model limits: `{ "modelId": { "dailyLimit": N, "warning": 0.8, "critical": 0.9 } }` |
| `trackedSessionsDir` | string | (required) | Path to OpenClaw session trajectory files |
| `dataDir` | string | (auto) | Path for daily tracker files (default: same dir as config) |

---

## Troubleshooting

**"No such file or directory: ...trajectory.jsonl"**
→ Check `trackedSessionsDir` exists and has files. Your OpenClaw may store sessions at a different path.

**"0 calls, 0 tokens — always"**
→ The cursor file might be stuck. Delete `cursor.json` and try again:
```bash
rm /home/clawbox/.openclaw/workspace/data/token-watch/cursor.json
```

**Telegram alerts not arriving**
→ Make sure your Telegram bot is configured in OpenClaw and you've messaged the bot first. The token is read from `channels.telegram.botToken` in `openclaw.json`.

**"Can't parse entities" errors**
→ The Telegram-send.py script handles this automatically by retrying without markdown. If you see it, some character in the alert was misinterpreted as markdown formatting.

**Report shows "No data"**
→ Give it at least one day of scanning. The first scan populates today's tracker.

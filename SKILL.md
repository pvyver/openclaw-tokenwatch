---
name: token-watch
description: "Track daily AI token spend from OpenClaw trajectory logs, compare against budget, and alert via Telegram when approaching daily limit."
---

# Token Watch 🦞📊

Tracks actual token usage across all OpenClaw sessions by reading `model.completed` entries from trajectory JSONL files. Accumulates into a daily budget with warning/critical thresholds.

## How it works

1. **Parser** scans session trajectory files for usage data (input, output, cache, reasoning)
2. **Accumulator** adds new usage to a daily JSON tracker file
3. **Budget checker** compares against configured daily limit
4. **Alert writer** writes an alert flag when thresholds are hit
5. **Cron job** runs the monitor every 30 minutes and sends Telegram alerts

## Files

| Path | Purpose |
|------|---------|
| `scripts/token-watch.py` | Core monitor script |
| `data/token-watch/config.json` | Budget limits, thresholds, cooldown |
| `data/token-watch/daily-*.json` | Per-day accumulated usage |
| `data/token-watch/cursor.json` | Last-processed line per trajectory file |
| `data/token-watch/alert.json` | Active alert (if any) |
| `data/token-watch/last-alert.json` | Cooldown tracker |
| `token-watch/SKILL.md` | This skill doc |

## Config

Edit `data/token-watch/config.json`:

```json
{
  "dailyTokenLimit": 250000000,
  "alertThresholds": { "warning": 0.8, "critical": 0.9 },
  "alertCooldownMinutes": 30,
  "trackedSessionsDir": "/home/clawbox/.openclaw/agents/main/sessions"
}
```

## Usage

```bash
# Scan and report
python3 scripts/token-watch.py

# JSON output (for cron/scripting)
python3 scripts/token-watch.py --json

# Reset today's tracker
python3 scripts/token-watch.py --reset-daily

# Check if alert is active (exit code)
python3 scripts/token-watch.py --check-alert
```

## Alert flow

1. Cron job runs script every 30 min
2. Script detects new trajectory data, accumulates, checks budget
3. If over threshold, writes `alert.json` with level/ratio/remaining
4. Cron agent reads alert and sends Telegram message
5. Cooldown prevents alert spam (re-escalation bypasses cooldown)

## Telegram setup

1. Message the bot on Telegram to pair your account
2. Once paired, alerts go to your Telegram DM automatically
3. Alerts also appear as system events in the main session

## Budget tips

- Local Llama 3.2 3B (`${BACKGROUND_MODEL}`) = free, no budget hit
- DeepSeek Flash (`${CONVERSATION_MODEL}`) = cloud, this is what you're budgeting
- Typical session: ~28k input + ~400 output tokens per exchange
- Cache hits reduce effective input cost

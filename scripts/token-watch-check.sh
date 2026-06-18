#!/bin/bash
# token-watch-check.sh
# Self-notifying monitor. Sends alert.json content to Telegram if file exists.
# Uses unified telegram-send.py for delivery. Silent (exit 0) when no alert.

cd /home/clawbox/.openclaw/workspace || exit 0
ALERT_FILE="/home/clawbox/.openclaw/workspace/data/token-watch/alert.json"

if [ -f "$ALERT_FILE" ] && [ -s "$ALERT_FILE" ]; then
  TMPFILE=$(mktemp /tmp/token-alert-XXXXXX.txt)
  trap 'rm -f "$TMPFILE"' EXIT
  cat "$ALERT_FILE" > "$TMPFILE"
  python3 scripts/telegram-send.py "$TMPFILE" --silent --parse-mode markdown 2>/dev/null
fi
exit 0

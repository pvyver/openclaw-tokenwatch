#!/bin/bash
# token-watch-daily-check.sh
# Self-notifying wrapper for token-watch-report.py.
# Uses unified telegram-send.py for delivery. Silent on failure.

cd /home/clawbox/.openclaw/workspace || exit 0
TMPFILE=$(mktemp /tmp/token-watch-daily-XXXXXX.txt)
trap 'rm -f "$TMPFILE"' EXIT

python3 scripts/token-watch-report.py > "$TMPFILE" 2>/dev/null
if [ -s "$TMPFILE" ]; then
  python3 scripts/telegram-send.py "$TMPFILE" --silent 2>/dev/null
fi
exit 0

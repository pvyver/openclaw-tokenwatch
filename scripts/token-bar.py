#!/usr/bin/env python3
"""
Print a one-line token budget status with a progress bar for use in daily summaries.

Usage:
  python3 scripts/token-bar.py                # yesterday's usage
  python3 scripts/token-bar.py --date 2026-06-03  # specific date
  python3 scripts/token-bar.py --today        # today's usage (for live checks)
"""

import json
import sys
from datetime import date, timedelta
from pathlib import Path

BAR_CHARS = "█"  # full block
BAR_EMPTY = "░"  # light shade

def load_daily(date_str: str) -> dict | None:
    path = Path(__file__).resolve().parent.parent / "data" / "token-watch" / f"daily-{date_str}.json"
    if path.exists():
        with open(path) as f:
            return json.load(f)
    return None

def load_config() -> dict:
    path = Path(__file__).resolve().parent.parent / "data" / "token-watch" / "config.json"
    with open(path) as f:
        return json.load(f)

def progress_bar(ratio: float, width: int = 12) -> str:
    filled = int(ratio * width)
    filled = min(filled, width)
    empty = width - filled
    bar = BAR_CHARS * filled + BAR_EMPTY * empty
    pct = min(ratio * 100, 100)
    return f"{bar} {pct:.0f}%"

def main():
    config = load_config()
    limit = config.get("dailyTokenLimit", 250000000)
    metric = config.get("budgetMetric", "total")

    # Determine date to show
    args = set(sys.argv[1:])
    if "--today" in args:
        target_date = date.today().isoformat()
    elif "--date" in args:
        idx = sys.argv.index("--date") + 1
        target_date = sys.argv[idx] if idx < len(sys.argv) else date.today().isoformat()
    else:
        # Default: yesterday
        target_date = (date.today() - timedelta(days=1)).isoformat()

    data = load_daily(target_date)
    if data is None:
        # Fall back to today if yesterday doesn't exist (first day of tracking)
        today = date.today().isoformat()
        if target_date != today:
            data = load_daily(today)
        if data is None:
            print(f"📊 Token Budget ({target_date}): No data yet")
            return

    if metric == "fresh":
        used = data.get("inputTokens", 0) + data.get("outputTokens", 0)
        label = "fresh tokens"
    else:
        used = data.get("totalTokens", 0)
        label = "ClawBox tokens"

    ratio = used / limit if limit > 0 else 0
    bar = progress_bar(ratio)
    calls = data.get("calls", 0)
    # Approximate actual data transferred: 1 ClawBox token ≈ 4 bytes
    approx_bytes = used * 4
    if approx_bytes >= 1_000_000_000:
        vol = f"{approx_bytes / 1_000_000_000:.1f} GB"
    elif approx_bytes >= 1_000_000:
        vol = f"{approx_bytes / 1_000_000:.0f} MB"
    else:
        vol = f"{approx_bytes / 1_000:.0f} KB"

    print(f"📊 Token Budget ({target_date}): {bar}")
    print(f"   {used:,} / {limit:,} {label} ({vol} transferred) · {calls} calls")

if __name__ == "__main__":
    main()

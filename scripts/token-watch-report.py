#!/usr/bin/env python3
"""
Daily token watch report: last 7 days with stacked cloud/local bar charts,
trend indicators, per-model breakdown, and budget projection.

Optimized for Telegram rendering — compact, visual, scannable.
"""

import json
import glob
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
WORKSPACE = SCRIPT_DIR.parent

DATA_DIR = WORKSPACE / "data" / "token-watch"
CONFIG_FILE = DATA_DIR / "config.json"

CLD_SYMBOL = "░"
LOC_SYMBOL = "▓"
EMP_SYMBOL = "·"
BAR_WIDTH = 10


def load_config():
    with open(CONFIG_FILE) as f:
        return json.load(f)


def get_cloud_models(config):
    limits = config.get("modelLimits", {})
    return set(limits.keys())


def load_all_daily():
    files = sorted(glob.glob(str(DATA_DIR / "daily-2026-06-*.json")))
    data = {}
    for f in files:
        dt = f.replace(str(DATA_DIR / "daily-"), "").replace(".json", "")
        with open(f) as fh:
            data[dt] = json.load(fh)
    return data


def classify_models(cloud_models, tracker_models):
    cloud = 0
    local = 0
    for model_id, md in tracker_models.items():
        tokens = md.get("tokens", 0)
        if model_id in cloud_models:
            cloud += tokens
        else:
            local += tokens
    return cloud, local


def trend(prev, curr):
    if prev is None or prev == 0:
        return "→"
    pct = (curr - prev) / prev
    if pct > 0.05:
        return "↑"
    elif pct < -0.05:
        return "↓"
    return "→"


DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def fmt_tokens(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    elif n >= 1_000:
        return f"{n / 1_000:.0f}K"
    return str(n)


def day_of_week(date_str):
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return DOW[dt.weekday()]


def mini_sparkline(values, width=8):
    if not values:
        return ""
    mn = min(values)
    mx = max(values)
    rng = mx - mn if mx > mn else 1
    chars = "▁▂▃▄▅▆▇█"
    result = []
    for v in values:
        idx = int((v - mn) / rng * (len(chars) - 1))
        result.append(chars[idx])
    return "".join(result)


def short_model_name(model_id, max_len=20):
    """Shorten model names to fit Telegram mobile width."""
    if "deepseek/" in model_id:
        suffix = model_id.split("deepseek/", 1)[1]
        short = suffix[:max_len]
        if len(suffix) > max_len:
            short = short[:max_len-1] + "\u2026"
        return f"ds:{short}"
    elif "ollama/" in model_id:
        suffix = model_id.split("ollama/", 1)[1]
        short = suffix[:max_len]
        if len(suffix) > max_len:
            short = short[:max_len-1] + "\u2026"
        return short
    return model_id[:max_len]


def main():
    config = load_config()
    cloud_models = get_cloud_models(config)
    daily_limit = config.get("dailyTokenLimit", 250_000_000)
    all_data = load_all_daily()
    last_7 = sorted(all_data.keys())[-7:]

    days = []
    for dt in last_7:
        d = all_data[dt]
        tracker_models = d.get("models", {})
        cloud, local = classify_models(cloud_models, tracker_models)
        tot = d.get("totalTokens", 0)
        calls = d.get("calls", 0)
        days.append({"dt": dt, "cloud": cloud, "local": local, "total": tot, "calls": calls})

    if not days:
        return

    max_total = max(d["total"] for d in days) or 1
    scale = max_total / BAR_WIDTH

    lines = ["🦞 *Token Watch \u2014 7d*"]

    # Sparkline
    spark_vals = [d["total"] for d in days]
    lines.append(f"`{mini_sparkline(spark_vals)}`  {fmt_tokens(daily_limit)}/d cap")
    lines.append("")

    cloud_total_7 = 0
    local_total_7 = 0
    grand_total = 0

    for i, d in enumerate(days):
        tot = d["total"]
        cloud = d["cloud"]
        local = d["local"]
        calls = d["calls"]

        prev_tot = days[i - 1]["total"] if i > 0 else None
        arrow = trend(prev_tot, tot)

        cloud_filled = int(cloud / scale)
        local_filled = int(local / scale)
        bar = CLD_SYMBOL * cloud_filled + LOC_SYMBOL * local_filled
        bar = bar.ljust(BAR_WIDTH, EMP_SYMBOL)

        short_date = d["dt"][5:]
        dow = day_of_week(d["dt"])
        limit_pct = round(tot / daily_limit * 100, 1) if daily_limit > 0 else 0

        lines.append(
            f"{short_date} {dow} {arrow} `{bar}` "
            f"{fmt_tokens(tot):>5} {calls:>3}c {limit_pct:>3.0f}%"
        )

        cloud_total_7 += cloud
        local_total_7 += local
        grand_total += tot

    # Summary
    lines.append("")
    avg = grand_total // 7
    cloud_pct_7 = round(cloud_total_7 / grand_total * 100) if grand_total > 0 else 0

    if avg > 0 and daily_limit > 0:
        days_remaining = (daily_limit - grand_total) / avg
        if days_remaining > 30:
            proj = f"✅ {days_remaining:.0f}d"
        elif days_remaining > 14:
            proj = f"👍 {days_remaining:.0f}d"
        elif days_remaining > 7:
            proj = f"⚠️ {days_remaining:.0f}d"
        elif days_remaining > 3:
            proj = f"🔶 {days_remaining:.0f}d"
        else:
            proj = f"🚨 {days_remaining:.0f}d"
    else:
        proj = "N/A"

    lines.append(
        f"7d tot: {fmt_tokens(grand_total)} · avg {fmt_tokens(avg)}/d · "
        f"\u2601\ufe0f {cloud_pct_7}% \U0001f4bb {100-cloud_pct_7}%"
    )
    lines.append(f"Budget: {fmt_tokens(daily_limit - grand_total)} left → {proj}")

    # 30-day summary
    last_30 = sorted(all_data.keys())[-30:]
    if len(last_30) > 7:
        total_30 = sum(all_data[dt].get("totalTokens", 0) for dt in last_30)
        calls_30 = sum(all_data[dt].get("calls", 0) for dt in last_30)
        avg_30 = total_30 // len(last_30)
        lines.append("")
        lines.append(f"30d: {fmt_tokens(total_30)} · {fmt_tokens(avg_30)}/d · {calls_30:,} calls")

    # Per-model breakdown
    model_totals = {}
    for dt in last_7:
        d = all_data[dt]
        for model_id, md in d.get("models", {}).items():
            model_totals.setdefault(model_id, {"calls": 0, "tokens": 0})
            model_totals[model_id]["calls"] += md.get("calls", 0)
            model_totals[model_id]["tokens"] += md.get("tokens", 0)

    if model_totals:
        sorted_models = sorted(model_totals.items(), key=lambda x: x[1]["tokens"], reverse=True)
        lines.append("")
        for model_id, md in sorted_models:
            cloud_icon = "☁️" if model_id in cloud_models else "💻"
            pct = round(md["tokens"] / grand_total * 100) if grand_total > 0 else 0
            short_name = short_model_name(model_id)
            lines.append(
                f"{cloud_icon} {short_name} — {fmt_tokens(md['tokens'])} ({md['calls']}c, {pct}%)"
            )

    lines.append("")
    now_utc = datetime.now(timezone.utc)
    lines.append(f"🦞 {now_utc.strftime('%a %d %b %H:%M')}")

    print("\n".join(lines))


if __name__ == "__main__":
    main()

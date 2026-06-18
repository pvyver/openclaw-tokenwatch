#!/usr/bin/env python3
"""
Token Watch — track daily AI token usage from OpenClaw trajectory logs,
compare against budget, and write alert flags for cron/agent delivery.

Usage:
  python scripts/token-watch.py                    # scan + report
  python scripts/token-watch.py --json              # output JSON summary
  python scripts/token-watch.py --reset-daily       # reset today's tracker
  python scripts/token-watch.py --check-alert       # exit code 1 if alert active
"""

import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

SCRIPT_DIR = Path(__file__).resolve().parent
WORKSPACE = SCRIPT_DIR.parent
DEFAULT_CONFIG = WORKSPACE / "data" / "token-watch" / "config.json"
CURSOR_FILE = WORKSPACE / "data" / "token-watch" / "cursor.json"
ALERT_FILE = WORKSPACE / "data" / "token-watch" / "alert.json"
LAST_ALERT_FILE = WORKSPACE / "data" / "token-watch" / "last-alert.json"


def load_config(path: Path = DEFAULT_CONFIG) -> dict:
    with open(path) as f:
        cfg = json.load(f)
    # Resolve relative paths
    for key in ("trackedSessionsDir", "dataDir"):
        val = cfg.get(key)
        if val and not Path(val).is_absolute():
            cfg[key] = str((WORKSPACE / val).resolve())
    return cfg


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def today_str() -> str:
    return date.today().isoformat()


def get_trajectory_files(sessions_dir: str) -> list[Path]:
    """Return all trajectory JSONL files, newest first."""
    p = Path(sessions_dir)
    files = sorted(p.glob("*.trajectory.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True)
    return files


def read_trajectory_cursor() -> dict:
    """Load the cursor that tracks which lines we've already processed."""
    if CURSOR_FILE.exists():
        with open(CURSOR_FILE) as f:
            return json.load(f)
    return {}


def write_trajectory_cursor(cursor: dict):
    CURSOR_FILE.write_text(json.dumps(cursor, indent=2))


def load_daily_tracker(today: str) -> dict:
    path = Path(str(DEFAULT_CONFIG.parent)) / f"daily-{today}.json"
    if path.exists():
        with open(path) as f:
            return json.load(f)
    return {"date": today, "totalTokens": 0, "inputTokens": 0, "outputTokens": 0,
            "cacheRead": 0, "reasoningTokens": 0, "calls": 0, "sessions": {}, "freshTokens": 0}


def save_daily_tracker(tracker: dict):
    today = tracker["date"]
    path = Path(str(DEFAULT_CONFIG.parent)) / f"daily-{today}.json"
    with open(path, "w") as f:
        json.dump(tracker, f, indent=2)


def scan_new_usage(config: dict) -> dict:
    """Scan trajectory files for unprocessed usage data."""
    sessions_dir = config["trackedSessionsDir"]
    cursor = read_trajectory_cursor()
    today = today_str()

    # Accumulator for this scan
    scan_usage = {"totalTokens": 0, "inputTokens": 0, "outputTokens": 0,
                  "cacheRead": 0, "reasoningTokens": 0, "calls": 0, "models": {}}

    for tf in get_trajectory_files(sessions_dir):
        tf_name = tf.name
        # Which line have we processed up to?
        processed_up_to = cursor.get(tf_name, -1)  # -1 = none processed
        line_num = -1
        session_id = tf_name.replace(".trajectory.jsonl", "")

        with open(tf) as f:
            for line in f:
                line_num += 1
                if line_num <= processed_up_to:
                    continue
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if entry.get("type") != "model.completed":
                    continue
                usage = entry.get("data", {}).get("usage")
                if not usage:
                    continue

                inp = usage.get("input", 0) or 0
                out = usage.get("output", 0) or 0
                cac = usage.get("cacheRead", 0) or 0
                rea = usage.get("reasoningTokens", 0) or 0
                total = usage.get("total", inp + out) or (inp + out)
                model = entry.get("modelId", "unknown")

                scan_usage["totalTokens"] += total
                scan_usage["inputTokens"] += inp
                scan_usage["outputTokens"] += out
                scan_usage["cacheRead"] += cac
                scan_usage["reasoningTokens"] += rea
                scan_usage["calls"] += 1
                if model not in scan_usage["models"]:
                    scan_usage["models"][model] = {"calls": 0, "tokens": 0}
                scan_usage["models"][model]["calls"] += 1
                scan_usage["models"][model]["tokens"] += total

        # Update cursor for this file
        if line_num >= 0:
            cursor[tf_name] = line_num

    write_trajectory_cursor(cursor)
    return scan_usage


def check_alert(config: dict, daily_usage: dict, used: int = None) -> Optional[dict]:
    """Check if we're approaching the daily limit. Returns alert dict or None.
    Uses 'used' for the metric if provided, otherwise computes based on budgetMetric config."""
    daily_limit = config.get("dailyTokenLimit", 1000000)
    if used is None:
        budget_metric = config.get("budgetMetric", "fresh")
        if budget_metric == "fresh":
            used = daily_usage.get("inputTokens", 0) + daily_usage.get("outputTokens", 0)
        else:
            used = daily_usage.get("totalTokens", 0)
    ratio = used / daily_limit if daily_limit > 0 else 0
    thresholds = config.get("alertThresholds", {"warning": 0.7, "critical": 0.9})
    cooldown_min = config.get("alertCooldownMinutes", 30)

    # Determine alert level
    level = None
    if ratio >= thresholds.get("critical", 0.9):
        level = "critical"
    elif ratio >= thresholds.get("warning", 0.7):
        level = "warning"

    if level is None:
        return None

    # Check cooldown
    if LAST_ALERT_FILE.exists():
        try:
            last = json.loads(LAST_ALERT_FILE.read_text())
            last_level = last.get("level")
            last_ts = last.get("timestamp")
            if last_level and last_ts:
                last_time = datetime.fromisoformat(last_ts)
                elapsed = (now_utc() - last_time).total_seconds() / 60
                # Only re-alert if level escalated or cooldown passed
                if level == last_level and elapsed < cooldown_min:
                    return None
        except (json.JSONDecodeError, ValueError):
            pass

    alert = {
        "level": level,
        "timestamp": now_utc().isoformat(),
        "used": used,
        "limit": daily_limit,
        "ratio": round(ratio, 3),
        "remaining": max(0, daily_limit - used),
        "calls": daily_usage.get("calls", 0),
        "date": daily_usage.get("date"),
        "models": daily_usage.get("models", {}),
    }
    ALERT_FILE.write_text(json.dumps(alert, indent=2))
    LAST_ALERT_FILE.write_text(json.dumps({"level": level, "timestamp": alert["timestamp"]}))
    return alert


def run(config: dict) -> dict:
    """Main scan cycle. Returns summary dict."""
    today = today_str()
    tracker = load_daily_tracker(today)

    # Scan for new usage
    new_usage = scan_new_usage(config)

    # Accumulate into tracker
    if new_usage["calls"] > 0:
        tracker["totalTokens"] += new_usage["totalTokens"]
        tracker["inputTokens"] += new_usage["inputTokens"]
        tracker["outputTokens"] += new_usage["outputTokens"]
        tracker["cacheRead"] += new_usage["cacheRead"]
        tracker["reasoningTokens"] += new_usage["reasoningTokens"]
        tracker["calls"] += new_usage["calls"]
        tracker["freshTokens"] = tracker["inputTokens"] + tracker["outputTokens"]
        # Per-model breakdown
        models = tracker.setdefault("models", {})
        for model, data in new_usage["models"].items():
            if model not in models:
                models[model] = {"calls": 0, "tokens": 0}
            models[model]["calls"] += data["calls"]
            models[model]["tokens"] += data["tokens"]
        tracker["lastUpdated"] = now_utc().isoformat()

    # Compute budget metric
    budget_metric = config.get("budgetMetric", "fresh")
    if budget_metric == "fresh":
        used_for_budget = tracker["inputTokens"] + tracker["outputTokens"]
        metric_label = "fresh (in+out)"
    else:
        used_for_budget = tracker["totalTokens"]
        metric_label = "total"

    save_daily_tracker(tracker)

    # Check alert using the budget metric
    alert = check_alert(config, tracker, used=used_for_budget)

    daily_limit = config.get("dailyTokenLimit", 1000000)
    ratio = round(used_for_budget / daily_limit, 3) if daily_limit > 0 else 0

    # Per-model limit checks
    model_alerts = {}
    model_limits = config.get("modelLimits", {})
    tracker_models = tracker.get("models", {})
    for model_id, limit_cfg in model_limits.items():
        md = tracker_models.get(model_id)
        if not md:
            continue
        m_used = md.get("tokens", 0)
        m_limit = limit_cfg["dailyLimit"]
        m_ratio = m_used / m_limit if m_limit > 0 else 0
        m_thresholds = {"warning": limit_cfg.get("warning", 0.7),
                        "critical": limit_cfg.get("critical", 0.9)}
        m_level = None
        if m_ratio >= m_thresholds["critical"]:
            m_level = "critical"
        elif m_ratio >= m_thresholds["warning"]:
            m_level = "warning"
        if m_level:
            model_alerts[model_id] = {
                "level": m_level,
                "used": m_used,
                "limit": m_limit,
                "ratio": round(m_ratio, 3),
                "remaining": max(0, m_limit - m_used),
            }

    # Merge model alerts into the main alert (upgrade if needed)
    if model_alerts and alert is None:
        # Create a combined alert from the worst model alert
        worst = max(model_alerts.values(), key=lambda x: x["ratio"])
        alert = {
            "level": worst["level"],
            "timestamp": now_utc().isoformat(),
            "used": used_for_budget,
            "limit": daily_limit,
            "ratio": round(ratio, 3),
            "remaining": max(0, daily_limit - used_for_budget),
            "calls": tracker.get("calls", 0),
            "date": today,
            "models": tracker.get("models", {}),
            "modelAlerts": model_alerts,
        }
        ALERT_FILE.write_text(json.dumps(alert, indent=2))
        LAST_ALERT_FILE.write_text(json.dumps({"level": alert["level"], "timestamp": alert["timestamp"]}))
    elif model_alerts and alert:
        alert["modelAlerts"] = model_alerts
        # Re-write alert with model data
        ALERT_FILE.write_text(json.dumps(alert, indent=2))

    summary = {
        "date": today,
        "newCalls": new_usage["calls"],
        "newTokens": new_usage["totalTokens"],
        "freshTokens": tracker["inputTokens"] + tracker["outputTokens"],
        "dailyTotal": used_for_budget,
        "dailyLimit": daily_limit,
        "ratio": ratio,
        "budgetMetric": metric_label,
        "alert": alert,
        "modelAlerts": model_alerts,
        "modelCounts": tracker.get("models", {}),
    }
    return summary


def print_summary(summary: dict):
    """Human-readable output."""
    metric = summary.get('budgetMetric', 'total')
    print(f"📊 Token Watch — {summary['date']} (metric: {metric})")
    print(f"   New this scan:  {summary['newCalls']} calls, {summary['newTokens']:,} tokens")
    print(f"   Fresh tokens:   {summary.get('freshTokens', 0):,}")
    print(f"   Daily total:    {summary['dailyTotal']:,} / {summary['dailyLimit']:,} tokens ({summary['ratio']*100:.1f}%)")
    # Per-model summary
    model_counts = summary.get("modelCounts", {})
    for model_id, data in model_counts.items():
        print(f"   {model_id}: {data['tokens']:,} tokens ({data['calls']} calls)", end="")
        malert = summary.get("modelAlerts", {}).get(model_id)
        if malert:
            icon = "🔴" if malert["level"] == "critical" else "⚠️"
            print(f"  {icon} {malert['level'].upper()} — {malert['ratio']*100:.1f}% of limit ({malert['remaining']:,} remaining)", end="")
        print()

    if summary["alert"]:
        a = summary["alert"]
        icon = "🔴" if a["level"] == "critical" else "⚠️"
        print(f"   {icon} ALERT: {a['level'].upper()} — {a['ratio']*100:.1f}% used (remaining: {a['remaining']:,})")
    else:
        print(f"   ✅ Within budget")


def format_notify_alert(alert: dict) -> str:
    """Format a short notification string from an alert dict."""
    level = alert.get("level", "unknown")
    icon = "🔴" if level == "critical" else "⚠️"
    ratio = alert.get("ratio", 0)
    remaining = alert.get("remaining", 0)
    calls = alert.get("calls", 0)
    date = alert.get("date", "")
    pct = round(ratio * 100, 1)
    lines = [
        f"{icon} Token Watch ALERT — {level.upper()}",
        f"   Date: {date}",
        f"   Usage: {pct}% (remaining: {remaining:,} tokens)",
        f"   Calls: {calls}",
    ]
    model_alerts = alert.get("modelAlerts", {})
    for model_id, ma in model_alerts.items():
        micon = "🔴" if ma["level"] == "critical" else "⚠️"
        lines.append(f"   {micon} {model_id}: {ma['level'].upper()} — {ma['ratio']*100:.1f}% (remaining: {ma['remaining']:,})")
    return "\n".join(lines)


def main():
    config = load_config()

    if "--reset-daily" in sys.argv:
        today = today_str()
        path = Path(str(DEFAULT_CONFIG.parent)) / f"daily-{today}.json"
        if path.exists():
            path.unlink()
        print(f"Reset daily tracker for {today}")
        if CURSOR_FILE.exists():
            CURSOR_FILE.unlink()
            print("Reset trajectory cursor")
        if ALERT_FILE.exists():
            ALERT_FILE.unlink()
        if LAST_ALERT_FILE.exists():
            LAST_ALERT_FILE.unlink()
        return 0

    if "--check-alert" in sys.argv:
        if ALERT_FILE.exists():
            sys.exit(1)
        sys.exit(0)

    summary = run(config)

    if "--notify" in sys.argv:
        alert = summary.get("alert")
        model_alerts = summary.get("modelAlerts", {})
        if alert or model_alerts:
            print(format_notify_alert(alert or {}))
        return 0

    if "--json" in sys.argv:
        print(json.dumps(summary, indent=2))
    else:
        print_summary(summary)

    return 0


if __name__ == "__main__":
    sys.exit(main())

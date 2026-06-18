# Changelog

## 2026-06-18 — Repo Launch

- Extracted from production ClawBox setup into standalone repo
- Sanitized all paths to use workspace-relative references
- Default config updated to 250M (ClawBox free plan) with DeepSeek Flash per-model limit
- Full documentation: README, ARCHITECTURE, SETUP, SKILL, CHANGELOG

## 2026-06-16 — Report Improvements

- Added `--notify` flag for one-shot alert formatting
- `token-watch-report.py`: added per-model breakdown to reports
- `token-watch-report.py`: added 30-day summary with average + call count
- `token-watch-report.py`: model name shortening for Telegram mobile width

## 2026-06-14 — Per-Model Limits

- Added `modelLimits` config for per-model daily limits
- Per-model alerts merged into global alert or create combined alert
- `token-watch-report.py`: classifies cloud vs local models for stacked bars

## 2026-06-12 — Budget Metric System

- Added `budgetMetric` config: `"total"` (all bytes) or `"fresh"` (input+output)
- `token-bar.py`: respects budgetMetric for display
- Track `freshTokens` in daily files as computed convenience field

## 2026-06-11 — Daily Report System

- `token-watch-report.py` created: 7-day history with stacked bars
- Trend arrows (↑↓→) for day-over-day comparison
- Budget projection: "at this rate you'll run out in N days"
- `token-watch-daily-report` cron job at 22:00

## 2026-06-09 — Daily Check Script

- `token-watch-daily-check.sh`: self-notifying wrapper for report
- `token-bar.py`: quick one-line progress bar for dashboards

## 2026-06-08 — Telegram Integration

- `telegram-send.py` created: sends files as Telegram messages
- Reads bot token from OpenClaw config
- Handles message splitting at 4096 char limit
- Retries with markdown disabled on parse errors
- `token-watch-check.sh`: auto-sends alert.json to Telegram

## 2026-06-03 — Initial Implementation

- `token-watch.py` created: scanning, accumulation, budget check
- Config system with thresholds and cooldown
- Cursor-based incremental processing
- Daily tracker files with per-model breakdown
- Initial cron job registration

# Software Engineer — Daily Work Register

A local developer-productivity **CLI (`dwr`)** and **Windows Desktop Application (`DailyWorkRegister.exe`)** backed by the same local SQLite database (`data/work_register.db`).

## 1. Developer CLI (`dwr`)

Run `dwr` from any terminal:

```powershell
# Quick 1-line daily logging (plus automatic git branch/commits/files sync)
dwr log --hours 8 --project "Core API" --done "ENG-42: Fix N+1 query" --tech "PostgreSQL: Composite index" --git-sync

# Interactive 5-minute wrap-up prompt
dwr log -i

# Task & bug tracking for today
dwr task add "Refactor retry middleware" --ticket ENG-45 --priority High
dwr task done ENG-45
dwr task list
dwr bug add --problem "Timeout on /orders" --root-cause "Missing index" --solution "Added idx_orders_user" --result "p95 900ms -> 120ms"

# Sync git branch, today's commits, and modified files into Section E
dwr git-sync

# Terminal Dashboard (KPIs, 60-day heatmap, weekly chart, top tech, recent logs)
dwr dash

# Standup generator (with clipboard copy)
dwr standup --copy

# Weekly / Monthly rollups & Resume Achievement Bank
dwr weekly --save
dwr monthly --save
dwr resume add --work "Orders API" --challenge "N+1 queries" --action "Added composite index" --result "p95 900ms -> 120ms"
dwr resume list
dwr search "composite index"
dwr export --json backup.json

# Open the Desktop GUI window anytime
dwr ui
```

## 2. Windows Desktop App (`DailyWorkRegister.exe`)

Double-click **[DailyWorkRegister.exe](DailyWorkRegister.exe)** to launch the standalone desktop window with full visual Dashboard, Daily Work Log (Sections A–I), Weekly & Monthly Summaries, Resume Achievement Bank, Rules checklist, and JSON/Markdown export.

## Running Tests

```powershell
python -m unittest discover -s tests -v
```

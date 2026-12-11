"""Developer-productivity CLI (`dwr`) for Software Engineer Daily Work Register."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table

from app import format_daily_markdown, get_data_dir
from db import WorkRegisterDB, default_daily_payload

console = Console()


def resolve_db(db_arg: str = "") -> WorkRegisterDB:
    if db_arg:
        return WorkRegisterDB(Path(db_arg))
    data_dir = get_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    return WorkRegisterDB(data_dir / "work_register.db")


def _today_iso() -> str:
    return date.today().isoformat()


def _monday_iso(target: date | None = None) -> str:
    dt = target or date.today()
    return (dt - timedelta(days=dt.weekday())).isoformat()


def _copy_to_clipboard(text: str) -> bool:
    try:
        subprocess.run(
            ["clip"],
            input=text.encode("utf-16-le"),
            check=True,
        )
        return True
    except Exception:
        return False


def _run_git(repo: Path, args: list[str]) -> str:
    try:
        res = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip()
    except Exception:
        return ""


def collect_git_activity(repo_dir: Path, log_date: str) -> dict[str, str]:
    """Collect branch, commits on `log_date`, and modified files from a git repo."""
    inside = _run_git(repo_dir, ["rev-parse", "--is-inside-work-tree"])
    if inside != "true":
        raise ValueError(f"Not a git repository: {repo_dir}")

    branch = _run_git(repo_dir, ["branch", "--show-current"]) or _run_git(
        repo_dir, ["rev-parse", "--short", "HEAD"]
    )
    commits_raw = _run_git(
        repo_dir,
        [
            "log",
            f"--since={log_date} 00:00:00",
            f"--until={log_date} 23:59:59",
            "--oneline",
        ],
    )
    commit_lines = [line.strip() for line in commits_raw.splitlines() if line.strip()]
    commits_str = (
        f"{len(commit_lines)} commit(s): " + "; ".join(commit_lines[:6])
        if commit_lines
        else ""
    )

    # Files changed in today's commits + current working tree changes
    files_set: list[str] = []
    committed_files = _run_git(
        repo_dir,
        [
            "log",
            f"--since={log_date} 00:00:00",
            f"--until={log_date} 23:59:59",
            "--name-only",
            "--pretty=format:",
        ],
    )
    for line in committed_files.splitlines():
        name = line.strip()
        if name and name not in files_set:
            files_set.append(name)

    dirty_files = _run_git(repo_dir, ["status", "--short"])
    for line in dirty_files.splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) == 2 and parts[1] not in files_set:
            files_set.append(parts[1])

    return {
        "branch": branch,
        "commits": commits_str,
        "files_modified": ", ".join(files_set[:15]),
    }


def _get_or_init_daily(db: WorkRegisterDB, log_date: str) -> dict[str, Any]:
    existing = db.get_daily_log(log_date)
    if existing:
        return existing
    payload = default_daily_payload(log_date)
    payload.update(db.get_latest_daily_metadata())
    payload["tasks"] = []
    return payload


def _parse_task_spec(spec: str, status: str, priority: str) -> dict[str, str]:
    ticket_id = ""
    desc = spec.strip()
    if ":" in desc:
        left, right = desc.split(":", 1)
        if left.strip() and " " not in left.strip():
            ticket_id = left.strip()
            desc = right.strip()
    return {
        "ticket_id": ticket_id,
        "description": desc,
        "priority": priority,
        "status": status,
    }


# --- Subcommand Handlers ---


def cmd_log(args: argparse.Namespace, db: WorkRegisterDB) -> int:
    log_date = args.date or _today_iso()
    entry = _get_or_init_daily(db, log_date)

    has_flags = any(
        [
            args.hours is not None,
            args.project,
            args.manager,
            args.location,
            args.done,
            args.task,
            args.tech,
            args.bug,
            args.accomplished,
            args.challenging,
            args.learned,
            args.tomorrow,
            args.impact,
            args.git_sync,
        ]
    )

    if args.interactive or not has_flags:
        console.print(Panel(f"[bold cyan]Quick Daily Log — {log_date}[/bold cyan]", expand=False))
        hrs_str = Prompt.ask("Working Hours", default=str(entry.get("working_hours") or 8.0))
        try:
            entry["working_hours"] = float(hrs_str)
        except ValueError:
            pass
        entry["team_project"] = Prompt.ask("Team / Project", default=entry.get("team_project") or "")
        entry["work_location"] = Prompt.ask(
            "Location (Office/Remote/Hybrid)", default=entry.get("work_location") or "Remote"
        )
        done_desc = Prompt.ask("Completed task (optional, e.g. ENG-12: Fix timeout)", default="")
        if done_desc.strip():
            entry["tasks"].append(_parse_task_spec(done_desc, status="Done", priority="Medium"))
        acc = Prompt.ask(
            "What did you accomplish today?",
            default=entry["summary"].get("accomplished") or "",
        )
        entry["summary"]["accomplished"] = acc
        lrn = Prompt.ask(
            "Key learning today (optional)",
            default=entry["summary"].get("learned") or "",
        )
        entry["summary"]["learned"] = lrn
        nxt = Prompt.ask(
            "Focus for tomorrow (optional)",
            default=entry["summary"].get("focus_tomorrow") or "",
        )
        entry["summary"]["focus_tomorrow"] = nxt
    else:
        if args.hours is not None:
            entry["working_hours"] = args.hours
        if args.project:
            entry["team_project"] = args.project
        if args.manager:
            entry["manager_mentor"] = args.manager
        if args.location:
            entry["work_location"] = args.location

        for spec in args.done or []:
            entry["tasks"].append(_parse_task_spec(spec, status="Done", priority="Medium"))
        for spec in args.task or []:
            entry["tasks"].append(_parse_task_spec(spec, status="In Progress", priority="Medium"))

        for tech_spec in args.tech or []:
            if ":" in tech_spec:
                tool, usage = tech_spec.split(":", 1)
            else:
                tool, usage = tech_spec, "Used during development"
            tool, usage = tool.strip(), usage.strip()
            updated = False
            for row in entry["technologies"]:
                if row.get("tool", "").lower() == tool.lower():
                    row["usage"] = usage
                    updated = True
                    break
            if not updated:
                entry["technologies"].append({"tool": tool, "usage": usage})

        for bug_spec in args.bug or []:
            parts = [p.strip() for p in bug_spec.split("::")]
            entry["bugs"].append(
                {
                    "problem": parts[0] if len(parts) > 0 else "",
                    "root_cause": parts[1] if len(parts) > 1 else "",
                    "solution": parts[2] if len(parts) > 2 else "",
                    "result": parts[3] if len(parts) > 3 else "",
                }
            )

        if args.accomplished:
            entry["summary"]["accomplished"] = args.accomplished
            entry["deliverables"]["completed_today"] = args.accomplished
            entry["deliverables"]["completed_checked"] = True
        if args.challenging:
            entry["summary"]["challenging"] = args.challenging
        if args.learned:
            entry["summary"]["learned"] = args.learned
        if args.tomorrow:
            entry["summary"]["focus_tomorrow"] = args.tomorrow
            entry["deliverables"]["next_day_plan"] = args.tomorrow
        if args.impact:
            entry["impact"]["other_impact"] = args.impact

        if args.git_sync:
            git_info = collect_git_activity(Path(args.repo).resolve(), log_date)
            for k, v in git_info.items():
                if v:
                    entry["git"][k] = v

    saved = db.upsert_daily_log(entry)
    console.print(
        f"[green]✓ Saved daily log for {saved['log_date']}[/green] "
        f"({saved['working_hours']}h, {len(saved['tasks'])} tasks, {len(saved['bugs'])} bugs)"
    )
    return 0


def cmd_task(args: argparse.Namespace, db: WorkRegisterDB) -> int:
    log_date = args.date or _today_iso()
    entry = _get_or_init_daily(db, log_date)

    if args.task_action == "list":
        tasks = [t for t in entry["tasks"] if t.get("description") or t.get("ticket_id")]
        if not tasks:
            console.print(f"[dim]No tasks logged for {log_date}.[/dim]")
            return 0
        tbl = Table(title=f"Tasks — {log_date}", box=box.ROUNDED)
        tbl.add_column("#", style="dim", width=4)
        tbl.add_column("Ticket", style="cyan")
        tbl.add_column("Description")
        tbl.add_column("Priority")
        tbl.add_column("Status")
        for idx, t in enumerate(tasks, start=1):
            st = t.get("status", "Todo")
            st_style = "green" if st.lower() == "done" else "yellow"
            tbl.add_row(
                str(idx),
                t.get("ticket_id") or "-",
                t.get("description") or "",
                t.get("priority") or "Medium",
                f"[{st_style}]{st}[/{st_style}]",
            )
        console.print(tbl)
        return 0

    if args.task_action == "add":
        entry["tasks"].append(
            {
                "ticket_id": args.ticket or "",
                "description": args.description,
                "priority": args.priority,
                "status": args.status,
            }
        )
        db.upsert_daily_log(entry)
        console.print(f"[green]✓ Added task to {log_date}:[/green] {args.description}")
        return 0

    if args.task_action == "done":
        target = args.target.strip()
        matched = False
        if target.isdigit():
            idx = int(target) - 1
            if 0 <= idx < len(entry["tasks"]):
                entry["tasks"][idx]["status"] = "Done"
                matched = True
        else:
            for t in entry["tasks"]:
                if (t.get("ticket_id") or "").lower() == target.lower():
                    t["status"] = "Done"
                    matched = True
        if not matched:
            console.print(f"[red]Task '{target}' not found in {log_date}.[/red]")
            return 1
        db.upsert_daily_log(entry)
        console.print(f"[green]✓ Marked '{target}' as Done ({log_date}).[/green]")
        return 0

    return 1


def cmd_bug(args: argparse.Namespace, db: WorkRegisterDB) -> int:
    log_date = args.date or _today_iso()
    entry = _get_or_init_daily(db, log_date)

    if args.bug_action == "list":
        bugs = entry["bugs"]
        if not bugs:
            console.print(f"[dim]No bugs logged for {log_date}.[/dim]")
            return 0
        tbl = Table(title=f"Bugs & Problems Solved — {log_date}", box=box.ROUNDED)
        tbl.add_column("#", width=4)
        tbl.add_column("Problem")
        tbl.add_column("Root Cause")
        tbl.add_column("Solution")
        tbl.add_column("Result", style="green")
        for idx, b in enumerate(bugs, start=1):
            tbl.add_row(str(idx), b.get("problem", ""), b.get("root_cause", ""), b.get("solution", ""), b.get("result", ""))
        console.print(tbl)
        return 0

    if args.bug_action == "add":
        entry["bugs"].append(
            {
                "problem": args.problem,
                "root_cause": args.root_cause or "",
                "solution": args.solution or "",
                "result": args.result or "",
            }
        )
        db.upsert_daily_log(entry)
        console.print(f"[green]✓ Recorded bug solution for {log_date}.[/green]")
        return 0
    return 1


def cmd_git_sync(args: argparse.Namespace, db: WorkRegisterDB) -> int:
    log_date = args.date or _today_iso()
    repo = Path(args.repo).resolve()
    info = collect_git_activity(repo, log_date)
    entry = _get_or_init_daily(db, log_date)
    for k, v in info.items():
        if v:
            entry["git"][k] = v
    db.upsert_daily_log(entry)
    console.print(
        Panel(
            f"[bold]Branch:[/bold] {info['branch'] or '-'}\n"
            f"[bold]Commits:[/bold] {info['commits'] or 'None today'}\n"
            f"[bold]Files:[/bold] {info['files_modified'] or '-'}",
            title=f"Git Synced -> {log_date}",
            border_style="green",
        )
    )
    return 0


def cmd_dash(args: argparse.Namespace, db: WorkRegisterDB) -> int:
    data = db.get_dashboard_data(days_range=args.days)
    k = data["kpis"]

    kpi_tbl = Table(title="Engineering Work Dashboard", box=box.ROUNDED, expand=True)
    kpi_tbl.add_column("Logged Days", justify="center")
    kpi_tbl.add_column("Total Hours", justify="center")
    kpi_tbl.add_column("Tasks Done", justify="center")
    kpi_tbl.add_column("Bugs Solved", justify="center")
    kpi_tbl.add_column("Git Velocity", justify="center")
    kpi_tbl.add_column("Resume Bullets", justify="center")
    kpi_tbl.add_column("Streak", justify="center")
    kpi_tbl.add_row(
        f"[bold]{k['total_days']}[/bold]",
        f"[bold]{k['total_hours']}h[/bold] ({k['avg_hours_per_day']}h/d)",
        f"[bold]{k['tasks_done']}/{k['total_tasks']}[/bold] ({k['completion_rate']}%)",
        f"[bold]{k['bugs_solved']}[/bold]",
        f"{k['prs_opened']} PRs • {k['commits_logged']} commits • {k['reviews_completed']} rev",
        f"[bold]{k['resume_bullets']}[/bold]",
        f"[cyan]{k['current_streak']}d[/cyan]",
    )
    console.print(kpi_tbl)

    # Terminal Consistency Heatmap
    heat_cells = []
    for cell in data["heatmap"][-60:]:
        if not cell["logged"]:
            heat_cells.append("[dim]□[/dim]")
        elif cell["hours"] >= 8 or cell["tasks_done"] >= 3:
            heat_cells.append("[bright_cyan]■[/bright_cyan]")
        elif cell["hours"] >= 4 or cell["tasks_done"] >= 1:
            heat_cells.append("[blue]■[/blue]")
        else:
            heat_cells.append("[dark_blue]■[/dark_blue]")
    console.print(Panel(" ".join(heat_cells), title=f"Consistency (Last {min(60, len(data['heatmap']))} Days)"))

    # Weekly trend bars
    if data["weekly_trend"]:
        max_h = max([w["hours"] for w in data["weekly_trend"]] + [10])
        lines = []
        for w in data["weekly_trend"]:
            bar_len = int((w["hours"] / max_h) * 28)
            bar = "█" * max(1, bar_len)
            lines.append(f"{w['week_start']}  [blue]{bar:<28}[/blue]  {w['hours']}h ({w['tasks_done']} done)")
        console.print(Panel("\n".join(lines), title="Weekly Hours & Tasks"))

    # Top tech
    techs = [t for t in data["top_technologies"] if t["count"] > 0]
    if techs:
        tech_str = "  |  ".join(f"[cyan]{t['name']}[/cyan]: {t['count']}" for t in techs[:8])
        console.print(Panel(tech_str, title="Top Stack"))

    # Recent logs
    if data["recent_logs"]:
        rec_tbl = Table(title="Recent Daily Logs", box=box.SIMPLE, expand=True)
        rec_tbl.add_column("Date", style="cyan")
        rec_tbl.add_column("Project")
        rec_tbl.add_column("Hours", justify="right")
        rec_tbl.add_column("Tasks", justify="right")
        rec_tbl.add_column("Bugs", justify="right")
        rec_tbl.add_column("Accomplished")
        for r in data["recent_logs"]:
            rec_tbl.add_row(
                f"{r['log_date']} ({r['day_of_week'][:3]})",
                r["team_project"] or "-",
                f"{r['working_hours']}h",
                str(r["tasks_count"]),
                str(r["bugs_count"]),
                (r["accomplished"] or "-")[:60],
            )
        console.print(rec_tbl)
    return 0


def _format_task_bullet(t: dict[str, Any], include_status: bool = False) -> str:
    tid = t.get("ticket_id") or ""
    prefix = f"[{tid}] " if tid else ""
    suffix = f" ({t.get('status')})" if include_status else ""
    return f"- {prefix}{t.get('description') or ''}{suffix}"


def cmd_standup(args: argparse.Namespace, db: WorkRegisterDB) -> int:
    logs = db.list_daily_logs(limit=1)
    if not logs:
        console.print("[yellow]No daily logs found yet. Run `dwr log` first.[/yellow]")
        return 0
    src = logs[0]
    done = [
        _format_task_bullet(t)
        for t in src["tasks"]
        if (t.get("status") or "").lower() == "done" and (t.get("description") or t.get("ticket_id"))
    ]
    todo = [
        _format_task_bullet(t, include_status=True)
        for t in src["tasks"]
        if (t.get("status") or "").lower() != "done" and (t.get("description") or t.get("ticket_id"))
    ]
    text = "\n".join(
        [
            f"Standup Update (from {src['log_date']}):",
            "",
            "Completed:",
            *(done or [f"- {src['deliverables'].get('completed_today') or src['summary'].get('accomplished') or 'See daily log'}"]),
            "",
            "Today / Next:",
            *(todo or [f"- {src['deliverables'].get('next_day_plan') or src['summary'].get('focus_tomorrow') or 'Continue sprint tasks'}"]),
            "",
            f"Blockers: {src['deliverables'].get('blockers') or 'None'}",
        ]
    )
    console.print(Panel(text, title="Daily Standup", border_style="cyan"))
    if args.copy:
        if _copy_to_clipboard(text):
            console.print("[green]✓ Copied standup to clipboard.[/green]")
        else:
            console.print("[yellow]Could not copy to clipboard.[/yellow]")
    return 0


def cmd_show(args: argparse.Namespace, db: WorkRegisterDB) -> int:
    target = args.date or _today_iso()
    item = db.get_daily_log(target)
    if not item:
        console.print(f"[yellow]No daily log found for {target}.[/yellow]")
        return 1
    console.print(format_daily_markdown(item))
    return 0


def cmd_weekly(args: argparse.Namespace, db: WorkRegisterDB) -> int:
    week_start = args.week or _monday_iso()
    draft = db.compile_weekly_draft(week_start)
    if args.save:
        db.upsert_weekly_summary(draft)
        console.print(f"[green]✓ Saved weekly summary for {week_start} -> {draft['week_end']}[/green]")
    if args.md:
        lines = [f"# Weekly Engineering Summary ({draft['week_start']} to {draft['week_end']})", ""]
        for k, v in draft["summary"].items():
            lines.extend([f"## {k.replace('_', ' ').title()}", v or "-", ""])
        print("\n".join(lines))
        return 0
    tbl = Table(title=f"Weekly Summary ({draft['week_start']} to {draft['week_end']}) — {draft['source_days_count']} day(s)", box=box.ROUNDED)
    tbl.add_column("Category", style="cyan", width=22)
    tbl.add_column("Summary")
    for k, v in draft["summary"].items():
        tbl.add_row(k.replace("_", " ").title(), v or "-")
    console.print(tbl)
    return 0


def cmd_monthly(args: argparse.Namespace, db: WorkRegisterDB) -> int:
    month_key = args.month or _today_iso()[:7]
    draft = db.compile_monthly_draft(month_key)
    if args.save:
        db.upsert_monthly_summary(draft)
        console.print(f"[green]✓ Saved monthly summary for {month_key}[/green]")
    if args.md:
        lines = [f"# Monthly Engineering Summary — {month_key}", ""]
        for k, v in draft["metrics"].items():
            lines.extend([f"## {k.replace('_', ' ').title()}", v or "-", ""])
        print("\n".join(lines))
        return 0
    tbl = Table(title=f"Monthly Summary ({month_key}) — {draft['source_days_count']} day(s)", box=box.ROUNDED)
    tbl.add_column("Metric", style="cyan", width=26)
    tbl.add_column("Record")
    for k, v in draft["metrics"].items():
        tbl.add_row(k.replace("_", " ").title(), v or "-")
    console.print(tbl)
    return 0


def cmd_resume(args: argparse.Namespace, db: WorkRegisterDB) -> int:
    if args.resume_action == "list":
        items = db.list_resume_achievements()
        if not items:
            console.print("[dim]No resume achievements saved yet.[/dim]")
            return 0
        tbl = Table(title="Resume Achievement Bank", box=box.ROUNDED)
        tbl.add_column("ID", width=4)
        tbl.add_column("Work", style="cyan")
        tbl.add_column("Result")
        tbl.add_column("Resume Bullet")
        for it in items:
            tbl.add_row(str(it["id"]), it["engineering_work"], it["measurable_result"], it["resume_bullet"])
        console.print(tbl)
        return 0

    if args.resume_action == "add":
        bullet = args.bullet
        if not bullet:
            parts = [p for p in [args.action, args.work, args.challenge, args.result] if p]
            bullet = ", ".join(parts) + ("." if parts else "")
        created = db.create_resume_achievement(
            {
                "engineering_work": args.work or "",
                "technical_challenge": args.challenge or "",
                "action_taken": args.action or "",
                "measurable_result": args.result or "",
                "resume_bullet": bullet,
                "source_date": args.date or _today_iso(),
                "tags": args.tags or "",
            }
        )
        console.print(f"[green]✓ Added resume bullet #{created['id']}:[/green] {created['resume_bullet']}")
        return 0

    if args.resume_action == "export":
        for it in db.list_resume_achievements():
            if it["resume_bullet"]:
                print(f"- {it['resume_bullet']}")
        return 0
    return 1


def cmd_search(args: argparse.Namespace, db: WorkRegisterDB) -> int:
    res = db.search(args.query)
    if not res["daily_logs"] and not res["resume_achievements"]:
        console.print(f"[dim]No matches for '{args.query}'.[/dim]")
        return 0
    if res["daily_logs"]:
        tbl = Table(title=f"Daily Logs matching '{args.query}'", box=box.SIMPLE)
        tbl.add_column("Date", style="cyan")
        tbl.add_column("Project")
        tbl.add_column("Hours")
        tbl.add_column("Accomplished")
        for d in res["daily_logs"]:
            tbl.add_row(d["log_date"], d["team_project"] or "-", f"{d['working_hours']}h", d["accomplished"] or "-")
        console.print(tbl)
    if res["resume_achievements"]:
        tbl = Table(title=f"Resume Bullets matching '{args.query}'", box=box.SIMPLE)
        tbl.add_column("ID", width=4)
        tbl.add_column("Bullet")
        for r in res["resume_achievements"]:
            tbl.add_row(str(r["id"]), r["resume_bullet"] or r["engineering_work"])
        console.print(tbl)
    return 0


def cmd_export(args: argparse.Namespace, db: WorkRegisterDB) -> int:
    if args.json is not None:
        bundle = db.export_all_json()
        text = json.dumps(bundle, indent=2, ensure_ascii=False)
        if args.json == "-":
            print(text)
        else:
            out = Path(args.json)
            out.write_text(text, encoding="utf-8")
            console.print(f"[green]✓ Exported JSON backup to {out}[/green]")
        return 0
    target = args.date or _today_iso()
    item = db.get_daily_log(target)
    if not item:
        console.print(f"[red]No daily log found for {target}.[/red]")
        return 1
    md = format_daily_markdown(item)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        console.print(f"[green]✓ Exported Markdown to {args.out}[/green]")
    else:
        print(md)
    return 0


def cmd_ui(args: argparse.Namespace, _db: WorkRegisterDB) -> int:
    root = Path(__file__).resolve().parent
    exe_path = root / "DailyWorkRegister.exe"
    if exe_path.is_file() and not args.from_source:
        subprocess.Popen([str(exe_path)])
        console.print(f"[green]Launched {exe_path}[/green]")
        return 0
    subprocess.Popen([sys.executable, str(root / "app.py")])
    console.print("[green]Launched Desktop UI from app.py[/green]")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dwr",
        description="Software Engineer Daily Work Register — Developer Productivity CLI",
    )
    parser.add_argument("--db", default="", help="Optional custom SQLite database path")

    sub = parser.add_subparsers(dest="command", required=True)

    # dwr log
    p_log = sub.add_parser("log", aliases=["add"], help="Log today's engineering work (flags or interactive)")
    p_log.add_argument("-d", "--date", help="YYYY-MM-DD (default: today)")
    p_log.add_argument("-H", "--hours", type=float, help="Working hours")
    p_log.add_argument("-p", "--project", help="Team / Project")
    p_log.add_argument("-m", "--manager", help="Manager / Mentor")
    p_log.add_argument("-l", "--location", choices=["Office", "Remote", "Hybrid"])
    p_log.add_argument("--done", action="append", help="Add completed task ('TICKET: description' or 'description')")
    p_log.add_argument("--task", action="append", help="Add active task ('TICKET: description' or 'description')")
    p_log.add_argument("--tech", action="append", help="Add tech usage ('Python: Async worker')")
    p_log.add_argument("--bug", action="append", help="Add bug ('problem :: root cause :: solution :: result')")
    p_log.add_argument("-a", "--accomplished", help="End-of-day accomplishment summary")
    p_log.add_argument("--challenging", help="What was technically challenging?")
    p_log.add_argument("--learned", help="What did I learn?")
    p_log.add_argument("--tomorrow", help="What should I focus on tomorrow?")
    p_log.add_argument("--impact", help="Measurable impact")
    p_log.add_argument("--git-sync", action="store_true", help="Pull today's branch/commits/files from git repo")
    p_log.add_argument("--repo", default=".", help="Git repo directory for --git-sync")
    p_log.add_argument("-i", "--interactive", action="store_true", help="Interactive quick wrap-up")

    # dwr task
    p_task = sub.add_parser("task", help="Manage daily tasks & tickets")
    task_sub = p_task.add_subparsers(dest="task_action", required=True)
    t_list = task_sub.add_parser("list", help="List tasks")
    t_list.add_argument("-d", "--date")
    t_add = task_sub.add_parser("add", help="Add a task")
    t_add.add_argument("description")
    t_add.add_argument("--ticket", default="")
    t_add.add_argument("--priority", default="Medium", choices=["Low", "Medium", "High", "Critical"])
    t_add.add_argument("--status", default="In Progress", choices=["Todo", "In Progress", "In Review", "Blocked", "Done"])
    t_add.add_argument("-d", "--date")
    t_done = task_sub.add_parser("done", help="Mark task done by # or ticket ID")
    t_done.add_argument("target")
    t_done.add_argument("-d", "--date")

    # dwr bug
    p_bug = sub.add_parser("bug", help="Log or list bugs & root-cause solutions")
    bug_sub = p_bug.add_subparsers(dest="bug_action", required=True)
    b_list = bug_sub.add_parser("list", help="List bugs")
    b_list.add_argument("-d", "--date")
    b_add = bug_sub.add_parser("add", help="Add a solved bug")
    b_add.add_argument("--problem", required=True)
    b_add.add_argument("--root-cause", default="")
    b_add.add_argument("--solution", default="")
    b_add.add_argument("--result", default="")
    b_add.add_argument("-d", "--date")

    # dwr git-sync
    p_gs = sub.add_parser("git-sync", help="Sync current git repo commits/branch/files into daily log")
    p_gs.add_argument("-d", "--date")
    p_gs.add_argument("--repo", default=".")

    # dwr dash
    p_dash = sub.add_parser("dash", help="Show terminal KPI dashboard & consistency heatmap")
    p_dash.add_argument("--days", type=int, default=90)

    # dwr standup
    p_su = sub.add_parser("standup", help="Generate standup update from latest daily log")
    p_su.add_argument("--copy", action="store_true", help="Copy to Windows clipboard")

    # dwr show
    p_show = sub.add_parser("show", help="Print a daily log in Markdown")
    p_show.add_argument("date", nargs="?", help="YYYY-MM-DD (default: today)")

    # dwr weekly
    p_wk = sub.add_parser("weekly", help="Compile or save weekly summary")
    p_wk.add_argument("--week", help="Monday YYYY-MM-DD")
    p_wk.add_argument("--save", action="store_true")
    p_wk.add_argument("--md", action="store_true")

    # dwr monthly
    p_mo = sub.add_parser("monthly", help="Compile or save monthly summary")
    p_mo.add_argument("--month", help="YYYY-MM")
    p_mo.add_argument("--save", action="store_true")
    p_mo.add_argument("--md", action="store_true")

    # dwr resume
    p_res = sub.add_parser("resume", help="Manage Resume Achievement Bank")
    res_sub = p_res.add_subparsers(dest="resume_action", required=True)
    res_sub.add_parser("list", help="List resume achievements")
    res_sub.add_parser("export", help="Print all resume bullets as Markdown list")
    r_add = res_sub.add_parser("add", help="Add a resume achievement")
    r_add.add_argument("--work", required=True)
    r_add.add_argument("--challenge", default="")
    r_add.add_argument("--action", default="")
    r_add.add_argument("--result", default="")
    r_add.add_argument("--bullet", default="")
    r_add.add_argument("--tags", default="")
    r_add.add_argument("-d", "--date", default="")

    # dwr search
    p_src = sub.add_parser("search", help="Search daily logs and resume bullets")
    p_src.add_argument("query")

    # dwr export
    p_exp = sub.add_parser("export", help="Export daily Markdown or full JSON backup")
    p_exp.add_argument("-d", "--date")
    p_exp.add_argument("--out", help="Output Markdown path")
    p_exp.add_argument("--json", nargs="?", const="-", help="Export full JSON backup ('-' for stdout or file path)")

    # dwr ui
    p_ui = sub.add_parser("ui", aliases=["gui"], help="Open the Desktop GUI window")
    p_ui.add_argument("--from-source", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    db = resolve_db(args.db)

    dispatch = {
        "log": cmd_log,
        "add": cmd_log,
        "task": cmd_task,
        "bug": cmd_bug,
        "git-sync": cmd_git_sync,
        "dash": cmd_dash,
        "standup": cmd_standup,
        "show": cmd_show,
        "weekly": cmd_weekly,
        "monthly": cmd_monthly,
        "resume": cmd_resume,
        "search": cmd_search,
        "export": cmd_export,
        "ui": cmd_ui,
        "gui": cmd_ui,
    }
    handler = dispatch[args.command]
    return handler(args, db)


if __name__ == "__main__":
    raise SystemExit(main())

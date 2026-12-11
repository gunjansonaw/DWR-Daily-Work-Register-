"""SQLite persistence, analytics, aggregation, and export helpers for the Daily Work Register."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

DEFAULT_TECH_STACK = [
    "Python",
    "FastAPI / Django",
    "PostgreSQL / SQL",
    "Git / GitHub",
    "Docker / Kubernetes",
    "AWS / Cloud",
]

TECH_WORK_CATEGORIES = [
    ("feature_dev", "Feature Development"),
    ("backend_api", "Backend / API Development"),
    ("frontend_dev", "Frontend Development"),
    ("database_sql", "Database / SQL Work"),
    ("infra_devops", "Infrastructure / DevOps"),
    ("testing_debugging", "Testing / Debugging"),
    ("refactoring_opt", "Code Refactoring / Optimization"),
]

REGISTER_RULES = [
    {
        "id": "five_ten_mins",
        "title": "5–10 Minutes Daily",
        "description": "Update this page before wrapping up work to keep entries accurate without context switching.",
    },
    {
        "id": "technical_details",
        "title": "Record Technical Details",
        "description": "Include concrete implementation specifics (e.g., query optimizations, concurrency edge cases) rather than vague task titles.",
    },
    {
        "id": "traceability_links",
        "title": "Include Traceability Links",
        "description": "Reference ticket IDs, PR links, commit hashes, or design doc links for future verification.",
    },
    {
        "id": "problems_solutions",
        "title": "Record Problems and Solutions",
        "description": "Document not only what failed, but the exact root cause analysis and resolution steps.",
    },
    {
        "id": "feedback_decisions",
        "title": "Capture Feedback and Decisions",
        "description": "Note down architecture decisions, tradeoffs accepted, and code review advice given by peers.",
    },
    {
        "id": "consolidate_regularly",
        "title": "Consolidate Regularly",
        "description": "Update weekly and monthly summaries to minimize prep time during formal reviews.",
    },
    {
        "id": "protect_confidentiality",
        "title": "Protect Confidentiality",
        "description": "Never paste raw customer data, private API keys, proprietary access credentials, or restricted source code into this log.",
    },
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _loads_json(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def _dumps_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _extract_count_or_items(text: str) -> int:
    """Estimate item count from text like '3', '4 commits (a, b)', or comma/newline separated items."""
    cleaned = (text or "").strip()
    if not cleaned:
        return 0
    leading_num = re.match(r"^(\d+)\b", cleaned)
    if leading_num:
        return int(leading_num.group(1))
    # Count non-empty lines or comma/semicolon-separated entries
    lines = [line.strip() for line in re.split(r"[\n,;]+", cleaned) if line.strip()]
    return len(lines)


def _day_name_from_iso(iso_date: str) -> str:
    try:
        dt = date.fromisoformat(iso_date)
        return dt.strftime("%A")
    except ValueError:
        return ""


def default_daily_payload(log_date: str | None = None) -> dict[str, Any]:
    target_date = log_date or date.today().isoformat()
    return {
        "log_date": target_date,
        "day_of_week": _day_name_from_iso(target_date),
        "working_hours": 8.0,
        "team_project": "",
        "manager_mentor": "",
        "work_location": "Remote",
        "tasks": [
            {"ticket_id": "", "description": "", "priority": "Medium", "status": "Todo"}
        ],
        "technical_work": {key: "" for key, _ in TECH_WORK_CATEGORIES},
        "technologies": [{"tool": name, "usage": ""} for name in DEFAULT_TECH_STACK],
        "bugs": [],
        "git": {
            "branch": "",
            "commits": "",
            "prs_opened": "",
            "reviews_completed": "",
            "reviews_received": "",
            "files_modified": "",
            "tests_written": "",
        },
        "deliverables": {
            "completed_today": "",
            "still_in_progress": "",
            "pending_tasks": "",
            "blockers": "",
            "next_day_plan": "",
            "completed_checked": False,
            "in_progress_checked": False,
            "pending_checked": False,
            "blockers_checked": False,
            "next_plan_checked": False,
        },
        "learnings": {
            "new_concepts": "",
            "architecture_insights": "",
            "feedback_received": "",
            "mistakes_improvements": "",
            "docs_resources": "",
        },
        "impact": {
            "time_saved": "",
            "performance_improvement": "",
            "bugs_eliminated": "",
            "apis_delivered": "",
            "users_benefited": "",
            "automation_introduced": "",
            "other_impact": "",
        },
        "summary": {
            "accomplished": "",
            "challenging": "",
            "learned": "",
            "focus_tomorrow": "",
        },
        "rules_checked": {},
    }


def _row_to_daily(row: sqlite3.Row) -> dict[str, Any]:
    defaults = default_daily_payload(row["log_date"])
    tasks = _loads_json(row["tasks_json"], defaults["tasks"])
    tech_work = {**defaults["technical_work"], **_loads_json(row["technical_work_json"], {})}
    technologies = _loads_json(row["technologies_json"], defaults["technologies"])
    bugs = _loads_json(row["bugs_json"], [])
    git = {**defaults["git"], **_loads_json(row["git_json"], {})}
    deliverables = {**defaults["deliverables"], **_loads_json(row["deliverables_json"], {})}
    learnings = {**defaults["learnings"], **_loads_json(row["learnings_json"], {})}
    impact = {**defaults["impact"], **_loads_json(row["impact_json"], {})}
    summary = {**defaults["summary"], **_loads_json(row["summary_json"], {})}
    rules_checked = _loads_json(row["rules_checked_json"], {})
    return {
        "id": row["id"],
        "log_date": row["log_date"],
        "day_of_week": row["day_of_week"] or _day_name_from_iso(row["log_date"]),
        "working_hours": float(row["working_hours"] or 0),
        "team_project": row["team_project"] or "",
        "manager_mentor": row["manager_mentor"] or "",
        "work_location": row["work_location"] or "Remote",
        "tasks": tasks,
        "technical_work": tech_work,
        "technologies": technologies,
        "bugs": bugs,
        "git": git,
        "deliverables": deliverables,
        "learnings": learnings,
        "impact": impact,
        "summary": summary,
        "rules_checked": rules_checked,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _row_to_weekly(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "week_start": row["week_start"],
        "week_end": row["week_end"],
        "summary": _loads_json(row["summary_json"], {}),
        "reflection": _loads_json(row["reflection_json"], {}),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _row_to_monthly(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "month_key": row["month_key"],
        "metrics": _loads_json(row["metrics_json"], {}),
        "growth": _loads_json(row["growth_json"], {}),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _row_to_resume(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "engineering_work": row["engineering_work"],
        "technical_challenge": row["technical_challenge"],
        "action_taken": row["action_taken"],
        "measurable_result": row["measurable_result"],
        "resume_bullet": row["resume_bullet"],
        "source_date": row["source_date"] or "",
        "tags": row["tags"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


class WorkRegisterDB:
    """Thread-safe SQLite repository for the Daily Work Register."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS daily_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    log_date TEXT UNIQUE NOT NULL,
                    day_of_week TEXT NOT NULL DEFAULT '',
                    working_hours REAL NOT NULL DEFAULT 0,
                    team_project TEXT NOT NULL DEFAULT '',
                    manager_mentor TEXT NOT NULL DEFAULT '',
                    work_location TEXT NOT NULL DEFAULT 'Remote',
                    tasks_json TEXT NOT NULL DEFAULT '[]',
                    technical_work_json TEXT NOT NULL DEFAULT '{}',
                    technologies_json TEXT NOT NULL DEFAULT '[]',
                    bugs_json TEXT NOT NULL DEFAULT '[]',
                    git_json TEXT NOT NULL DEFAULT '{}',
                    deliverables_json TEXT NOT NULL DEFAULT '{}',
                    learnings_json TEXT NOT NULL DEFAULT '{}',
                    impact_json TEXT NOT NULL DEFAULT '{}',
                    summary_json TEXT NOT NULL DEFAULT '{}',
                    rules_checked_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS weekly_summaries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    week_start TEXT UNIQUE NOT NULL,
                    week_end TEXT NOT NULL,
                    summary_json TEXT NOT NULL DEFAULT '{}',
                    reflection_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS monthly_summaries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    month_key TEXT UNIQUE NOT NULL,
                    metrics_json TEXT NOT NULL DEFAULT '{}',
                    growth_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS resume_achievements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    engineering_work TEXT NOT NULL DEFAULT '',
                    technical_challenge TEXT NOT NULL DEFAULT '',
                    action_taken TEXT NOT NULL DEFAULT '',
                    measurable_result TEXT NOT NULL DEFAULT '',
                    resume_bullet TEXT NOT NULL DEFAULT '',
                    source_date TEXT NOT NULL DEFAULT '',
                    tags TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_daily_logs_date ON daily_logs(log_date);
                CREATE INDEX IF NOT EXISTS idx_weekly_start ON weekly_summaries(week_start);
                CREATE INDEX IF NOT EXISTS idx_monthly_key ON monthly_summaries(month_key);
                """
            )

    # --- Daily Logs ---

    def list_daily_logs(self, limit: int | None = None, offset: int = 0) -> list[dict[str, Any]]:
        query = "SELECT * FROM daily_logs ORDER BY log_date DESC"
        params: tuple[Any, ...] = ()
        if limit is not None:
            query += " LIMIT ? OFFSET ?"
            params = (limit, offset)
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [_row_to_daily(r) for r in rows]

    def get_daily_log(self, log_date: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM daily_logs WHERE log_date = ?", (log_date,)
            ).fetchone()
        return _row_to_daily(row) if row else None

    def get_latest_daily_metadata(self) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT working_hours, team_project, manager_mentor, work_location
                FROM daily_logs
                ORDER BY log_date DESC
                LIMIT 1
                """
            ).fetchone()
        if not row:
            return {
                "working_hours": 8.0,
                "team_project": "",
                "manager_mentor": "",
                "work_location": "Remote",
            }
        return {
            "working_hours": float(row["working_hours"] or 8.0),
            "team_project": row["team_project"] or "",
            "manager_mentor": row["manager_mentor"] or "",
            "work_location": row["work_location"] or "Remote",
        }

    def upsert_daily_log(self, payload: dict[str, Any]) -> dict[str, Any]:
        log_date = (payload.get("log_date") or "").strip()
        if not log_date:
            raise ValueError("log_date is required (YYYY-MM-DD)")
        # Validate ISO date
        date.fromisoformat(log_date)

        defaults = default_daily_payload(log_date)
        now = _utc_now_iso()
        day_of_week = (payload.get("day_of_week") or _day_name_from_iso(log_date)).strip()
        try:
            working_hours = float(payload.get("working_hours", 0) or 0)
        except (TypeError, ValueError):
            working_hours = 0.0

        team_project = str(payload.get("team_project") or "")
        manager_mentor = str(payload.get("manager_mentor") or "")
        work_location = str(payload.get("work_location") or "Remote")

        tasks = payload.get("tasks") if isinstance(payload.get("tasks"), list) else []
        tech_work = {**defaults["technical_work"], **(payload.get("technical_work") or {})}
        technologies = (
            payload.get("technologies")
            if isinstance(payload.get("technologies"), list)
            else defaults["technologies"]
        )
        bugs = payload.get("bugs") if isinstance(payload.get("bugs"), list) else []
        git = {**defaults["git"], **(payload.get("git") or {})}
        deliverables = {**defaults["deliverables"], **(payload.get("deliverables") or {})}
        learnings = {**defaults["learnings"], **(payload.get("learnings") or {})}
        impact = {**defaults["impact"], **(payload.get("impact") or {})}
        summary = {**defaults["summary"], **(payload.get("summary") or {})}
        rules_checked = payload.get("rules_checked") if isinstance(payload.get("rules_checked"), dict) else {}

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO daily_logs (
                    log_date, day_of_week, working_hours, team_project, manager_mentor,
                    work_location, tasks_json, technical_work_json, technologies_json,
                    bugs_json, git_json, deliverables_json, learnings_json, impact_json,
                    summary_json, rules_checked_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(log_date) DO UPDATE SET
                    day_of_week = excluded.day_of_week,
                    working_hours = excluded.working_hours,
                    team_project = excluded.team_project,
                    manager_mentor = excluded.manager_mentor,
                    work_location = excluded.work_location,
                    tasks_json = excluded.tasks_json,
                    technical_work_json = excluded.technical_work_json,
                    technologies_json = excluded.technologies_json,
                    bugs_json = excluded.bugs_json,
                    git_json = excluded.git_json,
                    deliverables_json = excluded.deliverables_json,
                    learnings_json = excluded.learnings_json,
                    impact_json = excluded.impact_json,
                    summary_json = excluded.summary_json,
                    rules_checked_json = excluded.rules_checked_json,
                    updated_at = excluded.updated_at
                """,
                (
                    log_date,
                    day_of_week,
                    working_hours,
                    team_project,
                    manager_mentor,
                    work_location,
                    _dumps_json(tasks),
                    _dumps_json(tech_work),
                    _dumps_json(technologies),
                    _dumps_json(bugs),
                    _dumps_json(git),
                    _dumps_json(deliverables),
                    _dumps_json(learnings),
                    _dumps_json(impact),
                    _dumps_json(summary),
                    _dumps_json(rules_checked),
                    now,
                    now,
                ),
            )
        saved = self.get_daily_log(log_date)
        assert saved is not None
        return saved

    def delete_daily_log(self, log_date: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM daily_logs WHERE log_date = ?", (log_date,))
            return cur.rowcount > 0

    # --- Weekly Summaries ---

    def list_weekly_summaries(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM weekly_summaries ORDER BY week_start DESC"
            ).fetchall()
        return [_row_to_weekly(r) for r in rows]

    def get_weekly_summary(self, week_start: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM weekly_summaries WHERE week_start = ?", (week_start,)
            ).fetchone()
        return _row_to_weekly(row) if row else None

    def upsert_weekly_summary(self, payload: dict[str, Any]) -> dict[str, Any]:
        week_start = (payload.get("week_start") or "").strip()
        if not week_start:
            raise ValueError("week_start is required (YYYY-MM-DD)")
        start_dt = date.fromisoformat(week_start)
        week_end = (payload.get("week_end") or (start_dt + timedelta(days=4)).isoformat()).strip()
        date.fromisoformat(week_end)

        now = _utc_now_iso()
        summary = payload.get("summary") or {}
        reflection = payload.get("reflection") or {}

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO weekly_summaries (
                    week_start, week_end, summary_json, reflection_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(week_start) DO UPDATE SET
                    week_end = excluded.week_end,
                    summary_json = excluded.summary_json,
                    reflection_json = excluded.reflection_json,
                    updated_at = excluded.updated_at
                """,
                (
                    week_start,
                    week_end,
                    _dumps_json(summary),
                    _dumps_json(reflection),
                    now,
                    now,
                ),
            )
        saved = self.get_weekly_summary(week_start)
        assert saved is not None
        return saved

    def delete_weekly_summary(self, week_start: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM weekly_summaries WHERE week_start = ?", (week_start,)
            )
            return cur.rowcount > 0

    def compile_weekly_draft(self, week_start: str) -> dict[str, Any]:
        """Aggregate daily logs within [week_start, week_start + 6 days] into a weekly summary draft."""
        start_dt = date.fromisoformat(week_start)
        end_dt = start_dt + timedelta(days=6)
        friday_dt = start_dt + timedelta(days=4)

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM daily_logs
                WHERE log_date >= ? AND log_date <= ?
                ORDER BY log_date ASC
                """,
                (start_dt.isoformat(), end_dt.isoformat()),
            ).fetchall()
        logs = [_row_to_daily(r) for r in rows]

        completed_tasks: list[str] = []
        pending_tasks: list[str] = []
        features: list[str] = []
        bugs_resolved: list[str] = []
        prs: list[str] = []
        techs: list[str] = []
        challenges: list[str] = []
        concepts: list[str] = []
        impacts: list[str] = []
        feedbacks: list[str] = []

        for log in logs:
            d = log["log_date"]
            for t in log["tasks"]:
                desc = (t.get("description") or "").strip()
                tid = (t.get("ticket_id") or "").strip()
                if not desc and not tid:
                    continue
                label = f"[{tid}] {desc}".strip() if tid else desc
                if (t.get("status") or "").lower() == "done":
                    completed_tasks.append(f"({d}) {label}")
                else:
                    pending_tasks.append(f"({d}) {label} [{t.get('status', 'Todo')}]")

            if log["technical_work"].get("feature_dev", "").strip():
                features.append(f"({d}) {log['technical_work']['feature_dev'].strip()}")

            for b in log["bugs"]:
                prob = (b.get("problem") or "").strip()
                sol = (b.get("solution") or "").strip()
                if prob or sol:
                    bugs_resolved.append(f"({d}) {prob} -> {sol}".strip())

            pr_text = (log["git"].get("prs_opened") or "").strip()
            if pr_text:
                prs.append(f"({d}) {pr_text}")

            for tech in log["technologies"]:
                tool = (tech.get("tool") or "").strip()
                usage = (tech.get("usage") or "").strip()
                if tool and usage and tool not in techs:
                    techs.append(tool)

            if log["summary"].get("challenging", "").strip():
                challenges.append(f"({d}) {log['summary']['challenging'].strip()}")
            if log["learnings"].get("new_concepts", "").strip():
                concepts.append(f"({d}) {log['learnings']['new_concepts'].strip()}")
            if log["learnings"].get("feedback_received", "").strip():
                feedbacks.append(f"({d}) {log['learnings']['feedback_received'].strip()}")

            for k, val in log["impact"].items():
                if (val or "").strip():
                    impacts.append(f"({d}) {val.strip()}")

            if log["deliverables"].get("pending_tasks", "").strip():
                pending_tasks.append(f"({d}) {log['deliverables']['pending_tasks'].strip()}")

        return {
            "week_start": start_dt.isoformat(),
            "week_end": friday_dt.isoformat(),
            "source_days_count": len(logs),
            "summary": {
                "major_tasks": "\n".join(completed_tasks),
                "features_delivered": "\n".join(features),
                "bugs_resolved": "\n".join(bugs_resolved),
                "prs_merged": "\n".join(prs),
                "technologies_used": ", ".join(techs),
                "major_challenges": "\n".join(challenges),
                "new_concepts": "\n".join(concepts),
                "measurable_impact": "\n".join(impacts),
                "pending_work": "\n".join(pending_tasks),
            },
            "reflection": {
                "biggest_achievement": impacts[0] if impacts else (completed_tasks[0] if completed_tasks else ""),
                "most_challenging_problem": challenges[0] if challenges else (bugs_resolved[0] if bugs_resolved else ""),
                "team_feedback": "\n".join(feedbacks),
            },
        }

    # --- Monthly Summaries ---

    def list_monthly_summaries(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM monthly_summaries ORDER BY month_key DESC"
            ).fetchall()
        return [_row_to_monthly(r) for r in rows]

    def get_monthly_summary(self, month_key: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM monthly_summaries WHERE month_key = ?", (month_key,)
            ).fetchone()
        return _row_to_monthly(row) if row else None

    def upsert_monthly_summary(self, payload: dict[str, Any]) -> dict[str, Any]:
        month_key = (payload.get("month_key") or "").strip()
        if not re.match(r"^\d{4}-\d{2}$", month_key):
            raise ValueError("month_key is required in YYYY-MM format")

        now = _utc_now_iso()
        metrics = payload.get("metrics") or {}
        growth = payload.get("growth") or {}

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO monthly_summaries (
                    month_key, metrics_json, growth_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(month_key) DO UPDATE SET
                    metrics_json = excluded.metrics_json,
                    growth_json = excluded.growth_json,
                    updated_at = excluded.updated_at
                """,
                (month_key, _dumps_json(metrics), _dumps_json(growth), now, now),
            )
        saved = self.get_monthly_summary(month_key)
        assert saved is not None
        return saved

    def delete_monthly_summary(self, month_key: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM monthly_summaries WHERE month_key = ?", (month_key,)
            )
            return cur.rowcount > 0

    def compile_monthly_draft(self, month_key: str) -> dict[str, Any]:
        if not re.match(r"^\d{4}-\d{2}$", month_key):
            raise ValueError("month_key must be YYYY-MM")

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM daily_logs
                WHERE log_date LIKE ?
                ORDER BY log_date ASC
                """,
                (f"{month_key}-%",),
            ).fetchall()
        logs = [_row_to_daily(r) for r in rows]

        features: list[str] = []
        apis: list[str] = []
        bugs_count = 0
        bug_notes: list[str] = []
        prs: list[str] = []
        reviews: list[str] = []
        tests: list[str] = []
        modules: list[str] = []
        techs: list[str] = []
        perf: list[str] = []
        automation: list[str] = []
        contributions: list[str] = []
        new_tech: list[str] = []
        arch: list[str] = []
        improvements: list[str] = []

        for log in logs:
            d = log["log_date"]
            tw = log["technical_work"]
            if tw.get("feature_dev", "").strip():
                features.append(f"({d}) {tw['feature_dev'].strip()}")
            if tw.get("backend_api", "").strip():
                apis.append(f"({d}) {tw['backend_api'].strip()}")

            for b in log["bugs"]:
                if (b.get("problem") or "").strip() or (b.get("solution") or "").strip():
                    bugs_count += 1
                    bug_notes.append(f"({d}) {(b.get('problem') or '').strip()}")

            git = log["git"]
            if (git.get("prs_opened") or "").strip():
                prs.append(f"({d}) {git['prs_opened'].strip()}")
            if (git.get("reviews_completed") or "").strip():
                reviews.append(f"({d}) {git['reviews_completed'].strip()}")
            if (git.get("tests_written") or "").strip():
                tests.append(f"({d}) {git['tests_written'].strip()}")
            if (git.get("files_modified") or "").strip():
                modules.append(f"({d}) {git['files_modified'].strip()}")

            for tech in log["technologies"]:
                tool = (tech.get("tool") or "").strip()
                usage = (tech.get("usage") or "").strip()
                if tool and usage and tool not in techs:
                    techs.append(tool)

            imp = log["impact"]
            if (imp.get("performance_improvement") or "").strip():
                perf.append(f"({d}) {imp['performance_improvement'].strip()}")
            if (imp.get("automation_introduced") or "").strip():
                automation.append(f"({d}) {imp['automation_introduced'].strip()}")
            if (log["summary"].get("accomplished") or "").strip():
                contributions.append(f"({d}) {log['summary']['accomplished'].strip()}")

            lrn = log["learnings"]
            if (lrn.get("new_concepts") or "").strip():
                new_tech.append(f"({d}) {lrn['new_concepts'].strip()}")
            if (lrn.get("architecture_insights") or "").strip():
                arch.append(f"({d}) {lrn['architecture_insights'].strip()}")
            if (lrn.get("mistakes_improvements") or "").strip():
                improvements.append(f"({d}) {lrn['mistakes_improvements'].strip()}")

        return {
            "month_key": month_key,
            "source_days_count": len(logs),
            "metrics": {
                "features_developed": "\n".join(features),
                "apis_contributed": "\n".join(apis),
                "bugs_fixed": f"{bugs_count} logged\n" + "\n".join(bug_notes) if bugs_count else "",
                "prs_opened_merged": "\n".join(prs),
                "code_reviews_performed": "\n".join(reviews),
                "tests_added": "\n".join(tests),
                "systems_worked_on": "\n".join(modules),
                "technologies_used": ", ".join(techs),
                "performance_improvements": "\n".join(perf),
                "automation_delivered": "\n".join(automation),
                "major_contributions": "\n".join(contributions),
            },
            "growth": {
                "new_technologies": "\n".join(new_tech),
                "architecture_concepts": "\n".join(arch),
                "areas_of_improvement": "\n".join(improvements),
                "responsibilities_gained": "",
            },
        }

    # --- Resume Achievement Bank ---

    def list_resume_achievements(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM resume_achievements ORDER BY id DESC"
            ).fetchall()
        return [_row_to_resume(r) for r in rows]

    def create_resume_achievement(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = _utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO resume_achievements (
                    engineering_work, technical_challenge, action_taken, measurable_result,
                    resume_bullet, source_date, tags, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(payload.get("engineering_work") or ""),
                    str(payload.get("technical_challenge") or ""),
                    str(payload.get("action_taken") or ""),
                    str(payload.get("measurable_result") or ""),
                    str(payload.get("resume_bullet") or ""),
                    str(payload.get("source_date") or ""),
                    str(payload.get("tags") or ""),
                    now,
                    now,
                ),
            )
            new_id = cur.lastrowid
            row = conn.execute(
                "SELECT * FROM resume_achievements WHERE id = ?", (new_id,)
            ).fetchone()
        assert row is not None
        return _row_to_resume(row)

    def update_resume_achievement(
        self, item_id: int, payload: dict[str, Any]
    ) -> dict[str, Any] | None:
        now = _utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE resume_achievements SET
                    engineering_work = ?,
                    technical_challenge = ?,
                    action_taken = ?,
                    measurable_result = ?,
                    resume_bullet = ?,
                    source_date = ?,
                    tags = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    str(payload.get("engineering_work") or ""),
                    str(payload.get("technical_challenge") or ""),
                    str(payload.get("action_taken") or ""),
                    str(payload.get("measurable_result") or ""),
                    str(payload.get("resume_bullet") or ""),
                    str(payload.get("source_date") or ""),
                    str(payload.get("tags") or ""),
                    now,
                    item_id,
                ),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM resume_achievements WHERE id = ?", (item_id,)
            ).fetchone()
        return _row_to_resume(row) if row else None

    def delete_resume_achievement(self, item_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM resume_achievements WHERE id = ?", (item_id,))
            return cur.rowcount > 0

    # --- Dashboard Analytics ---

    def get_dashboard_data(self, days_range: int = 90) -> dict[str, Any]:
        logs = self.list_daily_logs()
        resume_items = self.list_resume_achievements()
        weekly_items = self.list_weekly_summaries()
        monthly_items = self.list_monthly_summaries()

        total_hours = 0.0
        total_tasks = 0
        tasks_done = 0
        task_status_counts: Counter[str] = Counter()
        task_priority_counts: Counter[str] = Counter()
        total_bugs_solved = 0
        total_prs_opened = 0
        total_reviews = 0
        total_commits = 0
        tech_counts: Counter[str] = Counter()
        work_category_counts: Counter[str] = Counter()
        location_counts: Counter[str] = Counter()

        log_by_date: dict[str, dict[str, Any]] = {}
        weekly_hours_map: dict[str, float] = defaultdict(float)
        weekly_tasks_done_map: dict[str, int] = defaultdict(int)

        for log in logs:
            d = log["log_date"]
            hrs = float(log.get("working_hours") or 0)
            total_hours += hrs
            location_counts[log.get("work_location") or "Remote"] += 1

            try:
                dt = date.fromisoformat(d)
                monday = (dt - timedelta(days=dt.weekday())).isoformat()
                weekly_hours_map[monday] += hrs
            except ValueError:
                monday = d

            day_tasks_count = 0
            day_done_count = 0
            for t in log["tasks"]:
                desc = (t.get("description") or "").strip()
                tid = (t.get("ticket_id") or "").strip()
                if not desc and not tid:
                    continue
                total_tasks += 1
                day_tasks_count += 1
                status = (t.get("status") or "Todo").strip() or "Todo"
                priority = (t.get("priority") or "Medium").strip() or "Medium"
                task_status_counts[status] += 1
                task_priority_counts[priority] += 1
                if status.lower() == "done":
                    tasks_done += 1
                    day_done_count += 1
                    weekly_tasks_done_map[monday] += 1

            day_bugs = 0
            for b in log["bugs"]:
                if (b.get("problem") or "").strip() or (b.get("solution") or "").strip():
                    day_bugs += 1
                    total_bugs_solved += 1

            git = log["git"]
            total_commits += _extract_count_or_items(git.get("commits", ""))
            total_prs_opened += _extract_count_or_items(git.get("prs_opened", ""))
            total_reviews += _extract_count_or_items(git.get("reviews_completed", ""))

            for tech in log["technologies"]:
                tool = (tech.get("tool") or "").strip()
                usage = (tech.get("usage") or "").strip()
                if tool and usage:
                    tech_counts[tool] += 1

            for key, label in TECH_WORK_CATEGORIES:
                if (log["technical_work"].get(key) or "").strip():
                    work_category_counts[label] += 1

            log_by_date[d] = {
                "log_date": d,
                "working_hours": hrs,
                "tasks_total": day_tasks_count,
                "tasks_done": day_done_count,
                "bugs_solved": day_bugs,
                "team_project": log.get("team_project", ""),
                "accomplished": log["summary"].get("accomplished", ""),
            }

        # Calculate logging streak (consecutive logged dates up to today or yesterday)
        logged_dates = sorted(log_by_date.keys(), reverse=True)
        streak = 0
        if logged_dates:
            today_dt = date.today()
            newest_dt = date.fromisoformat(logged_dates[0])
            if (today_dt - newest_dt).days <= 3:
                date_set = set(logged_dates)
                cursor = newest_dt
                while cursor.isoformat() in date_set:
                    streak += 1
                    cursor -= timedelta(days=1)

        # Build heatmap grid for last `days_range` days
        today_dt = date.today()
        start_heat = today_dt - timedelta(days=max(days_range - 1, 29))
        heatmap = []
        cursor = start_heat
        while cursor <= today_dt:
            iso = cursor.isoformat()
            info = log_by_date.get(iso)
            heatmap.append(
                {
                    "date": iso,
                    "logged": info is not None,
                    "hours": info["working_hours"] if info else 0,
                    "tasks_done": info["tasks_done"] if info else 0,
                    "bugs_solved": info["bugs_solved"] if info else 0,
                }
            )
            cursor += timedelta(days=1)

        # Weekly trend (last 8 weeks)
        weekly_trend = []
        all_mondays = sorted(weekly_hours_map.keys())[-8:]
        for wk in all_mondays:
            weekly_trend.append(
                {
                    "week_start": wk,
                    "hours": round(weekly_hours_map[wk], 1),
                    "tasks_done": weekly_tasks_done_map[wk],
                }
            )

        # Latest standup context (latest 2 logs)
        latest_logs = logs[:2]
        standup_source = latest_logs[0] if latest_logs else None

        completion_rate = round((tasks_done / total_tasks) * 100, 1) if total_tasks else 0.0

        return {
            "kpis": {
                "total_days": len(logs),
                "total_hours": round(total_hours, 1),
                "avg_hours_per_day": round(total_hours / len(logs), 1) if logs else 0.0,
                "total_tasks": total_tasks,
                "tasks_done": tasks_done,
                "completion_rate": completion_rate,
                "bugs_solved": total_bugs_solved,
                "prs_opened": total_prs_opened,
                "reviews_completed": total_reviews,
                "commits_logged": total_commits,
                "resume_bullets": len(resume_items),
                "weekly_summaries": len(weekly_items),
                "monthly_summaries": len(monthly_items),
                "current_streak": streak,
            },
            "heatmap": heatmap,
            "weekly_trend": weekly_trend,
            "top_technologies": [
                {"name": name, "count": count}
                for name, count in tech_counts.most_common(10)
            ],
            "work_categories": [
                {"name": label, "count": work_category_counts.get(label, 0)}
                for _, label in TECH_WORK_CATEGORIES
            ],
            "task_statuses": dict(task_status_counts),
            "task_priorities": dict(task_priority_counts),
            "locations": dict(location_counts),
            "recent_logs": [
                {
                    "log_date": log["log_date"],
                    "day_of_week": log["day_of_week"],
                    "working_hours": log["working_hours"],
                    "team_project": log["team_project"],
                    "work_location": log["work_location"],
                    "tasks_count": len(
                        [
                            t
                            for t in log["tasks"]
                            if (t.get("description") or "").strip()
                            or (t.get("ticket_id") or "").strip()
                        ]
                    ),
                    "bugs_count": len(
                        [
                            b
                            for b in log["bugs"]
                            if (b.get("problem") or "").strip()
                            or (b.get("solution") or "").strip()
                        ]
                    ),
                    "accomplished": log["summary"].get("accomplished", ""),
                }
                for log in logs[:7]
            ],
            "standup_source": standup_source,
        }

    # --- Search & Export / Import ---

    def search(self, query: str) -> dict[str, list[dict[str, Any]]]:
        q = (query or "").strip().lower()
        if not q:
            return {"daily_logs": [], "resume_achievements": []}

        daily_matches = []
        for log in self.list_daily_logs():
            blob = json.dumps(log, ensure_ascii=False).lower()
            if q in blob:
                daily_matches.append(
                    {
                        "log_date": log["log_date"],
                        "team_project": log["team_project"],
                        "accomplished": log["summary"].get("accomplished", ""),
                        "working_hours": log["working_hours"],
                    }
                )

        resume_matches = []
        for item in self.list_resume_achievements():
            blob = json.dumps(item, ensure_ascii=False).lower()
            if q in blob:
                resume_matches.append(item)

        return {
            "daily_logs": daily_matches[:25],
            "resume_achievements": resume_matches[:25],
        }

    def export_all_json(self) -> dict[str, Any]:
        return {
            "exported_at": _utc_now_iso(),
            "version": 1,
            "daily_logs": self.list_daily_logs(),
            "weekly_summaries": self.list_weekly_summaries(),
            "monthly_summaries": self.list_monthly_summaries(),
            "resume_achievements": self.list_resume_achievements(),
        }

    def import_all_json(self, bundle: dict[str, Any]) -> dict[str, int]:
        counts = {"daily_logs": 0, "weekly_summaries": 0, "monthly_summaries": 0, "resume_achievements": 0}
        for log in bundle.get("daily_logs", []):
            if isinstance(log, dict) and log.get("log_date"):
                self.upsert_daily_log(log)
                counts["daily_logs"] += 1
        for wk in bundle.get("weekly_summaries", []):
            if isinstance(wk, dict) and wk.get("week_start"):
                self.upsert_weekly_summary(wk)
                counts["weekly_summaries"] += 1
        for mo in bundle.get("monthly_summaries", []):
            if isinstance(mo, dict) and mo.get("month_key"):
                self.upsert_monthly_summary(mo)
                counts["monthly_summaries"] += 1
        for res in bundle.get("resume_achievements", []):
            if isinstance(res, dict):
                self.create_resume_achievement(res)
                counts["resume_achievements"] += 1
        return counts

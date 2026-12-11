"""Automated tests for SQLite persistence, aggregation, and HTTP API."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app import STATIC_DIR, start_server  # noqa: E402
from db import WorkRegisterDB  # noqa: E402


class WorkRegisterTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_register.db"
        self.db = WorkRegisterDB(self.db_path)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_daily_log_crud_and_dashboard(self) -> None:
        saved = self.db.upsert_daily_log(
            {
                "log_date": "2026-12-11",
                "working_hours": 8.5,
                "team_project": "Core API",
                "manager_mentor": "Alex",
                "work_location": "Remote",
                "tasks": [
                    {
                        "ticket_id": "ENG-42",
                        "description": "Optimize SQL query",
                        "priority": "High",
                        "status": "Done",
                    },
                    {
                        "ticket_id": "ENG-43",
                        "description": "Write retry test",
                        "priority": "Medium",
                        "status": "In Progress",
                    },
                ],
                "technical_work": {"backend_api": "Added connection pooling"},
                "technologies": [
                    {"tool": "Python", "usage": "Async worker"},
                    {"tool": "PostgreSQL / SQL", "usage": "Composite index"},
                ],
                "bugs": [
                    {
                        "problem": "Timeout on /orders",
                        "root_cause": "Missing index",
                        "solution": "Created index idx_orders_user",
                        "result": "p95 dropped 900ms -> 120ms",
                    }
                ],
                "git": {
                    "branch": "fix/orders-index",
                    "commits": "3 commits",
                    "prs_opened": "1 PR (#108)",
                    "reviews_completed": "2 PRs",
                },
                "summary": {"accomplished": "Fixed orders latency"},
            }
        )
        self.assertEqual(saved["day_of_week"], "Friday")
        self.assertEqual(saved["working_hours"], 8.5)

        dash = self.db.get_dashboard_data(days_range=30)
        kpis = dash["kpis"]
        self.assertEqual(kpis["total_days"], 1)
        self.assertEqual(kpis["total_hours"], 8.5)
        self.assertEqual(kpis["tasks_done"], 1)
        self.assertEqual(kpis["total_tasks"], 2)
        self.assertEqual(kpis["bugs_solved"], 1)
        self.assertEqual(kpis["prs_opened"], 1)
        self.assertEqual(kpis["commits_logged"], 3)
        self.assertEqual(kpis["reviews_completed"], 2)

        # Weekly & Monthly auto-populate
        wk_draft = self.db.compile_weekly_draft("2026-12-07")
        self.assertEqual(wk_draft["source_days_count"], 1)
        self.assertIn("ENG-42", wk_draft["summary"]["major_tasks"])
        self.assertIn("Timeout on /orders", wk_draft["summary"]["bugs_resolved"])

        mo_draft = self.db.compile_monthly_draft("2026-12")
        self.assertEqual(mo_draft["source_days_count"], 1)
        self.assertIn("1 logged", mo_draft["metrics"]["bugs_fixed"])

        # Search
        res = self.db.search("idx_orders_user")
        self.assertEqual(len(res["daily_logs"]), 1)

        # Delete
        self.assertTrue(self.db.delete_daily_log("2026-12-11"))
        self.assertIsNone(self.db.get_daily_log("2026-12-11"))

    def test_weekly_monthly_resume_and_backup(self) -> None:
        wk = self.db.upsert_weekly_summary(
            {
                "week_start": "2026-12-07",
                "week_end": "2026-12-11",
                "summary": {"major_tasks": "Shipped v1"},
                "reflection": {"biggest_achievement": "Zero downtime"},
            }
        )
        self.assertEqual(wk["summary"]["major_tasks"], "Shipped v1")

        mo = self.db.upsert_monthly_summary(
            {
                "month_key": "2026-12",
                "metrics": {"features_developed": "Auth & Search"},
                "growth": {"new_technologies": "SQLite WAL"},
            }
        )
        self.assertEqual(mo["metrics"]["features_developed"], "Auth & Search")

        bullet = self.db.create_resume_achievement(
            {
                "engineering_work": "Orders API",
                "technical_challenge": "High p95 latency",
                "action_taken": "Added composite index",
                "measurable_result": "900ms -> 120ms",
                "resume_bullet": "Optimized Orders API queries via composite indexing, cutting p95 latency from 900ms to 120ms.",
            }
        )
        self.assertGreater(bullet["id"], 0)

        bundle = self.db.export_all_json()
        new_db = WorkRegisterDB(Path(self.tmpdir.name) / "restored.db")
        counts = new_db.import_all_json(bundle)
        self.assertEqual(counts["weekly_summaries"], 1)
        self.assertEqual(counts["monthly_summaries"], 1)
        self.assertEqual(counts["resume_achievements"], 1)

    def test_http_api_roundtrip(self) -> None:
        server, port = start_server(self.db_path, host="127.0.0.1", port=0, static_dir=STATIC_DIR)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            base = f"http://127.0.0.1:{port}"
            with opener.open(f"{base}/api/health") as resp:
                self.assertEqual(resp.status, 200)
                health = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(health["status"], "ok")

            payload = json.dumps(
                {
                    "working_hours": 7.5,
                    "team_project": "Desktop App",
                    "tasks": [
                        {
                            "ticket_id": "APP-1",
                            "description": "Build dashboard",
                            "priority": "High",
                            "status": "Done",
                        }
                    ],
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                f"{base}/api/daily/2026-12-11",
                data=payload,
                method="PUT",
                headers={"Content-Type": "application/json"},
            )
            with opener.open(req) as resp:
                self.assertEqual(resp.status, 200)
                saved = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(saved["item"]["team_project"], "Desktop App")

            with opener.open(f"{base}/api/dashboard?days=30") as resp:
                dash = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(dash["kpis"]["total_days"], 1)
                self.assertEqual(dash["kpis"]["tasks_done"], 1)

            with opener.open(f"{base}/api/daily/2026-12-11/markdown") as resp:
                md = resp.read().decode("utf-8")
                self.assertIn("APP-1", md)
                self.assertIn("Build dashboard", md)

            with opener.open(f"{base}/") as resp:
                html = resp.read().decode("utf-8")
                self.assertIn("Software Engineer — Daily Work Register", html)
        finally:
            server.shutdown()
            server.server_close()

    def test_pin_auth_and_manifest(self) -> None:
        import http.cookiejar
        import urllib.error

        server, port = start_server(
            self.db_path,
            host="127.0.0.1",
            port=0,
            static_dir=STATIC_DIR,
            pin="4321",
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(cj),
        )
        try:
            base = f"http://127.0.0.1:{port}"
            with opener.open(f"{base}/manifest.json") as resp:
                manifest = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(manifest["display"], "standalone")

            with opener.open(f"{base}/api/auth/status") as resp:
                st = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(st["auth_required"])
                self.assertFalse(st["authenticated"])

            with self.assertRaises(urllib.error.HTTPError) as ctx:
                opener.open(f"{base}/api/dashboard")
            self.assertEqual(ctx.exception.code, 401)
            ctx.exception.close()

            req = urllib.request.Request(
                f"{base}/api/auth/login",
                data=json.dumps({"pin": "4321"}).encode("utf-8"),
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with opener.open(req) as resp:
                self.assertEqual(resp.status, 200)

            with opener.open(f"{base}/api/dashboard") as resp:
                self.assertEqual(resp.status, 200)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()

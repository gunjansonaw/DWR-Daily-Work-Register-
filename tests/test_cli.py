"""Automated tests for the `dwr` developer CLI and git-sync integration."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import cli  # noqa: E402
from db import WorkRegisterDB  # noqa: E402


class CliTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "cli_test.db"

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _run_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(["--db", str(self.db_path), *argv])
        return rc, buf.getvalue()

    def test_log_task_bug_dash_standup_resume_search_export(self) -> None:
        rc, out = self._run_cli(
            [
                "log",
                "--date",
                "2026-12-11",
                "--hours",
                "8.0",
                "--project",
                "CLI Tracker",
                "--location",
                "Remote",
                "--done",
                "ENG-10: Build CLI entrypoint",
                "--task",
                "ENG-11: Write docs",
                "--tech",
                "Python: Rich terminal UI",
                "--bug",
                "Slow startup :: Unclosed DB :: Added contextmanager :: 0 leaks",
                "--accomplished",
                "Shipped dwr CLI",
                "--learned",
                "Rich tables & panels",
                "--tomorrow",
                "Publish docs",
            ]
        )
        self.assertEqual(rc, 0)
        self.assertIn("2026-12-11", out)

        rc, out = self._run_cli(["task", "done", "ENG-11", "--date", "2026-12-11"])
        self.assertEqual(rc, 0)

        rc, out = self._run_cli(["task", "list", "--date", "2026-12-11"])
        self.assertEqual(rc, 0)
        self.assertIn("ENG-10", out)
        self.assertIn("ENG-11", out)

        rc, out = self._run_cli(
            [
                "bug",
                "add",
                "--date",
                "2026-12-11",
                "--problem",
                "Proxy 400",
                "--root-cause",
                "HTTP_PROXY env",
                "--solution",
                "ProxyHandler({})",
                "--result",
                "Tests pass",
            ]
        )
        self.assertEqual(rc, 0)

        rc, out = self._run_cli(["dash"])
        self.assertEqual(rc, 0)
        self.assertIn("Engineering Work Dashboard", out)

        rc, out = self._run_cli(["standup"])
        self.assertEqual(rc, 0)
        self.assertIn("ENG-10", out)

        rc, out = self._run_cli(["weekly", "--week", "2026-12-07", "--save"])
        self.assertEqual(rc, 0)

        rc, out = self._run_cli(["monthly", "--month", "2026-12", "--save"])
        self.assertEqual(rc, 0)

        rc, out = self._run_cli(
            [
                "resume",
                "add",
                "--work",
                "dwr CLI",
                "--challenge",
                "Slow daily logging",
                "--action",
                "Built rich CLI with git-sync",
                "--result",
                "Cut logging time to <30s",
            ]
        )
        self.assertEqual(rc, 0)

        rc, out = self._run_cli(["search", "Rich"])
        self.assertEqual(rc, 0)
        self.assertIn("2026-12-11", out)

        rc, out = self._run_cli(["export", "--json", "-"])
        self.assertEqual(rc, 0)
        bundle = json.loads(out)
        self.assertEqual(len(bundle["daily_logs"]), 1)
        self.assertEqual(len(bundle["resume_achievements"]), 1)

    def test_git_sync(self) -> None:
        repo = Path(self.tmpdir.name) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo, check=True)
        (repo / "app.py").write_text("print('hello')\n", encoding="utf-8")
        subprocess.run(["git", "add", "app.py"], cwd=repo, check=True)
        today_str = subprocess.check_output(
            ["python", "-c", "from datetime import date; print(date.today().isoformat())"],
            text=True,
        ).strip()
        subprocess.run(
            ["git", "commit", "-m", "feat: initial commit"],
            cwd=repo,
            check=True,
            capture_output=True,
        )

        rc, out = self._run_cli(["git-sync", "--date", today_str, "--repo", str(repo)])
        self.assertEqual(rc, 0)

        db = WorkRegisterDB(self.db_path)
        saved = db.get_daily_log(today_str)
        assert saved is not None
        self.assertIn("initial commit", saved["git"]["commits"])
        self.assertIn("app.py", saved["git"]["files_modified"])


if __name__ == "__main__":
    unittest.main()

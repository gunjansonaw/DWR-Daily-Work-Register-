"""Local HTTP server and Windows desktop app entry point for Daily Work Register."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import mimetypes
import os
import secrets
import shutil
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from db import (
    DEFAULT_TECH_STACK,
    REGISTER_RULES,
    TECH_WORK_CATEGORIES,
    WorkRegisterDB,
    default_daily_payload,
)


def get_bundle_dir() -> Path:
    """Return directory containing static assets (handles PyInstaller _MEIPASS)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def get_data_dir() -> Path:
    """Return persistent writable directory for SQLite database."""
    env_dir = os.environ.get("DAILY_REGISTER_DATA_DIR")
    if env_dir:
        return Path(env_dir)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidate = exe_dir / "data"
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return candidate
        except OSError:
            local_app = Path(os.environ.get("LOCALAPPDATA", Path.home()))
            return local_app / "DailyWorkRegister" / "data"
    return Path(__file__).resolve().parent / "data"


STATIC_DIR = get_bundle_dir() / "static"


def _json_response(
    handler: BaseHTTPRequestHandler,
    status: int,
    payload: Any,
) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def _read_json_body(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    length = int(handler.headers.get("Content-Length") or 0)
    if length <= 0:
        return {}
    raw = handler.rfile.read(length)
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("JSON body must be an object")
    return data


def format_daily_markdown(log: dict[str, Any]) -> str:
    lines = [
        f"# Daily Work Log — {log['log_date']} ({log['day_of_week']})",
        "",
        f"- **Working Hours:** {log['working_hours']}",
        f"- **Team / Project:** {log['team_project'] or '-'}",
        f"- **Manager / Mentor:** {log['manager_mentor'] or '-'}",
        f"- **Work Location:** {log['work_location'] or '-'}",
        "",
        "## A. Tasks and Tickets",
        "| # | Task / Ticket ID | Description | Priority | Status |",
        "|---|---|---|---|---|",
    ]
    for idx, t in enumerate(log.get("tasks", []), start=1):
        tid = (t.get("ticket_id") or "").replace("|", "\\|")
        desc = (t.get("description") or "").replace("|", "\\|")
        prio = t.get("priority") or ""
        stat = t.get("status") or ""
        if tid or desc:
            lines.append(f"| {idx} | {tid} | {desc} | {prio} | {stat} |")

    lines.extend(["", "## B. Technical Work Performed"])
    tw = log.get("technical_work", {})
    for key, label in TECH_WORK_CATEGORIES:
        val = (tw.get(key) or "").strip()
        if val:
            lines.append(f"- **{label}:** {val}")

    lines.extend([
        "",
        "## C. Technologies and Tools Used",
        "| Technology / Tool | How I Used It |",
        "|---|---|",
    ])
    for tech in log.get("technologies", []):
        tool = (tech.get("tool") or "").replace("|", "\\|")
        usage = (tech.get("usage") or "").replace("|", "\\|")
        if tool and usage:
            lines.append(f"| {tool} | {usage} |")

    lines.extend([
        "",
        "## D. Bugs and Problems Solved",
        "| Problem | Root Cause | Solution | Result |",
        "|---|---|---|---|",
    ])
    for b in log.get("bugs", []):
        p = (b.get("problem") or "").replace("|", "\\|")
        rc = (b.get("root_cause") or "").replace("|", "\\|")
        s = (b.get("solution") or "").replace("|", "\\|")
        r = (b.get("result") or "").replace("|", "\\|")
        if p or rc or s or r:
            lines.append(f"| {p} | {rc} | {s} | {r} |")

    git = log.get("git", {})
    lines.extend([
        "",
        "## E. Git and Code Contributions",
        f"- **Branch Created / Used:** {git.get('branch') or '-'}",
        f"- **Commits Made:** {git.get('commits') or '-'}",
        f"- **Pull Requests Opened:** {git.get('prs_opened') or '-'}",
        f"- **Code Reviews Completed:** {git.get('reviews_completed') or '-'}",
        f"- **Code Reviews Received:** {git.get('reviews_received') or '-'}",
        f"- **Files / Modules Modified:** {git.get('files_modified') or '-'}",
        f"- **Tests Written or Updated:** {git.get('tests_written') or '-'}",
    ])

    deliv = log.get("deliverables", {})
    lines.extend([
        "",
        "## F. Daily Deliverables",
        f"- [{'x' if deliv.get('completed_checked') else ' '}] **Completed Today:** {deliv.get('completed_today') or '-'}",
        f"- [{'x' if deliv.get('in_progress_checked') else ' '}] **Still in Progress:** {deliv.get('still_in_progress') or '-'}",
        f"- [{'x' if deliv.get('pending_checked') else ' '}] **Pending Tasks:** {deliv.get('pending_tasks') or '-'}",
        f"- [{'x' if deliv.get('blockers_checked') else ' '}] **Blockers / Dependencies:** {deliv.get('blockers') or '-'}",
        f"- [{'x' if deliv.get('next_plan_checked') else ' '}] **Next Working Day's Plan:** {deliv.get('next_day_plan') or '-'}",
    ])

    lrn = log.get("learnings", {})
    lines.extend([
        "",
        "## G. Engineering Learnings",
        f"- **New Technical Concepts Learned:** {lrn.get('new_concepts') or '-'}",
        f"- **Architecture / System Design Insights:** {lrn.get('architecture_insights') or '-'}",
        f"- **Feedback Received:** {lrn.get('feedback_received') or '-'}",
        f"- **Mistakes or Improvements Identified:** {lrn.get('mistakes_improvements') or '-'}",
        f"- **Documentation / Resources Referred To:** {lrn.get('docs_resources') or '-'}",
    ])

    imp = log.get("impact", {})
    lines.extend([
        "",
        "## H. Impact and Accomplishments",
        f"- **Time Saved:** {imp.get('time_saved') or '-'}",
        f"- **Performance Improvement:** {imp.get('performance_improvement') or '-'}",
        f"- **Bugs Eliminated:** {imp.get('bugs_eliminated') or '-'}",
        f"- **APIs / Services Delivered:** {imp.get('apis_delivered') or '-'}",
        f"- **Users / Teams Benefited:** {imp.get('users_benefited') or '-'}",
        f"- **Automation Introduced:** {imp.get('automation_introduced') or '-'}",
        f"- **Other Measurable Impact:** {imp.get('other_impact') or '-'}",
    ])

    sm = log.get("summary", {})
    lines.extend([
        "",
        "## I. End-of-Day Summary",
        f"- **What did I accomplish today?** {sm.get('accomplished') or '-'}",
        f"- **What was technically challenging?** {sm.get('challenging') or '-'}",
        f"- **What did I learn?** {sm.get('learned') or '-'}",
        f"- **What should I focus on tomorrow?** {sm.get('focus_tomorrow') or '-'}",
        "",
    ])
    return "\n".join(lines)


def make_handler(
    db: WorkRegisterDB,
    static_dir: Path,
    pin: str = "",
) -> type[BaseHTTPRequestHandler]:
    secret_key = hashlib.sha256(
        f"{pin}:{db.db_path}:{os.environ.get('DAILY_REGISTER_SECRET', 'local-dev')}".encode("utf-8")
    ).digest()
    expected_token = hmac.new(secret_key, b"dwr-session-v1", hashlib.sha256).hexdigest()

    def _is_authenticated(handler: BaseHTTPRequestHandler) -> bool:
        if not pin:
            return True
        raw_cookie = handler.headers.get("Cookie") or ""
        cookie = SimpleCookie()
        try:
            cookie.load(raw_cookie)
        except Exception:
            return False
        morsel = cookie.get("dwr_session")
        if not morsel:
            return False
        return secrets.compare_digest(morsel.value, expected_token)

    class RegisterHandler(BaseHTTPRequestHandler):
        server_version = "DailyWorkRegister/1.0"

        def log_message(self, format: str, *args: Any) -> None:
            # Keep console quiet in desktop mode unless debugging
            if os.environ.get("DAILY_REGISTER_VERBOSE") == "1":
                super().log_message(format, *args)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            query = urllib.parse.parse_qs(parsed.query)

            try:
                if path == "/api/health":
                    return _json_response(self, HTTPStatus.OK, {"status": "ok", "db": str(db.db_path)})

                if path == "/api/auth/status":
                    return _json_response(
                        self,
                        HTTPStatus.OK,
                        {"auth_required": bool(pin), "authenticated": _is_authenticated(self)},
                    )

                if path.startswith("/api/") and not _is_authenticated(self):
                    return _json_response(self, HTTPStatus.UNAUTHORIZED, {"error": "Authentication required"})

                if path == "/api/meta":
                    return _json_response(
                        self,
                        HTTPStatus.OK,
                        {
                            "default_tech_stack": DEFAULT_TECH_STACK,
                            "tech_work_categories": [
                                {"key": k, "label": lbl} for k, lbl in TECH_WORK_CATEGORIES
                            ],
                            "rules": REGISTER_RULES,
                            "latest_metadata": db.get_latest_daily_metadata(),
                        },
                    )

                if path == "/api/dashboard":
                    days = int((query.get("days") or ["90"])[0])
                    return _json_response(self, HTTPStatus.OK, db.get_dashboard_data(days_range=days))

                if path == "/api/daily":
                    limit_raw = (query.get("limit") or [None])[0]
                    limit = int(limit_raw) if limit_raw else None
                    return _json_response(self, HTTPStatus.OK, {"items": db.list_daily_logs(limit=limit)})

                if path.startswith("/api/daily/"):
                    parts = path.split("/")
                    # /api/daily/<date> or /api/daily/<date>/markdown
                    log_date = urllib.parse.unquote(parts[3])
                    if len(parts) == 5 and parts[4] == "markdown":
                        item = db.get_daily_log(log_date)
                        if not item:
                            return _json_response(self, HTTPStatus.NOT_FOUND, {"error": "Log not found"})
                        md = format_daily_markdown(item).encode("utf-8")
                        self.send_response(HTTPStatus.OK)
                        self.send_header("Content-Type", "text/markdown; charset=utf-8")
                        self.send_header("Content-Length", str(len(md)))
                        self.end_headers()
                        self.wfile.write(md)
                        return

                    item = db.get_daily_log(log_date)
                    if not item:
                        defaults = default_daily_payload(log_date)
                        latest = db.get_latest_daily_metadata()
                        defaults.update(latest)
                        return _json_response(self, HTTPStatus.OK, {"exists": False, "item": defaults})
                    return _json_response(self, HTTPStatus.OK, {"exists": True, "item": item})

                if path == "/api/weekly":
                    return _json_response(self, HTTPStatus.OK, {"items": db.list_weekly_summaries()})

                if path.startswith("/api/weekly/draft/"):
                    week_start = urllib.parse.unquote(path.split("/")[4])
                    return _json_response(self, HTTPStatus.OK, db.compile_weekly_draft(week_start))

                if path.startswith("/api/weekly/"):
                    week_start = urllib.parse.unquote(path.split("/")[3])
                    item = db.get_weekly_summary(week_start)
                    return _json_response(
                        self,
                        HTTPStatus.OK,
                        {"exists": item is not None, "item": item},
                    )

                if path == "/api/monthly":
                    return _json_response(self, HTTPStatus.OK, {"items": db.list_monthly_summaries()})

                if path.startswith("/api/monthly/draft/"):
                    month_key = urllib.parse.unquote(path.split("/")[4])
                    return _json_response(self, HTTPStatus.OK, db.compile_monthly_draft(month_key))

                if path.startswith("/api/monthly/"):
                    month_key = urllib.parse.unquote(path.split("/")[3])
                    item = db.get_monthly_summary(month_key)
                    return _json_response(
                        self,
                        HTTPStatus.OK,
                        {"exists": item is not None, "item": item},
                    )

                if path == "/api/resume":
                    return _json_response(self, HTTPStatus.OK, {"items": db.list_resume_achievements()})

                if path == "/api/search":
                    q = (query.get("q") or [""])[0]
                    return _json_response(self, HTTPStatus.OK, db.search(q))

                if path == "/api/export/json":
                    bundle = db.export_all_json()
                    body = json.dumps(bundle, indent=2, ensure_ascii=False).encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header(
                        "Content-Disposition",
                        'attachment; filename="daily_work_register_backup.json"',
                    )
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                # Serve static frontend files
                self._serve_static(path)
            except ValueError as exc:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                _json_response(self, HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

        def do_PUT(self) -> None:
            self._handle_write("PUT")

        def do_POST(self) -> None:
            self._handle_write("POST")

        def do_DELETE(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if path.startswith("/api/") and not _is_authenticated(self):
                return _json_response(self, HTTPStatus.UNAUTHORIZED, {"error": "Authentication required"})
            try:
                if path.startswith("/api/daily/"):
                    log_date = urllib.parse.unquote(path.split("/")[3])
                    deleted = db.delete_daily_log(log_date)
                    return _json_response(self, HTTPStatus.OK, {"deleted": deleted})

                if path.startswith("/api/weekly/"):
                    week_start = urllib.parse.unquote(path.split("/")[3])
                    deleted = db.delete_weekly_summary(week_start)
                    return _json_response(self, HTTPStatus.OK, {"deleted": deleted})

                if path.startswith("/api/monthly/"):
                    month_key = urllib.parse.unquote(path.split("/")[3])
                    deleted = db.delete_monthly_summary(month_key)
                    return _json_response(self, HTTPStatus.OK, {"deleted": deleted})

                if path.startswith("/api/resume/"):
                    item_id = int(path.split("/")[3])
                    deleted = db.delete_resume_achievement(item_id)
                    return _json_response(self, HTTPStatus.OK, {"deleted": deleted})

                return _json_response(self, HTTPStatus.NOT_FOUND, {"error": "Not found"})
            except ValueError as exc:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                _json_response(self, HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

        def _handle_write(self, method: str) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                body = _read_json_body(self)

                if path == "/api/auth/login" and method == "POST":
                    submitted = str(body.get("pin") or "")
                    if not pin or secrets.compare_digest(submitted, pin):
                        resp_body = json.dumps({"authenticated": True}).encode("utf-8")
                        self.send_response(HTTPStatus.OK)
                        self.send_header("Content-Type", "application/json; charset=utf-8")
                        self.send_header(
                            "Set-Cookie",
                            f"dwr_session={expected_token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000",
                        )
                        self.send_header("Content-Length", str(len(resp_body)))
                        self.end_headers()
                        self.wfile.write(resp_body)
                        return
                    return _json_response(self, HTTPStatus.UNAUTHORIZED, {"error": "Invalid PIN"})

                if path == "/api/auth/logout" and method == "POST":
                    resp_body = json.dumps({"authenticated": False}).encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header(
                        "Set-Cookie",
                        "dwr_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0",
                    )
                    self.send_header("Content-Length", str(len(resp_body)))
                    self.end_headers()
                    self.wfile.write(resp_body)
                    return

                if path.startswith("/api/") and not _is_authenticated(self):
                    return _json_response(self, HTTPStatus.UNAUTHORIZED, {"error": "Authentication required"})

                if path.startswith("/api/daily/") and method == "PUT":
                    log_date = urllib.parse.unquote(path.split("/")[3])
                    body["log_date"] = log_date
                    saved = db.upsert_daily_log(body)
                    return _json_response(self, HTTPStatus.OK, {"item": saved})

                if path == "/api/daily" and method == "POST":
                    saved = db.upsert_daily_log(body)
                    return _json_response(self, HTTPStatus.OK, {"item": saved})

                if path.startswith("/api/weekly/") and method == "PUT":
                    week_start = urllib.parse.unquote(path.split("/")[3])
                    body["week_start"] = week_start
                    saved = db.upsert_weekly_summary(body)
                    return _json_response(self, HTTPStatus.OK, {"item": saved})

                if path.startswith("/api/monthly/") and method == "PUT":
                    month_key = urllib.parse.unquote(path.split("/")[3])
                    body["month_key"] = month_key
                    saved = db.upsert_monthly_summary(body)
                    return _json_response(self, HTTPStatus.OK, {"item": saved})

                if path == "/api/resume" and method == "POST":
                    created = db.create_resume_achievement(body)
                    return _json_response(self, HTTPStatus.CREATED, {"item": created})

                if path.startswith("/api/resume/") and method == "PUT":
                    item_id = int(path.split("/")[3])
                    updated = db.update_resume_achievement(item_id, body)
                    if not updated:
                        return _json_response(self, HTTPStatus.NOT_FOUND, {"error": "Item not found"})
                    return _json_response(self, HTTPStatus.OK, {"item": updated})

                if path == "/api/import/json" and method == "POST":
                    counts = db.import_all_json(body)
                    return _json_response(self, HTTPStatus.OK, {"imported": counts})

                return _json_response(self, HTTPStatus.NOT_FOUND, {"error": "Endpoint not found"})
            except ValueError as exc:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except json.JSONDecodeError:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON"})
            except Exception as exc:
                _json_response(self, HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

        def _serve_static(self, req_path: str) -> None:
            rel = "index.html" if req_path in ("/", "") else req_path.lstrip("/")
            candidate = (static_dir / rel).resolve()
            if not str(candidate).startswith(str(static_dir.resolve())) or not candidate.is_file():
                # SPA fallback to index.html for unknown non-api paths
                candidate = static_dir / "index.html"

            ctype, _ = mimetypes.guess_type(str(candidate))
            ctype = ctype or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype = f"{ctype}; charset=utf-8"

            data = candidate.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

    return RegisterHandler


def start_server(
    db_path: Path,
    host: str = "127.0.0.1",
    port: int = 0,
    static_dir: Path | None = None,
    pin: str = "",
) -> tuple[ThreadingHTTPServer, int]:
    db = WorkRegisterDB(db_path)
    handler_cls = make_handler(db, static_dir or STATIC_DIR, pin=pin)
    server = ThreadingHTTPServer((host, port), handler_cls)
    actual_port = int(server.server_address[1])
    return server, actual_port


def _find_chromium_app_browser() -> str | None:
    """Locate Microsoft Edge or Google Chrome on Windows for chromeless --app fallback."""
    candidates = [
        shutil.which("msedge"),
        shutil.which("chrome"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for path in candidates:
        if path and Path(path).is_file():
            return path
    return None


def launch_desktop_window(url: str, server: ThreadingHTTPServer) -> None:
    """Open native Windows desktop window using pywebview if available, else Edge/Chrome app mode."""
    try:
        import webview  # type: ignore

        window = webview.create_window(
            "Software Engineer — Daily Work Register",
            url,
            width=1360,
            height=880,
            min_size=(1024, 680),
            text_select=True,
        )

        def _on_closed() -> None:
            threading.Thread(target=server.shutdown, daemon=True).start()

        window.events.closed += _on_closed
        webview.start()
        return
    except Exception:
        pass

    browser_exe = _find_chromium_app_browser()
    if browser_exe:
        profile_dir = get_data_dir() / ".app-profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        proc = subprocess.Popen(
            [
                browser_exe,
                f"--app={url}",
                f"--user-data-dir={profile_dir}",
                "--window-size=1360,880",
                "--no-first-run",
                "--no-default-browser-check",
            ]
        )
        proc.wait()
        server.shutdown()
        return

    webbrowser.open(url)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        server.shutdown()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Software Engineer Daily Work Register")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0, help="Port to bind (0 chooses a free port)")
    parser.add_argument("--db", default="", help="Custom SQLite database path")
    parser.add_argument(
        "--pin",
        default=os.environ.get("DAILY_REGISTER_PIN", ""),
        help="Optional PIN/passcode to protect web access (or set DAILY_REGISTER_PIN)",
    )
    parser.add_argument(
        "--server",
        action="store_true",
        help="Run headless HTTP server without launching desktop GUI window",
    )
    parser.add_argument("--open", action="store_true", help="Open in default browser (with --server)")
    args = parser.parse_args(argv)

    data_dir = get_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = Path(args.db) if args.db else (data_dir / "work_register.db")

    bind_port = args.port if args.port else (8765 if args.server else 0)
    server, actual_port = start_server(
        db_path=db_path, host=args.host, port=bind_port, pin=args.pin
    )
    url = f"http://{args.host}:{actual_port}/"

    if args.server:
        print(f"Daily Work Register running at {url}")
        print(f"Database: {db_path}")
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0

    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    try:
        launch_desktop_window(url, server)
    finally:
        server.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Local Web Server cho Course Auto-Register React UI (VHU & HUFLIT độc lập).

Chạy: python web_ui.py [--port 8765] [--config config.mmc407.yaml]
"""
import argparse
import json
import mimetypes
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from schools import create_school_managers

BASE_DIR = Path(__file__).resolve().parent
DIST_DIR = BASE_DIR / "frontend" / "dist"


def make_handler(managers):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass  # giữ terminal gọn

        def _get_manager(self, school):
            return managers.get(school) or managers["vhu"]

        def _send_json(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self):
            n = int(self.headers.get("Content-Length", "0") or 0)
            if n == 0:
                return {}
            return json.loads(self.rfile.read(n).decode("utf-8"))

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)
            school = qs.get("school", ["vhu"])[0]
            manager = self._get_manager(school)

            if path == "/api/status":
                return self._send_json(HTTPStatus.OK, manager.get_status())
            if path == "/api/portal/programs":
                ok, data = manager.get_study_programs()
                return self._send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "data": data if ok else None, "error": None if ok else data})
            if path == "/api/portal/quota":
                prog_id = qs.get("program_id", [None])[0]
                ok, data = manager.get_credit_quota(program_id=prog_id)
                return self._send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "data": data if ok else None, "error": None if ok else data})
            if path == "/api/portal/study-types":
                ok, data = manager.get_study_types()
                return self._send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "data": data if ok else None, "error": None if ok else data})
            if path == "/api/portal/registered":
                tid = qs.get("turn_id", [None])[0]
                prog_id = qs.get("program_id", [None])[0]
                ok, data = manager.get_registered_classes(turn_id=tid, program_id=prog_id)
                return self._send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "data": data if ok else None, "error": None if ok else data})
            if path == "/api/portal/overview":
                st = qs.get("study_type", [None])[0]
                prog_id = qs.get("program_id", [None])[0]
                ok, data = manager.get_portal_overview(study_type=st, program_id=prog_id)
                return self._send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "data": data if ok else None, "error": None if ok else data})

            if not DIST_DIR.exists():
                return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Chưa build React UI (chạy npm run build trong frontend/)"})
            rel = "index.html" if path == "/" else path.lstrip("/")
            target = (DIST_DIR / rel).resolve()
            if not str(target).startswith(str(DIST_DIR.resolve())) or not target.is_file():
                target = DIST_DIR / "index.html"
            mime, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            path = urlparse(self.path).path
            try:
                body = self._read_json()
            except Exception:
                return self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "JSON không hợp lệ"})

            manager = self._get_manager(body.get("school", "vhu"))

            if hasattr(manager, "handle_post"):
                handled = manager.handle_post(path, body)
                if handled is not None:
                    code, payload = handled
                    return self._send_json(code, payload)

            if path == "/api/login":
                ok, data = manager.login(
                    body.get("username", ""),
                    body.get("password", ""),
                    body.get("phonenumber", ""),
                )
                return self._send_json(
                    HTTPStatus.OK if ok else (HTTPStatus.TOO_MANY_REQUESTS if manager.login_blocked else HTTPStatus.UNAUTHORIZED),
                    {"ok": ok, "data": data if ok else None, "error": None if ok else data, "blocked": manager.login_blocked},
                )
            if path == "/api/login/browser":
                ok, data = manager.start_browser_login(
                    username=body.get("username", ""),
                    password=body.get("password", ""),
                )
                return self._send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "data": data if ok else None, "error": None if ok else data})
            if path == "/api/token":
                ok, data = manager.set_token(body.get("token", ""))
                return self._send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "data": data if ok else None, "error": None if ok else data})
            if path == "/api/lookup":
                ok, data = manager.lookup_course(body.get("course_id", ""), body.get("study_type", "KH"))
                return self._send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "data": data if ok else None, "error": None if ok else data})
            if path == "/api/portal/allow-regist":
                ok, data = manager.get_allow_regist_classes(
                    study_type=body.get("study_type", "KH"),
                    program_id=body.get("program_id"),
                    year_study=body.get("year_study"),
                    term_id=body.get("term_id"),
                    keyword=body.get("keyword", ""),
                )
                return self._send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "data": data if ok else None, "error": None if ok else data})
            if path == "/api/jobs/start":
                ok, data = manager.start_job(
                    body.get("course_id", ""),
                    body.get("class_ids", []),
                    body.get("interval", 3.0),
                    body.get("dry_run", False),
                    body.get("study_type", "KH"),
                )
                return self._send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "job": data if ok else None, "error": None if ok else data})
            if path == "/api/jobs/stop":
                ok, res = manager.stop_job(body.get("job_id", ""))
                return self._send_json(HTTPStatus.OK if ok else HTTPStatus.NOT_FOUND, {"ok": ok, "error": None if ok else res})
            if path == "/api/jobs/clear":
                removed = manager.clear_finished()
                return self._send_json(HTTPStatus.OK, {"ok": True, "removed": removed})
            return self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--config", default="config.mmc407.yaml")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    managers = create_school_managers(BASE_DIR, vhu_config=args.config)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(managers))
    url = f"http://127.0.0.1:{args.port}"
    print(f"Course Auto-Register Web UI đang chạy tại {url} (Ctrl+C để dừng)")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐang dừng...")
        server.shutdown()


if __name__ == "__main__":
    main()

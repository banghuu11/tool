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

from license_client import LicenseClient
from schools import create_school_managers

BASE_DIR = Path(__file__).resolve().parent
DIST_DIR = BASE_DIR / "frontend" / "dist"
_ALLOWED_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
MAX_JSON_BODY_BYTES = 1024 * 1024


def _extract_hostname(host_header):
    raw = (host_header or "").strip().lower()
    if not raw:
        return ""
    if raw.startswith("["):
        end = raw.find("]")
        return raw[1:end] if end != -1 else ""
    return raw.split(":", 1)[0]


def make_handler(managers, license_client: LicenseClient):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass  # giữ terminal gọn

        def _get_manager(self, school):
            return managers.get(school) or managers["vhu"]

        def _check_local_request(self, is_post=False):
            host = _extract_hostname(self.headers.get("Host"))
            if host and host not in _ALLOWED_LOCAL_HOSTS:
                self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Host không hợp lệ"})
                return False
            if is_post:
                ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if ctype != "application/json":
                    self._send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"ok": False, "error": "Yêu cầu Content-Type: application/json"})
                    return False
                origin = self.headers.get("Origin")
                if origin:
                    ohost = (urlparse(origin).hostname or "").lower()
                    if ohost not in _ALLOWED_LOCAL_HOSTS:
                        self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Origin không hợp lệ"})
                        return False
                sec_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
                if sec_site and sec_site not in {"same-origin", "same-site", "none"}:
                    self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Cross-site request bị từ chối"})
                    return False
            return True

        def _send_json(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self):
            n = int(self.headers.get("Content-Length", "0") or 0)
            if n < 0 or n > MAX_JSON_BODY_BYTES:
                raise ValueError("Content-Length vượt quá giới hạn cho phép")
            if n == 0:
                return {}
            data = json.loads(self.rfile.read(n).decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON body phải là object")
            return data

        def do_GET(self):
            if not self._check_local_request(is_post=False):
                return
            path = urlparse(self.path).path

            if not DIST_DIR.exists():
                return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Chưa build React UI (chạy npm run build trong frontend/)"})
            dist_root = DIST_DIR.resolve()
            rel = "index.html" if path == "/" else path.lstrip("/")
            target = (DIST_DIR / rel).resolve()
            if not target.is_relative_to(dist_root) or not target.is_file():
                target = DIST_DIR / "index.html"
            if not target.is_file():
                return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Không tìm thấy index.html trong frontend/dist"})
            mime, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

        def _dispatch_rpc(self, manager, op: str, data: dict):
            def ok_data(ok, res):
                return HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {
                    "ok": ok,
                    "data": res if ok else None,
                    "error": None if ok else res,
                }

            # --- Tool Auth, License & Billing / Admin Proxy ---
            if op == "u_status":
                return HTTPStatus.OK, {"ok": True, "data": license_client.get_auth_status(force_verify=bool(data.get("force")))}
            if op == "u_login":
                return ok_data(*license_client.login(data.get("identifier", ""), data.get("password", "")))
            if op == "u_register":
                return ok_data(*license_client.register(
                    data.get("email", ""),
                    data.get("username", ""),
                    data.get("password", ""),
                    data.get("full_name", ""),
                ))
            if op == "u_logout":
                return ok_data(*license_client.logout())
            if op == "k_activate":
                return ok_data(*license_client.activate_key(data.get("key_code", "")))
            if op == "be_proxy":
                method = str(data.get("method", "GET")).upper()
                path = str(data.get("path", ""))
                body = data.get("body")
                params = data.get("params")
                auth = bool(data.get("auth", True))
                ok, code, res = license_client.proxy_request(method, path, body=body, params=params, auth=auth)
                return (
                    HTTPStatus.OK if ok else code,
                    {"ok": ok, "data": res if ok else None, "error": None if ok else res},
                )

            # Kiểm tra License trước khi cho phép chạy thao tác cổng trường
            protected_ops = {"p1", "p2", "p3", "p4", "p5", "p6", "a1", "a2", "a3", "c1", "j1", "h1", "h2", "h3"}
            if op in protected_ops:
                lic = license_client.verify_license(school=manager.school)
                if not lic.get("valid"):
                    return HTTPStatus.FORBIDDEN, {
                        "ok": False,
                        "license_required": True,
                        "error": lic.get("reason") or "Vui lòng đăng nhập và kích hoạt License Key hợp lệ để sử dụng.",
                    }

            if op == "s0":
                return HTTPStatus.OK, manager.get_status()
            if op == "p1":
                return ok_data(*manager.get_study_programs())
            if op == "p2":
                return ok_data(*manager.get_credit_quota(program_id=data.get("program_id")))
            if op == "p3":
                return ok_data(*manager.get_study_types())
            if op == "p4":
                return ok_data(*manager.get_registered_classes(turn_id=data.get("turn_id"), program_id=data.get("program_id")))
            if op == "p5":
                return ok_data(*manager.get_portal_overview(study_type=data.get("study_type"), program_id=data.get("program_id")))
            if op == "p6":
                return ok_data(*manager.get_allow_regist_classes(
                    study_type=data.get("study_type", "KH"),
                    program_id=data.get("program_id"),
                    year_study=data.get("year_study"),
                    term_id=data.get("term_id"),
                    keyword=data.get("keyword", ""),
                ))
            if op == "a1":
                ok, res = manager.login(data.get("username", ""), data.get("password", ""), data.get("phonenumber", ""))
                return (
                    HTTPStatus.OK if ok else (HTTPStatus.TOO_MANY_REQUESTS if manager.login_blocked else HTTPStatus.UNAUTHORIZED),
                    {"ok": ok, "data": res if ok else None, "error": None if ok else res, "blocked": manager.login_blocked},
                )
            if op == "a2":
                return ok_data(*manager.start_browser_login(username=data.get("username", ""), password=data.get("password", "")))
            if op == "a3":
                return ok_data(*manager.set_token(data.get("token", "")))
            if op == "c1":
                return ok_data(*manager.lookup_course(data.get("course_id", ""), data.get("study_type", "KH")))
            if op == "j1":
                ok, res = manager.start_job(
                    data.get("course_id", ""),
                    data.get("class_ids", []),
                    data.get("interval", 3.0),
                    data.get("dry_run", False),
                    data.get("study_type", "KH"),
                )
                return HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "job": res if ok else None, "error": None if ok else res}
            if op == "j2":
                ok, res = manager.stop_job(data.get("job_id", ""))
                return HTTPStatus.OK if ok else HTTPStatus.NOT_FOUND, {"ok": ok, "error": None if ok else res}
            if op == "j3":
                return HTTPStatus.OK, {"ok": True, "removed": manager.clear_finished()}

            huflit_routes = {
                "h1": "/api/huflit/jobs/start-lhp",
                "h2": "/api/huflit/registered/cancel",
                "h3": "/api/huflit/registered/change-group",
            }
            if op in huflit_routes and hasattr(manager, "handle_post"):
                handled = manager.handle_post(huflit_routes[op], data)
                if handled is not None:
                    return handled
            return HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"}

        def do_POST(self):
            if not self._check_local_request(is_post=True):
                return
            if urlparse(self.path).path != "/api/rpc":
                return self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})
            try:
                body = self._read_json()
            except Exception:
                return self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "JSON không hợp lệ"})

            op = body.get("op", "")
            data = body.get("data")
            if data is None:
                data = {}
            if not isinstance(op, str) or not isinstance(data, dict):
                return self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Payload RPC không hợp lệ"})

            manager = self._get_manager(body.get("school", "vhu"))
            code, payload = self._dispatch_rpc(manager, op, data)
            return self._send_json(code, payload)

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--config", default="config.mmc407.yaml")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    managers = create_school_managers(BASE_DIR, vhu_config=args.config)
    license_client = LicenseClient(BASE_DIR)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(managers, license_client))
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

"""Client cục bộ kết nối Central Backend để xác thực User, License Key & HWID."""
import hashlib
import json
import os
import platform
import socket
import threading
import time
import uuid
from pathlib import Path

import requests


def get_device_hwid() -> str:
    """Sinh mã định danh máy ổn định (hash SHA-256 của node MAC + platform + hostname)."""
    raw = "|".join([
        str(uuid.getnode()),
        platform.system(),
        platform.machine(),
        socket.gethostname(),
    ])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get_device_name() -> str:
    return f"{socket.gethostname()} ({platform.system()})"


class LicenseClient:
    def __init__(self, base_dir: Path, backend_url: str | None = None):
        self.base_dir = Path(base_dir)
        self.state_path = self.base_dir / ".tool_auth.json"
        self.backend_url = (
            backend_url
            or os.environ.get("BACKEND_URL")
            or "http://127.0.0.1:8000"
        ).rstrip("/")
        self.hwid = get_device_hwid()
        self.device_name = get_device_name()
        self.lock = threading.RLock()
        self._verify_cache: dict[str, tuple[float, dict]] = {}
        self._state = self._load_state()

    def _load_state(self) -> dict:
        if self.state_path.exists():
            try:
                data = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {}

    def _save_state(self) -> None:
        self.state_path.write_text(json.dumps(self._state, ensure_ascii=False, indent=2), encoding="utf-8")

    def _auth_headers(self) -> dict:
        token = self._state.get("access_token") or ""
        return {"Authorization": f"Bearer {token}"} if token else {}

    def _request(self, method: str, path: str, json_body=None, params=None, auth: bool = True, timeout: int = 10):
        url = f"{self.backend_url}{path}"
        headers = self._auth_headers() if auth else {}
        try:
            r = requests.request(method, url, json=json_body, params=params, headers=headers, timeout=timeout)
        except requests.RequestException as e:
            return False, 503, f"Không kết nối được Central Backend ({type(e).__name__})"

        if r.status_code == 401 and auth and self._state.get("refresh_token") and path != "/api/v1/auth/refresh":
            if self._try_refresh():
                headers = self._auth_headers()
                try:
                    r = requests.request(method, url, json=json_body, params=params, headers=headers, timeout=timeout)
                except requests.RequestException as e:
                    return False, 503, f"Không kết nối được Central Backend ({type(e).__name__})"

        if r.status_code == 204:
            return True, 204, None
        try:
            data = r.json()
        except Exception:
            data = r.text
        if r.ok:
            return True, r.status_code, data
        msg = data.get("detail") if isinstance(data, dict) else str(data)[:200]
        return False, r.status_code, msg or f"Lỗi HTTP {r.status_code}"

    def _try_refresh(self) -> bool:
        rt = self._state.get("refresh_token")
        if not rt:
            return False
        ok, _code, data = self._request("POST", "/api/v1/auth/refresh", json_body={"refresh_token": rt}, auth=False)
        if ok and isinstance(data, dict) and data.get("access_token"):
            with self.lock:
                self._state["access_token"] = data["access_token"]
                self._state["refresh_token"] = data.get("refresh_token") or rt
                self._state["user"] = data.get("user")
                self._save_state()
            return True
        return False

    def login(self, identifier: str, password: str):
        ok, code, data = self._request(
            "POST",
            "/api/v1/auth/login",
            json_body={"identifier": identifier, "password": password},
            auth=False,
        )
        if ok and isinstance(data, dict):
            with self.lock:
                self._state = {
                    "access_token": data["access_token"],
                    "refresh_token": data["refresh_token"],
                    "user": data["user"],
                    "key_code": self._state.get("key_code", ""),
                }
                self._verify_cache.clear()
                self._save_state()
            return True, self.get_auth_status()
        return False, data

    def register(self, email: str, username: str, password: str, full_name: str = ""):
        ok, code, data = self._request(
            "POST",
            "/api/v1/auth/register",
            json_body={"email": email, "username": username, "password": password, "full_name": full_name},
            auth=False,
        )
        if ok and isinstance(data, dict):
            with self.lock:
                self._state = {
                    "access_token": data["access_token"],
                    "refresh_token": data["refresh_token"],
                    "user": data["user"],
                    "key_code": "",
                }
                self._verify_cache.clear()
                self._save_state()
            return True, self.get_auth_status()
        return False, data

    def logout(self):
        with self.lock:
            self._state = {}
            self._verify_cache.clear()
            if self.state_path.exists():
                self.state_path.unlink()
        return True, {"authenticated": False, "user": None, "license": {"valid": False}}

    def activate_key(self, key_code: str):
        ok, _code, data = self._request(
            "POST",
            "/api/v1/license/activate",
            json_body={"key_code": key_code, "hwid": self.hwid, "device_name": self.device_name},
        )
        if ok and isinstance(data, dict):
            with self.lock:
                self._state["key_code"] = data.get("key_code") or key_code.strip().upper()
                self._verify_cache.clear()
                self._save_state()
            return True, self.get_auth_status(force_verify=True)
        return False, data

    def verify_license(self, school: str | None = None, force: bool = False) -> dict:
        with self.lock:
            if not self._state.get("access_token"):
                return {"valid": False, "reason": "Chưa đăng nhập tài khoản tool"}
            user = self._state.get("user") or {}
            if user.get("role") == "admin":
                return {
                    "valid": True,
                    "reason": "Admin bypass",
                    "key_code": "ADMIN",
                    "status": "active",
                    "allowed_schools": ["vhu", "huflit"],
                }

            cache_key = school or "*"
            cached = self._verify_cache.get(cache_key)
            if not force and cached and (time.time() - cached[0]) < 300:
                return cached[1]

        ok, _code, data = self._request(
            "POST",
            "/api/v1/license/verify",
            json_body={
                "key_code": self._state.get("key_code") or None,
                "hwid": self.hwid,
                "device_name": self.device_name,
                "school": school,
            },
        )
        if ok and isinstance(data, dict):
            with self.lock:
                self._verify_cache[cache_key] = (time.time(), data)
            return data
        return {"valid": False, "reason": str(data)}

    def get_auth_status(self, force_verify: bool = False) -> dict:
        with self.lock:
            token = self._state.get("access_token")
            user = self._state.get("user")
        if not token:
            return {"authenticated": False, "user": None, "license": {"valid": False}, "hwid": self.hwid[:12]}

        ok, code, me_data = self._request("GET", "/api/v1/auth/me")
        if ok and isinstance(me_data, dict):
            with self.lock:
                self._state["user"] = me_data
                self._save_state()
            user = me_data
        elif code == 401:
            self.logout()
            return {"authenticated": False, "user": None, "license": {"valid": False}, "hwid": self.hwid[:12]}

        lic = self.verify_license(force=force_verify)
        return {
            "authenticated": True,
            "user": user,
            "license": lic,
            "hwid": self.hwid[:12],
        }

    def proxy_request(self, method: str, path: str, body=None, params=None, auth: bool = True):
        if not path.startswith("/api/v1/"):
            return False, 400, "Đường dẫn Backend không hợp lệ"
        return self._request(method, path, json_body=body, params=params, auth=auth)

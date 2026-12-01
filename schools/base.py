"""Base manager chia sẻ cho các cổng trường sử dụng PSC API."""
import copy
import json
import os
import random
import threading
import time
import uuid
from datetime import datetime
from urllib.parse import urlparse

import requests
import yaml

import register as core


class BaseSchoolManager:
    """Quản lý token, TurnID, 5 API cổng trường, job canh nhiều môn và log realtime."""

    school = "base"
    default_term_prefix = ""
    MAX_ACTIVE_JOBS = 20

    def __init__(
        self,
        base_dir,
        config_path,
        env_path=".env",
        env_key="TOKEN",
        api_base=core.VHU_API_BASE,
        headers=None,
        login_url=None,
    ):
        self.base_dir = base_dir
        self.config_path = str(base_dir / config_path)
        self.env_path = str(base_dir / env_path)
        self.env_key = env_key
        self.api_base = api_base
        self.headers = headers or core.VHU_DEFAULT_HEADERS
        self.login_url = login_url
        core.load_env(self.env_path)
        self.base_cfg = yaml.safe_load(open(self.config_path, encoding="utf-8"))
        self._session = self._create_session()
        self.lock = threading.RLock()
        self.jobs = {}
        self.logs = []
        self.turn_id = None
        self.quota = None
        self.login_blocked = False
        self.login_block_reason = ""
        self._login_in_flight = False
        self.browser_login_active = False
        self.browser_login_error = ""
        self.token_event = threading.Event()
        if os.environ.get(self.env_key):
            self.token_event.set()
        self._refresh_turn_id()

    def _create_session(self):
        return core.make_session()

    @property
    def session(self):
        return self._session

    def add_log(self, level, message, job_id=None, course_id=None):
        entry = {
            "id": uuid.uuid4().hex[:8],
            "time": datetime.now().strftime("%H:%M:%S.%f")[:-3],
            "level": level,
            "message": message,
            "job_id": job_id,
            "course_id": course_id,
        }
        with self.lock:
            self.logs.append(entry)
            if len(self.logs) > 300:
                self.logs = self.logs[-300:]

    def _build_cfg(self, study_type="KH", program_id=None):
        cfg = copy.deepcopy(self.base_cfg)
        if program_id:
            cfg.setdefault("vars", {})["program_id"] = program_id
            if "watch" in cfg and isinstance(cfg["watch"].get("request", {}).get("body"), dict):
                cfg["watch"]["request"]["body"]["ReqParam1"] = program_id
        if study_type and "watch" in cfg and isinstance(cfg["watch"].get("request", {}).get("body"), dict):
            cfg["watch"]["request"]["body"]["ReqParam2"] = study_type
        if self.turn_id is not None:
            cfg.setdefault("vars", {})["turn_id"] = self.turn_id
        return cfg

    def _refresh_turn_id(self):
        token = os.environ.get(self.env_key, "")
        if not token:
            return False
        info = core.decode_jwt_info(token)
        prog_id = (info or {}).get("program_ids") or self.base_cfg.get("vars", {}).get("program_id")
        cfg = self._build_cfg(program_id=prog_id)
        status, tid = core.fetch_turn_id(self.session, cfg, retries=2)
        if status == "ok" and tid is not None:
            with self.lock:
                self.turn_id = tid
            return True
        return False

    def login(self, username, password, phonenumber=""):
        with self.lock:
            if self._login_in_flight:
                return False, "Đang xử lý yêu cầu đăng nhập, vui lòng không gửi lặp lại."
            if self.login_blocked:
                return False, (
                    f"Đã dừng đăng nhập để tránh spam/khóa tài khoản ({self.login_block_reason}). "
                    "Hệ thống không cho thử lại — hãy kiểm tra trực tiếp trên cổng trường hoặc dùng tab Dán Token thủ công."
                )
            self._login_in_flight = True

        try:
            ok, res = core.login_vhu(
                self.session,
                username,
                password,
                phonenumber=phonenumber,
                api_base=self.api_base,
                headers=self.headers,
                school_name=self.school.upper(),
            )
        finally:
            with self.lock:
                self._login_in_flight = False

        if not ok:
            reason = str(res)
            with self.lock:
                self.login_blocked = True
                self.login_block_reason = reason
            warn_msg = (
                f"Đăng nhập thất bại: {reason}. "
                "Đã dừng hẳn cơ chế đăng nhập để tránh spam/khóa tài khoản (không thử lại). "
                "Vui lòng kiểm tra trên cổng trường hoặc chuyển sang Dán Token thủ công."
            )
            self.add_log("error", f"🛑 {warn_msg}")
            return False, warn_msg
        token = core.save_env_token(res["Token"], self.env_path, env_key=self.env_key)
        self.token_event.set()
        self._refresh_turn_id()
        info = core.decode_jwt_info(token) or {}
        self.add_log("success", f"✅ Đăng nhập thành công: {res.get('FullName') or info.get('name')} ({res.get('Id') or info.get('id')})")
        return True, self.get_status()

    def set_token(self, token):
        clean = (token or "").strip().strip('"')
        if clean.lower().startswith("bearer "):
            clean = clean[7:].strip()
        info = core.decode_jwt_info(clean)
        if not info or not info.get("id"):
            return False, "Token không đúng định dạng JWT (cần chuỗi bắt đầu bằng eyJ..., không phải URL)."
        exp = info.get("exp")
        if exp and exp <= time.time():
            exp_str = datetime.fromtimestamp(exp).strftime("%H:%M:%S %d/%m/%Y")
            return False, f"Token này đã hết hạn lúc {exp_str}. Vui lòng lấy token mới từ cổng {self.school.upper()}."
        core.save_env_token(clean, self.env_path, env_key=self.env_key)
        with self.lock:
            self.login_blocked = False
            self.login_block_reason = ""
        self.token_event.set()
        ok = self._refresh_turn_id()
        self.add_log(
            "success" if ok else "warn",
            f"🔑 Đã cập nhật Token {self.school.upper()} cho {info.get('name')} ({info.get('id')})."
            + ("" if ok else " (Chưa lấy được TurnID — cổng có thể chưa mở đợt đăng ký)"),
        )
        return True, self.get_status()

    @staticmethod
    def _extract_valid_jwt(raw):
        if not raw or not isinstance(raw, str):
            return None
        candidates = [raw]
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                for key in ("Token", "token", "access_token", "accessToken"):
                    val = parsed.get(key)
                    if isinstance(val, str):
                        candidates.insert(0, val)
            elif isinstance(parsed, str):
                candidates.insert(0, parsed)
        except Exception:
            pass
        now = time.time()
        for c in candidates:
            clean = c.strip().strip('"')
            if clean.lower().startswith("bearer "):
                clean = clean[7:].strip()
            info = core.decode_jwt_info(clean)
            if info and info.get("id"):
                exp = info.get("exp")
                if not exp or exp > now:
                    return clean
        return None

    def start_browser_login(self, timeout=300, username="", password=""):
        if not self.login_url:
            return False, f"Trường {self.school.upper()} chưa cấu hình đăng nhập qua trình duyệt."
        try:
            import playwright.sync_api  # noqa: F401
        except ImportError:
            return False, "Chưa cài Playwright. Hãy chạy: pip install playwright"

        with self.lock:
            if self.browser_login_active:
                return False, "Trình duyệt đăng nhập đang mở, vui lòng hoàn tất trên cửa sổ đó."
            self.browser_login_active = True
            self.browser_login_error = ""

        self.add_log("info", f"🌐 Đang mở trình duyệt đăng nhập {self.school.upper()} ({self.login_url})...")
        t = threading.Thread(
            target=self._run_browser_login,
            args=(timeout, (username or "").strip(), password or ""),
            daemon=True,
        )
        t.start()
        return True, self.get_status()

    def _launch_clean_browser(self, playwright, headless=True):
        base_kwargs = {
            "headless": headless,
            "chromium_sandbox": True,
            "ignore_default_args": ["--enable-automation"],
            "args": [
                "--no-first-run",
                "--no-default-browser-check",
                "--window-size=1280,900",
                "--password-store=basic",
            ],
        }
        last_err = None
        for channel in ("chrome", "msedge", None):
            try:
                kwargs = dict(base_kwargs)
                if channel:
                    kwargs["channel"] = channel
                return playwright.chromium.launch(**kwargs)
            except Exception as e:
                last_err = e
        raise last_err

    def _after_browser_goto(self, page, username, password):
        """Hook cho từng trường xử lý tự điền form sau khi mở trang đăng nhập."""
        return None

    def _run_browser_login(self, timeout=300, username="", password=""):
        from playwright.sync_api import sync_playwright

        found_token = {"value": None}
        api_host = urlparse(self.api_base).netloc.lower()
        login_host = urlparse(self.login_url).netloc.lower() if self.login_url else ""
        allowed_storage_hosts = {h for h in (api_host, login_host) if h}
        existing_valid = self._extract_valid_jwt(os.environ.get(self.env_key, ""))
        browser = None
        context = None
        try:
            with sync_playwright() as p:
                browser = self._launch_clean_browser(p, headless=bool(username and password))
                context = browser.new_context(no_viewport=True)

                def accept_token(tok):
                    if not tok:
                        return False
                    if existing_valid and tok == existing_valid:
                        return False
                    found_token["value"] = tok
                    return True

                def on_request(req):
                    if found_token["value"]:
                        return
                    try:
                        parsed_req = urlparse(req.url)
                        if parsed_req.scheme.lower() != "https" or parsed_req.netloc.lower() != api_host:
                            return
                        auth = req.headers.get("authorization") or req.headers.get("Authorization")
                        accept_token(self._extract_valid_jwt(auth))
                    except Exception:
                        pass

                context.on("request", on_request)
                page = context.pages[0] if context.pages else context.new_page()
                page.bring_to_front()
                page.goto(self.login_url, wait_until="domcontentloaded", timeout=60000)

                if username and password and not found_token["value"]:
                    login_err = self._after_browser_goto(page, username, password)
                    if login_err:
                        with self.lock:
                            self.browser_login_error = f"{login_err} (Đã dừng, không tự thử lại)."
                        self.add_log("error", f"🛑 {self.browser_login_error}")
                        return

                deadline = time.time() + timeout
                while time.time() < deadline and not found_token["value"]:
                    pages = list(context.pages)
                    if not pages or all(pg.is_closed() for pg in pages):
                        break
                    for pg in pages:
                        if pg.is_closed():
                            continue
                        try:
                            pg_parsed = urlparse(pg.url)
                            if pg_parsed.scheme.lower() != "https" or pg_parsed.netloc.lower() not in allowed_storage_hosts:
                                continue
                            storage = pg.evaluate(
                                """() => {
                                    const out = {};
                                    for (let i = 0; i < localStorage.length; i++) {
                                        const k = localStorage.key(i);
                                        out[k] = localStorage.getItem(k);
                                    }
                                    return out;
                                }"""
                            )
                            if isinstance(storage, dict):
                                values = []
                                if "authorizationData" in storage:
                                    values.append(storage["authorizationData"])
                                values.extend(v for k, v in storage.items() if k != "authorizationData")
                                for val in values:
                                    if accept_token(self._extract_valid_jwt(val)):
                                        break
                        except Exception:
                            pass
                        if found_token["value"]:
                            break
                    if not found_token["value"]:
                        try:
                            alive = next((pg for pg in context.pages if not pg.is_closed()), None)
                            if alive is None:
                                break
                            alive.wait_for_timeout(500)
                        except Exception:
                            time.sleep(0.5)

                if found_token["value"]:
                    ok, res = self.set_token(found_token["value"])
                    if not ok:
                        with self.lock:
                            self.browser_login_error = str(res)
                        self.add_log("error", f"❌ Lưu Token {self.school.upper()} thất bại: {res}")
                else:
                    msg = "Đã đóng trình duyệt hoặc hết thời gian chờ trước khi lấy được Token."
                    with self.lock:
                        self.browser_login_error = msg
                    self.add_log("warn", f"⚠️ {msg}")
        except Exception as e:
            msg = f"Lỗi mở trình duyệt Playwright: {e}"
            with self.lock:
                self.browser_login_error = msg
            self.add_log("error", f"❌ {msg}")
        finally:
            if context is not None:
                try:
                    context.close()
                except Exception:
                    pass
            if browser is not None:
                try:
                    browser.close()
                except Exception:
                    pass
            with self.lock:
                self.browser_login_active = False

    def lookup_course(self, raw_code, study_type="KH"):
        code = (raw_code or "").strip().upper()
        if not code:
            return False, "Vui lòng nhập mã môn."
        prefix = str(self.base_cfg.get("term_prefix", self.default_term_prefix))
        course_id = code if (not prefix or code.startswith(prefix)) else prefix + code
        info = core.decode_jwt_info(os.environ.get(self.env_key, "")) or {}
        prog_id = info.get("program_ids") or self.base_cfg.get("vars", {}).get("program_id")
        cfg = self._build_cfg(study_type=study_type, program_id=prog_id)
        if self.turn_id is None:
            self._refresh_turn_id()
            cfg = self._build_cfg(study_type=study_type, program_id=prog_id)
        base = {"course_id": course_id, **cfg.get("vars", {}), "class_id": ""}
        items = core.fetch_items(self.session, cfg, base)
        if items == "auth":
            return False, "Token hết hạn hoặc không hợp lệ. Vui lòng đăng nhập lại."
        if not isinstance(items, dict):
            return False, "Lỗi kết nối khi tải danh sách lớp."
        if not items:
            return False, f"Không tìm thấy lớp nào cho môn {course_id} ({study_type})."
        classes = sorted(items.values(), key=lambda x: x.get("CurriculumID", ""))
        return True, {"course_id": course_id, "study_type": study_type, "classes": classes}

    def start_job(self, course_id, class_ids, interval=3.0, dry_run=False, study_type="KH"):
        if not isinstance(class_ids, (list, tuple)) or not class_ids:
            return False, "Chưa chọn lớp nào để canh."
        clean_classes = [str(c).strip() for c in class_ids if isinstance(c, (str, int)) and str(c).strip()]
        if not clean_classes:
            return False, "Danh sách lớp không hợp lệ."
        try:
            safe_interval = max(2.0, float(interval or 3.0))
        except (TypeError, ValueError):
            return False, "Chu kỳ kiểm tra (interval) không hợp lệ."
        with self.lock:
            active_count = sum(1 for j in self.jobs.values() if j.get("status") in ("running", "waiting_token"))
            if active_count >= self.MAX_ACTIVE_JOBS:
                return False, f"Đã đạt giới hạn tối đa {self.MAX_ACTIVE_JOBS} luồng canh đang chạy."
        job_id = uuid.uuid4().hex[:8]
        stop_event = threading.Event()
        job = {
            "id": job_id,
            "course_id": str(course_id or "").strip(),
            "study_type": str(study_type or "KH").strip(),
            "class_ids": clean_classes,
            "interval": safe_interval,
            "dry_run": bool(dry_run),
            "status": "running",
            "rounds": 0,
            "slots": {cid: "?" for cid in clean_classes},
            "result": None,
            "stop_event": stop_event,
        }
        with self.lock:
            self.jobs[job_id] = job
        t = threading.Thread(target=self._run_job, args=(job_id,), daemon=True)
        t.start()
        mode = "[THỬ] " if dry_run else ""
        self.add_log("info", f"👀 {mode}Bắt đầu canh {job['course_id']} ({len(clean_classes)} lớp)", job_id=job_id, course_id=job['course_id'])
        return True, self._public_job(job)

    def stop_job(self, job_id):
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                return False, "Không tìm thấy job."
            job["stop_event"].set()
            if job["status"] in ("running", "waiting_token"):
                job["status"] = "stopped"
        self.add_log("warn", f"⏹ Đã dừng canh {job['course_id']}", job_id=job_id, course_id=job["course_id"])
        return True, True

    def clear_finished(self):
        with self.lock:
            to_del = [jid for jid, j in self.jobs.items() if j["status"] in ("stopped", "success", "error")]
            for jid in to_del:
                del self.jobs[jid]
        return len(to_del)

    def _run_job(self, job_id):
        info = core.decode_jwt_info(os.environ.get(self.env_key, "")) or {}
        prog_id = info.get("program_ids") or self.base_cfg.get("vars", {}).get("program_id")
        last_turn_refresh = 0.0
        error_streak = 0
        while True:
            with self.lock:
                job = self.jobs.get(job_id)
                if not job or job["stop_event"].is_set():
                    return
                course_id = job["course_id"]
                class_ids = list(job["class_ids"])
                interval = max(2.0, float(job["interval"] or 3.0))
                dry_run = job["dry_run"]
                study_type = job["study_type"]

            if self.turn_id is None and (time.time() - last_turn_refresh) >= 60.0:
                last_turn_refresh = time.time()
                self._refresh_turn_id()
            cfg = self._build_cfg(study_type=study_type, program_id=prog_id)
            base = {"course_id": course_id, **cfg.get("vars", {})}
            items = core.fetch_items(self.session, cfg, {**base, "class_id": ""})
            if items == "auth":
                with self.lock:
                    job["status"] = "waiting_token"
                self.token_event.clear()
                self.add_log("auth", f"🔑 Token hết hạn! Đang tạm dừng {course_id} chờ đăng nhập lại...", job_id=job_id, course_id=course_id)
                while not job["stop_event"].is_set() and not self.token_event.wait(timeout=1.0):
                    pass
                if job["stop_event"].is_set():
                    return
                with self.lock:
                    job["status"] = "running"
                continue

            if items is None:
                error_streak += 1
                backoff = min(60.0, interval * (2 ** min(error_streak - 1, 4))) + random.uniform(0.3, 1.2)
                self.add_log(
                    "warn",
                    f"⚠️ Lỗi mạng khi kiểm tra {course_id}, chờ {backoff:.1f}s rồi thử lại...",
                    job_id=job_id,
                    course_id=course_id,
                )
                job["stop_event"].wait(backoff)
                continue

            error_streak = 0
            with self.lock:
                job["rounds"] += 1
                for cid in class_ids:
                    it = items.get(cid)
                    job["slots"][cid] = str(it.get("NumberRegistOfEmpty", "?")) if it else "?"

            for cid in class_ids:
                if job["stop_event"].is_set():
                    return
                it = items.get(cid)
                n = int((it or {}).get("NumberRegistOfEmpty") or 0)
                if n <= 0:
                    continue
                mode = "[THỬ] " if dry_run else ""
                self.add_log("slot", f"🔔 {mode}CÓ CHỖ TRỐNG ở {cid} ({n} chỗ) -> đang đăng ký...", job_id=job_id, course_id=course_id)
                ctx = {**base, "class_id": cid, "_item": it}
                try:
                    res = core.try_register(self.session, cfg, ctx, dry_run)
                except core.NETWORK_ERRORS as e:
                    self.add_log("warn", f"⚠️ Lỗi mạng khi đăng ký {cid}: {type(e).__name__}", job_id=job_id, course_id=course_id)
                    res = "retry"

                if res == "success":
                    with self.lock:
                        job["status"] = "success"
                        job["result"] = cid
                    self.add_log("success", f"✅ {mode}ĐĂNG KÝ THÀNH CÔNG: {cid}", job_id=job_id, course_id=course_id)
                    return
                if res == "auth":
                    with self.lock:
                        job["status"] = "waiting_token"
                    self.token_event.clear()
                    self.add_log("auth", f"🔑 Token hết hạn khi đăng ký {cid}!", job_id=job_id, course_id=course_id)
                    break
                if res == "full":
                    self.add_log("warn", f"⏳ {cid} vừa đầy (có người nhanh hơn), thử lớp khác...", job_id=job_id, course_id=course_id)
                elif res == "retry":
                    self.add_log("warn", "🔁 Server bận, thử lại...", job_id=job_id, course_id=course_id)
                    break
                else:
                    self.add_log("error", f"❌ {cid} bị từ chối: {res}", job_id=job_id, course_id=course_id)

            job["stop_event"].wait(interval + random.uniform(0.3, 1.0))

    def _public_job(self, job):
        return {k: v for k, v in job.items() if k != "stop_event"}

    def _portal_request(self, method, rel_path, params=None, payload=None, timeout=10):
        token = os.environ.get(self.env_key, "")
        if not token:
            return False, "Chưa có Token. Vui lòng đăng nhập trước."
        headers = {**self.headers, "Authorization": f"Bearer {token}"}
        url = self.api_base + rel_path.lstrip("/")
        try:
            r = self.session.request(method, url, headers=headers, params=params, json=payload, timeout=timeout)
            if r.status_code in (401, 403):
                return False, "Token hết hạn hoặc không hợp lệ. Vui lòng đăng nhập lại."
            try:
                data = r.json()
            except Exception:
                data = None
            if not r.ok:
                msg = (data.get("message") or data.get("Message") or data.get("error")) if isinstance(data, dict) else r.text[:200]
                return False, msg or f"Lỗi API {rel_path} (HTTP {r.status_code})"
            return True, data
        except core.NETWORK_ERRORS as e:
            return False, f"Lỗi kết nối máy chủ {self.school.upper()}: {type(e).__name__}"

    def _resolve_program_id(self, program_id=None):
        if program_id:
            return program_id
        info = core.decode_jwt_info(os.environ.get(self.env_key, "")) or {}
        if info.get("program_ids"):
            return str(info["program_ids"]).split(",")[0].strip()
        ok, progs = self.get_study_programs()
        if ok and isinstance(progs, list) and progs:
            return progs[0].get("StudyProgramID") or ""
        return self.base_cfg.get("vars", {}).get("program_id", "")

    def get_study_programs(self):
        """1. GET Authen/GetAllStudyProgramRegist"""
        return self._portal_request("GET", "Authen/GetAllStudyProgramRegist")

    def get_credit_quota(self, program_id=None):
        """2. GET Regist/GetRegistSemesterCreditQuota?StudyProgramID=..."""
        prog_id = self._resolve_program_id(program_id)
        if not prog_id:
            return False, "Không xác định được mã chương trình đào tạo (StudyProgramID)."
        ok, data = self._portal_request(
            "GET",
            "Regist/GetRegistSemesterCreditQuota",
            params={"StudyProgramID": prog_id},
        )
        if ok and isinstance(data, dict):
            with self.lock:
                self.quota = data
                if data.get("IdDot") is not None:
                    self.turn_id = data.get("IdDot")
        return ok, data

    def get_study_types(self):
        """3. GET Authen/GetAllStudyType"""
        ok, data = self._portal_request("GET", "Authen/GetAllStudyType")
        if ok and isinstance(data, list):
            items = [x for x in data if x.get("HienThi", True)]
            items.sort(key=lambda x: x.get("ThuTu") or 0)
            return True, items
        return ok, data

    def _registered_req_param1(self, quota):
        """Override theo từng trường cho ReqParam1 của GetAllClassRegisted."""
        return "0"

    def get_registered_classes(self, turn_id=None, program_id=None):
        """4. POST Regist/GetAllClassRegisted"""
        quota = self.quota if isinstance(self.quota, dict) else None
        tid = turn_id if turn_id not in (None, "") else self.turn_id
        if tid in (None, "", 0) or quota is None:
            ok_q, qdata = self.get_credit_quota(program_id=program_id)
            if ok_q and isinstance(qdata, dict):
                quota = qdata
                if tid in (None, "", 0):
                    tid = qdata.get("IdDot")
        if tid in (None, ""):
            return False, "Chưa lấy được mã đợt đăng ký (IdDot)."
        req_param1 = self._registered_req_param1(quota)
        ok, data = self._portal_request(
            "POST",
            "Regist/GetAllClassRegisted",
            payload={"ReqParam1": str(req_param1), "ReqParam2": str(tid)},
        )
        if ok and isinstance(data, dict):
            return True, {"turn_id": tid, "rows": data.get("Rows") or [], "raw": data}
        return ok, data

    def get_allow_regist_classes(
        self,
        study_type="KH",
        program_id=None,
        year_study=None,
        term_id=None,
        keyword="",
    ):
        """5. POST Regist/GetAllClassAllowRegist"""
        prog_id = self._resolve_program_id(program_id)
        quota = self.quota if isinstance(self.quota, dict) else None
        if not year_study or not term_id:
            if not quota or not quota.get("YearStudy") or not quota.get("TermID"):
                ok_q, qdata = self.get_credit_quota(program_id=prog_id)
                if ok_q and isinstance(qdata, dict):
                    quota = qdata
            year_study = year_study or (quota or {}).get("YearStudy") or ""
            term_id = term_id or (quota or {}).get("TermID") or ""
        if not prog_id:
            return False, "Không xác định được mã chương trình đào tạo (StudyProgramID)."
        payload = {
            "ReqParam1": str(prog_id),
            "ReqParam2": str(study_type or "KH"),
            "ReqParam3": str(year_study or ""),
            "ReqParam4": str(term_id or ""),
            "ReqParam5": str(keyword or ""),
        }
        ok, data = self._portal_request("POST", "Regist/GetAllClassAllowRegist", payload=payload)
        if ok:
            rows = data.get("Rows", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
            return True, {
                "program_id": prog_id,
                "study_type": payload["ReqParam2"],
                "year_study": payload["ReqParam3"],
                "term_id": payload["ReqParam4"],
                "rows": rows,
            }
        return ok, data

    def get_portal_overview(self, study_type=None, program_id=None):
        """Gọi đồng bộ cả 5 API cổng trường (không hardcode dữ liệu)."""
        out = {
            "programs": [],
            "program_id": None,
            "quota": None,
            "study_types": [],
            "active_study_type": None,
            "registered": [],
            "allow_regist": [],
            "errors": {},
        }
        ok_p, progs = self.get_study_programs()
        if ok_p and isinstance(progs, list):
            out["programs"] = progs
        else:
            out["errors"]["programs"] = progs

        prog_id = (
            program_id
            or (progs[0].get("StudyProgramID") if ok_p and isinstance(progs, list) and progs else None)
            or self._resolve_program_id()
        )
        out["program_id"] = prog_id

        ok_q, quota = self.get_credit_quota(program_id=prog_id)
        if ok_q and isinstance(quota, dict):
            out["quota"] = quota
        else:
            out["errors"]["quota"] = quota

        ok_st, stypes = self.get_study_types()
        if ok_st and isinstance(stypes, list):
            out["study_types"] = stypes
        else:
            out["errors"]["study_types"] = stypes

        chosen_st = study_type
        if not chosen_st and out["study_types"]:
            enabled = []
            for st in out["study_types"]:
                map_id = st.get("MapID")
                if not map_id or (isinstance(out["quota"], dict) and bool(out["quota"].get(map_id))):
                    enabled.append(st)
            kh = next((x for x in enabled if x.get("LoaiHinh") == "KH"), None)
            chosen_st = (kh or (enabled[0] if enabled else out["study_types"][0])).get("LoaiHinh")
        out["active_study_type"] = chosen_st or "KH"

        tid = out["quota"].get("IdDot") if isinstance(out["quota"], dict) else self.turn_id
        ok_reg, reg_data = self.get_registered_classes(turn_id=tid, program_id=prog_id)
        if ok_reg and isinstance(reg_data, dict):
            out["registered"] = reg_data.get("rows") or []
        else:
            out["errors"]["registered"] = reg_data

        ok_allow, allow_data = self.get_allow_regist_classes(
            study_type=out["active_study_type"],
            program_id=prog_id,
            year_study=(out["quota"] or {}).get("YearStudy") if isinstance(out["quota"], dict) else None,
            term_id=(out["quota"] or {}).get("TermID") if isinstance(out["quota"], dict) else None,
        )
        if ok_allow and isinstance(allow_data, dict):
            out["allow_regist"] = allow_data.get("rows") or []
        else:
            out["errors"]["allow_regist"] = allow_data

        return True, out

    def get_status(self):
        token = os.environ.get(self.env_key, "")
        info = core.decode_jwt_info(token)
        now = time.time()
        exp = info["exp"] if info and info.get("exp") else None
        remaining = max(0, int(exp - now)) if exp else 0
        with self.lock:
            return {
                "school": self.school,
                "user": info,
                "has_token": bool(token),
                "token_valid": bool(info and exp and exp > now),
                "expires_at": datetime.fromtimestamp(exp).strftime("%H:%M:%S %d/%m/%Y") if exp else None,
                "remaining_seconds": remaining,
                "turn_id": self.turn_id,
                "login_blocked": self.login_blocked,
                "login_block_reason": self.login_block_reason,
                "browser_login_active": self.browser_login_active,
                "browser_login_error": self.browser_login_error,
                "jobs": [self._public_job(j) for j in self.jobs.values()],
                "logs": list(self.logs[-120:]),
            }

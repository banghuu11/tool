"""Base manager chia sẻ cho các cổng trường sử dụng PSC API."""
import copy
from datetime import datetime
from http import HTTPStatus
import json
import os
import random
import threading
import time
import uuid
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
        self._known_study_unit_ids = set()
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

    def _derive_course_id(self, lhp_code):
        code = str(lhp_code or "").strip().upper()
        with self.lock:
            known = sorted(self._known_study_unit_ids, key=len, reverse=True)
        for suid in known:
            if code.startswith(suid) and len(code) >= len(suid):
                return suid
        if self.school == "vhu":
            # Mã môn VHU thường 9 ký tự (vd: 262MMC407 + hậu tố 01..13)
            return code[:9] if len(code) > 9 else code
        # Mã môn HUFLIT chuẩn 10 ký tự (vd: 2621230384 + hậu tố 06 / 54 / 100)
        return code[:10] if len(code) > 10 else code

    def _fetch_schedule_list(self, course_id, study_type, program_id):
        """Gọi GetAllScheduleUnitAllowRegist và giữ nguyên list (không ghi đè trùng CurriculumID khác ParentID)."""
        token = os.environ.get(self.env_key, "")
        if not token:
            return "auth"
        headers = {**self.headers, "Authorization": f"Bearer {token}"}
        url = self.api_base + "Regist/GetAllScheduleUnitAllowRegist"
        payload = {
            "ReqParam1": str(program_id),
            "ReqParam2": str(study_type or "KH"),
            "ReqParam3": str(course_id),
            "ReqParam4": "0",
        }
        try:
            r = self.session.post(url, headers=headers, json=payload, timeout=15)
            if r.status_code in (401, 403):
                return "auth"
            if not r.ok:
                return None
            data = r.json()
            return data if isinstance(data, list) else None
        except Exception:
            return None

    @staticmethod
    def _group_theory_practice(schedule_list):
        """Gom các lớp Thực hành (ParentID == LT.CurriculumID) vào mảng `children` của lớp Lý thuyết."""
        theories = []
        theory_map = {}
        practices = []

        for raw in schedule_list:
            if not isinstance(raw, dict):
                continue
            item = dict(raw)
            parent_id = str(item.get("ParentID") or "").strip().upper()
            is_lt = (not parent_id) or item.get("StudyUnitTypeID") == 1
            if is_lt:
                item["children"] = []
                theories.append(item)
                cid = str(item.get("CurriculumID") or "").strip().upper()
                sid = str(item.get("ScheduleStudyUnitID") or "").strip().upper()
                if cid and cid not in theory_map:
                    theory_map[cid] = item
                if sid and sid not in theory_map:
                    theory_map[sid] = item
            else:
                practices.append(item)

        orphans = []
        for th in practices:
            parent_id = str(th.get("ParentID") or "").strip().upper()
            parent = theory_map.get(parent_id)
            if parent is not None:
                parent["children"].append(th)
            else:
                th["children"] = []
                orphans.append(th)

        for lt in theories:
            lt["children"].sort(key=lambda x: str(x.get("CurriculumID") or ""))

        grouped = sorted(theories, key=lambda x: str(x.get("CurriculumID") or ""))
        if orphans:
            grouped.extend(sorted(orphans, key=lambda x: str(x.get("CurriculumID") or "")))
        return grouped

    def lookup_course(self, raw_code, study_type="KH"):
        """Tìm danh sách lớp, giữ đủ nhóm Thực hành lồng dưới từng lớp Lý thuyết."""
        code = (raw_code or "").strip().upper()
        if not code:
            return False, "Vui lòng nhập mã môn."
        prefix = str(self.base_cfg.get("term_prefix", self.default_term_prefix))
        course_id = code if (not prefix or code.startswith(prefix)) else prefix + code
        prog_id = self._resolve_program_id()
        if not prog_id:
            return False, "Không xác định được mã chương trình đào tạo (StudyProgramID)."
        schedule_list = self._fetch_schedule_list(course_id, study_type, prog_id)
        if schedule_list == "auth":
            return False, "Token hết hạn hoặc không hợp lệ. Vui lòng đăng nhập lại."
        if not isinstance(schedule_list, list):
            return False, "Lỗi kết nối khi tải danh sách lớp."
        if not schedule_list:
            return False, f"Không tìm thấy lớp nào cho môn {course_id} ({study_type})."
        classes = self._group_theory_practice(schedule_list)
        return True, {"course_id": course_id, "study_type": study_type, "classes": classes}

    @staticmethod
    def _find_lhp_pair(schedule_list, theory_id, practice_id=""):
        lt_obj = None
        for it in schedule_list:
            if not isinstance(it, dict):
                continue
            if str(it.get("CurriculumID") or "").strip().upper() == theory_id:
                is_lt = (not str(it.get("ParentID") or "").strip()) or it.get("StudyUnitTypeID") == 1
                if is_lt:
                    lt_obj = it
                    break
                if lt_obj is None:
                    lt_obj = it

        th_obj = None
        if practice_id:
            fallback_th = None
            for it in schedule_list:
                if not isinstance(it, dict):
                    continue
                if str(it.get("CurriculumID") or "").strip().upper() == practice_id:
                    parent = str(it.get("ParentID") or "").strip().upper()
                    if parent == theory_id:
                        th_obj = it
                        break
                    if fallback_th is None:
                        fallback_th = it
            if th_obj is None:
                th_obj = fallback_th
        return lt_obj, th_obj

    def _register_lhp_items(self, payload_items, program_id, dry_run=False, action="REGIST", turn_id=None):
        if dry_run:
            return "success", "DRY-RUN: bỏ qua gửi đăng ký thật"
        tid = turn_id if turn_id not in (None, "", 0) else self.turn_id
        if tid in (None, "", 0):
            ok_q, qdata = self.get_credit_quota(program_id=program_id)
            if ok_q and isinstance(qdata, dict):
                tid = qdata.get("IdDot")
        if tid in (None, ""):
            return "error", "Chưa lấy được TurnID (IdDot) của đợt đăng ký."

        token = os.environ.get(self.env_key, "")
        if not token:
            return "auth", "Chưa có token."
        headers = {**self.headers, "Authorization": f"Bearer {token}"}
        url = self.api_base + "Regist/RegistScheduleStudyUnit"
        params = {
            "TurnID": str(tid),
            "Action": action,
            "StudyProgramID": str(program_id),
        }
        try:
            r = self.session.post(url, headers=headers, params=params, json=payload_items, timeout=15)
        except core.NETWORK_ERRORS as e:
            return "network", f"Lỗi mạng: {type(e).__name__}"

        if r.status_code in (401, 403):
            return "auth", f"HTTP {r.status_code}"
        text = (r.text or "").strip().strip('"')
        low = text.lower()
        if r.ok:
            if any(w in low for w in ("đầy", "hết chỗ", "full", "vượt quá sĩ số")):
                return "full", text[:200]
            if "thành công" in low:
                return "success", text[:200]
            return "error", text[:200] or f"HTTP {r.status_code}"
        return "error", text[:200] or f"HTTP {r.status_code}"

    def start_lhp_jobs(self, pairs, interval=3.0, dry_run=False, study_type="KH"):
        """Tạo song song nhiều job canh trực tiếp theo cặp Mã LHP (Lý thuyết + Thực hành)."""
        if not isinstance(pairs, list) or not pairs:
            return False, "Chưa nhập cặp Mã LHP nào."
        if len(pairs) > self.MAX_ACTIVE_JOBS:
            return False, f"Tối đa {self.MAX_ACTIVE_JOBS} cặp môn mỗi lần khởi chạy."

        try:
            safe_interval = max(2.0, float(interval or 3.0))
        except (TypeError, ValueError):
            return False, "Chu kỳ kiểm tra (interval) không hợp lệ."

        with self.lock:
            active_count = sum(1 for j in self.jobs.values() if j["status"] in ("running", "waiting_token"))
            if active_count >= self.MAX_ACTIVE_JOBS:
                return False, f"Đã đạt giới hạn tối đa {self.MAX_ACTIVE_JOBS} luồng canh đang chạy."

        created = []
        for raw in pairs:
            if not isinstance(raw, dict):
                continue
            theory_id = str(raw.get("theory_id") or "").strip().upper()
            practice_id = str(raw.get("practice_id") or "").strip().upper()
            if not theory_id:
                continue
            with self.lock:
                active_now = sum(1 for j in self.jobs.values() if j["status"] in ("running", "waiting_token"))
                if active_now >= self.MAX_ACTIVE_JOBS:
                    break
            st = str(raw.get("study_type") or study_type or "KH").strip().upper()
            raw_cid = str(raw.get("course_id") or "").strip().upper()
            prefix = str(self.base_cfg.get("term_prefix", self.default_term_prefix))
            derived = raw_cid or self._derive_course_id(theory_id)
            course_id = derived if (not prefix or derived.startswith(prefix)) else prefix + derived
            if not prefix or theory_id.startswith(prefix):
                full_lt = theory_id
            else:
                full_lt = prefix + theory_id
            full_th = (prefix + practice_id) if (practice_id and prefix and not practice_id.startswith(prefix)) else practice_id
            class_ids = [full_lt] + ([full_th] if full_th else [])

            job_id = uuid.uuid4().hex[:8]
            stop_event = threading.Event()
            job = {
                "id": job_id,
                "course_id": course_id,
                "study_type": st,
                "class_ids": class_ids,
                "theory_id": full_lt,
                "practice_id": full_th,
                "interval": safe_interval,
                "dry_run": bool(dry_run),
                "status": "running",
                "rounds": 0,
                "slots": {cid: "?" for cid in class_ids},
                "result": None,
                "started_at": datetime.now().strftime("%H:%M:%S"),
                "stop_event": stop_event,
            }
            with self.lock:
                self.jobs[job_id] = job
            label = f"LT {full_lt} + TH {full_th}" if full_th else f"LT {full_lt}"
            self.add_log(
                "info",
                f"🚀 Bắt đầu canh nhanh [{course_id}/{st}] {label} (mỗi {safe_interval:.1f}s)",
                job_id=job_id,
                course_id=course_id,
            )
            t = threading.Thread(target=self._run_lhp_job, args=(job_id,), daemon=True)
            t.start()
            created.append(self._public_job(job))

        if not created:
            return False, "Vui lòng nhập ít nhất 1 Mã LHP Lý thuyết hợp lệ."
        return True, created

    def _run_lhp_job(self, job_id):
        prog_id = self._resolve_program_id()
        error_streak = 0
        while True:
            with self.lock:
                job = self.jobs.get(job_id)
                if not job or job["stop_event"].is_set():
                    return
                course_id = job["course_id"]
                theory_id = job["theory_id"]
                practice_id = job["practice_id"]
                study_type = job["study_type"]
                interval = max(2.0, float(job["interval"] or 3.0))
                dry_run = job["dry_run"]

            if not prog_id:
                prog_id = self._resolve_program_id()

            schedule_list = self._fetch_schedule_list(course_id, study_type, prog_id)
            if schedule_list == "auth":
                with self.lock:
                    job["status"] = "waiting_token"
                self.token_event.clear()
                self.add_log("auth", f"🔑 Token hết hạn! Tạm dừng canh {theory_id} chờ đăng nhập lại...", job_id=job_id, course_id=course_id)
                while not job["stop_event"].is_set() and not self.token_event.wait(timeout=1.0):
                    pass
                if job["stop_event"].is_set():
                    return
                with self.lock:
                    job["status"] = "running"
                continue

            if schedule_list is None:
                error_streak += 1
                backoff = min(60.0, interval * (2 ** min(error_streak - 1, 4))) + random.uniform(0.3, 1.2)
                self.add_log("warn", f"⚠️ Lỗi mạng khi kiểm tra {course_id}, chờ {backoff:.1f}s rồi thử lại...", job_id=job_id, course_id=course_id)
                job["stop_event"].wait(backoff)
                continue

            error_streak = 0
            lt_obj, th_obj = self._find_lhp_pair(schedule_list, theory_id, practice_id)

            def _parse_slots(obj):
                if not obj:
                    return -1, "?"
                raw = obj.get("NumberRegistOfEmpty")
                try:
                    n = int(raw or 0)
                    return n, str(n)
                except (ValueError, TypeError):
                    return 0, str(raw or "?")

            lt_slots, lt_text = _parse_slots(lt_obj)
            th_slots, th_text = _parse_slots(th_obj) if practice_id else (1, "")

            with self.lock:
                job["rounds"] += 1
                job["slots"][theory_id] = lt_text
                if practice_id:
                    job["slots"][practice_id] = th_text

            if not lt_obj or (practice_id and not th_obj):
                if job["rounds"] == 1:
                    missing = []
                    if not lt_obj:
                        missing.append(f"LT {theory_id}")
                    if practice_id and not th_obj:
                        missing.append(f"TH {practice_id}")
                    self.add_log(
                        "warn",
                        f"⚠️ Chưa tìm thấy {', '.join(missing)} trong môn {course_id} ({study_type}) — kiểm tra đúng mã LHP & loại hình.",
                        job_id=job_id,
                        course_id=course_id,
                    )
            else:
                if not practice_id and int(lt_obj.get("NumberOfChilds") or 0) > 0 and job["rounds"] == 1:
                    self.add_log(
                        "warn",
                        f"⚠️ Lớp LT {theory_id} có {lt_obj.get('NumberOfChilds')} nhóm Thực hành kèm theo — nên nhập thêm Mã LHP Thực hành.",
                        job_id=job_id,
                        course_id=course_id,
                    )

                ready = lt_slots > 0 and (not practice_id or th_slots > 0)
                if ready:
                    payload_items = [{**lt_obj, "isOpen": True, "isOpenChilrentTask": False}]
                    if practice_id and th_obj:
                        payload_items.append({**th_obj, "isOpen": False, "isOpenChilrentTask": True})
                    pair_label = f"LT {theory_id} ({lt_slots}) + TH {practice_id} ({th_slots})" if practice_id else f"LT {theory_id} ({lt_slots})"
                    self.add_log("info", f"🎯 Có chỗ {pair_label} — đang gửi đăng ký...", job_id=job_id, course_id=course_id)
                    res_status, res_msg = self._register_lhp_items(payload_items, prog_id, dry_run=dry_run)
                    if res_status == "auth":
                        with self.lock:
                            job["status"] = "waiting_token"
                        self.token_event.clear()
                        self.add_log("auth", f"🔑 Token hết hạn khi đăng ký {theory_id}!", job_id=job_id, course_id=course_id)
                        continue
                    if res_status == "success":
                        with self.lock:
                            job["status"] = "success"
                            job["result"] = f"Đã đăng ký {pair_label}"
                        self.add_log("success", f"✅ {res_msg} ({pair_label})", job_id=job_id, course_id=course_id)
                        return
                    if res_status == "full":
                        self.add_log("warn", f"⏳ {pair_label} vừa hết chỗ ({res_msg}), tiếp tục canh...", job_id=job_id, course_id=course_id)
                    elif res_status == "network":
                        self.add_log("warn", f"⚠️ {res_msg}, tiếp tục canh...", job_id=job_id, course_id=course_id)
                    else:
                        with self.lock:
                            job["status"] = "stopped"
                            job["result"] = f"Từ chối: {res_msg}"
                        self.add_log("error", f"🛑 Cổng trường từ chối {pair_label}: {res_msg}", job_id=job_id, course_id=course_id)
                        return

            job["stop_event"].wait(interval)

    def cancel_registered_class(self, row, turn_id=None, program_id=None):
        """POST Regist/RemoveScheduleStudyUnit (gửi object lớp Lý thuyết từ GetAllClassRegisted)."""
        if not isinstance(row, dict) or not (row.get("ScheduleStudyUnitID") or row.get("ScheduleStudyUnitAlias")):
            return False, "Thiếu thông tin lớp học phần cần hủy."
        prog_id = self._resolve_program_id(program_id)
        if not prog_id:
            return False, "Không xác định được mã chương trình đào tạo (StudyProgramID)."
        tid = turn_id if turn_id not in (None, "") else self.turn_id
        if tid in (None, "", 0):
            ok_q, qdata = self.get_credit_quota(program_id=prog_id)
            if ok_q and isinstance(qdata, dict):
                tid = qdata.get("IdDot")
        if tid in (None, ""):
            return False, "Chưa lấy được mã đợt đăng ký (IdDot)."

        token = os.environ.get(self.env_key, "")
        if not token:
            return False, "Chưa có Token. Vui lòng đăng nhập trước."
        headers = {**self.headers, "Authorization": f"Bearer {token}"}
        url = self.api_base + "Regist/RemoveScheduleStudyUnit"
        params = {
            "TurnID": str(tid),
            "StudyProgramID": str(prog_id),
            "OtpCode": "99999",
            "OtpType": "OTP_CANCEL",
        }
        try:
            r = self.session.post(url, headers=headers, params=params, json=row, timeout=15)
        except core.NETWORK_ERRORS as e:
            return False, f"Lỗi kết nối máy chủ {self.school.upper()}: {type(e).__name__}"

        if r.status_code in (401, 403):
            return False, "Token hết hạn hoặc không hợp lệ. Vui lòng đăng nhập lại."
        text = (r.text or "").strip().strip('"')
        if r.ok and "thành công" in text.lower():
            cid = row.get("ScheduleStudyUnitID") or row.get("StudyUnitID") or ""
            self.add_log("info", f"🗑️ {text or f'Đã hủy lớp học phần {cid}'}")
            return True, text or f"Hủy đăng ký thành công {cid}"
        return False, text[:200] or f"Hủy lớp thất bại (HTTP {r.status_code})"

    def change_registered_group(self, row, target_theory_id="", target_practice_id="", study_type="KH", turn_id=None, program_id=None):
        """POST Regist/RegistScheduleStudyUnit?Action=CHANGE để chuyển nhóm LHP đã đăng ký."""
        if not isinstance(row, dict) or not (row.get("ScheduleStudyUnitID") or row.get("ScheduleStudyUnitAlias") or row.get("CurriculumID")):
            return False, "Thiếu thông tin lớp học phần hiện tại."
        lt_id = str(target_theory_id or "").strip().upper()
        th_id = str(target_practice_id or "").strip().upper()
        if not lt_id:
            return False, "Vui lòng chọn lớp Lý thuyết đích để chuyển nhóm."
        prog_id = self._resolve_program_id(program_id)
        if not prog_id:
            return False, "Không xác định được mã chương trình đào tạo (StudyProgramID)."

        course_id = str(row.get("StudyUnitID") or "").strip().upper() or self._derive_course_id(
            row.get("ScheduleStudyUnitID") or row.get("ScheduleStudyUnitAlias") or row.get("CurriculumID") or ""
        )
        schedule_list = self._fetch_schedule_list(course_id, study_type or "KH", prog_id)
        if schedule_list == "auth":
            return False, "Token hết hạn hoặc không hợp lệ. Vui lòng đăng nhập lại."
        if not isinstance(schedule_list, list) or not schedule_list:
            return False, f"Không tải được danh sách nhóm cho môn {course_id}."

        lt_obj, th_obj = self._find_lhp_pair(schedule_list, lt_id, th_id)
        if lt_obj is None:
            return False, f"Không tìm thấy lớp Lý thuyết {lt_id}."
        if th_id and th_obj is None:
            return False, f"Không tìm thấy nhóm Thực hành {th_id}."

        payload_items = [lt_obj] + ([th_obj] if th_obj else [])
        status, msg = self._register_lhp_items(payload_items, prog_id, dry_run=False, action="CHANGE", turn_id=turn_id)
        if status == "success":
            self.add_log("success", f"🔄 {msg} ({lt_id}{f' + {th_id}' if th_id else ''})")
            return True, msg
        return False, msg

    def handle_post(self, path, body):
        """Các route POST mở rộng (canh LHP song song, hủy môn, đổi nhóm) cho cổng PSC."""
        if path.endswith("/jobs/start-lhp"):
            ok, data = self.start_lhp_jobs(
                pairs=body.get("pairs", []),
                interval=body.get("interval", 3.0),
                dry_run=body.get("dry_run", False),
                study_type=body.get("study_type", "KH" if self.school == "vhu" else "NKH"),
            )
            return (
                HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST,
                {"ok": ok, "jobs": data if ok else None, "error": None if ok else data},
            )
        if path.endswith("/registered/cancel"):
            ok, data = self.cancel_registered_class(
                row=body.get("row"),
                turn_id=body.get("turn_id"),
                program_id=body.get("program_id"),
            )
            return (
                HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST,
                {"ok": ok, "message": data if ok else None, "error": None if ok else data},
            )
        if path.endswith("/registered/change-group"):
            ok, data = self.change_registered_group(
                row=body.get("row"),
                target_theory_id=body.get("target_theory_id", ""),
                target_practice_id=body.get("target_practice_id", ""),
                study_type=body.get("study_type", "KH" if self.school == "vhu" else "NKH"),
                turn_id=body.get("turn_id"),
                program_id=body.get("program_id"),
            )
            return (
                HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST,
                {"ok": ok, "message": data if ok else None, "error": None if ok else data},
            )
        return None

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
            with self.lock:
                for row in rows:
                    if isinstance(row, dict):
                        suid = str(row.get("StudyUnitID") or row.get("CurriculumID") or "").strip().upper()
                        if suid:
                            self._known_study_unit_ids.add(suid)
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

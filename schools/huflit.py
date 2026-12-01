"""Module riêng cho cổng trường HUFLIT (Đại học Ngoại ngữ - Tin học TP.HCM)."""
from datetime import datetime
from http import HTTPStatus
import os
import random
import threading
import uuid
from urllib.parse import urlparse

import register as core
from .base import BaseSchoolManager

try:
    import certifi
    from curl_cffi import requests as curl_requests
    _CURL_VERIFY = certifi.where()
except ImportError:
    curl_requests = None
    _CURL_VERIFY = True


HUFLIT_API_BASE = "https://dkmhapi.huflit.edu.vn/api/"
HUFLIT_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Origin": "https://dkmh.huflit.edu.vn",
    "Referer": "https://dkmh.huflit.edu.vn/",
}
if curl_requests is None:
    # Fallback khi chưa cài curl-cffi: tránh User-Agent mặc định của python-requests bị 403
    HUFLIT_HEADERS["User-Agent"] = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )


class HuflitManager(BaseSchoolManager):
    """Manager độc lập cho HUFLIT."""

    school = "huflit"
    default_term_prefix = ""

    def __init__(self, base_dir, config_path="config.huflit.yaml", env_path=".env"):
        # Không gọi fetch_turn_id() lúc khởi động server (tránh treo/in "Lấy TurnID lỗi mạng");
        # IdDot (turn_id) sẽ được lấy khi UI gọi get_credit_quota / overview.
        self._initializing = True
        self._known_study_unit_ids = set()
        self._session_local = threading.local()
        try:
            super().__init__(
                base_dir=base_dir,
                config_path=config_path,
                env_path=env_path,
                env_key="HUFLIT_TOKEN",
                api_base=HUFLIT_API_BASE,
                headers=HUFLIT_HEADERS,
                login_url="https://dkmh.huflit.edu.vn/student",
            )
            if curl_requests is None:
                self.add_log("warn", "⚠️ Chưa cài curl-cffi, HUFLIT đang dùng requests thường (chạy: pip install curl-cffi).")
        finally:
            self._initializing = False

    def _create_session(self):
        if curl_requests is not None:
            return None
        return core.make_session()

    @property
    def session(self):
        if curl_requests is None:
            return self._session
        s = getattr(self._session_local, "session", None)
        if s is None:
            s = curl_requests.Session(impersonate="chrome", verify=_CURL_VERIFY)
            self._session_local.session = s
        return s

    def _refresh_turn_id(self):
        if getattr(self, "_initializing", False):
            return False
        ok, data = self.get_credit_quota()
        return bool(ok and isinstance(data, dict) and data.get("IdDot") is not None)

    def _registered_req_param1(self, quota):
        # HUFLIT gửi số ngẫu nhiên 5 chữ số cho ReqParam1 của GetAllClassRegisted để tránh cache
        return str(random.randint(10000, 99999))

    @staticmethod
    def _flatten_allow_regist(data):
        if isinstance(data, dict):
            raw_rows = data.get("Rows")
            return raw_rows if isinstance(raw_rows, list) else []
        if not isinstance(data, list):
            return []

        flat = []
        seen = set()
        for entry in data:
            if not isinstance(entry, dict):
                continue
            class_units = entry.get("classStudyUnits")
            if isinstance(class_units, list):
                group_name = entry.get("CurriculumTypeGroupName") or ""
                for unit in class_units:
                    if not isinstance(unit, dict):
                        continue
                    sel_name = unit.get("SelectionName") or ""
                    for sel in unit.get("Selections") or []:
                        if not isinstance(sel, dict):
                            continue
                        code = str(sel.get("StudyUnitID") or sel.get("CurriculumID") or "").strip()
                        if not code or code in seen:
                            continue
                        seen.add(code)
                        item = dict(sel)
                        if sel.get("CurriculumID") and sel.get("StudyUnitID") and sel["CurriculumID"] != sel["StudyUnitID"]:
                            item["OriginalCurriculumID"] = sel["CurriculumID"]
                        # Ưu tiên StudyUnitID (vd: 2621010462) để tương thích nút chọn nhanh mà không sửa UI chung
                        item["CurriculumID"] = code
                        if not (item.get("CurriculumName") or item.get("StudyUnitName") or item.get("TenMonHoc")):
                            item["CurriculumName"] = " - ".join(p for p in (group_name, sel_name) if p)
                        item["CurriculumTypeGroupName"] = group_name
                        item["SelectionName"] = sel_name
                        flat.append(item)
            else:
                flat.append(entry)
        return flat

    def get_allow_regist_classes(
        self,
        study_type="KH",
        program_id=None,
        year_study=None,
        term_id=None,
        keyword="",
    ):
        """POST Regist/GetAllClassAllowRegist (trải phẳng cấu trúc lồng 3 cấp của HUFLIT)."""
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
        ok, data = self._portal_request("POST", "Regist/GetAllClassAllowRegist", payload=payload, timeout=15)
        if ok:
            rows = self._flatten_allow_regist(data)
            with self.lock:
                for row in rows:
                    suid = str(row.get("StudyUnitID") or row.get("CurriculumID") or "").strip()
                    if suid:
                        self._known_study_unit_ids.add(suid)
            return True, {
                "program_id": prog_id,
                "study_type": payload["ReqParam2"],
                "year_study": payload["ReqParam3"],
                "term_id": payload["ReqParam4"],
                "rows": rows,
                "groups": data if isinstance(data, list) else [],
            }
        return ok, data

    def get_portal_overview(self, study_type=None, program_id=None):
        """Nếu loại hình mặc định (vd: KH) trống trên HUFLIT, tự thử loại hình được mở tiếp theo (vd: NKH)."""
        ok, out = super().get_portal_overview(study_type=study_type, program_id=program_id)
        if not ok or study_type or out.get("allow_regist"):
            return ok, out

        quota = out.get("quota") if isinstance(out.get("quota"), dict) else {}
        tried = {out.get("active_study_type")}
        for st in out.get("study_types") or []:
            lh = st.get("LoaiHinh")
            map_id = st.get("MapID")
            if not lh or lh in tried:
                continue
            if map_id and not bool(quota.get(map_id)):
                continue
            tried.add(lh)
            ok_allow, allow_data = self.get_allow_regist_classes(
                study_type=lh,
                program_id=out.get("program_id"),
                year_study=quota.get("YearStudy"),
                term_id=quota.get("TermID"),
            )
            if ok_allow and isinstance(allow_data, dict) and allow_data.get("rows"):
                out["active_study_type"] = lh
                out["allow_regist"] = allow_data["rows"]
                out.get("errors", {}).pop("allow_regist", None)
                break
        return ok, out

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
            return False, f"Lỗi kết nối máy chủ HUFLIT: {type(e).__name__}"

        if r.status_code in (401, 403):
            return False, "Token hết hạn hoặc không hợp lệ. Vui lòng đăng nhập lại."
        text = (r.text or "").strip().strip('"')
        if r.ok and "thành công" in text.lower():
            cid = row.get("ScheduleStudyUnitID") or row.get("StudyUnitID") or ""
            self.add_log("info", f"🗑️ {text or f'Đã hủy lớp học phần {cid}'}")
            return True, text or f"Hủy đăng ký thành công {cid}"
        return False, text[:200] or f"Hủy lớp thất bại (HTTP {r.status_code})"

    def _derive_course_id(self, lhp_code):
        code = str(lhp_code or "").strip().upper()
        with self.lock:
            known = sorted(self._known_study_unit_ids, key=len, reverse=True)
        for suid in known:
            if code.startswith(suid) and len(code) >= len(suid):
                return suid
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
            "ReqParam2": str(study_type or "NKH"),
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
        """Tìm danh sách lớp HUFLIT giữ nguyên toàn bộ nhóm Thực hành lồng dưới từng lớp Lý thuyết."""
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

    def start_lhp_jobs(self, pairs, interval=3.0, dry_run=False, study_type="NKH"):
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
            active_count = sum(1 for j in self.jobs.values() if j.get("status") in ("running", "waiting_token"))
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
                active_now = sum(1 for j in self.jobs.values() if j.get("status") in ("running", "waiting_token"))
                if active_now >= self.MAX_ACTIVE_JOBS:
                    break
            st = str(raw.get("study_type") or study_type or "NKH").strip().upper()
            course_id = str(raw.get("course_id") or "").strip().upper() or self._derive_course_id(theory_id)
            class_ids = [theory_id] + ([practice_id] if practice_id else [])

            job_id = uuid.uuid4().hex[:8]
            stop_event = threading.Event()
            job = {
                "id": job_id,
                "course_id": course_id,
                "study_type": st,
                "class_ids": class_ids,
                "theory_id": theory_id,
                "practice_id": practice_id,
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
            label = f"LT {theory_id} + TH {practice_id}" if practice_id else f"LT {theory_id}"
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

    def change_registered_group(self, row, target_theory_id="", target_practice_id="", study_type="NKH", turn_id=None, program_id=None):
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
        schedule_list = self._fetch_schedule_list(course_id, study_type or "NKH", prog_id)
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
        """Các route POST riêng của HUFLIT (tách khỏi web_ui.py chung)."""
        if path == "/api/huflit/jobs/start-lhp":
            ok, data = self.start_lhp_jobs(
                pairs=body.get("pairs", []),
                interval=body.get("interval", 3.0),
                dry_run=body.get("dry_run", False),
                study_type=body.get("study_type", "NKH"),
            )
            return (
                HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST,
                {"ok": ok, "jobs": data if ok else None, "error": None if ok else data},
            )
        if path == "/api/huflit/registered/cancel":
            ok, data = self.cancel_registered_class(
                row=body.get("row"),
                turn_id=body.get("turn_id"),
                program_id=body.get("program_id"),
            )
            return (
                HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST,
                {"ok": ok, "message": data if ok else None, "error": None if ok else data},
            )
        if path == "/api/huflit/registered/change-group":
            ok, data = self.change_registered_group(
                row=body.get("row"),
                target_theory_id=body.get("target_theory_id", ""),
                target_practice_id=body.get("target_practice_id", ""),
                study_type=body.get("study_type", "NKH"),
                turn_id=body.get("turn_id"),
                program_id=body.get("program_id"),
            )
            return (
                HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST,
                {"ok": ok, "message": data if ok else None, "error": None if ok else data},
            )
        return None

    @staticmethod
    def _is_trusted_sso_url(url):
        try:
            p = urlparse(url or "")
        except Exception:
            return False
        if p.scheme.lower() != "https":
            return False
        host = (p.hostname or "").lower()
        return (
            host == "dkmh.huflit.edu.vn"
            or host.endswith(".huflit.edu.vn")
            or host == "login.microsoftonline.com"
            or host.endswith(".microsoftonline.com")
            or host == "login.microsoft.com"
            or host == "login.live.com"
        )

    def _after_browser_goto(self, page, username, password):
        """Tự động bấm Office 365 (bắt cả popup/tab mới) và điền TK/MK 1 lần cho HUFLIT."""
        if not username or not password:
            return None

        auth_page = page
        try:
            o365_btn = page.locator("button:has-text('Office 365')").first
            if o365_btn.is_visible(timeout=5000):
                try:
                    with page.context.expect_page(timeout=8000) as popup_info:
                        o365_btn.click()
                    auth_page = popup_info.value
                except Exception:
                    if len(page.context.pages) > 1:
                        auth_page = page.context.pages[-1]
                if auth_page != page:
                    try:
                        auth_page.wait_for_url(lambda u: bool(u) and not u.startswith("about:"), timeout=10000)
                        auth_page.wait_for_load_state("domcontentloaded", timeout=15000)
                    except Exception:
                        pass
        except Exception:
            pass

        if not self._is_trusted_sso_url(auth_page.url):
            return f"Chuyển hướng đăng nhập không thuộc trang Microsoft/HUFLIT hợp lệ ({auth_page.url})."

        try:
            other_acc = auth_page.locator("#otherTile").first
            if other_acc.is_visible(timeout=2000):
                other_acc.click()
        except Exception:
            pass

        try:
            email_input = auth_page.locator("input[name='loginfmt'], input[type='email']").first
            email_input.wait_for(state="visible", timeout=15000)
            if not self._is_trusted_sso_url(auth_page.url):
                return "Trang nhập tài khoản không thuộc origin tin cậy."
            email_input.fill(username)
            auth_page.locator("#idSIButton9, input[type='submit']").first.click()
            auth_page.wait_for_timeout(800)
            err_el = auth_page.locator("#usernameError").first
            if err_el.is_visible(timeout=800):
                return f"Sai tài khoản/email: {err_el.inner_text().strip()}"
        except Exception:
            pass

        try:
            pwd_input = auth_page.locator("input[name='passwd'], input[type='password']").first
            pwd_input.wait_for(state="visible", timeout=15000)
            if not self._is_trusted_sso_url(auth_page.url):
                return "Trang nhập mật khẩu không thuộc origin tin cậy."
            pwd_input.fill(password)
            auth_page.locator("#idSIButton9, input[type='submit']").first.click()
            auth_page.wait_for_timeout(1200)
            err_el = auth_page.locator("#passwordError").first
            if err_el.is_visible(timeout=1000):
                return f"Sai mật khẩu: {err_el.inner_text().strip()}"
        except Exception:
            return None

        try:
            if not auth_page.is_closed():
                kmsi = auth_page.locator("#KmsiDescription, input[name='DontShowAgain']").first
                if kmsi.is_visible(timeout=3000):
                    auth_page.locator("#idSIButton9, input[type='submit']").first.click()
        except Exception:
            pass

        return None

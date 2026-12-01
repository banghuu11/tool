"""Module riêng cho cổng trường HUFLIT (Đại học Ngoại ngữ - Tin học TP.HCM)."""
import random
import threading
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

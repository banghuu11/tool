"""Module riêng cho cổng trường HUFLIT (Đại học Ngoại ngữ - Tin học TP.HCM)."""
from .base import BaseSchoolManager


HUFLIT_API_BASE = "https://dkmhapi.huflit.edu.vn/api/"
HUFLIT_HEADERS = {
    "Content-Type": "application/json",
    "Origin": "https://dkmh.huflit.edu.vn",
    "Referer": "https://dkmh.huflit.edu.vn/",
}


class HuflitManager(BaseSchoolManager):
    """Manager độc lập cho HUFLIT."""

    school = "huflit"
    default_term_prefix = ""

    def __init__(self, base_dir, config_path="config.huflit.yaml", env_path=".env"):
        super().__init__(
            base_dir=base_dir,
            config_path=config_path,
            env_path=env_path,
            env_key="HUFLIT_TOKEN",
            api_base=HUFLIT_API_BASE,
            headers=HUFLIT_HEADERS,
            login_url="https://dkmh.huflit.edu.vn/student",
        )

    def _registered_req_param1(self, quota):
        # HUFLIT dùng ReqParam1 = RandID từ GetRegistSemesterCreditQuota (VD: "36043")
        if isinstance(quota, dict) and quota.get("RandID") is not None:
            return str(quota["RandID"])
        return "0"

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
                    auth_page.wait_for_load_state("domcontentloaded", timeout=15000)
                except Exception:
                    if len(page.context.pages) > 1:
                        auth_page = page.context.pages[-1]
        except Exception:
            pass

        try:
            other_acc = auth_page.locator("#otherTile").first
            if other_acc.is_visible(timeout=2000):
                other_acc.click()
        except Exception:
            pass

        try:
            email_input = auth_page.locator("input[name='loginfmt'], input[type='email']").first
            email_input.wait_for(state="visible", timeout=15000)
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

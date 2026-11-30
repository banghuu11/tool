"""Module riêng cho cổng trường VHU (Đại học Văn Hiến)."""
import register as core
from .base import BaseSchoolManager


class VhuManager(BaseSchoolManager):
    """Manager độc lập cho VHU."""

    school = "vhu"
    default_term_prefix = "262"

    def __init__(self, base_dir, config_path="config.mmc407.yaml", env_path=".env"):
        super().__init__(
            base_dir=base_dir,
            config_path=config_path,
            env_path=env_path,
            env_key="TOKEN",
            api_base=core.VHU_API_BASE,
            headers=core.VHU_DEFAULT_HEADERS,
            login_url="https://regist.vhu.edu.vn",
        )

    def _registered_req_param1(self, quota):
        # VHU dùng ReqParam1 = "0" khi gọi GetAllClassRegisted
        return "0"

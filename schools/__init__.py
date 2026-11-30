"""Registry các cổng trường độc lập."""
from .huflit import HuflitManager
from .vhu import VhuManager


def create_school_managers(base_dir, vhu_config="config.mmc407.yaml"):
    return {
        "vhu": VhuManager(base_dir=base_dir, config_path=vhu_config),
        "huflit": HuflitManager(base_dir=base_dir),
    }

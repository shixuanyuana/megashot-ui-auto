"""工程配置：被测站点地址、运行参数、凭据来源与产物目录。

凭据只从命令行参数或环境变量读取，不落盘、不写进仓库。
每次运行（自动化或巡检）都生成唯一 run_id，产物写入 artifacts/runs/<run_id>/。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = PROJECT_ROOT / "artifacts"
RUNTIME = PROJECT_ROOT / ".runtime"
RUNS_DIR = ARTIFACTS / "runs"
DASHBOARD_DIR = ARTIFACTS / "dashboard"
DASHBOARD_HTML = DASHBOARD_DIR / "index.html"

DEFAULT_BASE_URL = "https://z.megashot.cn:9022"
DEFAULT_BROWSER_CHANNEL = "msedge"

ENV_BASE_URL = "MEGASHOT_BASE_URL"
ENV_USERNAME = "MEGASHOT_USERNAME"
ENV_PASSWORD = "MEGASHOT_PASSWORD"
ENV_RUN_MODE = "MEGASHOT_RUN_MODE"
ENV_RUN_ID = "MEGASHOT_RUN_ID"
ENV_RUN_DIR = "MEGASHOT_RUN_DIR"
ENV_MANIFEST = "MEGASHOT_MANIFEST"
ENV_SELECTION = "MEGASHOT_SELECTION"

KIND_SUITE = "suite"
KIND_TOUR = "tour"
KIND_LABELS = {KIND_SUITE: "自动化用例", KIND_TOUR: "点击巡检"}


@dataclass(frozen=True)
class Settings:
    base_url: str
    headed: bool = False
    browser_channel: str = DEFAULT_BROWSER_CHANNEL
    slow_mo: int = 0
    timeout_ms: int = 15000

    @classmethod
    def from_env(cls, headed: bool = False, slow_mo: int = 0) -> "Settings":
        base = os.environ.get(ENV_BASE_URL, DEFAULT_BASE_URL).strip().rstrip("/")
        channel = os.environ.get("MEGASHOT_BROWSER_CHANNEL", DEFAULT_BROWSER_CHANNEL).strip()
        return cls(base_url=base, headed=headed, browser_channel=channel, slow_mo=slow_mo)


def env_credentials() -> dict[str, str] | None:
    """测试环境账号密码，仅来自环境变量（run_ui.py 会把命令行参数转成环境变量）。"""
    username = os.environ.get(ENV_USERNAME, "").strip()
    password = os.environ.get(ENV_PASSWORD, "")
    if username and password:
        return {"username": username, "password": password}
    return None


def run_dir(run_id: str) -> Path:
    return RUNS_DIR / run_id


def suite_dir(run_id: str) -> Path:
    return run_dir(run_id) / KIND_SUITE


def tour_dir(run_id: str) -> Path:
    return run_dir(run_id) / KIND_TOUR


def ensure_dirs() -> None:
    for directory in (ARTIFACTS, RUNTIME, RUNS_DIR, DASHBOARD_DIR):
        directory.mkdir(parents=True, exist_ok=True)

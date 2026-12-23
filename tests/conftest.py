"""pytest 夹具：浏览器、登录态、失败截图与结果收集。"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from megashot_ui.collector import ResultRecorder  # noqa: E402
from megashot_ui.config import (  # noqa: E402
    ENV_RUN_MODE,
    REPORT_DIR,
    RESULTS_JSON,
    RUN_DIR,
    SCREENSHOT_DIR,
    Settings,
    env_credentials,
    ensure_dirs,
)
from megashot_ui.pages import LoginPage, RecordingPage  # noqa: E402

VIEWPORT = {"width": 1600, "height": 950}


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--headed", action="store_true", default=False, help="显示浏览器窗口")
    parser.addoption("--slow-mo", type=int, default=0, help="每步操作放慢的毫秒数")


def pytest_configure(config: pytest.Config) -> None:
    ensure_dirs()
    recorder = ResultRecorder()
    config.pluginmanager.register(recorder, "megashot-recorder")
    config._megashot_recorder = recorder  # type: ignore[attr-defined]


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    config = session.config
    recorder: ResultRecorder | None = getattr(config, "_megashot_recorder", None)
    if recorder is None:
        return
    finished = time.time()
    totals = recorder.totals()
    payload = {
        "finished_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(finished)),
        "duration": round(finished - recorder.started_at, 1),
        "exit_code": int(exitstatus),
        "mode": __import__("os").environ.get(ENV_RUN_MODE, "suite"),
        "base_url": Settings.from_env().base_url,
        "totals": totals,
        "tests": recorder.results(),
    }
    try:
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        RESULTS_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo) -> Any:
    outcome = yield
    rep = outcome.get_result()
    if not (rep.when == "call" and rep.failed):
        return
    page: Page | None = None
    for key in ("page", "logged_page", "recording_page"):
        obj = item.funcargs.get(key)
        if obj is None:
            continue
        page = obj if isinstance(obj, Page) else getattr(obj, "page", None)
        if page is not None:
            break
    if page is None:
        return
    try:
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", item.name)[:80]
        path = SCREENSHOT_DIR / f"{safe}_{int(time.time())}.png"
        page.screenshot(path=str(path), full_page=True)
        try:
            import base64

            from pytest_html import extras

            extra = list(getattr(rep, "extras", []))
            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            extra.append(extras.image(encoded, name="失败截图"))
            rep.extras = extra  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001
        pass


@pytest.fixture(scope="session")
def settings(pytestconfig: pytest.Config) -> Settings:
    headed = bool(pytestconfig.getoption("--headed"))
    slow_mo = int(pytestconfig.getoption("--slow-mo"))
    return Settings.from_env(headed=headed, slow_mo=slow_mo)


@pytest.fixture(scope="session")
def credentials() -> dict[str, str] | None:
    return env_credentials()


@pytest.fixture(scope="session")
def playwright_instance() -> Any:
    with sync_playwright() as p:
        yield p


@pytest.fixture(scope="session")
def browser(playwright_instance: Any, settings: Settings) -> Any:
    browser = playwright_instance.chromium.launch(
        channel=settings.browser_channel,
        headless=not settings.headed,
        slow_mo=settings.slow_mo,
        args=["--ignore-certificate-errors"],
    )
    yield browser
    browser.close()


def _new_context(browser: Browser, settings: Settings, storage_state: str | dict | None = None) -> BrowserContext:
    return browser.new_context(
        viewport=VIEWPORT,
        ignore_https_errors=True,
        locale="zh-CN",
        storage_state=storage_state,
        base_url=settings.base_url,
    )


@pytest.fixture()
def context(browser: Browser, settings: Settings) -> Any:
    ctx = _new_context(browser, settings)
    yield ctx
    ctx.close()


@pytest.fixture()
def page(context: BrowserContext, settings: Settings) -> Any:
    page = context.new_page()
    page.set_default_timeout(settings.timeout_ms)
    yield page
    page.close()


@pytest.fixture(scope="session")
def auth_state(browser: Browser, settings: Settings, credentials: dict[str, str] | None) -> dict:
    """整个测试会话只做一次真实界面登录，后续用例复用登录态。"""
    if not credentials:
        pytest.skip("未提供测试环境账号密码（--username/--password 或 MEGASHOT_USERNAME / MEGASHOT_PASSWORD）")
    ctx = _new_context(browser, settings)
    page = ctx.new_page()
    page.set_default_timeout(settings.timeout_ms)
    try:
        login = LoginPage(page, settings.base_url)
        login.open()
        login.login(credentials["username"], credentials["password"])
        page.wait_for_url(re.compile(r"^(?!.*?/login).*$"), timeout=20000)
        page.wait_for_load_state("networkidle")
        assert page.evaluate("() => localStorage.getItem('token')"), "登录后未拿到 token"
        state = ctx.storage_state()
    finally:
        ctx.close()
    return state


@pytest.fixture()
def logged_context(browser: Browser, settings: Settings, credentials: dict[str, str] | None, auth_state: dict) -> Any:
    if not credentials:
        pytest.skip("未提供测试环境账号密码")
    ctx = _new_context(browser, settings, storage_state=auth_state)
    yield ctx
    ctx.close()


@pytest.fixture()
def logged_page(logged_context: BrowserContext, settings: Settings) -> Any:
    page = logged_context.new_page()
    page.set_default_timeout(settings.timeout_ms)
    yield page
    page.close()


@pytest.fixture()
def recording_page(logged_page: Page, settings: Settings) -> RecordingPage:
    rp = RecordingPage(logged_page, settings.base_url)
    rp.initial_data = rp.open()  # type: ignore[attr-defined]
    return rp

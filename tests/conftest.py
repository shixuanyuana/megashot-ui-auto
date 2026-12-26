"""pytest 夹具：运行批次、浏览器、登录态、失败取证与结果收集。"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from megashot_ui.collector import ResultRecorder  # noqa: E402
from megashot_ui.config import (  # noqa: E402
    ENV_MANIFEST,
    ENV_RUN_DIR,
    ENV_RUN_ID,
    ENV_SELECTION,
    KIND_SUITE,
    Settings,
    ensure_dirs,
    env_credentials,
    suite_dir,
)
from megashot_ui.evidence import (  # noqa: E402
    attach_evidence,
    capture_failure_evidence,
    pop_pending,
    redact,
    register_sensitive,
    store_pending,
)
from megashot_ui.pages import LoginPage, RecordingPage, ShellPage  # noqa: E402
from megashot_ui.offline import ok as offline_ok, recording_payload as offline_recording_payload  # noqa: E402
from megashot_ui.runs import create_run, load_manifests, manifest_path, set_run_env  # noqa: E402

VIEWPORT = {"width": 1600, "height": 950}
LOGIN_FIXTURES = {"auth_state", "logged_context", "logged_page", "recording_page", "credentials"}


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--headed", action="store_true", default=False, help="显示浏览器窗口")
    parser.addoption("--slow-mo", type=int, default=0, help="每步操作放慢的毫秒数")


def _current_manifest() -> dict[str, Any] | None:
    raw = os.environ.get(ENV_MANIFEST, "").strip()
    if raw and Path(raw).is_file():
        try:
            return json.loads(Path(raw).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
    return None


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    ensure_dirs()
    manifest = _current_manifest()
    if manifest is None:
        selection = {"source": "direct_pytest", "args": [str(a) for a in config.invocation_params.args]}
        manifest = create_run(KIND_SUITE, Settings.from_env().base_url, selection=selection)
        set_run_env(manifest)
    run_id = str(manifest["run_id"])
    suite_path = Path(os.environ.get(ENV_RUN_DIR) or suite_dir(run_id))
    suite_path.mkdir(parents=True, exist_ok=True)
    set_run_env(manifest, suite_path)

    # 默认把 pytest-html 报告写入当前批次目录（run_ui 也会显式传入同一路径）
    htmlpath = getattr(config.option, "htmlpath", None)
    if not htmlpath:
        try:
            config.option.htmlpath = str(suite_path / "report.html")
            config.option.self_contained_html = True
        except Exception:  # noqa: BLE001
            pass

    selection = manifest.get("selection") or {}
    env_selection = os.environ.get(ENV_SELECTION, "").strip()
    if env_selection:
        try:
            loaded = json.loads(env_selection)
            if isinstance(loaded, dict):
                selection = loaded
        except ValueError:
            pass
    creds = env_credentials()
    if creds:
        register_sensitive(creds.get("username"), creds.get("password"))

    recorder = ResultRecorder(manifest=manifest, run_dir=suite_path, selection=selection)
    config.pluginmanager.register(recorder, "megashot-recorder")
    config._megashot_recorder = recorder  # type: ignore[attr-defined]
    config._megashot_manifest = manifest  # type: ignore[attr-defined]
    config._megashot_suite_dir = suite_path  # type: ignore[attr-defined]
    config._megashot_ctx: dict[str, Any] = {}  # type: ignore[attr-defined]


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """自动标记需要测试环境账号的用例，便于 --public-only 只跑公开登录页检查。"""
    from megashot_ui.scenarios import select
    for item in items:
        names = set(getattr(item, "fixturenames", []) or [])
        if names & LOGIN_FIXTURES:
            if item.get_closest_marker("login_required") is None:
                item.add_marker(pytest.mark.login_required)
        if item.get_closest_marker("login_required") is not None and item.get_closest_marker("login") is None:
            item.add_marker(pytest.mark.login)
    select(items, config, json.loads(os.getenv(ENV_SELECTION) or "{}"))


# ---------- 浏览器夹具 ----------
@pytest.fixture(scope="session")
def settings(pytestconfig: pytest.Config) -> Settings:
    headed = bool(pytestconfig.getoption("--headed"))
    slow_mo = int(pytestconfig.getoption("--slow-mo"))
    return Settings.from_env(headed=headed, slow_mo=slow_mo)


@pytest.fixture(scope="session")
def credentials() -> dict[str, str] | None:
    creds = env_credentials()
    if creds:
        register_sensitive(creds.get("username"), creds.get("password"))
    return creds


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
def page(context: BrowserContext, settings: Settings, request: pytest.FixtureRequest) -> Any:
    page = context.new_page()
    page.set_default_timeout(settings.timeout_ms)
    request.node._megashot_page = page  # type: ignore[attr-defined]
    yield page
    page.close()


# ---------- 登录态 ----------
@pytest.fixture(scope="session")
def auth_state(browser: Browser, settings: Settings, credentials: dict[str, str] | None, pytestconfig: pytest.Config) -> dict:
    """整个测试会话只做一次真实界面登录，后续用例复用登录态。"""
    if not credentials:
        pytest.fail(
            "未提供测试环境账号密码：请使用 --username/--password 或 MEGASHOT_USERNAME / MEGASHOT_PASSWORD；"
            "仅运行公开登录页检查请加 --public-only",
            pytrace=False,
        )
    out_dir: Path = pytestconfig._megashot_suite_dir  # type: ignore[attr-defined]
    ctx = _new_context(browser, settings)
    page = ctx.new_page()
    page.set_default_timeout(settings.timeout_ms)
    try:
        login = LoginPage(page, settings.base_url)
        login.open()
        login.login(credentials["username"], credentials["password"])
        page.wait_for_url(re.compile(r"^(?!.*?/login).*$"), timeout=20000)
        ShellPage(page, settings.base_url).wait_ready(timeout=20000)
        assert page.evaluate("() => localStorage.getItem('token')"), "登录后未拿到 token"
        state = ctx.storage_state()
    except Exception as exc:
        note = capture_failure_evidence(
            page,
            out_dir=out_dir,
            stage="setup:auth_state",
            reason=f"登录失败：{type(exc).__name__}: {exc}",
            nodeid="auth_state",
            label="登录并保存登录态",
        )
        store_pending("auth_state", note)
        raise
    finally:
        ctx.close()
    return state


@pytest.fixture()
def logged_context(browser: Browser, settings: Settings, credentials: dict[str, str] | None, auth_state: dict) -> Any:
    ctx = _new_context(browser, settings, storage_state=auth_state)
    yield ctx
    ctx.close()


@pytest.fixture()
def logged_page(logged_context: BrowserContext, settings: Settings, request: pytest.FixtureRequest) -> Any:
    page = logged_context.new_page()
    page.set_default_timeout(settings.timeout_ms)
    request.node._megashot_page = page  # type: ignore[attr-defined]
    yield page
    page.close()


@pytest.fixture()
def recording_page(logged_page: Page, settings: Settings, request: pytest.FixtureRequest, pytestconfig: pytest.Config) -> RecordingPage:
    rp = RecordingPage(logged_page, settings.base_url)
    try:
        rp.initial_data = rp.open()  # type: ignore[attr-defined]
    except Exception as exc:
        note = capture_failure_evidence(
            logged_page,
            out_dir=pytestconfig._megashot_suite_dir,  # type: ignore[attr-defined]
            stage="setup:recording_page",
            reason=f"打开录像列表页失败：{type(exc).__name__}: {exc}",
            nodeid=request.node.nodeid,
            label=request.node.name,
        )
        store_pending(request.node.nodeid, note)
        raise
    return rp


# ---------- 失败取证 ----------
def _page_from_item(item: pytest.Item) -> Page | None:
    page = getattr(item, "_megashot_page", None)
    if isinstance(page, Page):
        return page
    for key in ("page", "logged_page", "recording_page"):
        obj = item.funcargs.get(key) if hasattr(item, "funcargs") else None
        if obj is None:
            continue
        candidate = obj if isinstance(obj, Page) else getattr(obj, "page", None)
        if isinstance(candidate, Page):
            return candidate
    return None


def _note_summary(note: dict[str, Any]) -> str:
    parts = [f"失败阶段：{note.get('stage', '')}"]
    if note.get("page"):
        parts.append(f"页面：{note['page']}")
    if note.get("reason"):
        parts.append(f"原因：{note['reason']}")
    if note.get("screenshot_error"):
        parts.append(f"截图失败原因：{note['screenshot_error']}")
    elif note.get("screenshot"):
        parts.append(f"截图：{Path(note['screenshot']).name}")
    return "\n".join(parts)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo) -> Any:
    outcome = yield
    rep = outcome.get_result()
    if not rep.failed:
        return
    stage = rep.when
    note: dict[str, Any] | None = None
    pending = pop_pending(item.nodeid) or pop_pending("auth_state")
    if pending and stage != "call":
        note = pending
    else:
        page = _page_from_item(item)
        if page is not None:
            config = item.config
            note = capture_failure_evidence(
                page,
                out_dir=getattr(config, "_megashot_suite_dir", Path("artifacts")),
                stage=stage,
                reason=redact(getattr(rep, "longreprtext", "") or str(rep.longrepr or ""))[:600],
                nodeid=item.nodeid,
                label=item.name,
            )
    if note is not None:
        attach_evidence(rep, note)
        try:
            rep.sections.append(("失败定位", _note_summary(note)))  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass


# ---------- 离线 Mock 夹具（无需真实账号，只验证页面与接口约定） ----------
def _offline_storage_script(user: dict[str, Any], menus: list[dict[str, Any]]) -> str:
    return (
        "(() => {"
        "try {"
        "localStorage.setItem('token', 'offline-dummy-token');"
        f"localStorage.setItem('user', {json.dumps(json.dumps(user, ensure_ascii=False))});"
        f"localStorage.setItem('dynamic_menus', {json.dumps(json.dumps(menus, ensure_ascii=False))});"
        "} catch (e) {}"
        "})();"
    )


OFFLINE_USER = {
    "currentUserInfo": {
        "id": 38,
        "username": "offline_user",
        "nickname": "离线用户",
        "role": "admin",
        "phone": "",
        "sms_notification_enabled": False,
        "sms_notification_phone": [],
    },
    "permissions": [
        "record:recording:list",
        "record:recording:query",
        "record:recording:edit",
        "record:recording:remove",
        "record:recording:setHot",
        "record:clipTask:list",
        "record:clipTask:query",
        "record:clipTask:remove",
    ],
}
OFFLINE_MENUS = [
    {
        "rule_id": 1,
        "parent_id": 0,
        "rule_name": "录像管理",
        "rule_name_en": "Record Management",
        "slug": "",
        "type": "folder",
        "api_path": None,
        "path": None,
        "component": None,
        "icon": "videocamera-outlined",
        "sort": 10,
        "is_super_admin_only": "no",
        "children": [
            {
                "rule_id": 2,
                "parent_id": 1,
                "rule_name": "录像列表",
                "rule_name_en": "Recording",
                "slug": "record:recording:list",
                "type": "menu",
                "api_path": None,
                "path": "/recording",
                "component": "@/views/recording/index.vue",
                "icon": "",
                "sort": 10,
                "is_super_admin_only": "no",
                "children": [],
            }
        ],
    }
]


def default_offline_develop(route: Any) -> None:
    """离线 Mock：除录像列表外的其余后台接口返回最小合法数据。"""
    url = route.request.url
    if "/develop/recordings" in url:
        route.fulfill(status=200, content_type="application/json", body=json.dumps(offline_recording_payload([], 0)))
    elif "/develop/auth/users/" in url:
        body = {**OFFLINE_USER["currentUserInfo"], "rule_tree": OFFLINE_USER["permissions"], "role_ids": [1], "rule_ids": []}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(offline_ok(body)))
    elif "unfinished" in url or url.endswith("/shops-options") or url.endswith("/stores-options"):
        route.fulfill(status=200, content_type="application/json", body=json.dumps(offline_ok([])))
    elif "/groups/options" in url:
        route.fulfill(status=200, content_type="application/json", body=json.dumps(offline_ok({"groups": [], "total": 0})))
    elif "/users/select-options" in url:
        route.fulfill(status=200, content_type="application/json", body=json.dumps(offline_ok({"users": [], "total": 0})))
    elif "/notifications/unread-count" in url:
        route.fulfill(status=200, content_type="application/json", body=json.dumps(offline_ok({"unread_count": 0, "recent_notifications": []})))
    else:
        route.fulfill(status=200, content_type="application/json", body=json.dumps(offline_ok([])))


@pytest.fixture()
def offline_context(browser: Browser, settings: Settings) -> Any:
    """创建无真实登录态的浏览器上下文，并预置离线后台接口 Mock。"""
    ctx = browser.new_context(
        viewport=VIEWPORT,
        ignore_https_errors=True,
        locale="zh-CN",
        base_url=settings.base_url,
    )
    ctx.add_init_script(_offline_storage_script(OFFLINE_USER, OFFLINE_MENUS))
    ctx.route("**/develop/**", default_offline_develop)
    yield ctx
    ctx.close()


@pytest.fixture()
def offline_page(offline_context: BrowserContext, settings: Settings) -> Any:
    page = offline_context.new_page()
    page.set_default_timeout(settings.timeout_ms)
    yield page
    page.close()


# 兼容：直接以模块方式引用批次环境
__all__ = [
    "ENV_MANIFEST",
    "ENV_RUN_DIR",
    "ENV_RUN_ID",
    "ENV_SELECTION",
    "load_manifests",
    "manifest_path",
]

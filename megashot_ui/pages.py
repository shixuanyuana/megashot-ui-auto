"""赛事云导播平台页面对象（Playwright）。

覆盖登录页、侧边栏/账号菜单（ShellPage）与录像列表页（RecordingPage）。
只做界面点击与断言，不直接调用后端接口。
"""
from __future__ import annotations

import re
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Locator, Page, Response, expect

APP_NAME = "AI 赛事云导播平台"

# 侧边栏结构：分组 -> [(菜单名, 路由)]
SIDEBAR_GROUPS: dict[str, list[tuple[str, str]]] = {
    "直播管理": [("直播预约", "/reservation"), ("直播列表", "/match"), ("直播订单", "/order")],
    "录像管理": [("录像列表", "/recording"), ("录像订单", "/recording/order"), ("综合集锦", "/comprehensive-highlights")],
    "场馆管理": [("球馆列表", "/venue/list"), ("场地列表", "/venue/court")],
    "设备管理": [("服务器列表", "/device/server"), ("摄像机列表", "/device/camera")],
    "系统管理": [("用户列表", "/user"), ("角色列表", "/role"), ("收费规则", "/pricing-rule")],
}
STANDALONE_LINKS: list[tuple[str, str]] = [
    ("群组列表", "/group"),
    ("标签面板", "/tag-panel"),
    ("数据面板", "/dashboard"),
    ("支付凭证", "/payment-voucher"),
]


def page_title(menu_label: str) -> str:
    return f"{menu_label} - {APP_NAME}"


def nav_items() -> list[tuple[str, str, str | None]]:
    """全部 17 个侧边栏菜单项：(名称, 路由, 所属分组或 None)。"""
    items: list[tuple[str, str, str | None]] = []
    for group, links in SIDEBAR_GROUPS.items():
        for label, href in links:
            items.append((label, href, group))
    for label, href in STANDALONE_LINKS:
        items.append((label, href, None))
    return items


def parse_list_payload(response: Response) -> dict[str, Any]:
    """解析 /develop/recordings 列表返回，供用例与界面数据互相校验。"""
    payload = response.json()
    data = payload.get("data") if isinstance(payload, dict) else {}
    if not isinstance(data, dict):
        data = {}
    items = data.get("data") or data.get("list") or []
    if not isinstance(items, list):
        items = []
    total = data.get("total")
    if total is None:
        total = len(items)
    return {"payload": payload, "code": payload.get("code") if isinstance(payload, dict) else None, "items": items, "total": total, "url": response.url}


class BasePage:
    def __init__(self, page: Page, base_url: str) -> None:
        self.page = page
        self.base_url = base_url.rstrip("/")

    def url_of(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def goto(self, path: str) -> None:
        self.page.goto(self.url_of(path), wait_until="domcontentloaded")

    def current_path(self) -> str:
        return urlparse(self.page.url).path

    def current_query(self) -> dict[str, list[str]]:
        return parse_qs(urlparse(self.page.url).query)


class LoginPage(BasePage):
    PATH = "/login"

    @property
    def username_input(self) -> Locator:
        return self.page.locator("#form_item_username")

    @property
    def password_input(self) -> Locator:
        return self.page.locator("#form_item_password")

    @property
    def submit_button(self) -> Locator:
        return self.page.locator("button.ant-btn-primary").first

    @property
    def language_button(self) -> Locator:
        return self.page.locator(".language-selector").first

    @property
    def form_errors(self) -> Locator:
        return self.page.locator(".ant-form-item-explain-error")

    @property
    def messages(self) -> Locator:
        return self.page.locator(".ant-message-notice-content")

    def open(self) -> "LoginPage":
        self.goto(self.PATH)
        expect(self.username_input).to_be_visible(timeout=15000)
        expect(self.submit_button).to_be_visible()
        return self

    def fill(self, username: str, password: str) -> None:
        self.username_input.fill(username)
        self.password_input.fill(password)

    def submit(self) -> None:
        self.submit_button.click()

    def login(self, username: str, password: str) -> None:
        self.fill(username, password)
        self.submit()


class ShellPage(BasePage):
    """登录后的整体框架：侧边栏菜单、页签、账号菜单。"""

    @property
    def nav_links(self) -> Locator:
        return self.page.locator("a.nav-menu-link")

    def menu_link(self, href: str) -> Locator:
        return self.page.locator(f'a.nav-menu-link[href="{href}"]')

    def submenu_item(self, group: str) -> Locator:
        title = self.page.locator(".ant-menu-submenu-title").filter(has_text=group).first
        return title.locator("xpath=ancestor::li[1]")

    def ensure_group_open(self, group: str) -> None:
        item = self.submenu_item(group)
        if "ant-menu-submenu-open" not in (item.get_attribute("class") or ""):
            item.locator(".ant-menu-submenu-title").click()
            expect(item).to_have_class(re.compile(r"ant-menu-submenu-open"))

    def open_menu(self, label: str, href: str, group: str | None = None) -> None:
        link = self.menu_link(href)
        if not link.is_visible():
            if group:
                self.ensure_group_open(group)
        expect(link).to_be_visible()
        link.click()
        self.page.wait_for_url(re.compile(rf"^{re.escape(self.url_of(href))}(\?.*)?$"))
        expect(self.menu_link(href).locator("xpath=ancestor::li[1]")).to_have_class(re.compile(r"ant-menu-item-selected"))

    def active_menu_href(self) -> str | None:
        return self.page.locator("li.ant-menu-item-selected a.nav-menu-link").first.get_attribute("href")

    def active_menu_text(self) -> str:
        return self.page.locator("li.ant-menu-item-selected a.nav-menu-link").first.inner_text().strip()

    @property
    def tags_view_titles(self) -> Locator:
        return self.page.locator(".tags-view-title")

    def open_user_menu(self) -> Locator:
        self.page.locator(".global-header-user").click()
        popover = self.page.locator(".ant-popover:not(.ant-popover-hidden)").filter(has_text="退出登录").first
        expect(popover).to_be_visible(timeout=8000)
        return popover

    def click_blank(self) -> None:
        """点击页面右下角空白处，用于关闭弹层（Escape 对部分弹层无效）。"""
        self.page.mouse.click(1560, 900)

    def close_popovers(self) -> None:
        if self.page.locator(".ant-popover:visible, .ant-dropdown:visible").count():
            self.click_blank()
        expect(self.page.locator(".ant-popover:visible")).to_have_count(0, timeout=5000)
        expect(self.page.locator(".ant-dropdown:visible")).to_have_count(0, timeout=5000)

    def logout(self) -> None:
        popover = self.open_user_menu()
        popover.get_by_text("退出登录", exact=True).click()
        self.page.wait_for_url(re.compile(r"/login(\?.*)?$"))


class RecordingPage(ShellPage):
    """录像列表页：/recording。"""

    PATH = "/recording"
    TAB_LIST = "录像列表"
    TAB_SCHEDULE = "日程表"
    LIST_API = "/develop/recordings?"

    # ---------- 基础定位 ----------
    @property
    def cards(self) -> Locator:
        return self.page.locator(".recording-card-link")

    @property
    def card_titles(self) -> Locator:
        return self.page.locator(".recording-card__title")

    @property
    def status_badges(self) -> Locator:
        return self.page.locator(".recording-status-badge__text")

    @property
    def group_headers(self) -> Locator:
        return self.page.locator(".virtual-grouped-media-list__header")

    @property
    def empty_state(self) -> Locator:
        return self.page.get_by_text("暂无录像数据", exact=True)

    @property
    def footer(self) -> Locator:
        return self.page.locator("text=已显示全部")

    @property
    def list_root(self) -> Locator:
        return self.page.locator(".recording-list-items, .virtual-grouped-media-list").first

    @property
    def loading_spinner(self) -> Locator:
        return self.page.locator(".ant-spin-spinning")

    def card_by_title(self, title: str) -> Locator:
        return self.page.get_by_role("link", name=title, exact=True)

    # 筛选表单
    @property
    def name_input(self) -> Locator:
        return self.page.locator("#form_item_recording_name")

    @property
    def id_input(self) -> Locator:
        return self.page.locator("#form_item_recording_id")

    def status_radio(self, label: str) -> Locator:
        return self.page.locator("label.ant-radio-wrapper").filter(has_text=re.compile(rf"^\s*{re.escape(label)}\s*$"))

    def view_tab(self, label: str) -> Locator:
        return self.page.locator("label.ant-radio-button-wrapper").filter(has_text=re.compile(rf"^\s*{re.escape(label)}\s*$"))

    def button(self, name: str) -> Locator:
        return self.page.get_by_role("button", name=name, exact=True)

    @property
    def filter_toggle(self) -> Locator:
        return self.page.locator("button.filter-toggle-button")

    @property
    def auto_refresh_button(self) -> Locator:
        return self.page.locator("button[aria-label='自动刷新设置']:visible").first

    @property
    def refresh_popover(self) -> Locator:
        return self.page.locator(".refresh-popover:visible").first

    # ---------- 打开与等待 ----------
    def wait_ready(self, timeout: int = 15000) -> None:
        expect(self.filter_toggle).to_be_visible(timeout=timeout)
        self.page.wait_for_function("() => !document.querySelector('.ant-spin-spinning')", timeout=timeout)

    def open(self) -> dict[str, Any]:
        with self.page.expect_response(
            lambda r: self.LIST_API in r.url and r.request.method == "GET", timeout=30000
        ) as info:
            self.goto(self.PATH)
        result = parse_list_payload(info.value)
        self.wait_ready()
        expect(self.page).to_have_title(re.compile(r"^录像列表"))
        expect(self.view_tab(self.TAB_LIST)).to_have_class(re.compile(r"ant-radio-button-wrapper-checked"))
        return result

    def _with_list_response(self, action: Callable[[], None], timeout: int = 20000) -> dict[str, Any]:
        with self.page.expect_response(
            lambda r: self.LIST_API in r.url and r.request.method == "GET", timeout=timeout
        ) as info:
            action()
        result = parse_list_payload(info.value)
        self.wait_ready(timeout=timeout)
        return result

    # ---------- 筛选交互 ----------
    def search_name(self, name: str) -> dict[str, Any]:
        self.name_input.fill(name)
        return self._with_list_response(lambda: self.name_input.press("Enter"))

    def search_id(self, recording_id: str) -> dict[str, Any]:
        self.id_input.fill(str(recording_id))
        return self._with_list_response(lambda: self.id_input.press("Enter"))

    def select_status(self, label: str) -> dict[str, Any]:
        radio = self.status_radio(label)
        expect(radio).to_be_visible()
        return self._with_list_response(lambda: radio.click())

    def clear_filters(self) -> dict[str, Any]:
        result = self._with_list_response(lambda: self.button("清空筛选").first.click())
        self.page.wait_for_url(re.compile(rf"^{re.escape(self.url_of(self.PATH))}(\?.*)?$"))
        return result

    def refresh(self) -> dict[str, Any]:
        return self._with_list_response(lambda: self.button("刷新").click())

    def collapse_filters(self) -> None:
        self.button("收起").click()
        expect(self.button("展开")).to_be_visible()

    def expand_filters(self) -> None:
        self.button("展开").click()
        expect(self.button("收起")).to_be_visible()

    # ---------- 自动刷新弹层 ----------
    def open_auto_refresh(self) -> Locator:
        self.auto_refresh_button.click()
        expect(self.refresh_popover).to_be_visible(timeout=8000)
        return self.refresh_popover

    # ---------- 卡片交互 ----------
    def hover_card(self, index: int = 0) -> None:
        self.cards.nth(index).hover()
        self.page.wait_for_timeout(300)

    def card_quick_actions(self, index: int = 0) -> Locator:
        return self.cards.nth(index).locator(".recording-card__quick-actions")

    def open_card_more(self, index: int = 0) -> Locator:
        self.hover_card(index)
        more = self.card_quick_actions(index).locator("button").nth(1)
        expect(more).to_be_visible()
        more.click()
        menu = self.page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
        expect(menu).to_be_visible(timeout=8000)
        return menu

    # ---------- 视图切换与剪辑任务 ----------
    def switch_to_schedule(self) -> dict[str, Any]:
        with self.page.expect_response(
            lambda r: "/develop/recordings?" in r.url and "type=plan" in r.url and r.request.method == "GET",
            timeout=20000,
        ) as info:
            self.view_tab(self.TAB_SCHEDULE).click()
        result = parse_list_payload(info.value)
        expect(self.page.locator(".fc")).to_be_visible(timeout=15000)
        expect(self.view_tab(self.TAB_SCHEDULE)).to_have_class(re.compile(r"ant-radio-button-wrapper-checked"))
        return result

    def switch_to_list(self) -> None:
        self.view_tab(self.TAB_LIST).click()
        expect(self.view_tab(self.TAB_LIST)).to_have_class(re.compile(r"ant-radio-button-wrapper-checked"))
        expect(self.list_root.or_(self.empty_state)).to_be_visible(timeout=20000)
        self.wait_ready()

    def open_clip_tasks(self) -> Locator:
        self.button("剪辑任务").click()
        drawer = self.page.locator(".ant-drawer-open").filter(has_text="剪辑任务").last
        expect(drawer).to_be_visible(timeout=10000)
        return drawer

    def close_drawer(self, drawer: Locator) -> None:
        drawer.locator(".ant-drawer-close").click()
        expect(drawer).to_be_hidden(timeout=10000)

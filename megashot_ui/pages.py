"""赛事云导播平台页面对象（Playwright）。

覆盖登录页、侧边栏/账号菜单（ShellPage）与录像列表页（RecordingPage）。
只做界面点击与断言，不直接调用后端接口；接口响应仅用于与界面展示互相校验。
"""
from __future__ import annotations

import re
import time
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Locator, Page, Request, Response, expect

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

# 每个菜单页主内容区的独有元素与允许出现的合法空态
ROUTE_CONTENT: dict[str, dict[str, Any]] = {
    "/reservation": {"label": "直播预约", "root": ".reservation-container", "markers": [r"添加预约", r"预约列表", r"授权码"], "empty": [r"暂无数据"]},
    "/match": {"label": "直播列表", "root": ".match-container", "markers": [r"添加直播", r"直播名称", r"直播状态"], "empty": [r"暂无数据"]},
    "/order": {"label": "直播订单", "root": ".order-container", "markers": [r"订单号", r"直播名称", r"创建人"], "empty": [r"暂无数据"]},
    "/recording": {"label": "录像列表", "root": ".recording-container", "markers": [r"剪辑任务", r"录像列表", r"日程表"], "empty": [r"暂无录像数据"]},
    "/recording/order": {"label": "录像订单", "root": ".recording-order-refund-container", "markers": [r"订单号", r"退款状态", r"录像名称"], "empty": [r"暂无数据"]},
    "/comprehensive-highlights": {"label": "综合集锦", "root": ".comprehensive-highlights-container", "markers": [r"新建集锦", r"集锦名称"], "empty": [r"暂无数据", r"暂无集锦"]},
    "/venue/list": {"label": "球馆列表", "root": ".venue-container", "markers": [r"添加球馆", r"球馆名称", r"批量删除"], "empty": [r"暂无数据"]},
    "/venue/court": {"label": "场地列表", "root": ".court-container", "markers": [r"添加场地", r"场地名称", r"规格信息"], "empty": [r"暂无数据"]},
    "/device/server": {"label": "服务器列表", "root": ".server-container", "markers": [r"云服务器", r"物理服务器", r"添加服务器", r"服务器名称"], "empty": [r"暂无数据"]},
    "/device/camera": {"label": "摄像机列表", "root": ".camera-container", "markers": [r"添加摄像机", r"摄像机名称", r"摄像机总数"], "empty": [r"暂无数据"]},
    "/user": {"label": "用户列表", "root": ".user-container", "markers": [r"添加用户", r"用户名称", r"用户昵称"], "empty": [r"暂无数据"]},
    "/role": {"label": "角色列表", "root": ".role-container", "markers": [r"添加角色", r"角色名称", r"角色描述"], "empty": [r"暂无数据"]},
    "/pricing-rule": {"label": "收费规则", "root": ".pricing-rule-page", "markers": [r"新增规则", r"规则名称"], "empty": [r"暂无数据"]},
    "/group": {"label": "群组列表", "root": ".group-container", "markers": [r"添加群组", r"群组名称"], "empty": [r"暂无数据"]},
    "/tag-panel": {"label": "标签面板", "root": ".tag-panel-container", "markers": [r"添加面板"], "empty": [r"暂无标签面板"]},
    "/dashboard": {"label": "数据面板", "root": ".dashboard-container", "markers": [r"\d+\s*个场地有预警", r"更新于", r"场地名称"], "empty": [r"暂无数据", r"暂无任务"]},
    "/payment-voucher": {"label": "支付凭证", "root": ".payment-voucher-container", "markers": [r"凭证列表", r"凭证办理", r"凭证账单"], "empty": [r"暂无数据"]},
}

ERROR_TEXT_RE = re.compile(r"请求失败|加载失败|网络异常|网络错误|系统繁忙|服务器错误|接口异常|数据加载失败|服务异常|无权限访问|页面不存在")

STATUS_API_VALUE: dict[str, str | tuple[str, ...] | None] = {
    "全部": None,
    "未开始": "pending",
    "录制中": "recording",
    "处理中": "uploading",
    "完成": "completed",
    "已取消": ("cancelled", "canceled"),
    "失败": "failed",
}

FILTER_QUERY_KEYS = (
    "recording_id",
    "recording_name",
    "sport_type",
    "shop_id",
    "store_id",
    "viewable_groups",
    "created_by",
    "data_analysis_enable",
    "is_marked",
    "year",
    "month",
    "day",
    "video_status",
)


class ListPayloadError(AssertionError):
    """列表接口返回不符合约定：HTTP 状态、业务码或列表字段类型异常。"""

    def __init__(self, reason: str, *, url: str = "", status: int | None = None, code: Any = None) -> None:
        self.reason = reason
        self.url = _safe_path(url)
        self.status = status
        self.code = code
        detail = f"{reason}（接口：{self.url or '-'}"
        if status is not None:
            detail += f"，HTTP {status}"
        if code is not None:
            detail += f"，code={code}"
        detail += "）"
        super().__init__(detail)


def _safe_path(url: str) -> str:
    try:
        parsed = urlparse(url)
        return parsed.path or url
    except Exception:  # noqa: BLE001
        return ""


def _safe_msg(message: str, limit: int = 80) -> str:
    text = re.sub(r"(?i)(token|password|密码|账号)\s*[=:]\s*\S+", r"\1=***", str(message or ""))
    text = re.sub(r"[A-Za-z0-9_\-]{32,}", "***", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, str):
        return "string"
    if isinstance(value, (int, float)):
        return "number"
    return type(value).__name__


def parse_list_payload(response: Response) -> dict[str, Any]:
    """严格解析 /develop/recordings 列表返回。

    - HTTP 状态必须为 200；
    - 业务码必须为 200（兼容 0）；
    - data 必须为对象，且 data.data（或后端兼容的 data.list）必须为数组；
    - total 若存在必须为整数；
    错误信息只保留状态、业务码与截断后的 msg，不输出完整响应体。
    """
    url = getattr(response, "url", "") or ""
    status = getattr(response, "status", None)
    if status != 200:
        raise ListPayloadError(f"HTTP 状态异常：期望 200，实际 {status}", url=url, status=status)
    try:
        payload = response.json()
    except Exception as exc:  # noqa: BLE001
        raise ListPayloadError(f"响应不是合法 JSON：{type(exc).__name__}", url=url, status=status) from exc
    if not isinstance(payload, dict):
        raise ListPayloadError(f"响应顶层类型异常：期望 object，实际 {_type_name(payload)}", url=url, status=status)
    code = payload.get("code")
    msg = _safe_msg(str(payload.get("msg") or ""))
    if code not in (200, 0, "200", "0"):
        raise ListPayloadError(f"业务码异常：code={code} msg={msg or '-'}", url=url, status=status, code=code)
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ListPayloadError(f"data 字段异常：期望 object，实际 {_type_name(data)}", url=url, status=status, code=code)
    items: Any = None
    key_used = ""
    for key in ("data", "list"):
        if key in data:
            key_used = key
            items = data[key]
            break
    if not key_used:
        raise ListPayloadError("响应缺少列表字段 data.data", url=url, status=status, code=code)
    if not isinstance(items, list):
        raise ListPayloadError(
            f"列表字段 data.{key_used} 类型异常：期望 array，实际 {_type_name(items)}",
            url=url,
            status=status,
            code=code,
        )
    total = data.get("total", len(items))
    if isinstance(total, bool) or not isinstance(total, int):
        raise ListPayloadError(
            f"total 字段类型异常：期望 integer，实际 {_type_name(total)}",
            url=url,
            status=status,
            code=code,
        )
    return {
        "code": code,
        "message": msg,
        "items": items,
        "total": total,
        "url": url,
    }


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

    def wait_ready(self, timeout: int = 15000) -> None:
        """登录/进入后台后等待左侧菜单就绪（替代全站 networkidle）。"""
        expect(self.nav_links.first).to_be_visible(timeout=timeout)
        expect(self.page.locator(".tags-view-title").first).to_be_visible(timeout=timeout)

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
        expect(self.page.locator("#form_item_username")).to_be_visible(timeout=15000)


def _query_matches(url: str, expected: dict[str, Any]) -> bool:
    parsed = urlparse(url)
    if parsed.path != "/develop/recordings":
        return False
    query = parse_qs(parsed.query, keep_blank_values=True)
    for key, want in expected.items():
        actual = query.get(key)
        if want is None:
            if actual and any(str(v) != "" for v in actual):
                return False
            continue
        allowed = [str(v) for v in want] if isinstance(want, (list, tuple, set)) else [str(want)]
        if not actual or len(actual) != 1 or str(actual[0]) not in allowed:
            return False
    return True


def _request_matches(request: Request, expected: dict[str, Any]) -> bool:
    return request.method == "GET" and _query_matches(request.url, expected)


def _visible_text_or(root: Locator, patterns: list[str]) -> Locator | None:
    combined: Locator | None = None
    for pattern in patterns:
        loc = root.get_by_text(re.compile(pattern)).filter(visible=True)
        combined = loc if combined is None else combined.or_(loc)
    return combined


def verify_route_content(page: Page, label: str, href: str, timeout: int = 15000) -> None:
    """校验菜单页主内容区的独有元素或合法空态；主体空白或出现业务错误提示即失败。"""
    spec = ROUTE_CONTENT[href]
    root = page.locator(f".layout-content {spec['root']}").first
    try:
        expect(root).to_be_visible(timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        raise AssertionError(
            f"{label}（{href}）页面主体缺失：未找到主容器 {spec['root']} 或主容器不可见；期望元素 {spec['markers']}"
        ) from exc

    content = _visible_text_or(root, spec["markers"] + spec.get("empty", []))
    error_alert = page.locator(".ant-message-error:visible, .ant-notification-notice-error:visible, .ant-alert-error:visible")
    error_text_loc = None
    for pattern in (r"请求失败", r"加载失败", r"网络异常", r"网络错误", r"系统繁忙", r"服务器错误", r"接口异常", r"数据加载失败", r"服务异常", r"无权限访问"):
        loc = root.get_by_text(re.compile(pattern)).filter(visible=True)
        error_text_loc = loc if error_text_loc is None else error_text_loc.or_(loc)
    contenders = content
    if error_text_loc is not None:
        contenders = contenders.or_(error_text_loc)
    contenders = contenders.or_(error_alert)
    try:
        expect(contenders.first).to_be_visible(timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        body_text = ""
        try:
            body_text = root.inner_text()[:160]
        except Exception:  # noqa: BLE001
            pass
        raise AssertionError(
            f"{label}（{href}）页面主体内容缺失：未找到独有元素 {spec['markers']}（主容器 {spec['root']}，当前文本：{body_text!r}）"
        ) from exc

    # 页面出现业务错误提示时直接判定失败（即使表头等静态元素仍可见）
    error_parts: list[str] = []
    if error_alert.count():
        error_parts.extend(t.strip() for t in error_alert.all_inner_texts() if t.strip())
    if error_text_loc is not None and error_text_loc.count():
        error_parts.extend(t.strip() for t in error_text_loc.all_inner_texts() if t.strip())
    try:
        root_text = root.inner_text()
    except Exception:  # noqa: BLE001
        root_text = ""
    match = ERROR_TEXT_RE.search(root_text)
    if match:
        error_parts.append(match.group(0))
    if error_parts:
        raise AssertionError(
            f"{label}（{href}）页面出现业务错误提示，判定失败：{'；'.join(dict.fromkeys(error_parts))[:160]}；期望元素 {spec['markers']}"
        )


class RecordingPage(ShellPage):
    """录像列表页：/recording。"""

    PATH = "/recording"
    LIST_PATH = "/develop/recordings"
    TAB_LIST = "录像列表"
    TAB_SCHEDULE = "日程表"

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
        return self.page.locator("button[aria-label='自动刷新设置']").filter(visible=True).first

    @property
    def refresh_popover(self) -> Locator:
        return self.page.locator(".refresh-popover").filter(visible=True).first

    # ---------- 打开与等待 ----------
    def wait_ready(self, timeout: int = 15000) -> None:
        expect(self.filter_toggle).to_be_visible(timeout=timeout)
        try:
            self.page.wait_for_function("() => !document.querySelector('.ant-spin-spinning')", timeout=timeout)
        except Exception:  # noqa: BLE001
            expect(self.page.locator(".ant-spin-spinning")).to_have_count(0, timeout=timeout)

    def _with_list_response(
        self,
        action: Callable[[], None],
        *,
        expected: dict[str, Any] | None = None,
        view_type: str = "video",
        timeout: int = 20000,
        wait_ready: bool = True,
    ) -> dict[str, Any]:
        """执行操作并精确绑定它触发的列表请求，再解析对应响应。

        通过 expect_request 锁定本次操作新发起的请求（按路径、方法与筛选参数匹配），
        因此不会误读此前仍在途的旧响应。
        """
        params: dict[str, Any] = {"type": view_type}
        if expected:
            for key, value in expected.items():
                if value is None:
                    params[key] = None
                elif isinstance(value, (list, tuple, set)):
                    params[key] = list(value)
                else:
                    params[key] = str(value)
        with self.page.expect_request(lambda req: _request_matches(req, params), timeout=timeout) as info:
            action()
        request = info.value
        response = request.response()
        if response is None:
            raise ListPayloadError("列表请求未收到响应", url=request.url)
        result = parse_list_payload(response)
        if wait_ready:
            self.wait_ready(timeout=timeout)
        return result

    def open(self) -> dict[str, Any]:
        result = self._with_list_response(lambda: self.goto(self.PATH), expected={}, timeout=30000)
        expect(self.page).to_have_title(re.compile(r"^录像列表"))
        expect(self.view_tab(self.TAB_LIST)).to_have_class(re.compile(r"ant-radio-button-wrapper-checked"))
        return result

    # ---------- 筛选交互 ----------
    def search_name(self, name: str) -> dict[str, Any]:
        self.name_input.fill(name)
        return self._with_list_response(lambda: self.name_input.press("Enter"), expected={"recording_name": name})

    def search_id(self, recording_id: str) -> dict[str, Any]:
        self.id_input.fill(str(recording_id))
        return self._with_list_response(lambda: self.id_input.press("Enter"), expected={"recording_id": str(recording_id)})

    def select_status(self, label: str) -> dict[str, Any]:
        if label not in STATUS_API_VALUE:
            raise ValueError(f"未知录像状态筛选项：{label}")
        radio = self.status_radio(label)
        expect(radio).to_be_visible()
        return self._with_list_response(lambda: radio.click(), expected={"video_status": STATUS_API_VALUE[label]})

    def clear_filters(self) -> dict[str, Any]:
        expected = {key: None for key in FILTER_QUERY_KEYS}
        result = self._with_list_response(
            lambda: self.button("清空筛选").first.click(),
            expected=expected,
        )
        clean_url = re.compile(rf"^{re.escape(self.url_of(self.PATH))}(\?.*)?$")
        self.page.wait_for_url(clean_url)
        expect(self.name_input).to_have_value("")
        expect(self.id_input).to_have_value("")
        return result

    def refresh(self) -> dict[str, Any]:
        return self._with_list_response(lambda: self.button("刷新").click(), expected={})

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
    def hover_card(self, index: int = 0) -> Locator:
        card = self.cards.nth(index)
        card.hover()
        actions = self.card_quick_actions(index)
        expect(actions.locator("button").first).to_be_visible(timeout=8000)
        return actions

    def card_quick_actions(self, index: int = 0) -> Locator:
        return self.cards.nth(index).locator(".recording-card__quick-actions")

    def open_card_more(self, index: int = 0) -> Locator:
        self.hover_card(index)
        more = self.card_quick_actions(index).locator("button").nth(1)
        expect(more).to_be_visible()
        more.click()
        menu = self.page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
        expect(menu).to_be_visible(timeout=8000)
        expect(menu.locator(".ant-dropdown-menu-item").first).to_be_visible(timeout=8000)
        return menu

    # ---------- 视图切换与剪辑任务 ----------
    def switch_to_schedule(self) -> dict[str, Any]:
        result = self._with_list_response(
            lambda: self.view_tab(self.TAB_SCHEDULE).click(),
            expected={},
            view_type="plan",
            wait_ready=False,
        )
        expect(self.view_tab(self.TAB_SCHEDULE)).to_have_class(re.compile(r"ant-radio-button-wrapper-checked"))
        expect(self.page.locator(".fc").first).to_be_visible(timeout=15000)
        expect(
            self.page.locator(".fc .fc-dayGridMonth-view, .fc .fc-timeGridWeek-view, .fc .fc-dayGridDay-view").first
        ).to_be_visible(timeout=15000)
        return result

    def switch_to_list(self) -> None:
        self.view_tab(self.TAB_LIST).click()
        expect(self.view_tab(self.TAB_LIST)).to_have_class(re.compile(r"ant-radio-button-wrapper-checked"))
        expect(self.filter_toggle).to_be_visible(timeout=20000)
        expect(self.list_root.or_(self.empty_state)).to_be_visible(timeout=20000)
        self.wait_ready()

    def open_clip_tasks(self) -> Locator:
        self.button("剪辑任务").click()
        drawer = self.page.locator(".ant-drawer-open").filter(has_text="剪辑任务").last
        expect(drawer).to_be_visible(timeout=10000)
        expect(drawer.locator(".ant-drawer-title")).to_have_text("剪辑任务")
        expect(drawer.locator("thead").first).to_be_visible(timeout=10000)
        expect(
            drawer.locator("tbody tr.ant-table-row").first.or_(drawer.locator("tr.ant-table-placeholder").get_by_text("暂无数据", exact=True).first)
        ).to_be_visible(timeout=10000)
        return drawer

    def close_drawer(self, drawer: Locator) -> None:
        drawer.locator(".ant-drawer-close").click()
        expect(drawer).to_be_hidden(timeout=10000)

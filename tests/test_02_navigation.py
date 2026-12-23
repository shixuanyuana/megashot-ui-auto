"""侧边栏导航、页签与主内容区校验用例。"""
from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

from megashot_ui.pages import (
    SIDEBAR_GROUPS,
    STANDALONE_LINKS,
    ShellPage,
    nav_items,
    page_title,
    verify_route_content,
)

NAV_CASES = nav_items()


def _open_shell(logged_page, settings) -> ShellPage:
    shell = ShellPage(logged_page, settings.base_url)
    shell.goto("/reservation")
    expect(shell.nav_links.first).to_be_visible(timeout=15000)
    return shell


@pytest.mark.smoke
def test_sidebar_contains_all_groups_and_links(logged_page, settings):
    """侧边栏包含 5 个分组与 17 个菜单链接，文案和路由与预期一致。"""
    page = logged_page
    shell = _open_shell(page, settings)
    for group in SIDEBAR_GROUPS:
        expect(page.locator(".ant-menu-submenu-title").filter(has_text=group).first).to_be_visible()
    expect(shell.nav_links).to_have_count(17)
    actual = [tuple(x) for x in shell.nav_links.evaluate_all("els => els.map(e => [e.innerText.trim(), e.getAttribute('href')])")]
    expected = [(label, href) for label, href, _ in NAV_CASES]
    assert actual == expected
    for label, href in STANDALONE_LINKS:
        expect(shell.menu_link(href)).to_be_visible()


def _route_mark(href: str) -> list[pytest.MarkDecorator]:
    # 直播预约、录像列表、球馆列表作为冒烟导航的核心页面
    return [pytest.mark.smoke] if href in ("/reservation", "/recording", "/venue/list") else []


@pytest.mark.parametrize(
    "label,href,group",
    [pytest.param(label, href, group, marks=_route_mark(href)) for label, href, group in NAV_CASES],
    ids=[item[0] for item in NAV_CASES],
)
def test_sidebar_menu_navigates_to_page(logged_page, settings, label, href, group):
    """点击左侧菜单可进入对应页面：路由、标题、选中态、页签、主内容区正确且无脚本异常。"""
    page = logged_page
    errors: list[str] = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    shell = _open_shell(page, settings)
    shell.open_menu(label, href, group)

    expect(page).to_have_url(re.compile(re.escape(settings.base_url + href) + r"(\?.*)?$"))
    expect(page).to_have_title(re.compile(rf"^{re.escape(page_title(label))}$"))
    expect(page.locator("li.ant-menu-item-selected a.nav-menu-link").first).to_have_attribute("href", href)
    expect(page.locator(".tags-view-title").filter(has_text=re.compile(rf"^{re.escape(label)}$")).first).to_be_visible()
    # 主内容区必须出现该路由独有的元素或合法空态；主体空白、业务错误提示都会明确失败
    verify_route_content(page, label, href)
    assert "页面不存在" not in page.inner_text("body")
    assert errors == [], f"{label} 页面出现脚本异常：{errors[:3]}"


@pytest.mark.smoke
def test_tags_view_switches_between_open_pages(logged_page, settings):
    """通过顶部页签可以在已打开的页面之间切换。"""
    page = logged_page
    shell = _open_shell(page, settings)
    shell.open_menu("录像列表", "/recording", "录像管理")
    expect(page).to_have_url(re.compile(re.escape(settings.base_url + "/recording") + r"(\?.*)?$"))
    expect(page.locator(".tags-view-title").filter(has_text=re.compile(r"^录像列表$")).first).to_be_visible()

    page.locator('.tags-view-link[title="直播预约"]').click()
    page.wait_for_url(re.compile(re.escape(settings.base_url + "/reservation") + r"(\?.*)?$"))
    expect(page.locator("li.ant-menu-item-selected a.nav-menu-link").first).to_have_attribute("href", "/reservation")
    expect(page).to_have_title(re.compile(r"^直播预约 - "))
    verify_route_content(page, "直播预约", "/reservation")

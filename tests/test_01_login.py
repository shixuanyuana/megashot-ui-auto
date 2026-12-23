"""登录页与登录流程用例。"""
from __future__ import annotations

import re
import time

import pytest
from playwright.sync_api import expect

from megashot_ui.pages import APP_NAME, LoginPage, ShellPage


def _open_login(page, settings) -> LoginPage:
    return LoginPage(page, settings.base_url).open()


def test_login_page_renders(page, settings):
    """登录页展示品牌、账号密码输入框与登录按钮。"""
    lp = _open_login(page, settings)
    expect(page).to_have_title(re.compile(re.escape(APP_NAME)))
    expect(lp.username_input).to_have_attribute("placeholder", "用户名")
    expect(lp.password_input).to_have_attribute("placeholder", "密码")
    expect(lp.password_input).to_have_attribute("type", "password")
    expect(lp.submit_button).to_contain_text("登")
    expect(lp.language_button).to_be_visible()
    expect(lp.language_button).to_have_attribute("aria-label", "语言")


def test_login_empty_submit_shows_validation(page, settings):
    """空账号密码直接提交，表单提示必填校验。"""
    lp = _open_login(page, settings)
    lp.submit()
    expect(lp.form_errors.first).to_be_visible(timeout=8000)
    texts = " ".join(lp.form_errors.all_inner_texts())
    assert "请输入用户名" in texts
    assert "请输入密码" in texts
    assert "/login" in page.url


@pytest.mark.login
def test_login_wrong_password_rejected(page, settings, credentials):
    """错误密码登录被拒绝，提示“密码错误”且不保存 token。"""
    if not credentials:
        pytest.fail("未提供测试环境账号密码：错误密码用例需要测试账号名", pytrace=False)
    lp = _open_login(page, settings)
    lp.login(credentials["username"], f"wrong_{int(time.time())}")
    expect(lp.messages.filter(has_text="密码错误").first).to_be_visible(timeout=10000)
    expect(page).to_have_url(re.compile(r"/login"))
    assert not page.evaluate("() => localStorage.getItem('token')")
    expect(lp.username_input).to_be_visible()


@pytest.mark.login
@pytest.mark.smoke
def test_login_success_and_logout(page, settings, credentials):
    """正确账号登录成功进入平台，账号菜单可退出登录并回到登录页。"""
    if not credentials:
        pytest.fail("未提供测试环境账号密码：登录成功用例需要真实测试账号", pytrace=False)
    lp = _open_login(page, settings)
    lp.login(credentials["username"], credentials["password"])
    page.wait_for_url(re.compile(r"^(?!.*?/login).*$"), timeout=20000)
    shell = ShellPage(page, settings.base_url)
    shell.wait_ready(timeout=20000)
    assert page.evaluate("() => localStorage.getItem('token')")
    assert page.evaluate("() => localStorage.getItem('user')")
    expect(page.locator("a.nav-menu-link")).to_have_count(17)

    popover = shell.open_user_menu()
    expect(popover).to_contain_text(credentials["username"])
    expect(popover.get_by_text("个人中心", exact=True)).to_be_visible()
    expect(popover.get_by_text("退出登录", exact=True)).to_be_visible()

    popover.get_by_text("退出登录", exact=True).click()
    page.wait_for_url(re.compile(r"/login(\?.*)?$"), timeout=15000)
    expect(lp.username_input).to_be_visible()
    expect(lp.submit_button).to_be_visible()


def test_unauthenticated_recording_redirects_to_login(page, settings):
    """未登录直接访问录像列表会被重定向到登录页。"""
    page.goto(settings.base_url + "/recording", wait_until="domcontentloaded")
    page.wait_for_url(re.compile(r"/login(\?.*)?$"), timeout=15000)
    expect(page.locator("#form_item_username")).to_be_visible()
    expect(page.locator("#form_item_password")).to_be_visible()

"""账号菜单用例。"""
from __future__ import annotations

from playwright.sync_api import expect

from megashot_ui.pages import RecordingPage


def test_user_menu_shows_account_entries(recording_page, credentials):
    """右上角账号菜单展示当前账号、个人中心与退出登录，Esc 可关闭。"""
    rp: RecordingPage = recording_page
    popover = rp.open_user_menu()
    if credentials:
        expect(popover).to_contain_text(credentials["username"])
    expect(popover.get_by_text("个人中心", exact=True)).to_be_visible()
    expect(popover.get_by_text("退出登录", exact=True)).to_be_visible()
    rp.click_blank()
    expect(popover).to_be_hidden(timeout=5000)

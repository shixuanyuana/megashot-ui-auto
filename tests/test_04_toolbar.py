"""录像列表页工具栏交互：刷新、自动刷新、筛选收起展开与卡片快捷操作。"""
from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect


def test_refresh_button_reloads_list(recording_page):
    """点击刷新会重新请求录像列表并保持当前数据展示。"""
    rp = recording_page
    before = rp.cards.count()
    result = rp.refresh()
    assert result["code"] in (200, 0), f"刷新接口返回异常：{result['payload']}"
    assert "/develop/recordings" in result["url"]
    expect(rp.filter_toggle).to_be_visible()
    if before:
        expect(rp.cards).to_have_count(before, timeout=10000)
    else:
        expect(rp.empty_state).to_be_visible()


def test_auto_refresh_popover_and_switch(recording_page):
    """自动刷新弹层可打开：关闭时仅可看，开启后间隔选择可用，可再次关闭。"""
    rp = recording_page
    popover = rp.open_auto_refresh()
    expect(popover).to_contain_text("自动刷新")
    expect(popover).to_contain_text("间隔")
    switch = popover.locator("[role='switch']").first
    interval = popover.locator(".ant-select").first
    expect(switch).to_have_attribute("aria-checked", "false")
    expect(interval).to_have_class(re.compile(r"ant-select-disabled"))
    expect(interval).to_contain_text("5")

    switch.click()
    expect(switch).to_have_attribute("aria-checked", "true")
    expect(interval).not_to_have_class(re.compile(r"ant-select-disabled"))

    switch.click()
    expect(switch).to_have_attribute("aria-checked", "false")
    rp.auto_refresh_button.click()
    expect(rp.refresh_popover).to_be_hidden(timeout=8000)


def test_collapse_and_expand_filter_panel(recording_page):
    """点击收起隐藏第二行筛选条件，点击展开后恢复。"""
    rp = recording_page
    expect(rp.status_radio("完成")).to_be_visible()
    expect(rp.name_input).to_be_visible()

    rp.collapse_filters()
    expect(rp.status_radio("完成")).to_be_hidden()
    expect(rp.name_input).to_be_visible()

    rp.expand_filters()
    expect(rp.status_radio("完成")).to_be_visible()
    expect(rp.name_input).to_be_visible()


def test_card_hover_shows_quick_actions_and_more_menu(recording_page):
    """悬浮录像卡片显示编辑按钮，更多菜单包含“设为热门 / 删除”（只验证菜单不执行）。"""
    rp = recording_page
    if not rp.initial_data["items"]:
        pytest.skip("当前账号下暂无录像数据")
    rp.hover_card(0)
    actions = rp.card_quick_actions(0)
    edit_button = actions.locator("button").first
    expect(edit_button).to_be_visible(timeout=8000)
    expect(edit_button).to_have_attribute("aria-label", "编辑")

    menu = rp.open_card_more(0)
    items = [text.strip() for text in menu.locator(".ant-dropdown-menu-item").all_inner_texts()]
    assert "设为热门" in items, f"卡片更多菜单缺少“设为热门”：{items}"
    assert "删除" in items, f"卡片更多菜单缺少“删除”：{items}"
    rp.click_blank()
    expect(menu).to_be_hidden(timeout=5000)

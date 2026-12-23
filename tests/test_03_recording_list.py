"""录像列表页：卡片展示、筛选与清空筛选用例。

所有查询结果均按产品规则逐条校验（名称模糊、ID/状态精确、组合同时满足），
清空筛选后以清空接口返回的数据为准核对界面，不依赖初次加载数量。
"""
from __future__ import annotations

import random
import re

import pytest
from playwright.sync_api import expect

from megashot_ui.assertions import (
    verify_combined_filter,
    verify_id_filter,
    verify_list_rendering,
    verify_name_filter,
    verify_status_filter,
)

STATUS_UI = {
    "completed": "完成",
    "uploading": "处理中",
    "recording": "录制中",
    "pending": "未开始",
    "cancelled": "已取消",
    "canceled": "已取消",
    "failed": "失败",
}
STATUS_LABELS = ("全部", "未开始", "录制中", "处理中", "完成", "已取消", "失败")


def _items(rp) -> list:
    return rp.initial_data["items"]


@pytest.mark.smoke
def test_recording_list_loads_cards_and_groups(recording_page):
    """录像列表默认加载：有数据核对卡片/分组/状态/时长，合法空列表则验证空态。"""
    rp = recording_page
    items = _items(rp)
    expect(rp.page).to_have_title(re.compile(r"^录像列表 - "))
    if not items:
        # 合法空数组走空态断言（不因无数据把结构问题掩盖成通过）
        expect(rp.empty_state).to_be_visible()
        expect(rp.cards).to_have_count(0)
        assert rp.initial_data["total"] == 0
        return

    expect(rp.cards).to_have_count(len(items), timeout=15000)
    expect(rp.card_titles).to_have_count(len(items))
    assert rp.card_titles.all_inner_texts() == [str(item.get("recording_name") or "") for item in items]

    headers = rp.group_headers.all_inner_texts()
    assert headers, "录像列表缺少日期分组标题"
    for header in headers:
        assert re.match(r"^\d+\s*月\s*\d+\s*日（\d+）$", header.strip()), f"日期分组格式异常：{header!r}"

    badges = rp.status_badges.all_inner_texts()
    assert len(badges) == len(items)
    assert all(text.strip() for text in badges)

    durations = rp.page.locator(".video-card__duration-tag").all_inner_texts()
    assert durations, "录像卡片缺少时长标签"
    for duration in durations:
        assert re.match(r"^\d{1,2}:\d{2}:\d{2}$", duration.strip()), f"时长格式异常：{duration!r}"

    if rp.initial_data["total"] == len(items):
        expect(rp.footer).to_contain_text(f"已显示全部 {len(items)} 条")


def test_card_content_matches_api_data(recording_page):
    """首张录像卡片的标题、时长、创建人、场地与状态和列表数据一致。"""
    rp = recording_page
    items = _items(rp)
    if not items:
        pytest.skip("当前账号下暂无录像数据，跳过卡片内容对照")
    first = items[0]
    title = str(first.get("recording_name") or "")
    card = rp.cards.first
    expect(card).to_have_attribute("aria-label", title)
    expect(card.locator(".recording-card__title")).to_have_text(title)

    text = card.inner_text()
    for key in ("duration", "created_by_name", "store_name"):
        value = first.get(key)
        if value:
            assert str(value) in text, f"卡片缺少 {key}={value}"
    expected_status = STATUS_UI.get(str(first.get("video_status") or ""))
    if expected_status:
        expect(card.locator(".recording-status-badge__text")).to_have_text(expected_status)


@pytest.mark.smoke
def test_filter_by_recording_name_and_clear(recording_page):
    """按录像名称（模糊）筛选后所有可见标题均含关键字，清空后按清空接口返回核对界面。"""
    rp = recording_page
    items = _items(rp)
    if not items:
        pytest.skip("当前账号下暂无录像数据，无法选择名称筛选样本")
    target = str(items[0]["recording_name"])
    result = rp.search_name(target)

    expect(rp.name_input).to_have_value(target)
    assert rp.current_query().get("recording_name") == [target], f"地址栏筛选参数异常：{rp.page.url}"
    verify_name_filter(rp, target, result)

    clear_result = rp.clear_filters()
    expect(rp.name_input).to_have_value("")
    assert rp.current_query() == {}, f"清空筛选后地址栏仍带参数：{rp.page.url}"
    verify_list_rendering(rp, clear_result, context="清空录像名称筛选后")


def test_filter_by_recording_id_and_clear(recording_page):
    """按录像 ID（精确）筛选后只返回该录像，清空后以清空响应为准核对界面。"""
    rp = recording_page
    items = _items(rp)
    if not items:
        pytest.skip("当前账号下暂无录像数据，无法选择 ID 筛选样本")
    first = items[0]
    target_id = str(first.get("id") or first.get("recording_id") or "")
    if not target_id:
        pytest.skip("列表数据缺少录像 ID 字段，无法验证 ID 筛选")
    result = rp.search_id(target_id)

    expect(rp.id_input).to_have_value(target_id)
    assert rp.current_query().get("recording_id") == [target_id]
    verify_id_filter(rp, target_id, result)

    clear_result = rp.clear_filters()
    expect(rp.id_input).to_have_value("")
    assert rp.current_query() == {}
    verify_list_rendering(rp, clear_result, context="清空录像 ID 筛选后")


def test_filter_by_recording_status(recording_page):
    """按卡片当前状态筛选后所有可见卡片状态一致，切回“全部”以新响应核对界面。"""
    rp = recording_page
    items = _items(rp)
    if not items:
        pytest.skip("当前账号下暂无录像数据，无法选择状态筛选样本")
    status_text = rp.status_badges.first.inner_text().strip()
    if status_text not in STATUS_LABELS or status_text == "全部":
        pytest.skip(f"当前首张卡片状态 {status_text!r} 不在筛选项内")
    result = rp.select_status(status_text)

    assert "video_status" in rp.current_query(), f"地址栏缺少状态参数：{rp.page.url}"
    expect(rp.status_radio(status_text)).to_have_class(re.compile(r"ant-radio-wrapper-checked"))
    verify_status_filter(rp, status_text, result)

    all_result = rp.select_status("全部")
    assert "video_status" not in rp.current_query(), f"切回全部后地址栏仍带状态参数：{rp.page.url}"
    expect(rp.status_radio("全部")).to_have_class(re.compile(r"ant-radio-wrapper-checked"))
    verify_list_rendering(rp, all_result, context="状态切回全部后")


def test_filter_no_result_shows_empty_state(recording_page):
    """按不存在的录像名称筛选时返回合法空数组并展示“暂无录像数据”空态。"""
    rp = recording_page
    keyword = f"UI自动化不存在_{random.randint(100000, 999999)}"
    result = rp.search_name(keyword)

    assert result["items"] == [], "不存在的名称不应返回数据"
    assert result["total"] == 0
    expect(rp.name_input).to_have_value(keyword)
    expect(rp.empty_state).to_be_visible(timeout=10000)
    expect(rp.cards).to_have_count(0)
    expect(rp.footer).to_have_count(0)


def test_combined_name_and_status_filter(recording_page):
    """录像名称与录像状态叠加筛选：两个条件同时生效，逐条校验标题与状态。"""
    rp = recording_page
    items = _items(rp)
    if not items:
        pytest.skip("当前账号下暂无录像数据，无法选择组合筛选样本")
    first = items[0]
    name = str(first["recording_name"])
    status_text = STATUS_UI.get(str(first.get("video_status") or ""))
    if status_text not in STATUS_LABELS:
        status_text = rp.status_badges.first.inner_text().strip()
    if status_text not in STATUS_LABELS or status_text == "全部":
        pytest.skip(f"无法确定首张卡片的状态筛选项：{status_text!r}")

    name_result = rp.search_name(name)
    verify_name_filter(rp, name, name_result)
    result = rp.select_status(status_text)

    query = rp.current_query()
    assert query.get("recording_name") == [name]
    assert "video_status" in query
    verify_combined_filter(rp, name, status_text, result)

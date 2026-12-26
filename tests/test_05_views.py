"""录像列表页视图切换：日程表日历、剪辑任务抽屉。"""
from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect


def test_switch_to_schedule_shows_calendar(recording_page):
    """切到日程表展示日历并可按月/周/日切换视图。"""
    rp = recording_page
    result = rp.switch_to_schedule()
    assert "type=plan" in result["url"]
    assert result["code"] in (200, 0), f"日程表接口返回异常：{result['payload']}"

    fc = rp.page.locator(".fc")
    expect(fc).to_be_visible(timeout=15000)
    today = fc.locator(".fc-today-button")
    month = fc.locator(".fc-dayGridMonth-button")
    week = fc.locator(".fc-timeGridWeek-button")
    day = fc.locator(".fc-timeGridDay-button")
    expect(today).to_contain_text("今天")
    expect(today).to_have_attribute("title", "今天")
    expect(month).to_have_class(re.compile(r"fc-button-active"))

    week.click()
    expect(week).to_have_class(re.compile(r"fc-button-active"))
    expect(month).not_to_have_class(re.compile(r"fc-button-active"))

    day.click()
    expect(day).to_have_class(re.compile(r"fc-button-active"))

    month.click()
    expect(month).to_have_class(re.compile(r"fc-button-active"))

    # 当前日期就是今天时“今天”按钮为禁用态，否则可点击回到今天
    if today.is_enabled():
        today.click()
    else:
        expect(today).to_be_disabled()
    expect(fc).to_be_visible()


def test_switch_back_to_recording_list(recording_page):
    """从日程表切回录像列表，列表卡片恢复展示。"""
    rp = recording_page
    items = rp.initial_data["items"]
    rp.switch_to_schedule()
    rp.switch_to_list()
    expect(rp.view_tab(rp.TAB_LIST)).to_have_class(re.compile(r"ant-radio-button-wrapper-checked"))
    if items:
        expect(rp.cards.first).to_be_visible(timeout=15000)
        expect(rp.cards).to_have_count(len(items))
    else:
        expect(rp.empty_state).to_be_visible()


def test_clip_tasks_drawer_opens_with_filters_and_table(recording_page):
    """点击剪辑任务打开右侧抽屉，含筛选条件、表头与空态/数据，可正常关闭。"""
    rp = recording_page
    drawer = rp.open_clip_tasks()
    expect(drawer.locator(".ant-drawer-title")).to_have_text("剪辑任务")

    header = drawer.locator("thead").inner_text()
    for column in ("录像名称", "状态", "输出文件"):
        assert column in header, f"剪辑任务表头缺少列：{column}"
    for label in ("全部", "待处理", "录制中", "处理中", "已完成", "失败"):
        radio = drawer.locator("label.ant-radio-wrapper").filter(has_text=re.compile(rf"^\s*{label}\s*$"))
        expect(radio).to_be_visible()
    expect(drawer.locator("#form_item_recording_name")).to_be_visible()
    expect(drawer.locator("#form_item_created_by")).to_have_count(1)
    expect(drawer.locator("tr.ant-table-placeholder").get_by_text("暂无数据", exact=True).or_(drawer.locator("tbody tr.ant-table-row").first)).to_be_visible(timeout=10000)

    rp.close_drawer(drawer)


def test_clip_tasks_drawer_search_no_result(recording_page):
    """剪辑任务抽屉按不存在的录像名称查询时显示暂无数据。"""
    rp = recording_page
    drawer = rp.open_clip_tasks()
    keyword = "UI自动化不存在的剪辑任务"
    name_input = drawer.locator("#form_item_recording_name")
    name_input.fill(keyword)
    name_input.press("Enter")
    expect(drawer.locator("tr.ant-table-placeholder").get_by_text("暂无数据", exact=True)).to_be_visible(timeout=10000)
    expect(name_input).to_have_value(keyword)
    rp.close_drawer(drawer)

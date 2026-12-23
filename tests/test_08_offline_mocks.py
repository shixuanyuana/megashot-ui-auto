"""离线接口 Mock 回归（无需测试账号与真实业务数据）。

通过真实前端页面 + 拦截 /develop/** 接口，验证：
- HTTP 500 / 业务错误 / 缺少列表字段 / 列表类型错误 → 明确失败；
- 合法空数组 → 空态；正常列表 → 卡片展示正确；
- 请求响应绑定按参数匹配，不被旧响应带偏；
- 混入不匹配录像会被筛选断言发现；清空前新增录像不会误报；
- 延迟响应下显式等待连续 5 次稳定加载。
"""
from __future__ import annotations

import copy
import json
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.sync_api import expect

from megashot_ui.assertions import verify_list_rendering, verify_name_filter
from megashot_ui.config import Settings
from megashot_ui.offline import BASE_ITEM, recording_payload, sample_items
from megashot_ui.pages import ListPayloadError, RecordingPage, _request_matches


def _recordings_route(page, handler) -> None:
    page.route("**/develop/recordings**", handler)


def _payload_route(payload, status: int = 200):
    body = json.dumps(payload, ensure_ascii=False)
    return lambda route: route.fulfill(status=status, content_type="application/json", body=body)


@pytest.mark.parametrize(
    "status,payload,expected_text",
    [
        (500, {"code": 500, "msg": "mock internal error"}, "HTTP 状态异常"),
        (200, {"code": 500, "msg": "mock 业务失败"}, "业务码异常"),
        (200, {"code": 200, "msg": "success", "data": {}}, "缺少列表字段"),
        (200, {"code": 200, "msg": "success", "data": {"data": "oops", "total": 0}}, "类型异常"),
    ],
    ids=["http_500", "business_error", "missing_list_field", "wrong_list_type"],
)
def test_offline_invalid_api_response_fails_explicitly(offline_page, settings: Settings, status, payload, expected_text):
    _recordings_route(offline_page, _payload_route(payload, status))
    rp = RecordingPage(offline_page, settings.base_url)
    with pytest.raises(ListPayloadError) as exc_info:
        rp.open()
    assert expected_text in str(exc_info.value)
    if status != 200:
        assert "500" in str(exc_info.value)


def test_offline_valid_empty_array_shows_empty_state(offline_page, settings: Settings):
    _recordings_route(offline_page, _payload_route(recording_payload([], 0)))
    rp = RecordingPage(offline_page, settings.base_url)
    result = rp.open()
    assert result["items"] == [] and result["total"] == 0
    expect(rp.empty_state).to_be_visible(timeout=10000)
    expect(rp.cards).to_have_count(0)


def test_offline_normal_list_renders_cards(offline_page, settings: Settings):
    items = sample_items()
    _recordings_route(offline_page, _payload_route(recording_payload(items)))
    rp = RecordingPage(offline_page, settings.base_url)
    result = rp.open()
    assert [i["recording_name"] for i in result["items"]] == [i["recording_name"] for i in items]
    verify_list_rendering(rp, result, context="离线正常列表")
    assert rp.group_headers.count() == 2
    expect(rp.status_badges.first).to_have_text("完成")


def test_request_matcher_requires_path_method_and_filter_params():
    base = "https://z.megashot.cn:9022/develop/recordings?page_num=1&page_size=20&type=video"
    params = {"type": "video", "recording_name": "新录像"}
    old = SimpleNamespace(method="GET", url=base + "&recording_name=%E6%97%A7%E5%BD%95%E5%83%8F")
    new = SimpleNamespace(method="GET", url=base + "&recording_name=%E6%96%B0%E5%BD%95%E5%83%8F")
    post = SimpleNamespace(method="POST", url=base + "&recording_name=%E6%96%B0%E5%BD%95%E5%83%8F")
    assert not _request_matches(old, params)
    assert _request_matches(new, params)
    assert not _request_matches(post, params)
    assert not _request_matches(new, {"type": "plan", "recording_name": "新录像"})
    assert _request_matches(SimpleNamespace(method="GET", url=base), {"type": "video", "recording_name": None})
    assert not _request_matches(old, {"type": "video", "recording_name": None})


def test_offline_search_ignores_stale_response_with_old_params(offline_page, settings: Settings):
    items = sample_items()
    target = items[0]["recording_name"]
    stale = {**items[0], "id": "9999999", "recording_name": "陈旧响应录像"}

    def handler(route):
        query = parse_qs(urlparse(route.request.url).query)
        name = (query.get("recording_name") or [""])[0]
        if name == "old-keyword":
            rows = [stale]
        elif name:
            rows = [i for i in items if name in i["recording_name"]]
        else:
            rows = items
        route.fulfill(status=200, content_type="application/json", body=json.dumps(recording_payload(rows), ensure_ascii=False))

    _recordings_route(offline_page, handler)
    rp = RecordingPage(offline_page, settings.base_url)
    rp.open()
    # 模拟一个更早发起、参数不同的旧请求在途
    offline_page.evaluate(
        "() => { fetch('/develop/recordings?page_num=1&page_size=20&type=video&recording_name=old-keyword'); }"
    )
    result = rp.search_name(target)
    names = [i["recording_name"] for i in result["items"]]
    assert names == [target], f"读到了非本次筛选的响应：{names}"
    assert "陈旧响应录像" not in names


def test_offline_filter_assertion_detects_mismatched_item(offline_page, settings: Settings):
    items = sample_items()
    target = items[0]["recording_name"]
    mixed = {**items[0], "id": "9999998", "recording_name": "其他球馆-混入录像"}

    def handler(route):
        query = parse_qs(urlparse(route.request.url).query)
        name = (query.get("recording_name") or [""])[0]
        if name:
            rows = [i for i in items if name in i["recording_name"]] + [mixed]
        else:
            rows = items
        route.fulfill(status=200, content_type="application/json", body=json.dumps(recording_payload(rows), ensure_ascii=False))

    _recordings_route(offline_page, handler)
    rp = RecordingPage(offline_page, settings.base_url)
    rp.open()
    result = rp.search_name(target)
    assert len(result["items"]) == 2
    with pytest.raises(AssertionError) as exc_info:
        verify_name_filter(rp, target, result)
    assert "不匹配关键字" in str(exc_info.value) or "不匹配名称" in str(exc_info.value)


def test_offline_clear_after_new_recording_uses_new_response(offline_page, settings: Settings):
    items = sample_items()
    state = {"items": list(items)}

    def handler(route):
        query = parse_qs(urlparse(route.request.url).query)
        name = (query.get("recording_name") or [""])[0]
        if name:
            rows = [i for i in state["items"] if name in i["recording_name"]]
        else:
            rows = state["items"]
        route.fulfill(status=200, content_type="application/json", body=json.dumps(recording_payload(rows), ensure_ascii=False))

    _recordings_route(offline_page, handler)
    rp = RecordingPage(offline_page, settings.base_url)
    rp.open()
    keyword = "离线样例"
    name_result = rp.search_name(keyword)
    verify_name_filter(rp, keyword, name_result)

    # 筛选期间新增一条录像；清空筛选后按清空接口的新响应核对，不能按初次加载数量误报
    new_item = copy.deepcopy(BASE_ITEM)
    new_item.update({"id": "9000003", "recording_name": "新增录像 2026-12-01 10:00:00", "start_time": "2026-12-01 10:00:00"})
    # 接口按开始时间倒序返回，新录像排在最前
    state["items"].insert(0, new_item)
    clear_result = rp.clear_filters()
    assert len(clear_result["items"]) == 3
    verify_list_rendering(rp, clear_result, context="清空筛选（期间新增 1 条录像）")
    expect(rp.cards).to_have_count(3, timeout=15000)


def test_offline_delayed_responses_still_load_without_fixed_waits(offline_page, settings: Settings):
    body = json.dumps(recording_payload(sample_items()), ensure_ascii=False)

    def slow(route):
        time.sleep(0.8)
        route.fulfill(status=200, content_type="application/json", body=body)

    _recordings_route(offline_page, slow)
    rp = RecordingPage(offline_page, settings.base_url)
    for index in range(5):
        result = rp.open()
        assert len(result["items"]) == 2, f"第 {index + 1} 次延迟加载结果异常"
        expect(rp.cards).to_have_count(2, timeout=8000)
        expect(rp.card_titles.first).to_have_text(sample_items()[0]["recording_name"])

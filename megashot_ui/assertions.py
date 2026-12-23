"""录像列表筛选结果断言：按产品规则逐条校验界面与列表数据，避免漏报/误报。

规则（由测试环境实际行为确认）：
- 录像名称：模糊匹配（包含关键字，忽略大小写）；
- 录像 ID：精确匹配；
- 录像状态：精确匹配；
- 组合筛选：两个条件必须同时满足。
"""
from __future__ import annotations

from typing import Any

from playwright.sync_api import expect

STATUS_LABELS_BY_API = {
    "completed": "完成",
    "uploading": "处理中",
    "recording": "录制中",
    "pending": "未开始",
    "cancelled": "已取消",
    "canceled": "已取消",
    "failed": "失败",
}
PAGE_SIZE = 20


def visible_titles(rp: Any) -> list[str]:
    return [text.strip() for text in rp.card_titles.all_inner_texts()]


def visible_badges(rp: Any) -> list[str]:
    return [text.strip() for text in rp.status_badges.all_inner_texts()]


def _api_titles(items: list[dict[str, Any]], limit: int = PAGE_SIZE) -> list[str]:
    return [str(item.get("recording_name") or "") for item in items[:limit]]


def _assert_visible_matches_payload(rp: Any, result: dict[str, Any], context: str) -> None:
    items = result["items"]
    expect_titles = _api_titles(items)
    if expect_titles:
        expect(rp.cards).to_have_count(len(expect_titles), timeout=15000)
        actual = visible_titles(rp)
        assert actual == expect_titles, f"{context}：界面卡片标题与接口返回不一致\n界面：{actual}\n接口：{expect_titles}"
        expect(rp.card_by_title(expect_titles[0])).to_be_visible(timeout=15000)
    else:
        expect(rp.cards).to_have_count(0, timeout=15000)
        expect(rp.empty_state).to_be_visible(timeout=10000)


def verify_list_rendering(rp: Any, result: dict[str, Any], *, context: str = "列表渲染") -> None:
    """核对当前界面卡片/空态与本次响应数据完全一致。"""
    _assert_visible_matches_payload(rp, result, context)


def verify_name_filter(rp: Any, keyword: str, result: dict[str, Any]) -> None:
    items = result["items"]
    assert items, f"按录像名称 {keyword!r} 筛选结果为空（该名称取自当前列表，应至少返回 1 条）"
    api_titles = [str(item.get("recording_name") or "") for item in items]
    bad_api = [title for title in api_titles if keyword.casefold() not in title.casefold()]
    assert not bad_api, f"接口返回了不匹配关键字 {keyword!r} 的录像：{bad_api[:3]}"
    _assert_visible_matches_payload(rp, result, f"录像名称筛选 {keyword!r}")
    bad_ui = [title for title in visible_titles(rp) if keyword.casefold() not in title.casefold()]
    assert not bad_ui, f"界面展示了不匹配关键字 {keyword!r} 的录像：{bad_ui[:3]}"


def verify_id_filter(rp: Any, target_id: str, result: dict[str, Any]) -> None:
    items = result["items"]
    assert items, f"按录像 ID {target_id!r} 筛选结果为空（该 ID 取自当前列表，应至少返回 1 条）"
    bad_api = [item for item in items if str(item.get("id") or item.get("recording_id") or "") != str(target_id)]
    assert not bad_api, f"接口返回了 ID 不等于 {target_id!r} 的录像：{[i.get('id') for i in bad_api[:3]]}"
    _assert_visible_matches_payload(rp, result, f"录像 ID 筛选 {target_id!r}")


def verify_status_filter(rp: Any, label: str, result: dict[str, Any]) -> None:
    items = result["items"]
    assert items, f"按录像状态 {label!r} 筛选结果为空（该状态取自当前首张卡片，应至少返回 1 条）"
    bad_api = [item.get("video_status") for item in items if STATUS_LABELS_BY_API.get(str(item.get("video_status"))) != label]
    assert not bad_api, f"接口返回了状态不属于 {label!r} 的录像：{bad_api[:5]}"
    _assert_visible_matches_payload(rp, result, f"录像状态筛选 {label!r}")
    badges = visible_badges(rp)
    assert badges, "状态筛选后界面没有状态徽标"
    bad_ui = [badge for badge in badges if badge != label]
    assert not bad_ui, f"界面展示了状态不为 {label!r} 的录像：{bad_ui[:5]}"


def verify_combined_filter(rp: Any, keyword: str, label: str, result: dict[str, Any]) -> None:
    items = result["items"]
    assert items, f"名称 {keyword!r} + 状态 {label!r} 组合筛选结果为空"
    for item in items:
        title = str(item.get("recording_name") or "")
        assert keyword.casefold() in title.casefold(), f"组合筛选返回了不匹配名称 {keyword!r} 的录像：{title!r}"
        status_label = STATUS_LABELS_BY_API.get(str(item.get("video_status")))
        assert status_label == label, f"组合筛选返回了状态不为 {label!r} 的录像：{title!r} ({item.get('video_status')})"
    _assert_visible_matches_payload(rp, result, f"组合筛选 {keyword!r} + {label!r}")
    badges = visible_badges(rp)
    bad = [badge for badge in badges if badge != label]
    assert not bad, f"组合筛选界面展示了状态不为 {label!r} 的录像：{bad[:5]}"
    bad_titles = [title for title in visible_titles(rp) if keyword.casefold() not in title.casefold()]
    assert not bad_titles, f"组合筛选界面展示了不匹配名称 {keyword!r} 的录像：{bad_titles[:3]}"

"""使用真实前端和合成数据，覆盖接口 211 的筛选及刷新。"""
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect

from megashot_ui.offline import BASE_ITEM, recording_payload
from megashot_ui.pages import RecordingPage


def open_mock(page, settings, source):
    def handle(route):
        args = parse_qs(urlsplit(route.request.url).query)
        rows = source()
        for key, column in (("video_status", "video_status"), ("recording_id", "id")):
            if key in args:
                rows = [row for row in rows if row[column] in args[key]]
        route.fulfill(json=recording_payload(rows))

    page.route("**/develop/recordings**", handle)
    rp = RecordingPage(page, settings.base_url)
    rp.open()
    return rp


@pytest.mark.parametrize("status,label", [
    ("pending", "未开始"), ("recording", "录制中"), ("uploading", "处理中"),
    ("completed", "完成"), ("cancelled", "已取消"), ("failed", "失败"),
])
def test_business_mock_status(offline_page, settings, status, label):
    """从混合状态筛选指定状态，切回全部后恢复默认列表。"""
    other = "failed" if status != "failed" else "completed"
    rows = [dict(BASE_ITEM, id="901", video_status=other, recording_name="对照"),
            dict(BASE_ITEM, id="902", video_status=status, recording_name="目标")]
    rp = open_mock(offline_page, settings, lambda: rows)
    # 当前前端在默认列表隐藏未开始录像，显式筛选时才显示。
    default_titles = ["对照"] if status == "pending" else ["对照", "目标"]
    expect(rp.card_titles).to_have_text(default_titles)
    rp.select_status(label)
    expect(rp.card_titles).to_have_text(["目标"])
    expect(rp.status_badges).to_have_text([label])
    rp.select_status("全部")
    expect(rp.card_titles).to_have_text(default_titles)


def test_business_mock_duplicate(offline_page, settings):
    """两条同名录像按 ID 区分，不能保留另一条的状态。"""
    rows = [dict(BASE_ITEM, id="901"), dict(BASE_ITEM, id="902", video_status="failed")]
    rp = open_mock(offline_page, settings, lambda: rows)
    expect(rp.cards).to_have_count(2)
    rp.search_id("902")
    expect(rp.status_badges).to_have_text(["失败"])
    rp.clear_filters()
    expect(rp.cards).to_have_count(2)


def test_business_mock_refresh(offline_page, settings):
    """同一录像由处理中变为完成，刷新后更新原卡片且不重复。"""
    rows = [dict(BASE_ITEM, video_status="uploading")]
    rp = open_mock(offline_page, settings, lambda: rows)
    expect(rp.status_badges).to_have_text(["处理中"])
    rows[0]["video_status"] = "completed"
    rp.refresh()
    expect(rp.status_badges).to_have_text(["完成"])
    expect(rp.cards).to_have_count(1)

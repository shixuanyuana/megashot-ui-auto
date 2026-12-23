"""离线 Mock 数据：无需真实账号/真实列表数据即可验证列表解析与筛选断言。"""
from __future__ import annotations

import copy
from typing import Any

BASE_ITEM: dict[str, Any] = {
    "id": "9000001",
    "recording_name": "离线样例-测试球馆A 2026-10-27 09:44:00",
    "start_time": "2026-10-27 09:44:00",
    "end_time": "2026-10-27 09:59:00",
    "store_id": 118,
    "shop_id": 82,
    "store_name": "离线样例球馆A",
    "shop_name": "离线样例球馆A",
    "stores_type": "11",
    "sport_type": "2",
    "sport_type_text": "足球",
    "viewable_groups": [],
    "viewable_groups_name": [],
    "recording_status": "pending",
    "recording_status_text": "待处理",
    "upload_status": "not_started",
    "upload_status_text": "未开始",
    "duration": "00:15:00",
    "created_by": 38,
    "created_by_name": "offline_user",
    "created_at": "2026-10-27 09:44:38",
    "recording_remaining_days": 33,
    "is_marked": 0,
    "is_expired_hidden": 0,
    "updated_at": "2026-10-27 10:17:50",
    "cover_image": "",
    "cover_storage_id": "",
    "cover_storage_disk": "",
    "video_status": "completed",
    "recording_cameras": [],
    "data_analysis_enable": False,
    "first_half_start_time": None,
    "second_half_start_time": None,
    "is_test": False,
    "is_hot": "no",
    "is_public": "",
    "is_public_label": "未公开",
    "effective_public": "",
    "effective_public_label": "未公开",
    "match_id": None,
}

SECOND_ITEM: dict[str, Any] = {
    **BASE_ITEM,
    "id": "9000002",
    "recording_name": "离线样例-测试存储 2026-09-28 17:00:00",
    "start_time": "2026-09-28 17:00:00",
    "end_time": "2026-09-28 18:00:00",
    "store_name": "离线样例球馆B",
    "shop_name": "离线样例球馆B",
    "sport_type": "1",
    "sport_type_text": "篮球",
    "duration": "01:00:00",
    "video_status": "uploading",
    "created_by_name": "offline_user",
}


def ok(data: Any) -> dict[str, Any]:
    return {"code": 200, "msg": "success", "data": data, "time": "2026-12-23 00:00:00"}


def recording_payload(items: list[dict[str, Any]], total: int | None = None) -> dict[str, Any]:
    return ok(
        {
            "current_page": 1,
            "data": items,
            "per_page": 20,
            "total": len(items) if total is None else total,
            "last_page": 1,
        }
    )


def sample_items() -> list[dict[str, Any]]:
    return [copy.deepcopy(BASE_ITEM), copy.deepcopy(SECOND_ITEM)]

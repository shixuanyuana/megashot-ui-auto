"""离线回归（无需测试账号、无需访问真实站点）：接口解析、主内容区守卫与失败取证。

对应评审文档第二批第 3、4 条以及第三批失败取证要求。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from megashot_ui.evidence import attach_evidence, capture_failure_evidence, redact, register_sensitive
from megashot_ui.pages import ERROR_TEXT_RE, ListPayloadError, parse_list_payload, verify_route_content


class FakeResponse:
    def __init__(self, status: int = 200, payload=None, *, raw: str | None = None, url: str = "https://z.megashot.cn:9022/develop/recordings?page_num=1&page_size=20&type=video") -> None:
        self.status = status
        self._payload = payload
        self._raw = raw
        self.url = url

    def json(self):
        if self._raw is not None:
            return json.loads(self._raw)
        return self._payload


def _valid_payload(items=None, total=None, code=200, msg="success"):
    rows = [] if items is None else items
    return {"msg": msg, "code": code, "data": {"current_page": 1, "data": rows, "total": len(rows) if total is None else total, "per_page": 20}, "time": "2026-12-23 00:00:00"}


# ---------- 接口解析严格性 ----------
def test_parse_normal_list_and_empty_list_are_valid():
    normal = parse_list_payload(FakeResponse(200, _valid_payload([{"id": "1", "recording_name": "A"}])))
    assert normal["items"] == [{"id": "1", "recording_name": "A"}]
    assert normal["total"] == 1 and normal["code"] == 200

    empty = parse_list_payload(FakeResponse(200, _valid_payload([], 0)))
    assert empty["items"] == [] and empty["total"] == 0

    compat = parse_list_payload(FakeResponse(200, {"code": 0, "msg": "ok", "data": {"list": [], "total": 0}}))
    assert compat["items"] == []


@pytest.mark.parametrize(
    "response,expected",
    [
        (FakeResponse(500, {"msg": "internal error"}, url="/develop/recordings"), "HTTP 状态异常"),
        (FakeResponse(200, _valid_payload(code=500, msg="服务异常 secret_token=abc123")), "业务码异常"),
        (FakeResponse(200, {"code": 200, "msg": "success", "data": {}}), "缺少列表字段"),
        (FakeResponse(200, {"code": 200, "msg": "success", "data": {"data": "not-a-list"}}), "类型异常"),
        (FakeResponse(200, {"code": 200, "msg": "success", "data": []}), "data 字段异常"),
        (FakeResponse(200, {"code": 200, "msg": "success", "data": {"data": [], "total": "2"}}), "total 字段类型异常"),
        (FakeResponse(200, raw="{not-json"), "不是合法 JSON"),
    ],
)
def test_parse_invalid_payloads_fail_loudly(response, expected):
    with pytest.raises(ListPayloadError) as exc_info:
        parse_list_payload(response)
    message = str(exc_info.value)
    assert expected in message, message
    assert isinstance(exc_info.value, AssertionError)


def test_parse_error_message_is_truncated_and_redacted():
    long_msg = "token=super-secret-token-value " + ("错误详情" * 60)
    with pytest.raises(ListPayloadError) as exc_info:
        parse_list_payload(FakeResponse(200, _valid_payload(code=500, msg=long_msg)))
    message = str(exc_info.value)
    assert "super-secret-token-value" not in message
    assert "错误详情" * 20 not in message
    assert len(message) < 260


# ---------- 菜单主内容区校验 ----------
def test_route_content_accepts_real_content_and_legal_empty_state(page):
    page.set_content(
        '<div class="layout-content"><div class="reservation-container">'
        "<button>添加预约</button><table><thead><tr><th>授权码</th></tr></thead></table>"
        "</div></div>"
    )
    verify_route_content(page, "直播预约", "/reservation", timeout=1000)

    page.set_content('<div class="layout-content"><div class="reservation-container"><div class="ant-empty-description">暂无数据</div></div></div>')
    verify_route_content(page, "直播预约", "/reservation", timeout=1000)


def test_route_content_rejects_blank_main_area_with_menu_name_and_markers(page):
    page.set_content('<div class="layout-content"><div class="reservation-container"><span>占位</span></div></div>')
    with pytest.raises(AssertionError) as exc_info:
        verify_route_content(page, "直播预约", "/reservation", timeout=400)
    message = str(exc_info.value)
    assert "直播预约" in message
    assert "页面主体内容缺失" in message
    assert "添加预约" in message

    page.set_content('<div class="layout-content"></div>')
    with pytest.raises(AssertionError) as exc_info:
        verify_route_content(page, "录像列表", "/recording", timeout=400)
    message = str(exc_info.value)
    assert "录像列表" in message and "页面主体缺失" in message
    assert "剪辑任务" in message


def test_route_content_rejects_business_error_prompt(page):
    page.set_content(
        '<div class="layout-content"><div class="reservation-container">'
        "<button>添加预约</button>"
        '<div class="ant-message-error">请求失败：服务端内部错误</div>'
        "</div></div>"
    )
    with pytest.raises(AssertionError) as exc_info:
        verify_route_content(page, "直播预约", "/reservation", timeout=1000)
    message = str(exc_info.value)
    assert "直播预约" in message
    assert "业务错误提示" in message
    assert "请求失败" in message
    assert ERROR_TEXT_RE.search(message)


# ---------- 失败取证 ----------
def test_failure_evidence_redacts_credentials_and_saves_screenshot(page, tmp_path):
    register_sensitive("secret_user", "secret_pass")
    page.set_content(
        '<input id="form_item_username" value="secret_user">'
        '<input id="form_item_password" type="password" value="secret_pass">'
        '<div class="global-header-user">secret_user</div>'
    )
    note = capture_failure_evidence(
        page,
        out_dir=tmp_path,
        stage="setup:auth_state",
        reason="登录失败 username=secret_user password=secret_pass token=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
        nodeid="tests/test_01_login.py::test_login_success_and_logout",
        label="test_login_success_and_logout",
    )
    assert note["stage"] == "setup:auth_state"
    assert note["screenshot"] and Path(note["screenshot"]).is_file()
    assert Path(note["screenshot"]).stat().st_size > 0
    assert note["screenshot_error"] == ""
    assert "secret_user" not in note["reason"] and "secret_pass" not in note["reason"]
    assert "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" not in note["reason"]

    report = SimpleNamespace(extras=[])
    attach_evidence(report, note)
    names = [extra.get("name") for extra in report.extras]
    assert any("失败截图" in (name or "") for name in names)
    assert "失败定位" in names


def test_failure_evidence_records_screenshot_error_without_raising(tmp_path):
    class BrokenPage:
        url = "https://z.megashot.cn:9022/recording?token=secret"
        locator = lambda self, sel: SimpleNamespace(count=lambda: 0)  # noqa: E731
        screenshot = lambda self, **kwargs: (_ for _ in ()).throw(RuntimeError("页面已关闭"))  # noqa: E731

    note = capture_failure_evidence(BrokenPage(), out_dir=tmp_path, stage="call", reason="超时", nodeid="case_x")
    assert "RuntimeError" in note["screenshot_error"]
    assert "页面已关闭" in note["screenshot_error"]
    assert note["page"] == "https://z.megashot.cn:9022/recording"
    assert note["screenshot"] == ""


def test_redact_masks_registered_sensitive_values_and_tokens():
    register_sensitive("ceshi_user_xyz", "pass_word_xyz")
    text = redact("user=ceshi_user_xyz pwd=pass_word_xyz token=abcdefabcdefabcdefabcdefabcdefabcdef1234")
    assert "ceshi_user_xyz" not in text
    assert "pass_word_xyz" not in text
    assert "abcdefabcdefabcdefabcdefabcdefabcdef1234" not in text
    assert "***" in text

"""接口平台“网页页面查询”的 UI 回归。仅观察浏览器自行发出的 GET。"""
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from playwright.sync_api import expect


# 接口用例编号、页面、接口、输入框、查询参数
FILTERS = [
    ("13", "/reservation", "reservations", "授权码", "auth_code"),
    ("517", "/match", "matches", "直播名称", "matches_name"),
    ("519", "/order", "recording-order", "订单号", "order_number"),
    ("520", "/order", "recording-order", "直播名称", "matches_name"),
    ("522", "/recording/order", "recording-orders", "订单号", "order_no"),
    ("523", "/recording/order", "recording-orders", "录像名称", "recording_name"),
    ("232", "/venue/list", "shops", "球馆名称", "name"),
    ("329", "/venue/court", "stores", "场地名称", "stores_name"),
    ("237", "/device/camera", "devices", "摄像机名称", "device_name"),
    ("253", "/device/server", "servers", "服务器名称", "server_name"),
]


def observe(page, base, endpoint, key, value, action):
    def matches(response):
        url = urlsplit(response.url)
        return (response.request.method == "GET"
                and (url.scheme, url.netloc) == (urlsplit(base).scheme, urlsplit(base).netloc)
                and url.path == "/develop/" + endpoint
                and parse_qs(url.query).get("page_num") == ["1"]
                and parse_qs(url.query, keep_blank_values=True).get(key, [""]) == [value])

    with page.expect_response(matches, timeout=15000) as pending:
        action()
    response = pending.value
    assert response.ok, f"{endpoint} HTTP {response.status}"
    body = response.json()
    assert body["code"] in (0, 200), f"{endpoint} 业务异常"
    data = body["data"]
    rows = data["result"]
    assert isinstance(rows, list)
    assert int(data["current_page"]) == 1
    assert int(data["per_page"]) > 0
    assert len(rows) == min(int(data["total"]), int(data["per_page"]))
    table = page.locator(".ant-table-wrapper:visible").first
    expect(table).to_be_visible()
    expect(table.locator("tbody tr.ant-table-row:visible")).to_have_count(len(rows), timeout=10000)
    if not rows:
        expect(table.locator("tbody tr.ant-table-placeholder").get_by_text("暂无数据", exact=True)).to_be_visible()
    else:
        expect(table.locator("tbody tr.ant-table-placeholder").get_by_text("暂无数据", exact=True)).to_be_hidden()
    return rows


@pytest.mark.parametrize("case,path,endpoint,label,key", FILTERS,
                         ids=[f"api_{i}_{k}" for i, _, _, _, k in FILTERS])
def test_business_search_recovery(logged_page, settings, case, path, endpoint, label, key):
    """从列表查询不存在的值，验证空态，移除条件后重新核对第一页。"""
    page = logged_page
    base = settings.base_url
    observe(page, base, endpoint, key, "", lambda: page.goto(base + path, wait_until="domcontentloaded"))
    box = page.get_by_placeholder(label, exact=True)
    missing = str(900000000000 + uuid4().int % 100000000000)
    for value in (missing, ""):
        box.fill(value)
        rows = observe(page, base, endpoint, key, value, lambda: box.press("Enter"))
        expect(box).to_have_value(value)
        if value:
            assert len(rows) == 0, f"接口用例 {case} 未命中条件却返回数据"


@pytest.mark.parametrize("case,path,endpoint,label,key", [FILTERS[4], FILTERS[5]],
                         ids=["api_522_order_no", "api_523_recording_name"])
def test_business_recording_order_hit(logged_page, settings, case, path, endpoint, label, key):
    """用真实录像订单的编号或名称查询，检查命中记录、全部返回行和页面订单号。"""
    page = logged_page
    base = settings.base_url
    initial = observe(page, base, endpoint, key, "", lambda: page.goto(base + path, wait_until="domcontentloaded"))
    check_hit(page, base, endpoint, key, label, initial)


@pytest.mark.parametrize("case,path,endpoint,label,key", FILTERS[1:4],
                         ids=["api_517_matches_name", "api_519_order_number", "api_520_matches_name"])
def test_business_live_hit(logged_page, settings, case, path, endpoint, label, key):
    """直播或直播订单真实命中，检查对应直播、每行数据及页面显示。"""
    page = logged_page
    base = settings.base_url
    initial = observe(page, base, endpoint, key, "", lambda: page.goto(base + path, wait_until="domcontentloaded"))
    check_hit(page, base, endpoint, key, label, initial)


def check_hit(page, base, endpoint, key, label, initial):
    identity = {"recording-order": "order_number", "recording-orders": "order_no", "matches": "id"}[endpoint]

    def field(row):
        if endpoint == "recording-order" and key == "matches_name":
            return (row.get("match") or {}).get("matches_name")
        return row.get(key)

    def fail(message):
        pytest.fail(f"{endpoint} / {key}：{message}", pytrace=False)

    if not initial:
        pytest.skip("当前账号没有可供正向筛选的样本")
    sample = next((row for row in initial if field(row) and row.get(identity)), None)
    if sample is None:
        fail("非空列表缺少筛选字段或记录标识")
    value = str(field(sample))
    box = page.get_by_placeholder(label, exact=True)
    box.fill(value)
    rows = observe(page, base, endpoint, key, value, lambda: box.press("Enter"))
    if not any(row.get(identity) == sample[identity] for row in rows):
        fail("筛选后缺少原始样本")
    rendered = page.locator(".ant-table-wrapper:visible").first.locator("tbody tr.ant-table-row:visible")
    for index, row in enumerate(rows):
        actual = str(field(row) or "")
        matches = actual == value if key in ("order_number", "order_no") else value.casefold() in actual.casefold()
        if not matches or not row.get(identity):
            fail(f"第 {index+1} 行未满足筛选条件或缺少标识")
        expected = [actual] if identity == "id" else [str(row[identity]), actual]
        try:
            for text in set(expected):
                expect(rendered.nth(index)).to_contain_text(text)
        except AssertionError:
            fail(f"第 {index+1} 行和本次响应不一致")

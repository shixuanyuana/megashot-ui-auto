"""跨模块回归。只观察前端触发的业务请求，不主动构造后台调用。"""
from decimal import Decimal
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect
from megashot_ui.pages import RecordingPage


def read(page, settings, path, endpoint, action=None):
    def match(r):
        u = urlsplit(r.url)
        return (r.request.method == "GET" and u.netloc == urlsplit(settings.base_url).netloc
                and u.path == "/develop/" + endpoint)
    with page.expect_response(match, timeout=15000) as response:
        if action:
            action()
        else:
            page.goto(settings.base_url + path, wait_until="domcontentloaded")
    res = response.value
    assert res.ok, endpoint
    body = res.json()
    assert body["code"] in (0, 200), endpoint
    data = body["data"]
    rows = data if isinstance(data, list) else data.get("result", data.get("data"))
    assert isinstance(rows, list), endpoint
    if not isinstance(data, list) and "total" in data:
        assert int(data["total"]) >= len(rows)
        assert bool(rows) == (int(data["total"]) > 0)
    return rows


def require(ok, message):
    if not ok:
        pytest.fail(message, pytrace=False)


def content(page, field):
    """避免失败报告回显订单号和用户字段。"""
    require(bool(field), "缺少用于核对的字段")
    try:
        page.get_by_text(str(field), exact=False).first.wait_for(state="visible", timeout=6000)
    except Exception:
        pytest.fail("页面未显示响应中的预期字段", pytrace=False)


def join(left, key, right, other="id"):
    # 一个场地可以对应多场直播，不能用后一条覆盖前一条。
    index = {}
    for row in right:
        if row.get(other) not in (None, "", 0, "0"):
            index.setdefault(str(row[other]), []).append(row)
    pairs = [(row, match) for row in left for match in index.get(str(row.get(key)), ())]
    if not pairs:
        pytest.skip("两页首批数据缺少可关联样本，需预置同一业务记录")
    return pairs


@pytest.mark.parametrize("module", ["直播"])
def test_scenario_live_orders(logged_page, settings, module):
    """按场地关联预约和直播，按直播 ID 核对订单内嵌直播和名称。"""
    page = logged_page
    reservations = read(page, settings, "/reservation", "reservations")
    if not reservations:
        pytest.skip("暂无预约")
    content(page, reservations[0]["store_name"])
    matches = read(page, settings, "/match", "matches")
    for booking, live in join(reservations, "store_id", matches, "stores_id"):
        require(booking["store_name"] == live["store_name"], "同场地预约与直播名称不符")
    content(page, matches[0]["matches_name"])
    orders = read(page, settings, "/order", "recording-order")
    pairs = join(orders, "match_id", matches)
    for order, live in pairs:
        ref = order["match"]
        require(str(ref["id"]) == str(live["id"]) and ref["matches_name"] == live["matches_name"],
                "直播订单关联的直播 ID 或名称不一致")
    content(page, pairs[0][1]["matches_name"])


@pytest.mark.parametrize("module", ["设备"])
def test_scenario_device_chain(logged_page, settings, module):
    """核对球馆、场地、摄像机和数据面板中的场地归属。"""
    page = logged_page
    shops = read(page, settings, "/venue/list", "shops")
    courts = read(page, settings, "/venue/court", "stores")
    for court, shop in join(courts, "shop_id", shops):
        require(court["shop_name"] == shop["name"], "场地的球馆名称错误")
    content(page, courts[0]["stores_name"])
    cameras = read(page, settings, "/device/camera", "devices")
    for camera, court in join(cameras, "store_id", courts):
        require(str(camera["shop_id"]) == str(court["shop_id"]), "设备归属球馆冲突")
    content(page, cameras[0]["device_name"])
    servers = read(page, settings, "/device/server", "servers")
    if servers:
        content(page, servers[0]["server_name"])
    overview = read(page, settings, "/dashboard", "stores/status-overview")
    for card, court in join(overview, "id", courts):
        require(card["stores_name"] == court["stores_name"] and card["shop_name"] == court["shop_name"],
                "数据面板与场地档案不一致")
        for device in card["devices"]:
            if device.get("store_id"):
                require(str(device["store_id"]) == str(court["id"]), "数据面板混入其他场地设备")
        server = card.get("server")
        if isinstance(server, dict) and server.get("id"):
            for row in servers:
                if str(row["id"]) == str(server["id"]):
                    require(server["server_name"] == row["server_name"], "服务器名称不一致")
    content(page, overview[0]["stores_name"])


@pytest.mark.parametrize("module", ["录像"])
def test_scenario_recording_order(logged_page, settings, module):
    """录像 ID、场地、订单实付金额和退款状态核对。"""
    page = logged_page
    videos = read(page, settings, "/recording", "recordings")
    orders = read(page, settings, "/recording/order", "recording-orders")
    for order, video in join(orders, "recording_id", videos):
        require(str(order["store_id"]) == str(video["store_id"])
                and order["recording_name"] == video["recording_name"], "录像订单关联错误")
    for row in orders:
        original, discount, total = [Decimal(str(row[k])) for k in ("original_amount", "discount_amount", "total_amount")]
        require(original - discount == total and total >= 0, "原价、折扣与总额不平")
    first = orders[0]
    for key in ("recording_name", "payment_status_label", "refund_status_label"):
        content(page, first[key])


@pytest.mark.parametrize("module", ["日程与剪辑"])
def test_scenario_clip_tasks(logged_page, settings, module):
    """从录像列表进入剪辑任务，核对任务名称、状态或合法空态。"""
    rp = RecordingPage(logged_page, settings.base_url)
    rp.open()
    tasks = read(logged_page, settings, "", "clip-download/me/tasks", rp.open_clip_tasks)
    drawer = logged_page.locator(".ant-drawer-open").filter(has_text="剪辑任务").last
    rows = drawer.locator("tbody tr.ant-table-row:visible")
    expect(rows).to_have_count(len(tasks))
    if not tasks:
        expect(drawer.get_by_text("暂无数据").first).to_be_visible()
    for i, task in enumerate(tasks):
        expect(rows.nth(i)).to_contain_text(task["recording_name"])
        if task.get("status_label"):
            expect(rows.nth(i)).to_contain_text(task["status_label"])
    rp.close_drawer(drawer)


@pytest.mark.parametrize("module", ["账单"])
def test_scenario_statement(logged_page, settings, module):
    """从凭证列表切换到凭证账单，核对业务类型、流水类型和账单金额精度。"""
    page = logged_page
    vouchers = read(page, settings, "/payment-voucher", "payment-vouchers")
    if vouchers:
        content(page, vouchers[0]["user_name"])
    bills = read(page, settings, "", "payment-vouchers/statement",
                 lambda: page.get_by_text("凭证账单", exact=True).first.click())
    if not bills:
        expect(page.locator(".ant-table-placeholder:visible").first).to_be_visible()
        return
    for key in ("entry_type_label", "business_type_label"):
        content(page, bills[0][key])
    for bill in bills:
        if bill.get("amount") is not None:
            amount = Decimal(str(bill["amount"]))
            require(amount.is_finite() and amount == amount.quantize(Decimal("0.01")), "账单金额精度异常")


@pytest.mark.parametrize("module,path,api,key,empty", [
    ("权限", "/user", "auth/users", "username", "暂无数据"),
    ("权限", "/role", "roles", "roles_name", "暂无数据"),
    ("权限", "/group", "groups", "groups_name", "暂无数据"),
    ("集锦", "/tag-panel", "tag-panels", "tag_panels_name", "暂无标签面板"),
    ("集锦", "/comprehensive-highlights", "highlights", "highlights_name", "暂无集锦"),
    ("账单", "/pricing-rule", "pricing-rules", "rule_name", "暂无数据"),
], ids=["users", "roles", "groups", "panels", "highlights", "pricing"])
def test_scenario_catalog(logged_page, settings, module, path, api, key, empty):
    """核对当前账号可见列表及空态，禁止把接口异常视为空列表。"""
    rows = read(logged_page, settings, path, api)
    if rows:
        content(logged_page, rows[0][key])
    else:
        expect(logged_page.get_by_text(empty, exact=True).first).to_be_visible()

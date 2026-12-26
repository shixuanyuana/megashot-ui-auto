"""合成数据和拦截写请求的前端业务流程。"""
from copy import deepcopy
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

from megashot_ui.offline import BASE_ITEM, ok, recording_payload
from megashot_ui.pages import RecordingPage
from conftest import OFFLINE_MENUS, OFFLINE_USER, _offline_storage_script, default_offline_develop


@pytest.mark.parametrize("module", ["权限"])
def test_scenario_role_switch(browser, settings, module):
    """分别以编辑和只读权限启动独立会话，核对录像、编辑和剪辑入口隔离。"""
    for editor in (True, False):
        user = deepcopy(OFFLINE_USER)
        user["currentUserInfo"].update(id=38 if editor else 39, role="admin" if editor else "viewer")
        if not editor:
            user["permissions"] = ["record:recording:list", "record:recording:query"]
        title = "编辑组录像" if editor else "只读组录像"

        def handle(route):
            path = urlsplit(route.request.url).path
            if path.startswith("/develop/auth/users/"):
                route.fulfill(json=ok(dict(user["currentUserInfo"], rule_tree=user["permissions"],
                                           role_ids=[1 if editor else 2], rule_ids=[])))
            elif path == "/develop/recordings":
                route.fulfill(json=recording_payload([dict(BASE_ITEM, recording_name=title)]))
            else:
                default_offline_develop(route)

        ctx = browser.new_context(ignore_https_errors=True, service_workers="block")
        try:
            ctx.add_init_script(_offline_storage_script(user, OFFLINE_MENUS))
            ctx.route("**/develop/**", handle)
            page = ctx.new_page()
            rp = RecordingPage(page, settings.base_url)
            rp.open()
            expect(rp.card_titles).to_have_text([title])
            rp.cards.first.hover()
            edit = rp.card_quick_actions().locator('[aria-label="编辑"]')
            for control in (edit, page.get_by_text("剪辑任务", exact=True)):
                if editor:
                    expect(control).to_be_visible()
                else:
                    expect(control).to_have_count(0)
        finally:
            ctx.close()


@pytest.mark.parametrize("module", ["集锦"])
def test_scenario_create_highlight(browser, auth_state, settings, module):
    """真实新建集锦表单提交到内存，核对请求内容和刷新后的合成集锦。"""
    ctx = browser.new_context(storage_state=auth_state, service_workers="block", ignore_https_errors=True)
    title = "回归专用模拟集锦"
    writes = []

    def handle(route):
        request = route.request
        path = urlsplit(request.url).path
        if path == "/develop/highlights" and request.method == "POST":
            writes.append(request.post_data_json)
            route.fulfill(json=ok({"highlights_id": 9901}))
        elif request.method not in ("GET", "HEAD"):
            route.abort()
        elif path == "/develop/highlights":
            row = dict(highlights_id=9901, highlights_name=title, videos_count=0, total_duration=0,
                       is_shared="no", is_public="no", viewable_groups=[], groups_ids=[], created_by_name="UI")
            rows = [row] if writes else []
            route.fulfill(json=ok(dict(result=rows, total=len(rows), per_page=20, current_page=1, last_page=1)))
        else:
            route.continue_()

    try:
        ctx.route("**/*", handle)
        page = ctx.new_page()
        page.goto(settings.base_url + "/comprehensive-highlights", wait_until="domcontentloaded")
        page.get_by_text("新建集锦", exact=True).first.click()
        modal = page.locator(".ant-modal:visible").last
        name = modal.get_by_placeholder("请输入集锦名称")
        name.fill(title)
        modal.locator("button.ant-btn-primary").click()
        expect(modal).to_have_count(0)
        expect(page.get_by_text(title, exact=True).first).to_be_visible()
        assert len(writes) == 1 and writes[0]["highlights_name"] == title
        assert "groups_ids" in writes[0]
    finally:
        ctx.close()


@pytest.mark.parametrize("module", ["日程与剪辑"])
def test_scenario_task_filter(offline_page, settings, module):
    """剪辑抽屉输入名称，确认精确传参、命中和二次搜索清空旧行。"""
    page = offline_page
    from urllib.parse import parse_qs
    calls = []

    def serve(route):
        params = parse_qs(urlsplit(route.request.url).query)
        calls.append(params)
        tasks = [dict(id=401, recording_name="决赛录像", status="completed", created_by_name="UI")]
        if "不存在" in params.get("recording_name", []):
            tasks = []
        route.fulfill(json=ok(dict(result=tasks, total=len(tasks), per_page=20, current_page=1, last_page=1)))

    page.route("**/develop/clip-download/me/tasks**", serve)
    rp = RecordingPage(page, settings.base_url)
    rp.open()
    drawer = rp.open_clip_tasks()
    field = drawer.locator("#form_item_recording_name")
    for value in ("决赛录像", "不存在"):
        field.fill(value)
        with page.expect_response(lambda r: urlsplit(r.url).path == "/develop/clip-download/me/tasks"):
            field.press("Enter")
        assert calls[-1].get("recording_name") == [value]
        expect(drawer.locator("tbody tr.ant-table-row")).to_have_count(int(value == "决赛录像"))
    expect(drawer.locator("tr.ant-table-placeholder").get_by_text("暂无数据", exact=True).first).to_be_visible()


@pytest.mark.parametrize("module,path,endpoint,label", [
    ("账单", "/pricing-rule", "pricing-rules", "模拟分时收费"),
    ("集锦", "/tag-panel", "tag-panels", "模拟打点面板"),
], ids=["pricing_nonempty", "panel_nonempty"])
def test_scenario_nonempty_list(logged_page, settings, module, path, endpoint, label):
    """向真实页面提供一条合成收费规则或标签面板，验证非空展示。"""
    page = logged_page
    if endpoint == "tag-panels":
        rows = [dict(tag_panels_id=801, tag_panels_name=label, groups_ids=[], tags=[], layout_type=1)]
        data = rows
    else:
        rows = [dict(id=101, pricing_rule_id=101, rule_name=label, pricing_rule_name=label,
                     name=label, status="draft", status_label="草稿", created_by_name="UI")]
        data = dict(result=rows, total=1, current_page=1, per_page=20, last_page=1)
    page.route("**/develop/" + endpoint + "**", lambda route: route.fulfill(json=ok(data)))
    page.goto(settings.base_url + path, wait_until="domcontentloaded")
    expect(page.get_by_text(label, exact=True).first).to_be_visible(timeout=9000)


@pytest.mark.parametrize("module", ["直播"])
def test_scenario_reservation_preview(browser, settings, auth_state, module):
    """切换预约时长，验证试算的起止时间随之变化，不提交预约。"""
    ctx = browser.new_context(storage_state=auth_state, ignore_https_errors=True, service_workers="block")
    endpoint = "/develop/reservation-orders/price-preview"
    blocked = []

    def protect(route):
        if route.request.method in ("GET", "HEAD"):
            route.continue_()
        else:
            blocked.append(route.request.method)
            route.abort()

    try:
        page = ctx.new_page()
        ctx.route("**/*", protect)
        page.goto(settings.base_url + "/reservation", wait_until="domcontentloaded")
        page.get_by_text("添加预约", exact=True).first.click()
        modal = page.locator(".ant-modal:visible,.ant-drawer-open:visible").last
        modal.locator("#form_item_store_id").click()
        option = page.locator(".ant-select-tree-switcher-noop + .ant-select-tree-node-content-wrapper:visible").first
        option.click(timeout=7000)
        modal.get_by_text("5 分钟后", exact=True).first.click()
        from urllib.parse import parse_qs
        from datetime import datetime
        def preview(r):
            if urlsplit(r.url).path != endpoint:
                return False
            query = parse_qs(urlsplit(r.url).query)
            times = [datetime.fromisoformat(query[k][0]) for k in ("start_time", "end_time")]
            return (times[1] - times[0]).total_seconds() == expected

        durations = []
        for choice, expected in (("1 小时后", 3600), ("2 小时后", 7200)):
            with page.expect_response(preview, timeout=8000) as info:
                modal.get_by_text(choice, exact=True).first.click()
            response = info.value
            assert response.ok and response.json()["code"] in (0, 200)
            args = parse_qs(urlsplit(response.url).query)
            start, end = (datetime.fromisoformat(args[key][0]) for key in ("start_time", "end_time"))
            durations.append((end-start).total_seconds())
        assert durations == [3600, 7200]
        assert not blocked
    finally:
        ctx.close()



@pytest.mark.parametrize("module", ["录像"])
def test_scenario_polling(offline_page, settings, module):
    """开启自动刷新后接收新的卡片状态，关闭后跨过一个刷新周期不再请求。"""
    page = offline_page
    calls = []

    def respond(route):
        calls.append(route.request.method)
        status = "completed" if len(calls) > 1 else "uploading"
        route.fulfill(json=recording_payload([dict(BASE_ITEM, video_status=status)]))

    page.route("**/develop/recordings**", respond)
    rp = RecordingPage(page, settings.base_url)
    rp.open()
    expect(rp.status_badges).to_have_text(["处理中"])
    switch = rp.open_auto_refresh().locator("[role='switch']").first
    switch.click()
    expect(switch).to_have_attribute("aria-checked", "true")
    expect(rp.status_badges).to_have_text(["完成"], timeout=12000)
    switch.click()
    expect(switch).to_have_attribute("aria-checked", "false")
    count = len(calls)
    # 负向断言需要实际观察超过页面默认的 5 秒周期。
    page.wait_for_timeout(5600)
    assert len(calls) == count



@pytest.mark.parametrize("module", ["集锦"])
def test_scenario_detail_tag_unready(offline_page, settings, module):
    """列表进入录像详情，未就绪时禁止打点，切换剪辑页后仍可返回。"""
    page = offline_page
    writes = []
    video = dict(BASE_ITEM, recording_name="模拟决赛")
    endpoint = "/develop/recordings/" + video["id"]
    panel = dict(recording_tag_panels_id=5, tag_panels_id=7, layout_type=1,
                 tag_panels_name="进攻面板", tags=[dict(tags_id=1, position=1, sort=1, sort_order=1,
                                                      tag_index=1, index=1, duration_start=5, duration_end=5)])

    def serve(route):
        path = urlsplit(route.request.url).path
        if route.request.method != "GET":
            writes.append(path)
            route.abort()
        elif path == "/develop/recordings":
            route.fulfill(json=recording_payload([video]))
        elif path == endpoint:
            route.fulfill(json=ok(video))
        elif path == endpoint + "/tag-panels":
            route.fulfill(json=ok([panel]))
        else:
            route.fulfill(json=ok([]))

    page.route("**/develop/recordings**", serve)
    rp = RecordingPage(page, settings.base_url)
    rp.open()
    rp.cards.first.click()
    page.wait_for_url("**/recording/detail/" + video["id"])
    expect(page.get_by_text("模拟决赛", exact=True).first).to_be_visible()
    page.get_by_text("标签", exact=True).first.click()
    page.get_by_text("5秒 / 5秒").first.click()
    expect(page.get_by_text("视频尚未准备完成，无法添加标签", exact=True)).to_be_visible()
    page.get_by_text("视频剪辑", exact=True).first.click()
    expect(page.get_by_text("添加剪辑任务", exact=True)).to_be_visible()
    page.get_by_text("返回", exact=True).first.click()
    expect(rp.card_titles).to_have_text(["模拟决赛"])
    assert writes == []

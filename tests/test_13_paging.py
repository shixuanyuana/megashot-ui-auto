"""真实前端的虚拟滚动和分页。接口返回完全由用例控制。"""
from math import ceil
from urllib.parse import urlsplit, parse_qs

import pytest
from playwright.sync_api import expect

from megashot_ui.offline import BASE_ITEM, recording_payload
from megashot_ui.pages import RecordingPage


@pytest.mark.parametrize("total", [19, 20, 21, 41])
def test_scenario_virtual_pages(offline_page, settings, total):
    """逐屏收集卡片，检查末页、顺序、漏项、重复和筛选回第一页。"""
    page = offline_page
    titles = [f"场次-{i:04d}" for i in range(total)]
    requests = []

    def serve(route):
        query = parse_qs(urlsplit(route.request.url).query)
        num = int(query["page_num"][0])
        size = int(query["page_size"][0])
        name = query.get("recording_name", [""])[0]
        requests.append((num, size, name))
        items = [dict(BASE_ITEM, id=str(i+100), recording_name=t)
                 for i, t in enumerate(titles) if name in t]
        data = recording_payload(items[(num-1)*size:num*size], len(items))
        data["data"].update(current_page=num, last_page=ceil(len(items)/size))
        route.fulfill(json=data)

    page.route("**/develop/recordings**", serve)
    rp = RecordingPage(page, settings.base_url)
    rp.open()
    scroll = page.locator(".recording-list-scroll")
    expect(rp.card_titles.first).to_have_text(titles[0])
    seen = []
    for _ in range(total):
        visible = rp.card_titles.all_inner_texts()
        assert visible
        start = titles.index(visible[0])
        assert visible == titles[start:start+len(visible)]
        assert start <= len(seen), "滚动出现断层"
        seen.extend(visible[len(seen)-start:])
        if seen == titles:
            break
        scroll.evaluate("el => el.scrollBy(0, el.clientHeight * 0.55)")
        page.evaluate("() => new Promise(done => requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))")
    assert seen == titles
    assert requests == [(i, 20, "") for i in range(1, ceil(total/20)+1)]
    rp.search_name(titles[0])
    expect(rp.card_titles).to_have_text([titles[0]])
    assert requests[-1] == (1, 20, titles[0])

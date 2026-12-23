"""对真实测试环境做一次点击巡检，保存关键页面截图并生成画廊页。

所有步骤使用显式可见性/状态等待（不依赖固定延迟或全站网络空闲），
产物写入当前批次的独立目录（artifacts/runs/<run_id>/tour/），不再清空历史批次。
"""
from __future__ import annotations

import random
import re
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from .pages import LoginPage, RecordingPage, ShellPage, verify_route_content


def _shot(page, out_dir: Path, name: str) -> None:
    page.screenshot(path=str(out_dir / name), full_page=False, animations="disabled")


def run_tour(
    base_url: str,
    out_dir: Path,
    headed: bool = False,
    credentials: dict[str, str] | None = None,
    channel: str = "msedge",
) -> list[tuple[str, str]]:
    if not credentials:
        raise SystemExit("点击巡检需要测试环境账号密码：--username/--password 或 MEGASHOT_USERNAME / MEGASHOT_PASSWORD")

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    steps: list[tuple[str, str]] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(channel=channel, headless=not headed, args=["--ignore-certificate-errors"])
        ctx = browser.new_context(viewport={"width": 1600, "height": 950}, ignore_https_errors=True, locale="zh-CN")
        page = ctx.new_page()
        page.set_default_timeout(15000)
        try:
            # 1. 登录页
            login = LoginPage(page, base_url).open()
            _shot(page, out_dir, "01_login.png")
            steps.append(("01_login.png", "登录页：账号、密码与登录按钮"))

            # 2. 登录后进入直播预约首页
            login.login(credentials["username"], credentials["password"])
            page.wait_for_url(re.compile(r"^(?!.*?/login).*$"), timeout=20000)
            shell = ShellPage(page, base_url)
            shell.wait_ready(timeout=20000)
            shell.goto("/reservation")
            verify_route_content(page, "直播预约", "/reservation")
            _shot(page, out_dir, "02_reservation_home.png")
            steps.append(("02_reservation_home.png", "登录后进入直播预约页，左侧完整菜单"))

            # 3. 录像列表默认页
            rp = RecordingPage(page, base_url)
            data = rp.open()
            items = data["items"]
            _shot(page, out_dir, "03_recording_list.png")
            steps.append(("03_recording_list.png", f"录像列表默认页：{len(items)} 条录像卡片"))

            # 4. 按名称筛选
            status_text = rp.status_badges.first.inner_text().strip() if items else ""
            if items:
                target = str(items[0]["recording_name"])
                result = rp.search_name(target)
                assert result["items"], f"按名称 {target!r} 筛选结果为空"
                expect(rp.card_by_title(target)).to_be_visible(timeout=15000)
                _shot(page, out_dir, "04_filter_by_name.png")
                steps.append(("04_filter_by_name.png", f"按录像名称筛选：{target}"))
                clear_result = rp.clear_filters()
                expect(rp.cards).to_have_count(min(len(clear_result["items"]), 20), timeout=15000)

                # 5. 按状态筛选
                if status_text in ("未开始", "录制中", "处理中", "完成", "已取消", "失败"):
                    status_result = rp.select_status(status_text)
                    expect(rp.status_badges.first).to_have_text(status_text, timeout=15000)
                    if status_result["items"]:
                        expect(rp.cards).to_have_count(min(len(status_result["items"]), 20), timeout=15000)
                    else:
                        expect(rp.empty_state).to_be_visible(timeout=10000)
                    _shot(page, out_dir, "05_filter_by_status.png")
                    steps.append(("05_filter_by_status.png", f"按录像状态筛选：{status_text}"))
                    all_result = rp.select_status("全部")
                    expect(rp.cards).to_have_count(min(len(all_result["items"]), 20), timeout=15000)

            # 6. 空结果
            rp.search_name(f"UI自动化不存在_{random.randint(100000, 999999)}")
            expect(rp.empty_state).to_be_visible(timeout=10000)
            _shot(page, out_dir, "06_empty_state.png")
            steps.append(("06_empty_state.png", "按不存在的名称筛选时的空态“暂无录像数据”"))
            if items:
                clear_result = rp.clear_filters()
                expect(rp.cards).to_have_count(min(len(clear_result["items"]), 20), timeout=15000)

            # 7. 收起筛选
            rp.collapse_filters()
            _shot(page, out_dir, "07_filters_collapsed.png")
            steps.append(("07_filters_collapsed.png", "筛选区收起后只保留第一行条件"))
            rp.expand_filters()

            # 8. 日程表（月 / 周）
            rp.switch_to_schedule()
            expect(page.locator(".fc .fc-dayGridMonth-view").first).to_be_visible(timeout=15000)
            _shot(page, out_dir, "08_schedule_month.png")
            steps.append(("08_schedule_month.png", "日程表视图：月历"))
            fc = page.locator(".fc").first
            fc.locator(".fc-timeGridWeek-button").click()
            expect(fc.locator(".fc-timeGridWeek-view").first).to_be_visible(timeout=15000)
            _shot(page, out_dir, "09_schedule_week.png")
            steps.append(("09_schedule_week.png", "日程表视图：周视图"))
            fc.locator(".fc-dayGridMonth-button").click()
            expect(fc.locator(".fc-dayGridMonth-view").first).to_be_visible(timeout=15000)
            rp.switch_to_list()

            # 9. 剪辑任务抽屉
            drawer = rp.open_clip_tasks()
            _shot(page, out_dir, "10_clip_tasks_drawer.png")
            steps.append(("10_clip_tasks_drawer.png", "剪辑任务右侧抽屉：筛选条件、状态选项与任务表格"))
            rp.close_drawer(drawer)

            # 10. 自动刷新弹层
            rp.open_auto_refresh()
            _shot(page, out_dir, "11_auto_refresh.png")
            steps.append(("11_auto_refresh.png", "自动刷新弹层：开关与间隔选择"))
            rp.auto_refresh_button.click()
            expect(rp.refresh_popover).to_be_hidden(timeout=8000)

            # 11. 卡片悬浮快捷操作与更多菜单
            if items:
                menu = rp.open_card_more(0)
                expect(menu).to_be_visible()
                _shot(page, out_dir, "12_card_more_menu.png")
                steps.append(("12_card_more_menu.png", "鼠标悬浮卡片：编辑按钮与更多菜单（设为热门 / 删除）"))
                rp.click_blank()
                expect(menu).to_be_hidden(timeout=5000)

            # 12. 账号菜单
            pop = rp.open_user_menu()
            expect(pop).to_contain_text("退出登录")
            _shot(page, out_dir, "13_user_menu.png")
            steps.append(("13_user_menu.png", "右上角账号菜单：当前账号、个人中心、退出登录"))
            rp.click_blank()
            expect(pop).to_be_hidden(timeout=5000)

            # 13. 其他菜单页面
            rp.open_menu("球馆列表", "/venue/list", "场馆管理")
            verify_route_content(page, "球馆列表", "/venue/list")
            _shot(page, out_dir, "14_venue_list.png")
            steps.append(("14_venue_list.png", "侧边栏切换：球馆列表页"))
        finally:
            ctx.close()
            browser.close()

    lines = [f"生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}", f"被测站点：{base_url}", ""]
    lines += [f"{name}  {note}" for name, note in steps]
    (out_dir / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _write_gallery(out_dir, steps, base_url)
    return steps


def _write_gallery(out_dir: Path, steps: list[tuple[str, str]], base_url: str) -> None:
    cards = "\n".join(
        f'<figure class="shot"><img src="{name}" alt="{note}" loading="lazy"><figcaption><b>{name}</b><span>{note}</span></figcaption></figure>'
        for name, note in steps
    )
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>点击巡检截图 - 赛事云导播平台</title>
<style>
  :root {{ color-scheme: light; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: "Microsoft YaHei", "PingFang SC", system-ui, sans-serif; background: #f3f6fb; color: #1e2a3a; }}
  header {{ padding: 26px 32px 18px; background: #fff; border-bottom: 1px solid #e6edf6; }}
  header h1 {{ margin: 0 0 6px; font-size: 22px; }}
  header p {{ margin: 0; color: #5b6b80; font-size: 13px; }}
  main {{ padding: 24px 32px 40px; display: grid; grid-template-columns: repeat(auto-fill, minmax(460px, 1fr)); gap: 18px; }}
  .shot {{ margin: 0; background: #fff; border: 1px solid #e3ebf5; border-radius: 12px; overflow: hidden; box-shadow: 0 2px 10px rgba(30,60,110,.05); }}
  .shot img {{ display: block; width: 100%; height: auto; cursor: zoom-in; }}
  .shot figcaption {{ padding: 10px 14px 12px; display: flex; flex-direction: column; gap: 3px; font-size: 13px; }}
  .shot b {{ color: #1b4f9c; font-weight: 600; }}
  .shot span {{ color: #5b6b80; }}
  .lightbox {{ position: fixed; inset: 0; background: rgba(8,16,30,.86); display: none; align-items: center; justify-content: center; padding: 24px; z-index: 50; }}
  .lightbox.open {{ display: flex; }}
  .lightbox img {{ max-width: 96vw; max-height: 92vh; border-radius: 8px; box-shadow: 0 10px 40px rgba(0,0,0,.5); }}
</style>
</head>
<body>
<header>
  <h1>点击巡检截图 · 赛事云导播平台</h1>
  <p>被测站点：{base_url} ｜ 截图数量：{len(steps)} ｜ 生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}</p>
</header>
<main>
{cards}
</main>
<div class="lightbox" id="lightbox"><img id="lbImg" alt=""></div>
<script>
  const lb = document.getElementById('lightbox'), lbImg = document.getElementById('lbImg');
  document.querySelectorAll('.shot img').forEach(img => img.addEventListener('click', () => {{ lbImg.src = img.src; lb.classList.add('open'); }}));
  lb.addEventListener('click', () => lb.classList.remove('open'));
  document.addEventListener('keydown', e => {{ if (e.key === 'Escape') lb.classList.remove('open'); }});
</script>
</body>
</html>
"""
    (out_dir / "index.html").write_text(html, encoding="utf-8")

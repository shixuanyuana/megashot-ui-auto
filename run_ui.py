"""赛事云导播平台 UI 自动化入口。

用法：
  python run_ui.py --username 账号 --password 密码        # 运行全部 UI 用例并生成测试报告与看板
  python run_ui.py --username 账号 --password 密码 --headed   # 显示浏览器窗口观察点击过程
  python run_ui.py --username 账号 --password 密码 --tour     # 点击巡检并生成页面截图
  python run_ui.py -k recording                              # 只跑名称包含关键字的用例
  python run_ui.py --base-url https://z.megashot.cn:9022     # 指定被测站点

账号密码也可通过环境变量 MEGASHOT_USERNAME / MEGASHOT_PASSWORD 提供，不会写入任何文件。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from megashot_ui.config import (  # noqa: E402
    DEFAULT_BASE_URL,
    ENV_BASE_URL,
    ENV_PASSWORD,
    ENV_RUN_MODE,
    ENV_USERNAME,
    REPORT_HTML,
    RESULTS_JSON,
    TOUR_DIR,
    ensure_dirs,
    env_credentials,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="赛事云导播平台 UI 自动化（Playwright + pytest）")
    parser.add_argument("--username", help="测试环境账号（也可用环境变量 MEGASHOT_USERNAME）")
    parser.add_argument("--password", help="测试环境密码（也可用环境变量 MEGASHOT_PASSWORD）")
    parser.add_argument("--headed", action="store_true", help="显示浏览器窗口")
    parser.add_argument("--slow-mo", type=int, default=0, help="每步操作放慢的毫秒数")
    parser.add_argument("--tour", action="store_true", help="执行点击巡检并保存关键页面截图")
    parser.add_argument("--base-url", default=os.environ.get(ENV_BASE_URL, DEFAULT_BASE_URL), help="被测站点地址")
    parser.add_argument("-k", "--keyword", help="只运行名称匹配的 pytest 用例")
    return parser


def _apply_env(args: argparse.Namespace) -> None:
    if args.username:
        os.environ[ENV_USERNAME] = args.username.strip()
    if args.password:
        os.environ[ENV_PASSWORD] = args.password
    if args.base_url:
        os.environ[ENV_BASE_URL] = args.base_url.strip().rstrip("/")


def _print_summary() -> None:
    if not RESULTS_JSON.is_file():
        return
    try:
        data = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    totals = data.get("totals", {})
    print(
        "[UI] 汇总："
        f"共 {totals.get('total', 0)} 条，"
        f"通过 {totals.get('passed', 0)}，"
        f"失败/异常 {totals.get('failed_total', 0)}，"
        f"跳过 {totals.get('skipped', 0)}，"
        f"通过率 {totals.get('pass_rate', 0)}%，"
        f"耗时 {data.get('duration', 0)} 秒"
    )
    if REPORT_HTML.is_file():
        print(f"[UI] 测试报告：{REPORT_HTML}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    ensure_dirs()
    _apply_env(args)

    if args.tour:
        from megashot_ui.tour import run_tour

        credentials = env_credentials()
        if not credentials:
            print("[UI] 点击巡检需要测试环境账号密码：--username/--password 或 MEGASHOT_USERNAME / MEGASHOT_PASSWORD")
            return 2
        out_dir = TOUR_DIR
        print(f"[UI] 开始点击巡检：{os.environ.get(ENV_BASE_URL, DEFAULT_BASE_URL)}", flush=True)
        steps = run_tour(
            os.environ.get(ENV_BASE_URL, DEFAULT_BASE_URL).rstrip("/"),
            out_dir,
            headed=args.headed,
            credentials=credentials,
        )
        print(f"[UI] 点击巡检完成，共 {len(steps)} 张截图：{out_dir}", flush=True)
        for name, note in steps:
            print(f"  - {name}  {note}")
        from megashot_ui.dashboard import build_dashboard

        build_dashboard()
        print(f"[UI] 巡检画廊：{out_dir / 'index.html'}")
        return 0

    os.environ[ENV_RUN_MODE] = "suite"
    pytest_args = ["tests", "-p", "no:cacheprovider"]
    if args.headed:
        pytest_args.append("--headed")
    if args.slow_mo:
        pytest_args += ["--slow-mo", str(args.slow_mo)]
    if args.keyword:
        pytest_args += ["-k", args.keyword]

    import pytest

    print("[UI] 执行 pytest：" + " ".join(pytest_args))
    code = int(pytest.main(pytest_args))
    _print_summary()
    from megashot_ui.dashboard import build_dashboard

    build_dashboard()
    print(f"[UI] 看板页面：{ROOT / 'artifacts' / 'dashboard' / 'index.html'}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())

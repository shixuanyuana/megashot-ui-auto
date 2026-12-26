"""赛事云导播平台 UI 自动化入口。

用法：
  python run_ui.py --username 账号 --password 密码          # 完整回归（全部用例）
  python run_ui.py --username 账号 --password 密码 --smoke  # 冒烟回归（标记 smoke 的用例）
  python run_ui.py --public-only                            # 只跑公开登录页检查（无需账号）
  python run_ui.py --username 账号 --password 密码 --tour   # 点击巡检并生成页面截图
  python run_ui.py --username 账号 --password 密码 --headed # 显示浏览器窗口观察点击过程
  python run_ui.py --username 账号 --password 密码 -k recording  # 只跑名称匹配的用例

账号密码也可通过环境变量 MEGASHOT_USERNAME / MEGASHOT_PASSWORD 提供，不会写入任何文件。
每次运行生成唯一 run_id，结果、报告与截图归档到 artifacts/runs/<run_id>/。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from megashot_ui.config import (  # noqa: E402
    DEFAULT_BASE_URL,
    ENV_BASE_URL,
    ENV_PASSWORD,
    ENV_RUN_MODE,
    ENV_SELECTION,
    ENV_USERNAME,
    KIND_SUITE,
    KIND_TOUR,
    Settings,
    ensure_dirs,
    env_credentials,
    suite_dir,
    tour_dir,
)
from megashot_ui.evidence import redact, register_sensitive  # noqa: E402
from megashot_ui.runs import (  # noqa: E402
    create_run,
    finalize_suite_manifest,
    finalize_tour_manifest,
    manifest_path,
    set_run_env,
    update_run,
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
    parser.add_argument("--smoke", action="store_true", help="只运行标记为 smoke 的冒烟用例")
    parser.add_argument("--public-only", action="store_true", help="只运行无需测试账号的公开登录页检查")
    return parser


def _apply_env(args: argparse.Namespace) -> None:
    if args.username:
        os.environ[ENV_USERNAME] = args.username.strip()
    if args.password:
        os.environ[ENV_PASSWORD] = args.password
    if args.base_url:
        os.environ[ENV_BASE_URL] = args.base_url.strip().rstrip("/")
    creds = env_credentials()
    if creds:
        register_sensitive(creds.get("username"), creds.get("password"))


def _load_manifest(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _build_dashboard() -> None:
    try:
        from megashot_ui.dashboard import build_dashboard

        build_dashboard()
    except Exception as exc:  # noqa: BLE001
        print(f"[UI] 看板生成失败：{type(exc).__name__}: {exc}", file=sys.stderr, flush=True)


def _print_suite_summary(manifest: dict[str, Any], results_path: Path, report_path: Path) -> None:
    verdict = manifest.get("verdict") or {}
    totals = manifest.get("totals") or {}
    print(
        f"[UI] 批次 {manifest.get('run_id')} | 结论：{verdict.get('label', manifest.get('status_label', '-'))}"
        f"（{verdict.get('detail', '')}）"
    )
    if totals:
        print(
            f"[UI] 已执行 {totals.get('executed', 0)} / 选中 {totals.get('selected', 0)}"
            f"（未选中 {totals.get('unselected', 0)}）| 通过 {totals.get('passed', 0)}"
            f" 失败 {totals.get('failed', 0)} 异常 {totals.get('error', 0)} 跳过 {totals.get('skipped', 0)}"
            f" | 已执行用例通过率 {totals.get('pass_rate', 0)}%"
        )
    duration = manifest.get("duration")
    if duration is not None:
        print(f"[UI] 耗时 {duration} 秒 | 批次记录：{manifest_path(str(manifest['run_id']))}")
    if manifest.get("error"):
        print(f"[UI] 异常说明：{manifest['error']}")
    if report_path.is_file():
        print(f"[UI] 测试报告：{report_path}")
    if results_path.is_file():
        print(f"[UI] 结果文件：{results_path}")


def _suite_exit_code(status: str) -> int:
    if status in ("all_passed", "subset_passed"):
        return 0
    if status == "no_tests":
        return 5
    if status == "interrupted":
        return 130
    if status in ("write_failed", "error", "collection_error"):
        return 3
    if status == "failed":
        return 1
    # 部分跳过 / 全部跳过：不视为通过，返回非零让上层感知
    return 1


def _run_suite(args: argparse.Namespace) -> int:
    base_url = Settings.from_env().base_url
    creds = env_credentials()
    if not creds and not args.public_only:
        print(
            "[UI] 缺少测试环境账号密码：请提供 --username/--password 或环境变量 MEGASHOT_USERNAME / MEGASHOT_PASSWORD；"
            "仅验证公开登录页请使用 --public-only",
            file=sys.stderr,
            flush=True,
        )
        return 2

    marker_parts: list[str] = []
    if args.smoke:
        marker_parts.append("smoke")
    if args.public_only:
        marker_parts.append("not login_required")
    marker_expr = " and ".join(marker_parts)
    selection: dict[str, Any] = {
        "mode": "suite",
        "keyword": args.keyword or "",
        "smoke": bool(args.smoke),
        "public_only": bool(args.public_only),
        "markers": marker_expr,
        "source": "run_ui",
    }
    selected = os.getenv("MEGASHOT_SCENARIO")
    if selected:
        selection.update(json.loads(selected))
    manifest = create_run(KIND_SUITE, base_url, selection=selection)
    run_id = str(manifest["run_id"])
    suite_path = suite_dir(run_id)
    suite_path.mkdir(parents=True, exist_ok=True)
    manifest["run_dir"] = str(suite_path)
    set_run_env(manifest, suite_path)
    os.environ[ENV_RUN_MODE] = "suite"
    os.environ[ENV_SELECTION] = json.dumps(selection, ensure_ascii=False)

    report_path = suite_path / "report.html"
    results_path = suite_path / "results.json"
    pytest_args = [
        "tests",
        "-p",
        "no:cacheprovider",
        f"--html={report_path}",
        "--self-contained-html",
    ]
    if marker_expr:
        pytest_args += ["-m", marker_expr]
    if args.keyword:
        pytest_args += ["-k", args.keyword]
    if args.headed:
        pytest_args.append("--headed")
    if args.slow_mo:
        pytest_args += ["--slow-mo", str(args.slow_mo)]

    import pytest

    print(f"[UI] 批次 {run_id} | 被测站点：{base_url} | 模式：{'冒烟' if args.smoke else ('公开检查' if args.public_only else ('关键字筛选' if args.keyword else ('场景选择' if selected else '完整回归')))}")
    print("[UI] 执行 pytest：" + " ".join(pytest_args), flush=True)
    exit_from_pytest = 0
    try:
        exit_from_pytest = int(pytest.main(pytest_args))
    except KeyboardInterrupt:
        exit_from_pytest = 130
    manifest_file = manifest_path(run_id)
    manifest = _load_manifest(manifest_file) or manifest
    if manifest.get("status") == "running":
        # pytest 未走到 sessionfinish（例如外部中断）：按中断补齐批次状态
        interrupted = exit_from_pytest in (2, 130)
        totals = manifest.get("totals") or {}
        manifest = finalize_suite_manifest(
            manifest,
            selected=int(totals.get("selected") or 0),
            unselected=int(totals.get("unselected") or 0),
            passed=int(totals.get("passed") or 0),
            failed=int(totals.get("failed") or 0),
            error=int(totals.get("error") or 0),
            skipped=int(totals.get("skipped") or 0),
            pending=max(0, int(totals.get("selected") or 0) - int(totals.get("executed") or 0)),
            exit_code=130 if interrupted else exit_from_pytest,
        )
        if not interrupted:
            manifest = update_run(
                manifest,
                status="error",
                error=manifest.get("error") or f"pytest 异常结束（退出码 {exit_from_pytest}）",
            )

    _print_suite_summary(manifest, results_path, report_path)
    _build_dashboard()
    print(f"[UI] 看板页面：{ROOT / 'artifacts' / 'dashboard' / 'index.html'}")

    status = str(manifest.get("status") or "error")
    return _suite_exit_code(status)


def _run_tour(args: argparse.Namespace) -> int:
    base_url = Settings.from_env().base_url
    creds = env_credentials()
    if not creds:
        print(
            "[UI] 点击巡检需要测试环境账号密码：--username/--password 或 MEGASHOT_USERNAME / MEGASHOT_PASSWORD",
            file=sys.stderr,
            flush=True,
        )
        return 2
    selection = {"mode": "tour", "headed": bool(args.headed), "source": "run_ui"}
    manifest = create_run(KIND_TOUR, base_url, selection=selection)
    run_id = str(manifest["run_id"])
    out_dir = tour_dir(run_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    set_run_env(manifest)
    os.environ[ENV_RUN_MODE] = "tour"
    manifest = update_run(manifest, run_dir=str(out_dir))
    print(f"[UI] 批次 {run_id} | 开始点击巡检：{base_url} | 输出：{out_dir}", flush=True)
    code = 0
    try:
        from megashot_ui.tour import run_tour

        steps = run_tour(base_url, out_dir, headed=args.headed, credentials=creds)
        manifest = finalize_tour_manifest(manifest, steps=len(steps), exit_code=0)
        print(f"[UI] 点击巡检完成：{manifest['verdict']['label']}，共 {len(steps)} 张截图：{out_dir}", flush=True)
        for name, note in steps:
            print(f"  - {name}  {note}")
        print(f"[UI] 巡检画廊：{out_dir / 'index.html'}")
        code = 0
    except KeyboardInterrupt:
        manifest = finalize_tour_manifest(manifest, interrupted=True, error="用户中断（KeyboardInterrupt）", exit_code=130)
        print("[UI] 点击巡检被中断，本次批次标记为“巡检中断”，历史成功批次仍可在看板查看。", file=sys.stderr, flush=True)
        code = 130
    except SystemExit as exc:
        message = redact(str(exc))
        manifest = finalize_tour_manifest(manifest, failed=True, error=message, exit_code=1)
        print(f"[UI] 点击巡检失败：{message}", file=sys.stderr, flush=True)
        code = 1
    except Exception as exc:  # noqa: BLE001
        message = redact(f"{type(exc).__name__}: {exc}")[:800]
        manifest = finalize_tour_manifest(manifest, failed=True, error=message, exit_code=1)
        print(f"[UI] 点击巡检失败：{message}", file=sys.stderr, flush=True)
        code = 1
    _build_dashboard()
    print(f"[UI] 批次 {run_id} | 结论：{manifest['verdict']['label']} | 看板：{ROOT / 'artifacts' / 'dashboard' / 'index.html'}")
    return code


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    ensure_dirs()
    _apply_env(args)
    if args.tour:
        return _run_tour(args)
    return _run_suite(args)


if __name__ == "__main__":
    raise SystemExit(main())

"""测试看板生成：按运行批次展示最新与历史结果、pytest-html 报告和巡检截图。"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .config import (
    ARTIFACTS,
    DASHBOARD_HTML,
    DASHBOARD_DIR,
    KIND_SUITE,
    KIND_TOUR,
    Settings,
    ensure_dirs,
)
from .runs import load_manifests
from .verdict import STATUS_LABELS, status_tone

TEMPLATE = Path(__file__).resolve().parent / "dashboard_template.html"

# 这些状态下本次运行没有可用结果，需要回退展示历史成功批次
BAD_STATUSES = {"failed", "error", "interrupted", "write_failed", "collection_error", "no_tests"}
SUCCESS_STATUSES = {"all_passed", "subset_passed"}


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _parse_tour_notes(out_dir: Path) -> dict[str, str]:
    notes: dict[str, str] = {}
    summary = out_dir / "summary.txt"
    if not summary.is_file():
        return notes
    try:
        lines = summary.read_text(encoding="utf-8").splitlines()
    except OSError:
        return notes
    for line in lines:
        stripped = line.strip()
        idx = stripped.find(".png")
        if idx < 0:
            continue
        name = stripped[: idx + 4].strip()
        note = stripped[idx + 4 :].strip()
        if name:
            notes[name] = note
    return notes


def _tour_items(run_id: str) -> list[dict[str, str]]:
    out_dir = ARTIFACTS / "runs" / run_id / KIND_TOUR
    if not out_dir.is_dir():
        return []
    notes = _parse_tour_notes(out_dir)
    items = []
    for png in sorted(out_dir.glob("*.png")):
        items.append({"name": png.name, "note": notes.get(png.name, ""), "src": f"../runs/{run_id}/tour/{png.name}"})
    return items


def hydrate_suite(m: dict[str, Any]) -> dict[str, Any]:
    run_id = str(m.get("run_id"))
    suite_path = ARTIFACTS / "runs" / run_id / KIND_SUITE
    report_file = suite_path / "report.html"
    results_file = suite_path / "results.json"
    results = _read_json(results_file)
    data: dict[str, Any] = {
        "run_id": run_id,
        "kind": KIND_SUITE,
        "kind_label": "自动化用例",
        "status": m.get("status", "running"),
        "status_label": m.get("status_label") or STATUS_LABELS.get(str(m.get("status")), "未知"),
        "tone": m.get("tone") or status_tone(str(m.get("status"))),
        "verdict": m.get("verdict") or {},
        "started_at": m.get("started_at", ""),
        "finished_at": m.get("finished_at", ""),
        "duration": m.get("duration"),
        "base_url": m.get("base_url", ""),
        "exit_code": m.get("exit_code"),
        "selection": m.get("selection") or {},
        "error": m.get("error", ""),
        "totals": m.get("totals") or {},
        "tests": [],
        "report_exists": report_file.is_file(),
        "report_rel": f"../runs/{run_id}/suite/report.html" if report_file.is_file() else "",
        "results_exists": results_file.is_file(),
        "historical": False,
        "note": "",
    }
    if results:
        data["tests"] = results.get("tests") or []
        if results.get("totals"):
            data["totals"] = results["totals"]
        if not data["verdict"] and results.get("verdict"):
            data["verdict"] = results["verdict"]
        if not data["finished_at"]:
            data["finished_at"] = results.get("finished_at", "")
        if data["duration"] is None:
            data["duration"] = results.get("duration")
    return data


def hydrate_tour(m: dict[str, Any]) -> dict[str, Any]:
    run_id = str(m.get("run_id"))
    tour_path = ARTIFACTS / "runs" / run_id / KIND_TOUR
    gallery = tour_path / "index.html"
    items = _tour_items(run_id)
    data: dict[str, Any] = {
        "run_id": run_id,
        "kind": KIND_TOUR,
        "kind_label": "点击巡检",
        "status": m.get("status", "running"),
        "status_label": m.get("status_label") or STATUS_LABELS.get(str(m.get("status")), "未知"),
        "tone": m.get("tone") or status_tone(str(m.get("status"))),
        "verdict": m.get("verdict") or {},
        "started_at": m.get("started_at", ""),
        "finished_at": m.get("finished_at", ""),
        "duration": m.get("duration"),
        "base_url": m.get("base_url", ""),
        "exit_code": m.get("exit_code"),
        "selection": m.get("selection") or {},
        "error": m.get("error", ""),
        "items": items,
        "gallery_rel": f"../runs/{run_id}/tour/index.html" if gallery.is_file() else "",
        "historical": False,
        "note": "",
    }
    return data


def _pick_display(latest: dict[str, Any], successes: list[dict[str, Any]], kind: str) -> dict[str, Any] | None:
    # 部分跳过/全部跳过/正常结束等都属于本次可用结果，直接展示本次
    if latest["status"] not in BAD_STATUSES:
        return latest
    # 本次失败/中断/未写入：回退到最近一次成功批次，并明确标注为历史批次
    fallback = next((b for b in successes if b["run_id"] != latest["run_id"]), None)
    if fallback is None:
        return None
    display = dict(fallback)
    display["historical"] = True
    display["note"] = (
        f"本次运行为「{latest['status_label']}」，下方展示的是历史成功批次 {fallback['run_id']}"
        f"（{fallback.get('finished_at') or fallback.get('started_at')}）的结果，非本次结果。"
    )
    return display


def collect_dashboard_data() -> dict[str, Any]:
    manifests = load_manifests()
    suites = [hydrate_suite(m) for m in manifests if m.get("kind") == KIND_SUITE]
    tours = [hydrate_tour(m) for m in manifests if m.get("kind") == KIND_TOUR]

    latest_suite = suites[0] if suites else None
    latest_tour = tours[0] if tours else None

    suite_successes = [b for b in suites if b["status"] in SUCCESS_STATUSES and b.get("report_exists")]
    tour_successes = [b for b in tours if b["status"] == "completed"]

    suite_display = _pick_display(latest_suite, suite_successes, KIND_SUITE) if latest_suite else None
    tour_display = _pick_display(latest_tour, tour_successes, KIND_TOUR) if latest_tour else None

    history = []
    for m in manifests[:40]:
        kind = m.get("kind")
        run_id = str(m.get("run_id"))
        if kind == KIND_SUITE:
            report_rel = f"../runs/{run_id}/suite/report.html" if (ARTIFACTS / "runs" / run_id / "suite" / "report.html").is_file() else ""
            gallery_rel = ""
        else:
            report_rel = ""
            gallery_rel = f"../runs/{run_id}/tour/index.html" if (ARTIFACTS / "runs" / run_id / "tour" / "index.html").is_file() else ""
        history.append(
            {
                "run_id": run_id,
                "kind": kind,
                "kind_label": m.get("kind_label") or ("自动化用例" if kind == KIND_SUITE else "点击巡检"),
                "status": m.get("status", ""),
                "status_label": m.get("status_label") or "",
                "tone": m.get("tone") or status_tone(str(m.get("status"))),
                "verdict_label": (m.get("verdict") or {}).get("label", ""),
                "verdict_detail": (m.get("verdict") or {}).get("detail", ""),
                "started_at": m.get("started_at", ""),
                "finished_at": m.get("finished_at", ""),
                "duration": m.get("duration"),
                "base_url": m.get("base_url", ""),
                "error": m.get("error", ""),
                "report_rel": report_rel,
                "gallery_rel": gallery_rel,
            }
        )

    return {
        "meta": {
            "app": "赛事云导播平台",
            "base_url": Settings.from_env().base_url,
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        },
        "suite": {"latest": latest_suite, "display": suite_display},
        "tour": {"latest": latest_tour, "display": tour_display},
        "history": history,
    }


def build_dashboard() -> Path:
    ensure_dirs()
    from .scenarios import catalog
    data = collect_dashboard_data()
    data["catalog"] = catalog()
    template = TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = template.replace("__DATA_JSON__", payload, 1)
    DASHBOARD_HTML.write_text(html, encoding="utf-8")
    return DASHBOARD_HTML


if __name__ == "__main__":
    print(build_dashboard())

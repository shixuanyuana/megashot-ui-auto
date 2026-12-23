"""测试看板生成：汇总运行结果、pytest-html 报告与巡检截图，输出单文件 HTML。"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .config import (
    DASHBOARD_HTML,
    REPORT_HTML,
    RESULTS_JSON,
    TOUR_DIR,
    Settings,
    ensure_dirs,
)

TEMPLATE = Path(__file__).resolve().parent / "dashboard_template.html"


def _mtime_text(path: Path) -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(path.stat().st_mtime))
    except OSError:
        return ""


def collect_dashboard_data() -> dict[str, Any]:
    run: dict[str, Any] | None = None
    if RESULTS_JSON.is_file():
        try:
            run = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            run = None

    notes: dict[str, str] = {}
    summary = TOUR_DIR / "summary.txt"
    if summary.is_file():
        for line in summary.read_text(encoding="utf-8").splitlines():
            if line.strip().endswith(".png") or ".png" in line:
                for part in line.split("  "):
                    part = part.strip()
                    if part.endswith(".png"):
                        notes[part] = line.replace(part, "", 1).strip()
                        break

    tour_items: list[dict[str, str]] = []
    if TOUR_DIR.is_dir():
        for png in sorted(TOUR_DIR.glob("*.png")):
            tour_items.append({"name": png.name, "note": notes.get(png.name, "")})

    report = {
        "exists": REPORT_HTML.is_file(),
        "time": _mtime_text(REPORT_HTML) if REPORT_HTML.is_file() else "",
    }
    return {
        "run": run,
        "report": report,
        "tour": {"items": tour_items, "time": _mtime_text(TOUR_DIR)},
        "meta": {
            "app": "赛事云导播平台",
            "base_url": Settings.from_env().base_url,
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        },
    }


def build_dashboard() -> Path:
    ensure_dirs()
    data = collect_dashboard_data()
    template = TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = template.replace("__DATA_JSON__", payload, 1)
    DASHBOARD_HTML.write_text(html, encoding="utf-8")
    return DASHBOARD_HTML


if __name__ == "__main__":
    print(build_dashboard())

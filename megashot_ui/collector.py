"""pytest 结果收集插件：汇总每条用例的状态、耗时与失败信息，供测试看板展示。"""
from __future__ import annotations

import time
from typing import Any


class ResultRecorder:
    """作为 pytest 插件注册，记录全部用例结果（不改变测试本身逻辑）。"""

    def __init__(self) -> None:
        self._tests: dict[str, dict[str, Any]] = {}
        self.started_at = time.time()

    def pytest_collection_modifyitems(self, items: list[Any]) -> None:
        for item in items:
            raw_doc = getattr(getattr(item, "obj", None), "__doc__", "") or ""
            doc = raw_doc.strip().splitlines()[0].strip() if raw_doc.strip() else ""
            self._tests[item.nodeid] = {
                "nodeid": item.nodeid,
                "file": item.nodeid.split("::", 1)[0],
                "name": item.name,
                "doc": doc,
                "status": "pending",
                "duration": 0.0,
                "message": "",
            }

    @staticmethod
    def _skip_reason(report: Any) -> str:
        longrepr = report.longrepr
        if isinstance(longrepr, tuple) and len(longrepr) == 3:
            return str(longrepr[2])
        return str(longrepr) or "skipped"

    @staticmethod
    def _failure_text(report: Any) -> str:
        text = (getattr(report, "longreprtext", "") or str(report.longrepr or "")).strip()
        if len(text) > 4000:
            text = text[:4000] + "\n…（已截断）"
        return text

    def pytest_runtest_logreport(self, report: Any) -> None:
        entry = self._tests.get(report.nodeid)
        if entry is None:
            entry = self._tests[report.nodeid] = {
                "nodeid": report.nodeid,
                "file": report.nodeid.split("::", 1)[0],
                "name": report.nodeid.split("::")[-1],
                "doc": "",
                "status": "pending",
                "duration": 0.0,
                "message": "",
            }
        entry["duration"] += float(report.duration or 0.0)
        if report.when == "call":
            if report.passed:
                entry["status"] = "passed"
            elif report.failed:
                entry["status"] = "failed"
                entry["message"] = self._failure_text(report)
            elif report.skipped:
                entry["status"] = "skipped"
                entry["message"] = self._skip_reason(report)
        elif report.when == "setup":
            if report.failed:
                entry["status"] = "error"
                entry["message"] = self._failure_text(report)
            elif report.skipped:
                entry["status"] = "skipped"
                entry["message"] = self._skip_reason(report)
        elif report.when == "teardown" and report.failed:
            if entry["status"] in ("passed", "pending"):
                entry["status"] = "error"
            entry["message"] = (entry["message"] + "\n" + self._failure_text(report)).strip()

    def results(self) -> list[dict[str, Any]]:
        return list(self._tests.values())

    def totals(self) -> dict[str, Any]:
        rows = self.results()
        counts = {"passed": 0, "failed": 0, "skipped": 0, "error": 0, "pending": 0}
        for row in rows:
            counts[row["status"]] = counts.get(row["status"], 0) + 1
        total = len(rows)
        finished = total - counts["pending"]
        failed = counts["failed"] + counts["error"]
        return {
            "total": total,
            "finished": finished,
            "passed": counts["passed"],
            "failed": counts["failed"],
            "error": counts["error"],
            "skipped": counts["skipped"],
            "failed_total": failed,
            "pass_rate": round(counts["passed"] / (finished - counts["skipped"]) * 100, 1) if finished - counts["skipped"] else 0.0,
        }

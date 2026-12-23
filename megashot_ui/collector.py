"""pytest 结果收集插件：区分选中 / 未选中 / 跳过 / 未完成 / 中断，结果按运行批次落盘。

结论判定统一走 verdict.judge，命令行、结果文件与看板共用同一套语义。
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from .config import KIND_SUITE, Settings
from .runs import finalize_suite_manifest, update_run
from .verdict import judge


class ResultRecorder:
    """作为 pytest 插件注册，记录最近一批用例的结果与筛选统计。"""

    def __init__(self, manifest: dict[str, Any] | None = None, run_dir: Path | None = None, selection: dict[str, Any] | None = None) -> None:
        self.manifest = manifest
        self.run_dir = run_dir
        self.selection = selection or {}
        self._tests: dict[str, dict[str, Any]] = {}
        self._order: list[str] = []
        self._deselected: list[str] = []
        self.collection_finished = False
        self.collection_failed = False
        self.started_at = time.time()

    # ---------- 收集阶段 ----------
    def pytest_deselected(self, items: list[Any]) -> None:
        for item in items:
            nodeid = getattr(item, "nodeid", str(item))
            if nodeid not in self._deselected:
                self._deselected.append(nodeid)

    def pytest_collectreport(self, report: Any) -> None:
        if getattr(report, "failed", False):
            self.collection_failed = True

    def pytest_collection_finish(self, session: Any) -> None:
        self.collection_finished = True
        for item in session.items:
            self._ensure_entry(item)

    def _ensure_entry(self, item: Any) -> dict[str, Any]:
        nodeid = getattr(item, "nodeid", str(item))
        entry = self._tests.get(nodeid)
        if entry is None:
            raw_doc = getattr(getattr(item, "obj", None), "__doc__", "") or ""
            doc = raw_doc.strip().splitlines()[0].strip() if raw_doc.strip() else ""
            entry = {
                "nodeid": nodeid,
                "file": nodeid.split("::", 1)[0],
                "name": getattr(item, "name", nodeid.split("::")[-1]),
                "doc": doc,
                "status": "pending",
                "stage": "",
                "duration": 0.0,
                "message": "",
            }
            self._tests[nodeid] = entry
            self._order.append(nodeid)
        return entry

    # ---------- 执行阶段 ----------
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
        nodeid = report.nodeid
        entry = self._tests.get(nodeid)
        if entry is None:
            entry = {
                "nodeid": nodeid,
                "file": nodeid.split("::", 1)[0],
                "name": nodeid.split("::")[-1],
                "doc": "",
                "status": "pending",
                "stage": "",
                "duration": 0.0,
                "message": "",
            }
            self._tests[nodeid] = entry
            self._order.append(nodeid)
        entry["duration"] += float(getattr(report, "duration", 0.0) or 0.0)
        if report.when == "call":
            if report.passed:
                entry["status"] = "passed"
                entry["stage"] = "call"
            elif report.failed:
                entry["status"] = "failed"
                entry["stage"] = "call"
                entry["message"] = self._failure_text(report)
            elif report.skipped:
                entry["status"] = "skipped"
                entry["stage"] = "call"
                entry["message"] = self._skip_reason(report)
        elif report.when == "setup":
            if report.failed:
                entry["status"] = "error"
                entry["stage"] = "setup"
                entry["message"] = self._failure_text(report)
            elif report.skipped:
                entry["status"] = "skipped"
                entry["stage"] = "setup"
                entry["message"] = self._skip_reason(report)
        elif report.when == "teardown" and report.failed:
            if entry["status"] in ("passed", "pending", "skipped"):
                entry["status"] = "error"
            entry["stage"] = "teardown"
            extra = self._failure_text(report)
            entry["message"] = (entry["message"] + "\n" + extra).strip() if entry["message"] else extra

    # ---------- 汇总 ----------
    def results(self) -> list[dict[str, Any]]:
        return [self._tests[nodeid] for nodeid in self._order if nodeid in self._tests]

    def counts(self) -> dict[str, int]:
        counter = Counter(row["status"] for row in self.results())
        return {key: int(counter.get(key, 0)) for key in ("passed", "failed", "error", "skipped", "pending")}

    def selected_count(self) -> int:
        if self.collection_finished:
            return len(self._order)
        return len(self._tests)

    def skip_reason_summary(self) -> list[str]:
        counter: Counter[str] = Counter()
        for row in self.results():
            if row["status"] != "skipped":
                continue
            reason = (row.get("message") or "skipped").strip().splitlines()
            text = reason[0][:80] if reason else "skipped"
            counter[text] += 1
        return [f"{text}（{count} 条）" for text, count in counter.most_common(3)]

    def build_payload(self, exitstatus: int, *, collection_error: bool, session: Any = None) -> dict[str, Any]:
        rows = self.results()
        counts = self.counts()
        selected = self.selected_count()
        unselected = len(self._deselected)
        pending = max(0, selected - (counts["passed"] + counts["failed"] + counts["error"] + counts["skipped"]))
        # 若收集阶段失败且没有选中的用例，视为收集异常而不是普通中断
        verdict = judge(
            selected=selected,
            unselected=unselected,
            passed=counts["passed"],
            failed=counts["failed"],
            error=counts["error"],
            skipped=counts["skipped"],
            pending=pending,
            exit_code=int(exitstatus),
            collection_error=collection_error and selected == 0,
            skip_reasons=self.skip_reason_summary(),
        )
        finished = time.time()
        settings = Settings.from_env()
        return {
            "run_id": self.manifest.get("run_id") if self.manifest else "",
            "kind": KIND_SUITE,
            "mode": "suite",
            "started_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.started_at)),
            "finished_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(finished)),
            "duration": round(finished - self.started_at, 1),
            "exit_code": int(exitstatus),
            "base_url": settings.base_url,
            "selection": self.selection,
            "verdict": verdict,
            "totals": {
                "selected": selected,
                "unselected": unselected,
                "executed": verdict["executed"],
                "total": selected,
                "passed": counts["passed"],
                "failed": counts["failed"],
                "error": counts["error"],
                "failed_total": counts["failed"] + counts["error"],
                "skipped": counts["skipped"],
                "pending": pending,
                "pass_rate": verdict["pass_rate"],
            },
            "tests": rows,
        }

    def pytest_sessionfinish(self, session: Any, exitstatus: int) -> None:
        if self.manifest is None or self.run_dir is None:
            return
        payload = self.build_payload(exitstatus, collection_error=self.collection_failed and not self.collection_finished, session=session)
        results_file = self.run_dir / "results.json"
        write_error = ""
        try:
            self.run_dir.mkdir(parents=True, exist_ok=True)
            tmp = results_file.with_name(f"results.json.tmp.{os.getpid()}")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, results_file)
        except Exception as exc:  # noqa: BLE001
            write_error = f"结果写入失败：{type(exc).__name__}: {exc}"
            print(f"[UI] {write_error}（目标：{results_file}）", file=sys.stderr, flush=True)
            try:
                (self.run_dir / "WRITE_ERROR.txt").write_text(write_error, encoding="utf-8")
            except OSError:
                pass
            # 明确以非零退出码告知上层，不静默忽略
            try:
                session.exitstatus = 3
            except Exception:  # noqa: BLE001
                pass
        try:
            manifest = finalize_suite_manifest(
                self.manifest,
                selected=payload["totals"]["selected"],
                unselected=payload["totals"]["unselected"],
                passed=payload["totals"]["passed"],
                failed=payload["totals"]["failed"],
                error=payload["totals"]["error"],
                skipped=payload["totals"]["skipped"],
                pending=payload["totals"]["pending"],
                exit_code=int(session.exitstatus if write_error else exitstatus),
                write_error=write_error,
                collection_error=payload["verdict"]["code"] == "collection_error",
                skip_reasons=self.skip_reason_summary(),
                totals=payload["totals"],
            )
            self.manifest = manifest
        except Exception as exc:  # noqa: BLE001
            print(f"[UI] 批次清单更新失败：{type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
            if write_error == "":
                try:
                    session.exitstatus = 3
                except Exception:  # noqa: BLE001
                    pass

    def patch_manifest_error(self, error: str) -> None:
        if self.manifest is not None:
            try:
                self.manifest = update_run(self.manifest, error=error)
            except Exception:  # noqa: BLE001
                pass

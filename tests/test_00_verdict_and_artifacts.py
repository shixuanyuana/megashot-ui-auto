"""离线回归：结果统计、共享结论判定与批次回退（无需测试账号与浏览器）。

覆盖评审文档第一批验收场景：
3 通过 37 跳过 / -k 只选 1 条通过 / 全部跳过 / 未选中任何用例 / 中途中断 / 全量通过 / 结果写入失败。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from megashot_ui.collector import ResultRecorder
from megashot_ui.dashboard import _pick_display
from megashot_ui.verdict import judge
from run_ui import _suite_exit_code


# ---------- 共享结论判定 ----------
def test_three_passed_37_skipped_reports_partial_skip_with_reasons():
    verdict = judge(
        selected=40,
        passed=3,
        skipped=37,
        exit_code=0,
        skip_reasons=["未提供测试环境账号密码（37 条）"],
    )
    assert verdict["code"] == "partial_skipped"
    assert verdict["label"] == "部分跳过"
    assert verdict["ok"] is False
    assert "通过 3 条" in verdict["detail"] and "跳过 37 条" in verdict["detail"]
    assert "未提供测试环境账号密码" in verdict["detail"]
    assert verdict["executed"] == 40 and verdict["selected"] == 40
    assert _suite_exit_code(verdict["code"]) != 0


def test_subset_one_selected_and_passed_not_counted_as_pending():
    verdict = judge(selected=1, unselected=39, passed=1, exit_code=0)
    assert verdict["label"] == "选中 1 条，通过 1 条"
    assert verdict["code"] == "subset_passed" and verdict["ok"] is True
    assert verdict["executed"] == 1 and verdict["pending"] == 0
    assert verdict["unselected"] == 39
    assert "39" in verdict["detail"] and "不计入待执行" in verdict["detail"]
    assert _suite_exit_code(verdict["code"]) == 0


def test_all_skipped_reports_distinct_label():
    verdict = judge(selected=5, skipped=5, exit_code=0, skip_reasons=["环境数据为空（5 条）"])
    assert verdict["code"] == "all_skipped" and verdict["label"] == "全部跳过"
    assert verdict["ok"] is False
    assert "全部跳过" in verdict["detail"] and "环境数据为空" in verdict["detail"]


def test_nothing_selected_reports_no_tests():
    verdict = judge(selected=0, unselected=40, exit_code=5)
    assert verdict["code"] == "no_tests" and verdict["label"] == "未选中用例"
    assert "40" in verdict["detail"]
    assert _suite_exit_code(verdict["code"]) == 5


def test_interrupted_run_reports_incomplete_counts():
    verdict = judge(selected=40, passed=10, pending=30, exit_code=2)
    assert verdict["code"] == "interrupted" and verdict["label"] == "运行中断"
    assert verdict["executed"] == 10 and verdict["pending"] == 30
    assert "已完成 10" in verdict["detail"] and "未完成 30" in verdict["detail"]
    assert _suite_exit_code(verdict["code"]) == 130


def test_full_run_all_passed_is_only_case_for_all_passed():
    verdict = judge(selected=40, passed=40, exit_code=0)
    assert verdict["code"] == "all_passed" and verdict["label"] == "全部通过"
    assert verdict["ok"] is True and _suite_exit_code(verdict["code"]) == 0

    with_skip = judge(selected=40, passed=39, skipped=1, exit_code=0)
    assert with_skip["label"] != "全部通过"
    assert with_skip["code"] == "partial_skipped"
    assert _suite_exit_code(with_skip["code"]) == 1

    subset = judge(selected=1, unselected=39, passed=1, exit_code=0)
    assert subset["label"] != "全部通过"


def test_failed_and_error_runs_never_label_passed():
    failed = judge(selected=40, passed=38, failed=1, skipped=1, exit_code=1)
    assert failed["code"] == "failed" and failed["label"] == "存在失败"
    assert "失败 1" in failed["detail"]
    assert _suite_exit_code(failed["code"]) == 1

    error = judge(selected=10, passed=9, error=1, exit_code=1)
    assert error["code"] == "failed" and "异常 1" in error["detail"]


def test_write_failure_and_collection_error_have_explicit_labels():
    write_failed = judge(selected=40, passed=40, exit_code=3, write_error=True)
    assert write_failed["code"] == "write_failed" and write_failed["label"] == "结果写入失败"
    assert write_failed["ok"] is False
    assert _suite_exit_code(write_failed["code"]) == 3

    collect = judge(selected=0, exit_code=2, collection_error=True)
    assert collect["code"] == "collection_error" and collect["label"] == "用例收集异常"


def test_pass_rate_is_labeled_for_executed_non_skipped_cases():
    verdict = judge(selected=10, passed=4, failed=1, skipped=5, exit_code=1)
    # 通过率 = 通过 / (通过 + 失败 + 异常)，跳过不计入分母
    assert verdict["pass_rate"] == 80.0
    assert verdict["executed"] == 10 and verdict["selected"] == 10


# ---------- ResultRecorder 收集统计 ----------
class FakeItem:
    def __init__(self, nodeid: str) -> None:
        self.nodeid = nodeid
        self.name = nodeid.split("::")[-1]

        def _func():
            """模拟用例说明"""

        _func.__doc__ = f"模拟用例 {nodeid}"
        self.obj = _func


class FakeReport:
    def __init__(self, nodeid: str, when: str, *, passed: bool = False, failed: bool = False, skipped: bool = False, reason: str = "") -> None:
        self.nodeid = nodeid
        self.when = when
        self.passed = passed
        self.failed = failed
        self.skipped = skipped
        self.duration = 0.01
        self.longrepr = ("", 0, reason) if skipped else ""
        self.longreprtext = reason


def _collect(nodeids, deselected=None) -> ResultRecorder:
    rec = ResultRecorder()
    if deselected:
        rec.pytest_deselected([FakeItem(n) for n in deselected])
    rec.pytest_collection_finish(SimpleNamespace(items=[FakeItem(n) for n in nodeids]))
    return rec


def test_recorder_counts_three_pass_37_skip():
    nodeids = [f"tests/test_mock.py::test_{i}" for i in range(40)]
    rec = _collect(nodeids)
    for i, nodeid in enumerate(nodeids):
        if i < 3:
            rec.pytest_runtest_logreport(FakeReport(nodeid, "call", passed=True))
        else:
            rec.pytest_runtest_logreport(FakeReport(nodeid, "setup", skipped=True, reason="未提供测试环境账号密码"))
    payload = rec.build_payload(exitstatus=0, collection_error=False)
    assert payload["totals"]["selected"] == 40
    assert payload["totals"]["passed"] == 3 and payload["totals"]["skipped"] == 37
    assert payload["totals"]["unselected"] == 0 and payload["totals"]["pending"] == 0
    verdict = payload["verdict"]
    assert verdict["code"] == "partial_skipped" and verdict["label"] == "部分跳过"
    assert "跳过原因" in verdict["detail"] and "未提供测试环境账号密码" in verdict["detail"]


def test_recorder_with_k_only_selected_one_and_39_deselected():
    all_ids = [f"tests/test_mock.py::test_{i}" for i in range(40)]
    rec = _collect(all_ids[:1], deselected=all_ids[1:])
    rec.pytest_runtest_logreport(FakeReport(all_ids[0], "call", passed=True))
    payload = rec.build_payload(exitstatus=0, collection_error=False)
    assert payload["totals"]["selected"] == 1
    assert payload["totals"]["unselected"] == 39
    assert payload["totals"]["executed"] == 1
    assert payload["totals"]["pending"] == 0
    assert payload["verdict"]["label"] == "选中 1 条，通过 1 条"
    assert payload["verdict"]["ok"] is True


def test_recorder_all_skipped_nothing_selected_and_interrupted():
    ids = [f"tests/test_mock.py::test_{i}" for i in range(2)]
    rec_skip = _collect(ids)
    for nodeid in ids:
        rec_skip.pytest_runtest_logreport(FakeReport(nodeid, "call", skipped=True, reason="无数据"))
    payload_skip = rec_skip.build_payload(exitstatus=0, collection_error=False)
    assert payload_skip["verdict"]["code"] == "all_skipped"

    rec_none = _collect([], deselected=[f"tests/test_mock.py::test_{i}" for i in range(5)])
    payload_none = rec_none.build_payload(exitstatus=5, collection_error=False)
    assert payload_none["totals"]["selected"] == 0 and payload_none["totals"]["unselected"] == 5
    assert payload_none["verdict"]["code"] == "no_tests"

    rec_interrupt = _collect(ids + ["tests/test_mock.py::test_extra"])
    rec_interrupt.pytest_runtest_logreport(FakeReport(ids[0], "call", passed=True))
    payload_interrupt = rec_interrupt.build_payload(exitstatus=2, collection_error=False)
    assert payload_interrupt["totals"]["pending"] == 2
    assert payload_interrupt["verdict"]["code"] == "interrupted"
    assert "未完成 2" in payload_interrupt["verdict"]["detail"]


def test_recorder_full_40_passed():
    ids = [f"tests/test_mock.py::test_{i}" for i in range(40)]
    rec = _collect(ids)
    for nodeid in ids:
        rec.pytest_runtest_logreport(FakeReport(nodeid, "call", passed=True))
    payload = rec.build_payload(exitstatus=0, collection_error=False)
    assert payload["verdict"]["code"] == "all_passed"
    assert payload["verdict"]["label"] == "全部通过"
    assert payload["totals"]["pass_rate"] == 100.0


def test_recorder_records_failure_stage_and_teardown_error():
    ids = ["tests/test_mock.py::test_a"]
    rec = _collect(ids)
    rec.pytest_runtest_logreport(FakeReport(ids[0], "setup", failed=True, reason="登录失败"))
    payload = rec.build_payload(exitstatus=1, collection_error=False)
    assert payload["tests"][0]["status"] == "error"
    assert payload["tests"][0]["stage"] == "setup"
    assert "登录失败" in payload["tests"][0]["message"]
    assert payload["verdict"]["code"] == "failed"


# ---------- 看板历史批次回退 ----------
def test_dashboard_falls_back_to_last_success_as_history():
    latest = {"run_id": "r_fail", "status": "write_failed", "status_label": "结果写入失败", "verdict": {"label": "结果写入失败"}}
    success = {"run_id": "r_ok", "status": "all_passed", "status_label": "全部通过", "finished_at": "2026-12-23 10:00:00", "verdict": {"label": "全部通过"}}
    display = _pick_display(latest, [success], "suite")
    assert display is not None
    assert display["run_id"] == "r_ok"
    assert display["historical"] is True
    assert "历史成功批次 r_ok" in display["note"]
    assert "结果写入失败" in display["note"]


def test_dashboard_without_history_does_not_fake_result():
    latest = {"run_id": "r_bad", "status": "interrupted", "status_label": "运行中断", "verdict": {"label": "运行中断"}}
    assert _pick_display(latest, [], "suite") is None


def test_dashboard_keeps_current_partial_result_and_history_for_interrupted_tour():
    latest = {"run_id": "r_part", "status": "partial_skipped", "status_label": "部分跳过", "verdict": {"label": "部分跳过"}}
    assert _pick_display(latest, [], "suite") is latest

    tour_latest = {"run_id": "t_bad", "status": "interrupted", "status_label": "巡检中断", "verdict": {"label": "巡检中断"}}
    tour_ok = {"run_id": "t_ok", "status": "completed", "status_label": "巡检完成", "finished_at": "2026-12-23 09:00:00"}
    t_display = _pick_display(tour_latest, [tour_ok], "tour")
    assert t_display is not None and t_display["run_id"] == "t_ok" and t_display["historical"] is True

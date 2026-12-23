"""统一的运行结论判定：命令行、结果文件与看板共用同一套语义。

结论不仅看退出码，还区分：未选中、跳过、未完成、中断、写入失败与真正全部通过。
"""
from __future__ import annotations

from typing import Any, Iterable

OK_CODES = {"all_passed", "subset_passed", "completed"}

STATUS_LABELS = {
    "running": "正在运行",
    "all_passed": "全部通过",
    "subset_passed": "选中用例全部通过",
    "partial_skipped": "部分跳过",
    "all_skipped": "全部跳过",
    "no_tests": "未选中用例",
    "interrupted": "运行中断",
    "failed": "存在失败",
    "error": "运行异常",
    "collection_error": "用例收集异常",
    "write_failed": "结果写入失败",
    "completed": "巡检完成",
    "tour_failed": "巡检失败",
}


def status_tone(status: str) -> str:
    """看板颜色语义：pass / warn / fail / run。"""
    if status in ("all_passed", "subset_passed", "completed"):
        return "pass"
    if status in ("running",):
        return "run"
    if status in ("partial_skipped", "all_skipped", "no_tests"):
        return "warn"
    return "fail"


def judge(
    *,
    selected: int,
    unselected: int = 0,
    passed: int = 0,
    failed: int = 0,
    error: int = 0,
    skipped: int = 0,
    pending: int = 0,
    exit_code: int = 0,
    interrupted: bool = False,
    write_error: bool = False,
    collection_error: bool = False,
    skip_reasons: Iterable[str] | None = None,
) -> dict[str, Any]:
    """根据选中/执行统计与退出状态给出结论。

    selected 为最终选中的用例数（已应用 -k / -m 等筛选），unselected 为被筛选排除的数量；
    pending 为选中但尚未完成的用例数（中断时 > 0）。
    """
    selected = int(selected or 0)
    unselected = int(unselected or 0)
    passed = int(passed or 0)
    failed = int(failed or 0)
    error = int(error or 0)
    skipped = int(skipped or 0)
    pending = int(pending or 0)
    executed = passed + failed + error + skipped
    effective_executed = passed + failed + error  # 不计跳过的已执行数
    pass_rate = round(passed / effective_executed * 100, 1) if effective_executed else 0.0
    base = {
        "selected": selected,
        "unselected": unselected,
        "executed": executed,
        "passed": passed,
        "failed": failed,
        "error": error,
        "skipped": skipped,
        "pending": pending,
        "pass_rate": pass_rate,
        "exit_code": int(exit_code),
    }

    reasons = [str(r).strip() for r in (skip_reasons or []) if str(r).strip()]
    reason_text = "；".join(dict.fromkeys(reasons))[:300]

    def result(code: str, label: str, detail: str, *, ok: bool = False, stage: str = "") -> dict[str, Any]:
        return {
            **base,
            "code": code,
            "label": label,
            "detail": detail,
            "ok": ok,
            "stage": stage,
            "tone": status_tone(code),
        }

    if write_error:
        return result("write_failed", STATUS_LABELS["write_failed"], "本次结果文件写入失败，未作为有效运行结果展示", stage="write")

    if collection_error:
        return result(
            "collection_error",
            STATUS_LABELS["collection_error"],
            "用例收集阶段出现错误，未能开始执行",
            stage="collection",
        )

    if interrupted or (pending > 0):
        detail = f"选中 {selected} 条，已完成 {executed} 条，未完成 {pending} 条"
        return result("interrupted", STATUS_LABELS["interrupted"], detail, stage="run")

    if exit_code == 2 and selected == 0:
        return result("interrupted", STATUS_LABELS["interrupted"], "运行被中断，未选中任何用例", stage="run")

    if selected == 0:
        detail = f"筛选条件未选中任何用例（已排除 {unselected} 条）" if unselected else "没有可执行的用例"
        return result("no_tests", STATUS_LABELS["no_tests"], detail, stage="collect")

    if exit_code in (3, 4) or error > 0:
        detail = f"通过 {passed} 条、失败 {failed} 条、异常 {error} 条、跳过 {skipped} 条"
        code = "error" if exit_code in (3, 4) else "failed"
        label = STATUS_LABELS[code]
        return result(code, label, detail, stage="run")

    failed_total = failed + error

    if failed_total > 0:
        detail = f"通过 {passed} 条、失败 {failed} 条、异常 {error} 条、跳过 {skipped} 条"
        if unselected:
            detail += f"；另有 {unselected} 条未选中"
        return result("failed", STATUS_LABELS["failed"], detail, stage="run")

    if skipped == selected:
        detail = f"选中 {selected} 条，全部跳过"
        if reason_text:
            detail += f"：{reason_text}"
        return result("all_skipped", STATUS_LABELS["all_skipped"], detail, stage="run")

    if skipped > 0:
        detail = f"通过 {passed} 条、跳过 {skipped} 条"
        if reason_text:
            detail += f"（跳过原因：{reason_text}）"
        if unselected:
            detail += f"；另有 {unselected} 条未选中"
        return result("partial_skipped", STATUS_LABELS["partial_skipped"], detail, stage="run")

    if passed == selected and executed == selected and exit_code == 0:
        if unselected > 0:
            detail = f"选中 {selected} 条，通过 {passed} 条；已排除 {unselected} 条未选中用例（不计入待执行）"
            return result("subset_passed", f"选中 {selected} 条，通过 {passed} 条", detail, ok=True)
        return result("all_passed", STATUS_LABELS["all_passed"], f"全部 {selected} 条用例通过", ok=True)

    # 其他情况（例如未正常结束但未标记 pending）
    detail = f"选中 {selected} 条，已执行 {executed} 条，通过 {passed} 条"
    return result("interrupted", STATUS_LABELS["interrupted"], detail, stage="run")

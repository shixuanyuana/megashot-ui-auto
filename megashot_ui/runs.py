"""运行批次（run_id）管理：每次自动化运行或点击巡检独立成批，产物按批次归档。"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

from .config import (
    ARTIFACTS,
    ENV_MANIFEST,
    ENV_RUN_DIR,
    ENV_RUN_ID,
    KIND_LABELS,
    KIND_SUITE,
    KIND_TOUR,
    RUNS_DIR,
    run_dir,
    suite_dir,
    tour_dir,
)
from .verdict import judge, status_tone

MANIFEST_NAME = "manifest.json"


def now_text(ts: float | None = None) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts if ts is not None else time.time()))


def new_run_id() -> str:
    return time.strftime("%Y%m%d_%H%M%S", time.localtime()) + "_" + uuid.uuid4().hex[:6]


def manifest_path(run_id: str) -> Path:
    return run_dir(run_id) / MANIFEST_NAME


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    try:
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def write_manifest(manifest: dict[str, Any], path: Path | None = None) -> Path:
    target = path or manifest_path(str(manifest["run_id"]))
    _atomic_write_json(target, manifest)
    return target


def create_run(kind: str, base_url: str, selection: dict[str, Any] | None = None, *, run_id: str | None = None) -> dict[str, Any]:
    if kind not in (KIND_SUITE, KIND_TOUR):
        raise ValueError(f"未知批次类型：{kind}")
    rid = run_id or new_run_id()
    started = time.time()
    manifest: dict[str, Any] = {
        "run_id": rid,
        "kind": kind,
        "kind_label": KIND_LABELS.get(kind, kind),
        "mode": "tour" if kind == KIND_TOUR else "suite",
        "status": "running",
        "status_label": "正在运行",
        "tone": "run",
        "verdict": {"code": "running", "label": "正在运行", "detail": "", "ok": False, "tone": "run"},
        "started_at": now_text(started),
        "started_ts": started,
        "finished_at": "",
        "finished_ts": None,
        "duration": None,
        "base_url": base_url,
        "exit_code": None,
        "selection": selection or {},
        "error": "",
        "context": {},
    }
    target = manifest_path(rid)
    write_manifest(manifest, target)
    return manifest


def update_run(manifest: dict[str, Any], **fields: Any) -> dict[str, Any]:
    merged = {**manifest, **fields}
    finished_ts = merged.get("finished_ts")
    if finished_ts:
        merged["finished_at"] = now_text(finished_ts)
        started = merged.get("started_ts")
        if started:
            merged["duration"] = round(max(0.0, float(finished_ts) - float(started)), 1)
    status = merged.get("status") or "running"
    merged["tone"] = status_tone(status)
    write_manifest(merged, manifest_path(str(merged["run_id"])))
    return merged


def finalize_suite_manifest(
    manifest: dict[str, Any],
    *,
    selected: int,
    unselected: int,
    passed: int,
    failed: int,
    error: int,
    skipped: int,
    pending: int,
    exit_code: int,
    write_error: str = "",
    collection_error: bool = False,
    skip_reasons: list[str] | None = None,
    totals: dict[str, Any] | None = None,
) -> dict[str, Any]:
    verdict = judge(
        selected=selected,
        unselected=unselected,
        passed=passed,
        failed=failed,
        error=error,
        skipped=skipped,
        pending=pending,
        exit_code=exit_code,
        write_error=bool(write_error),
        collection_error=collection_error,
        skip_reasons=skip_reasons,
    )
    error_text = write_error or ("" if verdict["ok"] or verdict["code"] in ("partial_skipped", "all_skipped", "subset_passed", "all_passed") else verdict["detail"])
    return update_run(
        manifest,
        status=verdict["code"],
        status_label=verdict["label"],
        verdict=verdict,
        totals=totals or {},
        exit_code=int(exit_code),
        finished_ts=time.time(),
        error=error_text,
    )


def finalize_tour_manifest(
    manifest: dict[str, Any],
    *,
    steps: int = 0,
    failed: bool = False,
    interrupted: bool = False,
    error: str = "",
    exit_code: int | None = None,
) -> dict[str, Any]:
    if interrupted:
        code, label = "interrupted", "巡检中断"
    elif failed or error:
        code, label = "tour_failed", "巡检失败"
    else:
        code, label = "completed", "巡检完成"
    verdict = {
        "code": code,
        "label": label,
        "detail": error or (f"生成 {steps} 张截图" if code == "completed" else ""),
        "ok": code == "completed",
        "tone": status_tone(code),
        "steps": steps,
    }
    return update_run(
        manifest,
        status=code,
        status_label=label,
        verdict=verdict,
        finished_ts=time.time(),
        exit_code=exit_code,
        error=error,
        context={"steps": steps},
    )


def load_manifests() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not RUNS_DIR.is_dir():
        return items
    for path in RUNS_DIR.glob(f"*/{MANIFEST_NAME}"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("run_id"):
            items.append(data)
    items.sort(key=lambda m: (float(m.get("started_ts") or 0), str(m.get("run_id"))), reverse=True)
    return items


def artifact_rel(kind: str, run_id: str, name: str) -> str:
    """返回相对 artifacts/ 的路径（用于看板相对链接 ../runs/...）。"""
    if kind == KIND_SUITE:
        return f"runs/{run_id}/{KIND_SUITE}/{name}"
    return f"runs/{run_id}/{KIND_TOUR}/{name}"


def env_manifest_path() -> Path | None:
    value = os.environ.get(ENV_MANIFEST, "").strip()
    return Path(value) if value else None


def set_run_env(manifest: dict[str, Any], suite_path: Path | None = None) -> None:
    rid = str(manifest["run_id"])
    os.environ[ENV_RUN_ID] = rid
    os.environ[ENV_MANIFEST] = str(manifest_path(rid))
    if manifest.get("kind") == KIND_SUITE:
        os.environ[ENV_RUN_DIR] = str(suite_path or suite_dir(rid))


__all__ = [
    "ARTIFACTS",
    "MANIFEST_NAME",
    "artifact_rel",
    "create_run",
    "env_manifest_path",
    "finalize_suite_manifest",
    "finalize_tour_manifest",
    "load_manifests",
    "manifest_path",
    "new_run_id",
    "now_text",
    "set_run_env",
    "suite_dir",
    "tour_dir",
    "update_run",
    "write_manifest",
]

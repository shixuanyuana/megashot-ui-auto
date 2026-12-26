"""失败取证：分阶段截图、敏感信息遮挡与定位说明，供 pytest-html 报告与看板定位失败。"""
from __future__ import annotations

import base64
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

MASK_SELECTORS = (
    ".reservation-container tbody, .order-container tbody, .recording-order-refund-container tbody",
    ".payment-voucher-container tbody, .user-container tbody",
    "input[placeholder='授权码'], input[placeholder='订单号']",
    "#form_item_password",
    "#form_item_username",
    "input[type='password']",
    ".global-header-user",
    ".ant-popover:has-text('退出登录') .ant-popover-inner",
)

SENSITIVE_VALUES: set[str] = set()
PENDING_EVIDENCE: dict[str, dict[str, Any]] = {}


def register_sensitive(*values: str | None) -> None:
    for value in values:
        if value and len(value) >= 3:
            SENSITIVE_VALUES.add(value)


def redact(text: str) -> str:
    out = str(text or "")
    for value in sorted(SENSITIVE_VALUES, key=len, reverse=True):
        out = out.replace(value, "***")
    out = re.sub(r"(?i)(token|password|密码|账号)\s*[=:]\s*\S+", r"\1=***", out)
    out = re.sub(r"[A-Za-z0-9_\-]{32,}", "***", out)
    return out


def safe_page(page: Any) -> str:
    try:
        parsed = urlparse(page.url)
        return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
    except Exception:  # noqa: BLE001
        return ""


def _mask_locators(page: Any) -> list[Any]:
    locators = []
    for selector in MASK_SELECTORS:
        try:
            loc = page.locator(selector)
            if loc.count() > 0:
                locators.append(loc)
        except Exception:  # noqa: BLE001
            continue
    return locators


def capture_failure_evidence(
    page: Any,
    *,
    out_dir: Path,
    stage: str,
    reason: str = "",
    nodeid: str = "",
    label: str = "",
) -> dict[str, Any]:
    """在上下文仍可用时截图并生成脱敏后的定位信息。

    截图失败不会抛错，而是把失败原因记录在返回信息中；敏感输入框与账号区域已遮挡。
    """
    out_dir = Path(out_dir)
    screenshot_dir = out_dir / "screenshots"
    safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", nodeid or "failure")[:80]
    path = screenshot_dir / f"{safe_name}_{re.sub(r'[^A-Za-z0-9]+', '_', stage)}.png"
    note: dict[str, Any] = {
        "stage": stage,
        "label": label,
        "page": safe_page(page),
        "reason": redact(reason)[:800],
        "screenshot": "",
        "screenshot_error": "",
    }
    if page is not None:
        try:
            screenshot_dir.mkdir(parents=True, exist_ok=True)
            page.screenshot(
                path=str(path),
                full_page=True,
                animations="disabled",
                mask=_mask_locators(page),
                mask_color="#6b7280",
                timeout=8000,
            )
            note["screenshot"] = str(path)
        except Exception as exc:  # noqa: BLE001
            note["screenshot_error"] = redact(f"{type(exc).__name__}: {exc}")[:300]
            if "path" in locals():
                try:
                    path.unlink()
                except OSError:
                    pass
    return note


def attach_evidence(report: Any, note: dict[str, Any]) -> None:
    """把截图与定位文本附加到 pytest-html 报告。"""
    try:
        from pytest_html import extras

        items = list(getattr(report, "extras", []))
        if note.get("screenshot"):
            png = Path(note["screenshot"])
            if png.is_file():
                encoded = base64.b64encode(png.read_bytes()).decode("ascii")
                items.append(extras.image(encoded, name=f"失败截图（{note.get('stage', '')}）"))
        summary = {
            "阶段": note.get("stage", ""),
            "页面": note.get("page", ""),
            "原因": note.get("reason", ""),
            "截图失败原因": note.get("screenshot_error", ""),
            "用例": note.get("label", ""),
        }
        text = "\n".join(f"{k}：{v}" for k, v in summary.items() if v)
        items.append(extras.text(text, name="失败定位"))
        report.extras = items  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass


def store_pending(key: str, note: dict[str, Any]) -> None:
    PENDING_EVIDENCE[key] = note


def pop_pending(key: str) -> dict[str, Any] | None:
    return PENDING_EVIDENCE.pop(key, None)

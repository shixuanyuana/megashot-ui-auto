"""赛事云导播平台 UI 自动化测试看板服务。

用法：
  python dashboard_server.py            # 启动 http://127.0.0.1:8766/ 并打开浏览器
  python dashboard_server.py --port 9000 --no-open

页面能力：
  - 查看最近一次 UI 自动化运行结果（用例明细、失败堆栈、耗时）
  - 直接预览 / 新窗口打开 pytest-html 测试报告
  - 浏览点击巡检截图（点击放大）
  - 在页面上填写账号密码触发：运行全部用例 / 点击巡检截图（账号密码仅在内存中传给子进程，不落盘）
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from megashot_ui.config import ARTIFACTS, DASHBOARD_HTML, DASHBOARD_DIR, ENV_PASSWORD, ENV_USERNAME  # noqa: E402
from megashot_ui.dashboard import build_dashboard  # noqa: E402

LOG_PATH = DASHBOARD_DIR / "run.log"
MODE_LABELS = {"plan": "自定义场景", "module": "模块回归", "case": "单条执行", "retry": "失败重跑", "suite": "运行全部用例", "business": "业务查询回归", "smoke": "运行冒烟用例", "tour": "点击巡检截图"}


class Runner:
    """管理后台运行的 run_ui.py 子进程，所有输出写入日志文件。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.process: subprocess.Popen | None = None
        self.mode: str | None = None
        self.started_ts: float | None = None
        self.finished_ts: float | None = None
        self.exit_code: int | None = None
        self.last_error = ""

    def running(self) -> bool:
        with self._lock:
            return self.process is not None

    def start(self, mode: str, headed: bool = False, username: str = "", password: str = "", target: str | dict = "") -> None:
        if mode not in MODE_LABELS:
            raise ValueError("未知运行模式")
        with self._lock:
            if self.process is not None:
                raise RuntimeError("已有任务正在运行，请等待完成")
            cmd = [sys.executable, "-u", str(ROOT / "run_ui.py")]
            if mode == "tour":
                cmd.append("--tour")
            elif mode == "smoke":
                cmd.append("--smoke")
            elif mode == "business":
                cmd.extend(["-k", "test_business"])
            if headed:
                cmd.append("--headed")

            env = os.environ.copy()
            env.pop("MEGASHOT_SCENARIO", None)
            if mode in ("module", "case", "retry", "plan"):
                from megashot_ui.scenarios import resolve
                ids, needs_login = resolve(mode, target)
                if not needs_login:
                    cmd.append("--public-only")
                elif not (username and password):
                    raise ValueError("请填写测试账号和密码")
                env["MEGASHOT_SCENARIO"] = json.dumps(
                    {"cases": ids, "scenario": mode, "target": target["name"] if mode == "plan" else target}, ensure_ascii=False)
            env["PYTHONUTF8"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            for key in (ENV_USERNAME, ENV_PASSWORD):
                env.pop(key, None)
            if username and password:
                env[ENV_USERNAME] = username
                env[ENV_PASSWORD] = password

            LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with open(LOG_PATH, "wb") as log_file:
                flags = 0
                if os.name == "nt" and not headed:
                    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(ROOT),
                    env=env,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    creationflags=flags,
                )
            self.process = proc
            self.mode = mode
            self.started_ts = time.time()
            self.finished_ts = None
            self.exit_code = None
            self.last_error = ""
            threading.Thread(target=self._wait, args=(proc,), daemon=True).start()

    def _wait(self, proc: subprocess.Popen) -> None:
        code = proc.wait()
        with self._lock:
            self.exit_code = code
            self.finished_ts = time.time()
            if self.process is proc:
                self.process = None
        try:
            build_dashboard()
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self.last_error = f"看板刷新失败：{exc}"

    def snapshot(self) -> dict:
        with self._lock:
            running = self.process is not None
            started = self.started_ts
            elapsed = round(time.time() - started, 1) if running and started else None
            state = {
                "running": running,
                "mode": self.mode if running else None,
                "mode_label": MODE_LABELS.get(self.mode or "", ""),
                "started_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(started)) if started else "",
                "elapsed_sec": elapsed,
                "finished_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.finished_ts)) if self.finished_ts else "",
                "exit_code": self.exit_code,
                "error": self.last_error,
            }
        state["log"] = _tail_log()
        return state


def _tail_log(max_chars: int = 16000) -> str:
    if not LOG_PATH.is_file():
        return ""
    try:
        size = LOG_PATH.stat().st_size
        with open(LOG_PATH, "rb") as handle:
            if size > max_chars:
                handle.seek(size - max_chars)
            text = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    lines = [line for line in text.splitlines() if line.strip()]
    return "\n".join(lines[-80:])


RUNNER = Runner()

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".log": "text/plain; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "MegashotUiDashboard/1.0"

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload: dict) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if path in ("/", ""):
            self.send_response(302)
            self.send_header("Location", "/dashboard/index.html")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/api/state":
            self._json(200, RUNNER.snapshot())
            return
        if path in ("/favicon.ico", "/robots.txt"):
            self._send(204, b"", "text/plain; charset=utf-8")
            return
        self._static(path)

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/run":
            self._json(404, {"error": "未知接口"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > 64 * 1024:
            self._json(400, {"error": "请求体为空或过大"})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("payload must be object")
        except (ValueError, UnicodeDecodeError):
            self._json(400, {"error": "请求格式不正确"})
            return
        mode = str(payload.get("mode") or "suite")
        headed = bool(payload.get("headed"))
        username = str(payload.get("username") or "").strip()
        password = str(payload.get("password") or "")
        if not username or not password:
            username, password = "", ""
        try:
            RUNNER.start(mode, headed=headed, username=username, password=password, target=payload.get("target", ""))
        except RuntimeError as exc:
            self._json(409, {"error": str(exc)})
            return
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
            return
        except OSError as exc:
            self._json(500, {"error": f"启动子进程失败：{exc}"})
            return
        self._json(200, {"ok": True, "mode": mode})

    def _static(self, path: str) -> None:
        root = ARTIFACTS.resolve()
        target = (root / path.lstrip("/")).resolve()
        if target != root and root not in target.parents:
            self._send(403, "forbidden".encode("utf-8"), "text/plain; charset=utf-8")
            return
        if not target.is_file():
            self._send(404, "404 未找到资源".encode("utf-8"), "text/plain; charset=utf-8")
            return
        suffix = target.suffix.lower()
        ctype = CONTENT_TYPES.get(suffix) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        try:
            body = target.read_bytes()
        except OSError as exc:
            self._send(500, f"读取失败：{exc}".encode("utf-8"), "text/plain; charset=utf-8")
            return
        self._send(200, body, ctype)


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="赛事云导播平台 UI 自动化测试看板服务")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766, help="监听端口（默认 8766，传 0 自动分配）")
    parser.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args(argv)

    build_dashboard()
    try:
        server = DashboardServer((args.host, args.port), DashboardHandler)
    except OSError as exc:
        print(f"[看板] 端口 {args.port} 无法监听：{exc}；可换端口：python dashboard_server.py --port 8767")
        return 1
    port = server.server_address[1]
    url = f"http://{args.host}:{port}/"
    print(f"[看板] 已启动：{url}")
    print(f"[看板] 页面文件：{DASHBOARD_HTML}")
    print("[看板] Ctrl+C 停止服务")
    if not args.no_open:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[看板] 已停止")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

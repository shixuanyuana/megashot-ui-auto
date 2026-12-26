"""按 pytest 收集结果管理可执行场景。用户输入不进入 pytest 参数。"""
import json
from pathlib import Path
import re
from uuid import uuid4

from .config import RUNTIME, RUNS_DIR

CATALOG = RUNTIME / "cases.json"
MODULES = {
    "01": "登录", "02": "导航", "03": "录像", "04": "工具栏", "05": "日程与剪辑",
    "06": "账号", "09": "业务查询", "10": "录像模拟", "11": "跨模块",
    "12": "业务规则", "13": "录像分页",
}


def describe(item):
    number = Path(item.nodeid.split("::")[0]).name.partition("_")[2].partition("_")[0]
    group = MODULES.get(number, "框架与离线验证")
    mode = "模拟" if number in {"08", "10", "13", "15"} else (
        "规则" if number in {"00", "07", "12", "14"} else "真实页面")
    params = getattr(getattr(item, "callspec", None), "params", {})
    if number == "09":
        group = {"match": "直播", "reservation": "直播", "order": "订单",
                 "recording": "订单", "venue": "场馆", "device": "设备"}[params["path"].split("/")[1]]
    if number in {"11", "12", "15"}:
        group = params.get("module", getattr(item.obj, "module", group))
    if item.name.startswith("test_scenario_reservation_preview"):
        mode = "真实页面"
    return dict(id=item.nodeid, group=group, mode=mode,
                title=(item.obj.__doc__ or item.name).strip().splitlines()[0],
                login=item.get_closest_marker("login_required") is not None)


def catalog():
    if not CATALOG.is_file():
        return []
    return json.loads(CATALOG.read_text(encoding="utf8"))


def select(items, config, selection):
    entries = [describe(item) for item in items]
    if selection.get("source") == "run_ui" and entries:
        CATALOG.parent.mkdir(exist_ok=True)
        tmp = CATALOG.with_suffix(f".{uuid4().hex}.tmp")
        tmp.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf8")
        tmp.replace(CATALOG)
    ids = selection.get("cases")
    if ids is None:
        return
    wanted = set(ids)
    if not wanted or wanted.difference(item.nodeid for item in items):
        import pytest
        raise pytest.UsageError("用例清单已变化，请刷新看板并重新选择")
    dropped = [item for item in items if item.nodeid not in wanted]
    items[:] = [item for item in items if item.nodeid in wanted]
    config.hook.pytest_deselected(items=dropped)


def resolve(mode, target):
    entries = catalog()
    if mode == "plan":
        if not isinstance(target, dict) or not isinstance(target.get("name"), str) or not 0 < len(target["name"]) <= 60:
            raise ValueError("场景名无效")
        ids = target.get("ids")
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            raise ValueError("请选择场景内的用例")
        known = {e["id"]: e for e in entries}
        if not set(ids).issubset(known):
            raise ValueError("场景包含不在当前目录的用例")
        return list(dict.fromkeys(ids)), any(known[i]["login"] for i in ids)
    if not isinstance(target, str):
        raise ValueError("选择参数无效")
    if mode == "retry":
        if not re.fullmatch(r"\d{8}_\d{6}_[0-9a-f]+", target):
            raise ValueError("批次号无效")
        path = RUNS_DIR / target / "suite" / "results.json"
        if not path.is_file():
            raise ValueError("无法找到原批次")
        failed = {row["nodeid"] for row in json.loads(path.read_text(encoding="utf8"))["tests"]
                  if row["status"] in {"failed", "error"}}
        if failed.difference(e["id"] for e in entries):
            raise ValueError("原批次包含已移除用例，请重新运行对应模块")
        chosen = [e for e in entries if e["id"] in failed]
    elif mode in ("module", "case"):
        key = "group" if mode == "module" else "id"
        chosen = [e for e in entries if e[key] == target]
    else:
        raise ValueError("未知选择模式")
    if not chosen:
        raise ValueError("没有匹配的用例")
    return [e["id"] for e in chosen], any(e["login"] for e in chosen)

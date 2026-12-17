"""Bounded, isolated Test5 probes. No command, origin or credentials from model/user text."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from app.services.eval.care import PORTAL, PROTOCOL, WEB, result
from app.services.eval.change_sources import digest
from app.services.eval.evidence import check
from app.services.eval.mobile_h5 import store_screenshots
from app.services.eval.planning import CHANNELS


def protocol(report: dict, rc: int):
    if report.get("mode") != "smoke" or report.get("environment") != "camel-care-test5":
        raise ValueError("客服来源不匹配")
    record = report["smoke"]
    ordered = [s for group in PROTOCOL.values() for s in group]
    checks = record["checks"]
    actual = [c["step"] for c in checks]
    if actual != ordered or any(type(c.get("passed")) is not bool for c in checks):
        raise ValueError("未取得完整单会话证据")
    complete = rc == 0 and report.get("result") == "COMPLETED" and record.get("unresolved") is False
    observed = {c["step"]: c["passed"] for c in checks}
    if not complete:
        observed["logout"] = False
    return observed, digest(report)


def smoke(root: Path, user: str, password: str, snapshot: dict):
    config = root / "config.test5.json"
    tool = root / ("cs-loadtest.exe" if os.name == "nt" else "cs-loadtest")
    raw = json.loads(config.read_text(encoding="utf8"))
    care = raw["care"]
    if (
        not root.is_absolute()
        or raw["env_name"] != "camel-care-test5"
        or care["origin"] != PORTAL.rstrip("/")
        or care["api"] != "https://camel-care-backend-test5.elelive.cn/api"
        or care["guest_ws"] != "/ws/guest"
        or care["staff_ws"] != "/ws/staff"
        or care["subprotocol"] != "camel-care.v1"
        or care.get("binding", {}).get("enabled")
    ):
        raise ValueError("仅允许 Test5 直访单会话")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "WINDIR", "HOME", "USERPROFILE")
    }
    env.update(CARE_STAFF_USER=user, CARE_STAFF_PASSWORD=password)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "receipt.json"
        proc = subprocess.run(
            [str(tool), "-config", str(config), "-mode", "smoke", "-execute", "-out", str(path)],
            cwd=root,
            env=env,
            timeout=180,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        report = json.loads(path.read_text(encoding="utf-8-sig"))
        snapshot["smoke"], snapshot["trace"] = protocol(report, proc.returncode)
        record = report["smoke"]
        if not all(snapshot["smoke"].values()):
            snapshot["reason"] = "单会话有失败，请复核会话归属及清理"
            return None
        return record["test_tag"], record["test_conversation_prefix"]


def visit(client, es):
    from app.qa_agent.mobile_devices import visit_browser_on_client
    from app.services.eval.collectors import _desktop

    if client == WEB:
        observed = asyncio.run(_desktop(PORTAL, news=False))
    else:
        observed = visit_browser_on_client(PORTAL, client_target=client, owner=f"eval:{es.id}:care", timeout_seconds=45)
    layout = observed.get("mobile_checks", {})
    proof = observed.get("client_evidence", {})
    facts = observed.get("care") or {}
    here = observed.get("final_url") == PORTAL
    if not here or observed.get("http_status") not in (200,304) or not observed.get("visible"):
        return result(client,[check("独立站首屏可用",None,True)],
                      reason=f"地址、网络或前台状态不足，HTTP {observed.get('http_status')}，不能判断访客功能")
    if facts.get("resumed"):
        return result(client,[check("全新访客",None,True)],{"model":proof.get("device_model")},
                      "设备已激活旧会话，未保存正文或清理设备数据，请使用独立访客复测")
    shots = store_screenshots(es.project_id, es.id, observed)
    checks = [
        check("访客端地址", here, True),
        check("目标端", proof.get("client_kind"), client),
        check(
            "前台与网络观测",
            True if all(observed.get(k) is True for k in ("visible", "network_observed", "http_observed")) else None,
            True,
        ),
        check("截图", True if shots else None, True),
        check("默认助手", facts.get("bot"), True),
        check("联系人工按钮", facts.get("handoff"), True),
        check("可编辑文本框上限", facts.get("input"), 2000),
        check("横向溢出", layout.get("horizontal_overflow"), False),
        check("缺少样式", layout.get("missing_stylesheets"), 0),
    ]
    if client != WEB:
        checks.append(check("实机", True if proof.get("real_device") is True else None, True))
    return result(
        client,
        checks,
        {
            "model": proof.get("device_model"),
            "http_status": observed.get("http_status"),
            "ui_variant": facts.get("uiVariant"),
            "width": layout.get("viewport_width"),
            "screenshots": shots,
            "observed_at": datetime.now(UTC).isoformat(),
            "errors": observed.get("console_errors", [])[:10],
            "resources": observed.get("failed_requests", [])[:10],
        },
    )


def collect(es, refs):
    from app.services.eval.care_desktop import desktop

    snapshot = {"smoke": {}, "visits": {}, "desktop": {}}
    suffix = str(es.project_id)
    root = os.getenv("QA_CARE_ROOT_" + suffix, "")
    user = os.getenv("QA_CARE_USER_" + suffix, "")
    password = os.getenv("QA_CARE_PASSWORD_" + suffix, "")
    enabled = bool(es.project_id > 0 and refs["care"]["smoke"] and root and user and password)
    marker = None
    if enabled:
        try:
            marker = smoke(Path(root), user, password, snapshot)
        except Exception as exc:
            snapshot["reason"] = f"Test5 单会话证据不完整，请核查清理状态 ({type(exc).__name__})"
    else:
        snapshot["reason"] = "未启用项目专属 Test5 单会话工具或测试坐席"
    clients = [c for c in CHANNELS[1:] if c in refs["requested_clients"]]
    for client in clients:
        try:
            snapshot["visits"][client] = visit(client, es)
        except Exception as exc:
            snapshot["visits"][client] = result(
                client,
                [check("真实浏览器观测", None, True)],
                reason=f"浏览器取证受阻，请核对前台测试页、解锁状态与调试连接 ({type(exc).__name__})",
            )
    if WEB in clients:
        try:
            asyncio.run(desktop(es, snapshot["desktop"], marker, user, password, refs["care"].get("desktop", [])))
        except Exception as exc:
            snapshot["desktop_error"] = type(exc).__name__
    return snapshot

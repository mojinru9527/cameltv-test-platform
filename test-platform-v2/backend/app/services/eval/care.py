"""Test5 customer support plans. Never carry outcomes forward from the reference suite."""

from __future__ import annotations

import json
import re
from pathlib import Path

from app.services.eval.change_sources import digest
from app.services.eval.planning import CHANNELS
from app.services.eval.requirements import clauses

WEB = CHANNELS[1]
PORTAL = "https://camel-care-frontend-test5.elelive.cn/"
CATALOG = json.loads(Path(__file__).with_name("care_reference.json").read_text("utf8"))
PROTOCOL = {
    "access": ("staff_login_ticket_ready", "guest_lazy_ready"),
    "queue": ("activate_handoff_waiting_push", "waiting_message", "waiting_restore"),
    "chat": ("accept_active_push", "guest_to_staff", "staff_to_guest", "active_restore"),
    "close": ("resolve_bot_push", "history_exactly_once_in_order", "logout"),
}
LABELS = {
    "access": "坐席票据与独立访客鉴权",
    "queue": "申请人工、等待状态推送、留言及重连",
    "chat": "接入推送、双向文本回执、实际送达和重连",
    "close": "恢复机器人、顺序与归档恰好一次、坐席退出",
    "visitor": "独立访客页面、默认助手、人工入口和输入边界",
}
BLOCKERS = {
    "FLOW-09": "缺少第二个隔离坐席和转接资格控制",
    "FLOW-10": "缺少双坐席和最后名额的隔离队列",
    "NEXT-01": "缺少第二个隔离测试坐席",
    "NEXT-02": "缺少第二个隔离测试坐席",
    "NEXT-04": "缺少可控满员队列",
    "NEXT-06": "缺少可还原的成交统计环境，不登记真实成交",
    "NEXT-07": "缺少双坐席与持久化清理环境",
    "NEXT-08": "需独立人工客服的真实答复",
    "NEXT-10": "无凭据失效演练环境",
    "NEXT-05": "浏览器观测不能证明系统软键盘与输入法行为",
    "UX-02": "无实际读屏观测",
}
HOST_GAP = "缺少经验证的主站比赛页、Konfi 客服映射及身份切换夹具，独立站不能代替"
DESKTOP = {"AUTH-03", "MSG-01", "AUTH-09", "MSG-02", "OPEN-07", "VIEW-04"}


def plan(pack: str, text: str, clients: list, refs: dict):
    if pack != "cameltv-sports" or "客服" not in text:
        return None
    full = bool(re.search(r"完整|全量|全部|[vV]3|全链路", text))
    host = full or bool(re.search("主站|悬浮|Konfi|挂件|直播", text, re.I))
    # A stateful smoke is explicit, visible before approval, and disabled without a project operator.
    smoke = bool(re.search("转人工|人工接待|人工客服|排队|双向|接手", text)) and not re.search(
        "只读|不|无须|无需|禁|仅|只看|生产|线上|勿|避免|关闭|跳过|排除|不得|拒绝|不要|read.only|prod", text, re.I
    )
    browsers = [c for c in clients if c in CHANNELS[1:]]
    entries = []
    acs: list[dict] = []
    questions = []
    excluded = []

    def add(code, title, expected, targets, kind, priority="P0", pre="", instruction="", dimension="contract"):
        ac = f"AC-{len(acs) + 1}"
        acs.append(dict(id=ac, text=expected, case=code))
        entries.append(
            dict(
                dimension=dimension,
                priority=priority,
                is_hard_gate=priority == "P0",
                title=f"{code} · {title}"[:220],
                source_trace={"ac_ref": ac, "care_id": code},
                preconditions=pre or "Test5 专用测试账号，独立会话，仅处理本次创建的访客",
                target_clients=targets,
                execution_mode="manual_only" if kind == "manual" else "care_evidence",
                executable_spec=dict(care=kind, case=code, instruction=instruction or expected),
                oracle={"expected": expected, "checks": [] if kind == "manual" else ["care_" + kind]},
            )
        )

    if browsers:
        add(
            "CARE-UI",
            LABELS["visitor"],
            "真实页面显示助手、人工入口、2000 字输入框且布局无横向溢出",
            browsers,
            "visitor",
            dimension="client_ux",
        )
    if smoke:
        for key, steps in PROTOCOL.items():
            add(
                "CARE-" + key.upper(),
                LABELS[key],
                "按顺序核验 " + "、".join(steps),
                ["api"],
                key,
                dimension="state_machine",
            )
    for row in CATALOG["cases"]:
        key = row["id"]
        if not row["scope_v3"]:
            excluded.append(dict(label=key, case=key, reason="依据 V3 人工口径本期暂缓，不计入通过"))
            continue
        main = row["scope"] == "主站接入"
        if not (full or (host and main) or key in text):
            continue
        kind = "manual"
        targets = browsers or ["api"]
        reason = HOST_GAP if main else BLOCKERS.get(key)
        if reason:
            kind = "blocked"
        elif key == "WAIT-07" and smoke:
            kind = "archive"
            targets = ["api"]
        elif key in DESKTOP and WEB in browsers and (key not in {"AUTH-09", "OPEN-07"} or smoke):
            kind = "desktop"
            targets = [WEB]
        add(
            key,
            row["name"],
            row["expected"],
            targets,
            kind,
            row["priority"],
            reason or row["prerequisites"],
            row["steps"],
            "compatibility_blast" if main else "security_invariant" if key.startswith("AUTH") else "contract",
        )
    if not smoke and (full or "api" in clients):
        add(
            "CARE-IM",
            "IM 单会话未启用",
            "核对转人工、收发与归档",
            ["api"],
            "blocked",
            pre="本次未明确授权测试转人工或只读，未创建会话",
        )
    if not full and re.search("工作台|坐席|退出|多标签|重连|结束|恢复|归档|接入", text) and not host and not smoke:
        add("CARE-SCOPE","补充验证范围",text,clients,"manual",pre="本次未启用完整客服基线，请逐项核对原需求")
    for clause in clauses(text):
        phrase = re.sub(r"\s+", "", clause)
        if re.fullmatch(
            r"(?:(?>请|按|依据|最新|需求|在|使用|连接|对|进行|验证|核验|测试|复测|及|与|和|含|包括|、|的|和|检查|回归|通过|Test5|Camel|客服|系统|V3|全量|完整|评测|验收|测试5|访客端?|独立站?|主站|接入|悬浮窗|Konfi|工作台|机器人|默认|人工接待|转人工|排队|双向|消息|IM|重连|恢复|归档|坐席|退出|多标签|四端|接口|API|Web|Android|iOS|实机|真机|放行建议|给出|状态|结束|受控专项|专项|客服端))+",
            phrase,
            re.I,
        ):
            continue
        questions.append("需要单独核验原文：" + clause[:160])
        add(
            f"EXTRA-{len(questions)}", "补充条件", clause, clients, "manual", pre="严禁按旧口径覆盖最新需求，冲突需确认"
        )
    if not entries:
        raise ValueError("请指定客服测试范围")
    refs["care"] = {
        "catalog_sha256": digest(CATALOG),
        "rules": CATALOG["rules"],
        "smoke": smoke,
        "full": full,
        "excluded": excluded,
        "desktop": [i["source_trace"]["care_id"] for i in entries if i["executable_spec"]["care"] == "desktop"],
    }
    return acs, entries, questions


def signature(items):
    return digest(
        [
            [
                i["item_code"],
                i["execution_mode"],
                i["executable_spec"],
                i["target_clients"],
                i["priority"],
                i["is_hard_gate"],
            ]
            for i in items
            if i["source_trace"].get("care_id")
        ]
    )


def validate(refs, items, extras):
    info = refs.get("care")
    if not info or info.get("catalog_sha256") != digest(CATALOG) or not set(extras) <= set(refs["requested_clients"]):
        raise ValueError("客服基线或目标端已改变，请重新生成")
    signature = [
        [
            i.item_code,
            i.execution_mode,
            json.loads(i.executable_spec_json),
            json.loads(i.target_clients_json),
            i.priority,
            i.is_hard_gate,
        ]
        for i in items
        if json.loads(i.source_trace_json).get("care_id")
    ]
    if digest(signature) != info["signature"]:
        raise ValueError("客服执行范围变化，请重新生成")


def result(client, checks, device=None, reason=None):
    from app.services.eval.evidence import aggregate

    outcome = aggregate([check["status"] for check in checks])
    return dict(
        client=client,
        probe=True,
        assertions=checks,
        outcome=outcome,
        business_outcome=outcome,
        device=device or {},
        reason=reason or "",
    )


def record(snapshot, item, client):
    from app.services.eval.evidence import check

    spec = json.loads(item.executable_spec_json)
    kind = spec["care"]
    if kind == "visitor":
        return snapshot["visits"][client]
    if kind == "desktop" and spec["case"] in snapshot["desktop"]:
        return snapshot["desktop"][spec["case"]]
    if kind in PROTOCOL or kind == "archive":
        steps = PROTOCOL.get(kind, tuple(s for group in PROTOCOL.values() for s in group))
        observed = snapshot["smoke"]
        checks = [check(step, observed.get(step), True) for step in steps]
        return result(
            client, checks, {"model": "Test5 camel-care.v1", "trace": snapshot.get("trace")}, snapshot.get("reason")
        )
    return result(
        client,
        [check("核验条件", None, True)],
        reason=item.preconditions if kind == "blocked" else "专项未取得完整证据",
    )

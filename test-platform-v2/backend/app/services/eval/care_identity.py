"""Live membership reconciliation on the host and its Test5 support frame."""

from __future__ import annotations

import asyncio
import json
import os

from app.services.eval.care_scope import HOME, ENTRY, MEMBER
from app.services.eval.care_members import fixtures, identity
from app.services.eval.care_journey import messages, ledger, issue
from app.services.eval.planning import CHANNELS


async def member_phone(lab, client, loop, evaluate, frame, proof):
    tag = lab.tag + ("-MA" if client == CHANNELS[2] else "-MI")
    step = "入口"
    accounts = fixtures(lab.es.project_id)
    from app.services.eval.care_cross import peer, together
    from app.services.eval.care_events import count, observe, same, project
    from app.services.eval.care_journey import field, settled

    chosen = set(lab.spec["journey"])
    keys = " ".join([*MEMBER, "MC-01", "MC-02", "MC-03", "MC-04", "MC-07", "MC-10", "MC-11", "MC-19"])
    details = {"model": proof.get("device_model"), "conversation": tag, "real_device": proof.get("real_device")}
    if not accounts:
        lab.missing(keys, "需两名独立测试会员", "BLOCKED_RESOURCE", client)
        return
    if not frame or not proof.get("real_device") or proof.get("client_kind") != client:
        lab.missing(keys, "缺少实机或窗口上下文", "CAPABILITY_GAP", client)
        return

    async def operator(task):
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(task, loop))

    def record(key, **facts):
        lab.record(
            key,
            client=client,
            details=details,
            实机=True,
            目标端=True,
            **facts,
        )

    async def js(code):
        return await evaluate(
            "(()=>{if(location.origin!==" + json.dumps(HOME) + "||document.visibilityState!=='visible')return null;"
            "const elements=[...document.querySelectorAll('button,a,span,div,p,li')].filter(e=>e.offsetWidth);"
            "const click=r=>{const el=elements.reverse().find(e=>r.test(e.innerText.trim()))"
            ";if(el)el.click();return !!el};" + code + "})()"
        )

    async def chat(code):
        return await frame(
            """(()=>{if(location.origin!=='https://camel-care-frontend-test5.elelive.cn'||
          !location.pathname.startsWith('/support/'))return null;
          const box=document.querySelector('textarea:not(:disabled)'),
          buttons=[...document.querySelectorAll('button')].filter(e=>e.offsetWidth&&!e.disabled);
          const hand=buttons.find(e=>/talk to an agent|人工客服|contact human support/i.test(e.innerText));
          const rows=[...document.querySelectorAll('article')].map(e=>e.innerText);"""
            + code
            + "})()"
        )

    async def navigate(path):
        if not await js("location.assign(" + json.dumps(path) + ");return true"):
            raise RuntimeError("host changed")
        await asyncio.sleep(5)

    async def reopen():
        await navigate(ENTRY)
        for attempt in range(14):
            if await chat("return !!box"):
                return
            if attempt in (0, 7) and await js("return !document.querySelector('iframe')"):
                await evaluate.tap_support()
            await asyncio.sleep(0.7)
        raise RuntimeError("support frame")

    async def fill(value):
        if not await chat(
            "if(!box||box.value)return false"
            ";Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(box,"
            + json.dumps(value)
            + ");box.dispatchEvent(new Event('input',{bubbles:true}));return true"
        ):
            raise RuntimeError("input")
        await asyncio.sleep(0.4)

    async def click_send(value):
        if not await chat(
            "if(!box||box.value!==" + json.dumps(value) + ")return false"
            ";const b=buttons.find(e=>/send|发送/i.test(e.getAttribute('aria-label')||e.innerText));"
            "if(b)b.click();return !!b"
        ):
            raise RuntimeError("send")

    async def submit(value):
        await fill(value)
        await click_send(value)
        await asyncio.sleep(1.2)

    async def matches(series):
        return await chat(
            "const seq="
            + json.dumps(series)
            + ";return JSON.stringify(rows.flatMap(r=>seq.filter(v=>r.includes(v))))===JSON.stringify(seq)"
        )

    async def read_order(markers):
        result = await chat(
            "const seq=" + json.dumps(markers) + ";return rows.flatMap(r=>seq.flatMap((v,i)=>r.includes(v)?[i]:[]))"
        )
        if not isinstance(result, list):
            raise ValueError("missing transcript")
        return result

    async def dual():
        pc, chat_pc = await operator(peer(lab, accounts[0]))
        try:
            if not await operator(contains_only(chat_pc, seq[0])):
                raise ValueError("unbound PC")
            tokens = [tag + "-from-pc", tag + "-from-phone", tag + "-dual-reply"]
            await operator(field(chat_pc).fill(tokens[0]))
            await fill(tokens[1])
            span = await together(lambda: operator(field(chat_pc).press("Enter")), lambda: click_send(tokens[1]))
            for token in tokens[:2]:
                await operator(settled(lambda: messages(lab.panel), token))
            await operator(lab.say(tag, tokens[2]))
            await asyncio.sleep(1.5)
            desk_order = project(await operator(messages(lab.panel)), tokens)
            pc_order = project(await operator(messages(chat_pc)), tokens)
            phone_order = await read_order(tokens)
            observe(
                lab,
                "MC-19",
                dict(
                    双端并发=span,
                    三方顺序一致=same(
                        [pc_order, phone_order, sorted(desk_order), desk_order[-1:]],
                        [desk_order, desk_order, [0, 1, 2], [2]],
                    ),
                ),
                client=client,
                details={**details, "order": {"pc": pc_order, "peer": phone_order, "staff": desk_order}},
            )
        finally:
            await operator(pc.close())

    async def contains_only(f, value):
        return (await messages(f)).count(value) == 1

    async def login(account):
        nonlocal step, owned
        step = "主站账号入口"
        await navigate(HOME + "/my")
        if not await js("return click(/^REGISTER$|^注册$/i)"):
            raise RuntimeError("not anonymous")
        await asyncio.sleep(1.4)
        step = "登录方式"
        for pattern in ("already have an account", "phone number"):
            if not await js("return click(/" + pattern + "/i)"):
                raise RuntimeError("login control")
            await asyncio.sleep(1)
        step = "区号"
        prefix = json.dumps("+" + str(int(account["country_code"])))
        region = (
            "const code=" + prefix + ",selected=document.querySelector('.register-mobile .select-selected');"
            "const matches=el=>el&&el.offsetWidth&&el.innerText.trim().split(/\\s/)[0]===code;"
        )
        if not await js(region + "return !!matches(selected)"):
            if not await js(region + "if(!selected)return false;selected.click();return true"):
                raise RuntimeError("country code")
            await asyncio.sleep(0.8)
            if not await js(
                region + "const item=elements.reverse().find(x=>!x.closest('.select-selected')&&matches(x));"
                "if(item)item.click();return !!item"
            ):
                raise RuntimeError("country option")
            await asyncio.sleep(0.8)
        if not await js(region + "return !!matches(selected)"):
            raise RuntimeError("region mismatch")
        step = "凭据输入"
        for kind, value in (("tel", account["phone"]), ("password", account["password"])):
            if not await js(
                "const el=document.querySelector('.register-content input[type=" + kind + "]');"
                "if(!el||!el.offsetWidth)return false"
                ";Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,"
                + json.dumps(value)
                + ");el.dispatchEvent(new Event('input',{bubbles:true}));return true"
            ):
                raise RuntimeError("login field")
            await asyncio.sleep(0.45)
        step = "登录确认"
        if not await js(
            "const e=elements.reverse().find(e=>e.closest('.register-content')&&/^login$/i.test(e.innerText.trim()))"
            ";if(e)e.click();return !!e"
        ):
            raise RuntimeError("confirm")
        owned = True
        await asyncio.sleep(4)
        if not await js(
            "return !!document.querySelector('.homeHeader-avatar,.homeHeader-avatarImage')"
            "&&!elements.some(e=>/^REGISTER$/i.test(e.innerText.trim()))"
            "&&!document.querySelector('.register-content input[type=password]')"
        ):
            raise RuntimeError("not authenticated")

    async def logout():
        nonlocal owned
        await navigate(HOME + "/my/setting")
        clicked = await js("return click(/^log ?out$|^退出登录$/i)")
        await asyncio.sleep(2)
        if clicked:
            await js("""const dlg=document.querySelector('[role=dialog],dialog,.MuiDialog-root');
            if(!dlg||!/log ?out|退出登录/i.test(dlg.innerText))return false;
            const ok=[...dlg.querySelectorAll('button')].filter(e=>e.offsetWidth&&
                /^(log ?out|退出登录|确定|确认|confirm|ok|yes)$/i.test(e.innerText.trim()));
            if(ok.length===1)ok[0].click();return ok.length===1""")
            await asyncio.sleep(1)
        await navigate(HOME + "/my")
        if not await js(
            "return !document.querySelector('.homeHeader-avatar,.homeHeader-avatarImage')"
            "&&elements.some(e=>/^(register|注册)$/i.test(e.innerText.trim()))"
        ):
            raise RuntimeError("logout incomplete")
        owned = False
        return bool(clicked)

    pc_b = None
    owned = False
    seq = [tag + "-visitor", tag + "-wait"]

    async def take():
        await lab.pick(tag)
        anonymous = not (await identity(lab))["logged"]
        await lab.take(tag)
        return anonymous, ledger(await messages(lab.panel), seq)

    try:
        if not await js("return location.pathname==='/customer-service'"):
            lab.missing(keys, "未确认主站测试页面", "CAPABILITY_GAP", client)
            return
        ready = await chat(
            "return !!box&&!box.value&&!!hand&&!/等待人工|"
            "等待接入|waiting for|agent (has )?(joined|connected)|人工客服已接入/i.test(document.body.innerText)"
        )
        if ready is None:
            lab.missing(keys, "跨域窗口未取得可验证上下文", "CAPABILITY_GAP", client)
            return
        if not ready or (
            await chat("return rows.length>1")
            and not (
                client == CHANNELS[2]
                and lab.scope["resume"]
                and os.getenv(f"QA_CARE_MERGE_IDLE_{lab.es.project_id}") == "1"
            )
        ):
            lab.missing(keys, "历史合并未授权、非空闲或有草稿", "BLOCKED_RESOURCE", client)
            return
        step = "访客身份核验"
        await navigate(HOME + "/my")
        anonymous = await js(
            "return !document.querySelector('.homeHeader-avatar,.homeHeader-avatarImage')"
            "&&elements.some(e=>/^(register|注册)$/i.test(e.innerText.trim()))"
        )
        if not anonymous:
            lab.missing(keys, "已有主站登录或无法确认匿名身份，保留现有账号", "BLOCKED_RESOURCE", client)
            return
        await reopen()
        if not await chat(
            "return !!box&&!box.value&&!!hand&&!/等待人工|等待接入|waiting for|"
            "agent (has )?(joined|connected)|人工客服已接入/i.test(document.body.innerText)"
        ):
            lab.missing(keys, "重开后未确认访客空闲", "BLOCKED_RESOURCE", client)
            return
        step = "访客收发"
        await submit(seq[0])
        if not await matches(seq[:1]):
            raise RuntimeError("visitor receipt")
        lab.opened[tag] = ""
        if not await chat("if(!hand)return false;hand.click();return true"):
            lab.opened.pop(tag)
            raise RuntimeError("handoff")
        await asyncio.sleep(1)
        await submit(seq[1])
        anonymous, desk = await operator(take())
        if not anonymous:
            lab.missing(keys, "坐席端已显示会员登录，无法证明匿名合并", "BLOCKED_RESOURCE", client)
            return
        record("MC-01", 匿名咨询=anonymous and await matches(seq))
        record("MC-02", 排队后接入=desk and await matches(seq) and bool(await chat("return !hand")))
        record("MEM-01", 匿名已验证=anonymous, 工作台可追溯=desk, 访客可追溯=await matches(seq))
        seq.append(tag + "-reply")
        await operator(lab.say(tag, seq[-1]))
        await login(accounts[0])
        step = "会员合并"
        await reopen()
        who = await operator(identity(lab))
        await operator(lab.guard(tag))
        linked = who["logged"] and who["owner"]
        record("MEM-02", 匿名及排队消息顺序次数=await matches(seq), 登录接待不中断=linked)
        if not linked:
            return
        record("MC-03", 原坐席=linked, 合并有序=await matches(seq) and ledger(await operator(messages(lab.panel)), seq))
        if "MC-11" in chosen:
            try:
                pc_b, other = await operator(peer(lab, accounts[1]))
            except Exception as exc:
                lab.missing("MC-11", issue(exc), client=client)
        seq.extend([tag + "-member", tag + "-answer"])
        await submit(seq[-2])
        await operator(lab.say(tag, seq[-1]))
        record(
            "MEM-04",
            原坐席持续接待=linked,
            双向交流=await matches(seq) and ledger(await operator(messages(lab.panel)), seq),
        )
        record("MC-04", 续聊一次=await matches(seq) and ledger(await operator(messages(lab.panel)), seq))
        if pc_b:
            staff_rows = await operator(messages(lab.panel))
            b_rows = await operator(messages(other))
            observe(
                lab,
                "MC-11",
                dict(
                    手机工作台各一次=same(
                        [await read_order(seq[-2:]), project(staff_rows, seq[-2:])], [[0, 1], [0, 1]]
                    ),
                    他人不可见=count(sum(tag in v for v in b_rows), 0),
                ),
                client=client,
                details=details,
            )
            await operator(pc_b.close())
            pc_b = None
        if "MC-19" in chosen:
            try:
                await dual()
            except Exception as exc:
                lab.missing("MC-19", issue(exc), client=client)
        step = "跨端历史"
        reference = getattr(lab, "member_marker", None)
        await navigate(HOME + "/my")
        seq.append(tag + "-offline")
        await operator(lab.say(tag, seq[-1]))
        await reopen()
        current = await operator(identity(lab))
        if reference and current["logged"] and current["owner"]:
            record("MEM-08", 另一设备登录=linked, 离线回复一次=await matches(seq), 本人历史=await matches([reference]))
        lab.member_marker = seq[-1]
        merge = "MC-10" in chosen
        if not merge:
            await operator(lab.end(tag))
        step = "退出隔离"
        explicit_exit = await logout()
        if not explicit_exit:
            lab.missing("MC-07 MC-25 MEM-06", "重开设置页时已匿名，无法证明主动退出", client=client)
        await reopen()
        private = await chat("return !document.body.innerText.includes(" + json.dumps(tag) + ")&&!box.value")
        if explicit_exit:
            record("MC-07", 退出隔离=private)
            record("MEM-06", 退出关闭=private, 匿名无旧正文草稿=private)
        if not private:
            return
        if explicit_exit and "MC-25" in chosen:
            await navigate(HOME + "/q/news")
            if await js("history.back();return true"):
                await asyncio.sleep(3)
                if await js("return location.pathname==='/customer-service'"):
                    if not await chat("return !!box") and not await js("return !!document.querySelector('iframe')"):
                        await evaluate.tap_support()
                        await asyncio.sleep(2)
                    hit = await chat(
                        "return box?Number((document.body.innerText+box.value).includes(" + json.dumps(tag) + ")):null"
                    )
                    if hit is not None:
                        observe(
                            lab,
                            "MC-25",
                            dict(返回无泄露=count(hit, 0), 重开无泄露=count(int(not private), 0)),
                            client=client,
                            details=details,
                        )
                        if hit:
                            return
        await login(accounts[1])
        await reopen()
        clean = await chat("return !document.body.innerText.includes(" + json.dumps(tag) + ")&&!box.value")
        record("MEM-07", 换号后无原账号内容=clean)
        await logout()
        if not clean:
            return
        await reopen()
        fresh = tag + "-new"
        await submit(fresh)
        await login(accounts[0])
        await reopen()
        if merge:
            await operator(lab.guard(tag))
            current = await operator(identity(lab))
            order = await read_order([*seq, fresh])
            observe(
                lab,
                "MC-10",
                dict(
                    七条有序=["sequence", order, 7],
                    原人接待=count(int(current["logged"] and current["owner"])),
                    离线恢复=count(order.count(5)),
                ),
                client=client,
                details=details,
            )
            await operator(lab.end(tag))
        record("MEM-05", 旧会员和新访客合并=await matches([*seq, fresh]), 无其他账号=clean)
    except Exception as exc:
        lab.missing(keys, step + " " + issue(exc), client=client)
    finally:
        if pc_b:
            await operator(pc_b.close())
        if owned:
            try:
                await logout()
            except Exception:
                lab.snapshot["unsafe"] = True
                lab.note("会员退出待核验")
        if tag in lab.opened:
            await operator(lab.finish_guests())

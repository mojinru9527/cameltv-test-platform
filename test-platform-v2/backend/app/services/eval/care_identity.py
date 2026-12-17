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
    keys = " ".join(MEMBER)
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
            details={"model": proof.get("device_model"), "conversation": tag},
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

    async def submit(value):
        if not await chat(
            "if(!box||box.value)return false"
            ";Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(box,"
            + json.dumps(value)
            + ");box.dispatchEvent(new Event('input',{bubbles:true}));return true"
        ):
            raise RuntimeError("input")
        await asyncio.sleep(0.4)
        if not await chat(
            "if(!box||box.value!==" + json.dumps(value) + ")return false"
            ";const b=buttons.find(e=>/send|发送/i.test(e.getAttribute('aria-label')||e.innerText));"
            "if(b)b.click();return !!b"
        ):
            raise RuntimeError("send")
        await asyncio.sleep(1.2)

    async def matches(series):
        return await chat(
            "const seq="
            + json.dumps(series)
            + ";return JSON.stringify(rows.flatMap(r=>seq.filter(v=>r.includes(v))))===JSON.stringify(seq)"
        )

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
        if not await js("return click(/^log out$|^退出登录$/i)"):
            raise RuntimeError("logout")
        await asyncio.sleep(2)
        await navigate(HOME + "/my")
        if not await js("return elements.some(e=>/^REGISTER$/i.test(e.innerText.trim()))"):
            raise RuntimeError("logout incomplete")
        owned = False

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
        seq.extend([tag + "-member", tag + "-answer"])
        await submit(seq[-2])
        await operator(lab.say(tag, seq[-1]))
        record(
            "MEM-04",
            原坐席持续接待=linked,
            双向交流=await matches(seq) and ledger(await operator(messages(lab.panel)), seq),
        )
        step = "跨端历史"
        reference = getattr(lab, "member_marker", None)
        await navigate(HOME + "/my")
        seq.append(tag + "-offline")
        await operator(lab.say(tag, seq[-1]))
        await reopen()
        if reference:
            record("MEM-08", 另一设备登录=linked, 离线回复一次=await matches(seq), 本人历史=await matches([reference]))
        lab.member_marker = seq[-1]
        await operator(lab.end(tag))
        step = "退出隔离"
        await logout()
        await reopen()
        private = await chat("return !document.body.innerText.includes(" + json.dumps(tag) + ")&&!box.value")
        record("MEM-06", 退出关闭=private, 匿名无旧正文草稿=private)
        if not private:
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
        record("MEM-05", 旧会员和新访客合并=await matches([*seq, fresh]), 无其他账号=clean)
    except Exception as exc:
        lab.missing(keys, step + " " + issue(exc), client=client)
    finally:
        if owned:
            try:
                await logout()
            except Exception:
                lab.snapshot["unsafe"] = True
                lab.note("会员退出待核验")
        if tag in lab.opened:
            await operator(lab.finish_guests())

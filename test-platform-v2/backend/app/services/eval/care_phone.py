"""Real device visit keeps the browser lease until the operator's response is observed."""

from __future__ import annotations
import asyncio
import re
import json
from app.services.eval.care import PORTAL
from app.services.eval.care_scope import ENTRY, MEMBER
from app.services.eval.care_journey import issue, messages
from app.services.eval.mobile_h5 import store_screenshots
from app.services.eval.planning import CHANNELS

BUTTONS = r"""[...document.querySelectorAll('button')].filter(e=>!e.disabled&&e.getBoundingClientRect().width>0)"""
HAND = r"/^(?:联系)?人工客服$|talk to an agent|live agent|human (agent|support)|contact (customer service|support)/i"
ACTIVE = r"/人工客服已接入|agent (has )?(joined|connected)|connected to (an? )?(agent|human)|live agent connected/i"
WAIT = r"/等待人工|waiting|queue|connecting/i"


async def mobile(lab, client):
    from app.qa_agent.mobile_devices import visit_browser_on_client
    from app.qa_agent.mobile_page import care_observer

    loop = asyncio.get_running_loop()
    tag = lab.tag + ("-D" if client == CHANNELS[2] else "-I")
    reply = tag + "-response"

    async def staff():
        await lab.pick(tag)
        delivered = (await messages(lab.panel)).count(tag) == 1
        await lab.take(tag)
        await lab.say(tag, reply)
        return delivered

    async def run(target, key):
        facts = {}
        details = {}

        async def observe(obs, evaluate, screenshot):
            async def js(expr):
                code = (
                    "(()=>{if(location.href!=="
                    + json.dumps(target)
                    + "||document.visibilityState!=='visible')return null;const buttons="
                    + BUTTONS
                    + ";const text=document.body.innerText;"
                    + expr
                    + "})()"
                )
                value = await evaluate(code)
                if value is None:
                    raise RuntimeError("target changed")
                return value

            if target == ENTRY:
                await asyncio.sleep(3.5)
                frame = getattr(evaluate, "support_frame", None)
                opened = await js(
                    "if([...document.querySelectorAll('iframe')].some(e=>e.offsetWidth&&e.offsetHeight))return true;"
                    "const b=buttons.find(e=>/online support|在线客服/i.test(e.innerText));"
                    "if(!b)return false;window.__careOriginSeen=false;"
                    "window.addEventListener('message',e=>{if(e.origin==='" + PORTAL.rstrip("/") + "'&&"
                    "[...document.querySelectorAll('iframe')].some(f=>f.contentWindow===e.source))"
                    "window.__careOriginSeen=true});return true"
                )
                if opened and not await js("return !!document.querySelector('iframe')"):
                    tap = getattr(evaluate, "tap_support", None)
                    opened = bool(tap and await tap())
                details["entry_click"] = opened
                if opened:
                    for attempt in range(14):
                        await asyncio.sleep(0.75)
                        visible = await js(
                            "return [...document.querySelectorAll('iframe')].some(e=>"
                            "e.getBoundingClientRect().width>0&&e.getBoundingClientRect().height>0)"
                        )
                        verified = await js(
                            "return !!window.__careOriginSeen||performance.getEntriesByType('resource')"
                            ".some(e=>e.name.startsWith('" + PORTAL + "support/'))"
                        )
                        if frame and not (visible and verified):
                            try:
                                content = await frame(
                                    "!!document.querySelector('textarea')&&document.visibilityState==='visible'"
                                )
                                if content is True:
                                    visible = verified = True
                            except Exception as exc:
                                details["frame_error"] = type(exc).__name__
                        if visible and verified:
                            break
                        if attempt == 6 and not visible and not verified and not obs.get("care_frame_http"):
                            tap = getattr(evaluate, "tap_support", None)
                            if tap and not await js("return !!document.querySelector('iframe')"):
                                await tap()
                    details.update(
                        window_visible=bool(visible),
                        source_confirmed=bool(verified),
                        attempts=attempt + 1,
                        console_categories=obs.get("console_errors", [])[:4],
                    )
                    facts["主站客服窗口可见"] = visible or None
                    facts["客服来源"] = verified or obs.get("care_frame_http") in (200, 304) or None
                    details["frame_http"] = obs.get("care_frame_http")
                    if visible and facts["客服来源"] and lab.staff and lab.scope.get("member_write"):
                        from app.services.eval.care_identity import member_phone

                        await asyncio.sleep(2.2)
                        await member_phone(
                            lab,
                            client,
                            loop,
                            evaluate,
                            getattr(evaluate, "support_frame", None),
                            obs.get("client_evidence", {}),
                        )
                return
            resumed = bool(obs.get("care", {}).get("resumed"))
            if resumed and not lab.scope.get("resume"):
                lab.missing(key, "保留旧访客，需显式允许沿用空闲测试访客复测", "BLOCKED_RESOURCE", client)
                return
            idle = (
                "buttons.some(e=>" + HAND + ".test(e.innerText))&&!" + ACTIVE + ".test(text)&&!" + WAIT + ".test(text)"
            )
            if not await js("const e=document.querySelector('textarea:not(:disabled)');return !!e&&!e.value&&" + idle):
                lab.missing(key, "非空闲、有草稿或未能确认状态，未发消息", "BLOCKED_RESOURCE", client)
                return
            details["resumed"] = resumed
            if not await js(
                """const e=document.querySelector('textarea:not(:disabled)');
              if(!e||e.value||!!localStorage.getItem('care-activated')!=="""
                + json.dumps(resumed)
                + """||!("""
                + idle
                + """))return false;
              Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e,'"""
                + tag
                + """');
              e.dispatchEvent(new Event('input',{bubbles:true}));return true"""
            ):
                return
            await asyncio.sleep(0.4)
            if not await js(
                r"""const e=document.querySelector('textarea');if(e.value!=='"""
                + tag
                + r"""')return false;
                const send=buttons.find(b=>/发送消息|^send/i.test(
                    b.ariaLabel||b.getAttribute('aria-label')||b.innerText)||
                    b.getAttribute('type')==='submit');
                if(send)send.click();else e.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',
                    code:'Enter',bubbles:true,cancelable:true}));return true"""
            ):
                return
            await asyncio.sleep(1.5)
            token = await js(
                "return text.includes('" + tag + "')?(localStorage.getItem('care-activated')||'').slice(0,8):''"
            )
            if not re.fullmatch("[a-zA-Z0-9-]{8}", token):
                raise ValueError("no acknowledgement")
            details.update(conversation=token, messages=[tag, reply])
            lab.opened[tag] = token
            if not await js(
                "const b=buttons.find(e=>" + HAND + ".test(e.innerText));if(!b)return false;b.click();return true"
            ):
                lab.opened.pop(tag)
                raise ValueError("no handoff")
            await asyncio.sleep(1)
            facts["等待推送"] = await js("return " + WAIT + ".test(text)") or None
            facts["手机到工作台"] = await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(staff(), loop))
            await asyncio.sleep(1)
            seen = (
                "return [...document.querySelectorAll('article')].filter(e=>e.innerText.includes('"
                + reply
                + "')).length"
            )
            facts["坐席回复次数"] = (await js(seen), 1)
            facts["人工接入"] = await js("return " + ACTIVE + ".test(text)") or None
            if not resumed:
                details["screenshots"] = store_screenshots(
                    lab.es.project_id, lab.es.id, {"screenshot_png": await screenshot(obs["mobile_checks"])}
                )
                facts["实机画面"] = bool(details["screenshots"]) or None
            else:
                facts["仅核对本轮发言次数"] = (
                    await js(
                        "return [...document.querySelectorAll('article')].filter(e=>e.innerText.includes('"
                        + tag
                        + "')).length"
                    ),
                    2,
                )
            await js("setTimeout(()=>location.reload(),50);return true")
            await asyncio.sleep(3.4)
            samples = []
            for _ in range(10):
                samples.append(await js(seen))
                if samples[-1] or len(samples) >= 10:
                    break
                await asyncio.sleep(0.65)
            details["reload_counts"] = samples
            facts["重载回复次数"] = (samples[-1], 1)
            await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(lab.end(tag), loop))
            await asyncio.sleep(1)
            facts["恢复人工入口"] = await js("return buttons.some(e=>" + HAND + ".test(e.innerText))")

        token = care_observer.set(observe)
        try:
            observed = await asyncio.to_thread(
                visit_browser_on_client,
                target,
                client_target=client,
                owner=f"eval:{lab.es.id}:care",
                timeout_seconds=315 if target == ENTRY and lab.scope.get("member_write") else 75,
            )
            proof = observed.get("client_evidence", {})
            if facts:
                lab.record(
                    key,
                    reason="主站入口已触发，窗口或来源缺证" if key == "CARE-HOST" and not all(facts.values()) else "",
                    client=client,
                    details={**details, "model": proof.get("device_model")},
                    实机=proof.get("real_device") or None,
                    目标端=proof.get("client_kind") == client,
                    **facts,
                )
            else:
                lab.missing(key, "未识别可操作入口或未获得设备观测", client=client)
        except Exception as exc:
            lab.missing(
                key,
                issue(exc),
                "CAPABILITY_GAP" if facts or (key == "CARE-E2E" and tag in lab.opened) else "BLOCKED_RESOURCE",
                client,
            )
        finally:
            care_observer.reset(token)

    if lab.staff and lab.scope["exchange"]:
        await run(PORTAL, "CARE-E2E")
    if lab.scope["host"] and not lab.opened:
        await run(ENTRY, "CARE-HOST")
        lab.missing(" ".join(MEMBER), "主站跨域客服窗口尚未取得实机会员登录和身份对账证据", client=client)

"""USB Safari WebInspector driver. Use a foreground test tab, never an unrelated application."""

from __future__ import annotations

import asyncio
import base64
import json
from contextlib import suppress
from typing import Any

from app.qa_agent.mobile_page import BrowserEvents, capture, same_origin, test_tab_matches


async def find_page(inspector: Any, safari: Any, url: str) -> Any:
    for _ in range(15):
        await inspector.get_open_pages()
        pages = inspector.application_pages.get(safari.id_, {})
        candidates = sorted(pages.values(), key=lambda p: p.id_, reverse=True)
        for page in candidates:
            # These two fixed Test5 surfaces are used consecutively in one acceptance run.
            if test_tab_matches(page.web_url or "", url) or page.web_url in (
                "about:blank",
                "favorites://",
                "about:startpage",
            ):
                return page
        await asyncio.sleep(0.3)
    raise RuntimeError("请在 iPhone Safari 前台打开测试站或空白页并开启网页检查器")


async def _actions(evaluate: Any, actions: list[dict], wait_selector: str, url: str) -> None:
    steps = ([{"type": "wait_selector", "selector": wait_selector}] if wait_selector else []) + actions
    for action in steps:
        kind = action.get("type")
        sel = json.dumps(str(action.get("selector", "")))
        element = f"document.querySelector({sel})"
        if kind == "wait_ms":
            await asyncio.sleep(max(0.05, int(action.get("ms") or 500) / 1000))
        elif kind == "wait_selector":
            async with asyncio.timeout(8):
                while not await evaluate(f"Boolean({element})"):
                    await asyncio.sleep(0.25)
        elif kind == "scroll":
            await evaluate(f"window.scrollBy(0,{int(action.get('y', action.get('delta_y', 500)))})")
        elif kind in {"click", "tap", "fill", "press"}:
            if not same_origin(str(await evaluate("location.href")), url):
                raise RuntimeError("Safari 已离开目标站点")
            effect = "el.click()"
            if kind == "fill":
                value = json.dumps(str(action.get("value", "")))
                effect = f"el.value={value}; el.dispatchEvent(new Event('input',{{bubbles:true}}))"
            elif kind == "press":
                key = json.dumps(str(action.get("key", "Enter")))
                effect = f"el.dispatchEvent(new KeyboardEvent('keydown',{{key:{key},bubbles:true}}))"
            if not await evaluate(f"(() => {{const el={element}; if(!el)return false; {effect}; return true}})()"):
                raise RuntimeError("Safari 未找到操作目标")
        else:
            raise ValueError("Safari 不支持此操作")
        await asyncio.sleep(0.25)


async def visit(url: str, device: Any, actions: list[dict], wait_selector: str, news: bool) -> dict:
    from pymobiledevice3.lockdown import create_using_usbmux
    from pymobiledevice3.services.webinspector import WebinspectorService

    if not device.serial_or_udid:
        raise ValueError("iPhone 缺少设备标识")
    lockdown = await create_using_usbmux(serial=device.serial_or_udid, autopair=False)
    inspector = WebinspectorService(lockdown=lockdown)
    obs: dict[str, Any] = {
        "network_observed": False,
        "popups": [],
        "forbidden_popups": [],
        "visible_selectors": {},
        "occluded_selectors": [],
        "interactive_dom_snapshot": [],
        "console_observed": False,
        "screenshot_png": b"",
        "client_evidence": {
            "client_kind": "ios_real_safari",
            "real_device": True,
            "device_id": device.device_id,
            "device_model": device.model,
            "os_version": device.os_version,
            "browser_name": "Safari",
            "browser_version": device.browser_version,
            "connection_mode": "usb_webinspector",
        },
    }
    session = None
    try:
        await inspector.connect()
        safari = await inspector.open_app("com.apple.mobilesafari")
        if safari.bundle != "com.apple.mobilesafari":
            raise RuntimeError("应用不是 Safari")
        page = await find_page(inspector, safari, url)
        session = await asyncio.wait_for(inspector.inspector_session(safari, page), 6)
        events = BrowserEvents(obs, url)
        # Register both messages: the library's repeat handler expects its own last-message cache.
        # Unknown WebKit events may contain raw cookies or signed URLs. The upstream
        # fallback logs their entire payload. Drop unused notifications before dispatch.
        dispatch = session.response_methods["Target.dispatchMessageFromTarget"]

        def filtered(message: dict) -> None:
            inner = json.loads(message["params"]["message"])
            if "id" in inner or inner.get("method") in session.response_methods:
                dispatch(message)

        session.response_methods["Target.dispatchMessageFromTarget"] = filtered
        for name in (
            "Network.responseReceived",
            "Network.requestWillBeSent",
            "Network.loadingFailed",
            "Network.loadingFinished",
            "Network.webSocketFrameError",
            "Console.messageAdded",
            "Console.messageRepeatCountUpdated",
        ):
            session.response_methods[name] = events.receive

        async def send(method: str, **params: Any) -> dict:
            reply = await asyncio.wait_for(session.send_command(method, **params), 5)
            message = json.loads(reply["params"]["message"]) if session.target_id else reply
            if "result" not in message:
                raise RuntimeError("WebInspector 未返回可验证结果")
            return message["result"]

        async def evaluate(script: str) -> Any:
            return await asyncio.wait_for(session.runtime_evaluate(script, return_by_value=True), 5)

        async def screenshot(layout: dict) -> bytes:
            with suppress(RuntimeError, TimeoutError, ValueError, KeyError):
                result = await send(
                    "Page.snapshotRect",
                    x=0,
                    y=0,
                    width=layout["viewport_width"],
                    height=layout["viewport_height"],
                    coordinateSystem="Viewport",
                )
                prefix = "data:image/png;base64,"
                if result["dataURL"].startswith(prefix):
                    return base64.b64decode(result["dataURL"][len(prefix) :], validate=True)
            return b""

        if await evaluate("document.visibilityState") != "visible":
            raise RuntimeError("目标 Safari 标签页未在前台")
        if url == "https://camelive-g3-test5.elelive.cn/customer-service":
            contexts = {}

            def register(message):
                info = message.get("params", {}).get("context", {})
                if info.get("frameId") and info.get("id") is not None:
                    contexts[info["frameId"]] = info["id"]

            session.response_methods["Runtime.executionContextCreated"] = register

            async def support_frame(script):
                tree = (await send("Page.getResourceTree"))["frameTree"]
                if tree["frame"]["url"] != url:
                    return None
                # Safari can omit cross-origin children from Page.getResourceTree.
                # Check each page context before evaluating any visitor action.
                valid = []
                for context in list(contexts.values()):
                    try:
                        probe = await send(
                            "Runtime.evaluate",
                            expression="window!==top && "
                            "location.origin==='https://camel-care-frontend-test5.elelive.cn' && "
                            "location.pathname.startsWith('/support/')",
                            contextId=context,
                            returnByValue=True,
                        )
                        if probe.get("result", {}).get("value") is True:
                            valid.append(context)
                    except RuntimeError:
                        continue
                if len(set(valid)) != 1:
                    return None
                result = await send("Runtime.evaluate", expression=script, contextId=valid[0], returnByValue=True)
                return result.get("result", {}).get("value")

            async def tap_support():
                response = await send(
                    "Runtime.evaluate",
                    expression="""(()=>{
                      if(location.href!=='https://camelive-g3-test5.elelive.cn/customer-service'||
                         document.visibilityState!=='visible'||document.querySelector('iframe'))return false;
                      const items=[...document.querySelectorAll('button')].filter(e=>e.offsetWidth&&!e.disabled&&
                        /^(online support|在线客服)$/i.test(e.innerText.trim()));
                      if(items.length!==1)return false;
                      items[0].click();return true;
                    })()""",
                    emulateUserGesture=True,
                    returnByValue=True,
                )
                return response.get("result", {}).get("value") is True

            evaluate.tap_support = tap_support  # type: ignore[attr-defined]
            evaluate.support_frame = support_frame  # type: ignore[attr-defined]
            await send("Runtime.enable")
            await send("Page.enable")
        await send("Network.enable")
        await send("Console.enable")
        await asyncio.sleep(0.3)
        events.reset()  # Discard WebKit's buffered log for the previous page.
        obs.update(network_observed=True, console_observed=True)
        # JSON encoding avoids interpolating URL characters as executable JavaScript.
        await evaluate(f"location.assign({json.dumps(url)})")
        await asyncio.sleep(2)
        while not await evaluate("document.body && document.readyState!='loading'"):
            await asyncio.sleep(0.3)
        await _actions(evaluate, actions, wait_selector, url)
        await capture(obs, url, evaluate, screenshot, news=news, settle=8.0)
        if session._receive_task.done():
            obs.update(network_observed=False, console_observed=False)
        return obs
    finally:
        if session is not None:
            session._receive_task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await session._receive_task
        try:
            await inspector.close()
        finally:
            await lockdown.close()

"""Business probes confined to this evaluation's own marked visitors."""

from __future__ import annotations

import asyncio
import re

from app.services.eval.care import PORTAL
from app.services.eval.care_archive import owned_history
from app.services.eval.care_events import count, same, observe, present, series
from app.services.eval.care_journey import guest, button, field, send, messages, settled
from app.services.eval.care_retest import accept
from app.services.eval.care_routes import DESK
from app.services.eval.care_timing import fail_post
from app.services.eval.care_translation_flows import preview, confirm
from app.services.eval.care_languages import language


async def translated(lab, visitor, x, second, y):
    await lab.pick(x)
    before = await messages(visitor)
    draft = "请确认直播线路。"
    text = await preview(lab, x, draft, "英语")
    panel = await lab.panel.inner_text()
    await confirm(lab, x, text)
    rows = await settled(lambda: messages(visitor), text)
    other = await messages(second)
    await language(lab.panel, "阿拉伯语")
    after = await messages(visitor)
    observe(
        lab,
        "CHAT-01",
        dict(
            目标可辨=count(int("英语" in panel)),
            预览实收一致=same([len(rows) - len(before), rows.count(text), other.count(text)], [1, 1, 0]),
            原文未泄露=count(rows.count(draft), 0),
            历史不变=count(int(rows == after)),
        ),
    )


async def interrupted(lab, visitor, x, second, y):
    await lab.pick(x)
    before = await messages(visitor)
    original = await messages(second)
    marker = x + "-retry"
    await language(lab.panel, "英语")
    await field(lab.panel).fill(marker)
    async with fail_post(lab.staff, r"/translat") as hits:
        await button(lab.panel, "翻译回复").first.click()
        await asyncio.sleep(1.5)
    if not hits:
        raise ValueError("no controlled failure")
    await lab.pick(y)
    isolated = marker not in await field(lab.panel).input_value()
    await lab.pick(x)
    recovered = await field(lab.panel).input_value() == marker
    clean = before == await messages(visitor) and original == await messages(second)
    delivered = None
    if clean and isolated and recovered:
        await field(lab.panel).fill("")
        reply = x + "-explicit"
        await lab.say(x, reply)
        delivered = same([(await messages(visitor)).count(reply), (await messages(second)).count(reply)], [1, 0])
    observe(
        lab,
        "CHAT-02",
        dict(
            失败未投递=same([int(clean), int(isolated)], [1, 1]), 草稿恢复=count(int(recovered)), 仅本人一次=delivered
        ),
    )


async def switch_translation(lab, a, x, b, y):
    await lab.pick(x)
    note = x + " please check the match"
    await send(a, note)
    line = lab.panel.locator("article").filter(has_text=note).last
    hold = asyncio.Event()
    arrived = asyncio.Event()
    pattern = re.compile("/translat")

    async def delay(route):
        response = await route.fetch()
        arrived.set()
        await hold.wait()
        await route.fulfill(response=response)

    await lab.staff.route(pattern, delay, times=1)
    try:
        await line.get_by_text("翻译", exact=True).first.click()
        await asyncio.wait_for(arrived.wait(), 16)
        await lab.pick(y)
        hold.set()
        await asyncio.sleep(1)
        private = note not in await lab.panel.inner_text()
        await lab.pick(x)
        if not await line.locator(".chat-bubble p").nth(1).is_visible():
            await asyncio.sleep(1)
        if not await line.locator(".chat-bubble p").nth(1).is_visible():
            observe(
                lab,
                "INB-08",
                dict(原文保留=count(int(note in await messages(lab.panel)))),
                reason="切回后未见译文，未验证按需重新展开策略",
            )
            return
        translated = await line.locator(".chat-bubble p").nth(1).inner_text()
        exact = note in await messages(lab.panel)
        target = await preview(lab, x, "请切换线路", "英语")
        await confirm(lab, x, target)
        observe(
            lab,
            "INB-08",
            dict(
                译文归位=present([len(translated)]),
                原文保留=count(int(exact)),
                他人隔离=same([int(private), (await messages(b)).count(translated)], [1, 0]),
                实收明确=same([(await messages(a)).count(target), (await messages(b)).count(target)], [1, 0]),
            ),
        )
    finally:
        hold.set()
        await lab.staff.unroute(pattern, delay)


async def history(lab, a, x, b, y):
    text = x + " 测试 " + "直播" * 720
    await send(a, text)
    await lab.pick(x)
    token = lab.opened[x]
    await lab.end(x)
    await asyncio.sleep(1)
    hit = await owned_history(lab, x, token)
    if not hit:
        raise ValueError("unbound archive")
    await lab.pick(y)
    observe(
        lab,
        "ARC-06",
        dict(
            历史不可发=count(int(hit["readonly"])),
            长文完整=series(hit["words"], [x, text]),
            未串译文=count(sum(x in s for s in await messages(lab.panel)), 0),
        ),
    )


async def search(lab, a, x, b, y):
    box = lab.staff.locator("input[type=search]:visible").first

    async def tabs():
        return await lab.staff.locator("button:visible").evaluate_all(
            r"els=>els.map(e=>e.innerText.trim()).filter(s=>/^(全部|我的|待接待|接待中)\s*\d+$/.test(s))"
        )

    async def outside(tag):
        return await lab.staff.get_by_text(lab.opened[tag], exact=True).evaluate_all(
            "es=>es.filter(e=>!e.closest('.agent-chat,aside.user-info')).length"
        )

    baseline = await tabs()
    try:
        await box.fill(lab.opened[x])
        await asyncio.sleep(0.9)
        filtered = await tabs()
        hits = [await outside(x), await outside(y)]
        for label in ["待接待", "我的"]:
            await lab.staff.get_by_role("button", name=re.compile("^" + label + r"\s*\d+")).first.click()
            await asyncio.sleep(0.5)
    finally:
        await box.fill("")
        await lab.staff.get_by_role("button", name=re.compile(r"^全部\s*\d+")).first.click()
    await asyncio.sleep(0.75)
    current = await tabs()
    observe(
        lab,
        "CHAT-03",
        dict(
            搜索范围=same(hits, [1, 0]),
            页签口径=present([len(filtered)]) if len(filtered) == 4 else None,
            团队不变=None,
            清空还原=same(current, baseline) if len(baseline) == 4 else None,
        ),
        reason="团队容量需独立观测，不从会话页签推算",
    )


async def notify(lab, a, x, b, y):
    await lab.pick(x)
    box = field(lab.panel)
    marker = x + "-draft"
    await box.fill(marker)
    try:
        m = y + "-incoming"
        await send(b, m)
        await asyncio.sleep(1.1)
        focused = await box.evaluate("el=>el===document.activeElement")
        await lab.guard(x)
        target = await box.input_value() == marker
        permission = await lab.staff.evaluate("typeof Notification==='undefined'?null:Notification.permission")
        delivered = None
        if permission == "denied" and target:
            await lab.say(x, x + "-confirmed")
            delivered = count((await messages(a)).count(x + "-confirmed"))
        observe(
            lab,
            "NTF-01",
            dict(提醒未抢焦点=count(int(focused)), 目标未变=count(int(target)), 拒绝仍可聊=delivered),
            reason="需在临时上下文观测通知拒绝",
            category="BLOCKED_RESOURCE",
        )
        observe(lab, "RBA-07", dict(聊天正常=delivered), reason="双标签通知开关与拒绝恢复须独立验证")
    finally:
        await lab.guard(x)
        if await box.input_value() == marker:
            await box.fill("")


async def online(lab, a, x, b, y):
    page = await lab.staff.context.new_page()
    try:
        page.set_default_timeout(7500)
        await page.goto(PORTAL + "staff/visitors/", wait_until="domcontentloaded")
        rows = [page.locator("tbody tr").filter(has_text=lab.opened[tag]) for tag in (x, y)]
        await rows[0].first.wait_for()
        values = [await row.count() for row in rows]
        matches = [
            int(
                "接待" in (await row.first.inner_text())
                and lab.operator.lower() in (await row.first.inner_text()).lower()
            )
            for row in rows
        ]
        observe(
            lab,
            "MC-13",
            dict(两条可定位=same(values, [1, 1]), 状态归属=same(matches, [1, 1]) if any(matches) else None),
        )
    finally:
        await page.close()


async def visitor_list(lab):
    from app.services.eval.care_journey import prefix

    visitor = await guest(lab.browser)
    page = await lab.staff.context.new_page()
    page.set_default_timeout(7500)
    try:
        x = lab.tag + "-poll"
        await send(visitor, x)
        token = await prefix(visitor)
        if not re.fullmatch("[a-zA-Z0-9-]{8}", token):
            raise ValueError("no token")
        await page.goto(PORTAL + "staff/visitors/", wait_until="domcontentloaded")
        row = page.locator("tbody tr").filter(has_text=token)
        await row.first.wait_for()
        if "VIS-06" in lab.spec["journey"]:
            await page.get_by_role("button", name=re.compile("机器人接待")).first.click()
            await asyncio.sleep(0.6)
            filtered = await row.count()
            if filtered == 1:
                await row.get_by_text(re.compile("查看会话|查看聊天")).first.click()
                await page.locator("article").filter(has_text=x).first.wait_for()
                can_take = await button(page, "接手会话").count()
                await page.go_back(wait_until="domcontentloaded")
                await row.first.wait_for()
                observe(
                    lab,
                    "VIS-06",
                    dict(机器人筛选=count(filtered), 查看不抢接=count(can_take), 返回定位=count(await row.count())),
                )
        if "VIS-01" in lab.spec["journey"]:
            other = await visitor.context.new_page()
            await other.goto(PORTAL, wait_until="domcontentloaded")
            await asyncio.sleep(5.6)
            if await prefix(other) != token:
                raise ValueError("second tab not linked")
            both = await row.count()
            await other.close()
            await asyncio.sleep(5.6)
            one = await row.count()
            await visitor.close()
            for _ in range(4):
                await asyncio.sleep(5.3)
                if not await row.count():
                    break
            observe(
                lab,
                "VIS-01",
                dict(
                    轮询去重=count(both),
                    单页关闭仍在线=count(one),
                    离开可追溯=count(0, 0) if not await row.count() else None,
                ),
                reason="轮询间隔不代表离线期限",
            )
    finally:
        await page.close()
        await visitor.context.close()


async def exercise(lab):
    selected = set(lab.spec["journey"]) & DESK
    if not selected or lab.opened or lab.snapshot.get("unsafe"):
        return
    if selected & {"VIS-01", "VIS-06"}:
        await lab.attempt("VIS-01 VIS-06", lambda: visitor_list(lab))
    if "NEXT-10" in selected:
        lab.missing("NEXT-10", "需专用短时凭据和可控失效时钟，未吊销共享登录", "BLOCKED_RESOURCE")
    actions = [
        ("MC-13", online),
        ("CHAT-03", search),
        ("CHAT-01", translated),
        ("CHAT-02", interrupted),
        ("INB-08", switch_translation),
        ("NTF-01 RBA-07", notify),
        ("ARC-06", history),
    ]
    todo = [(keys, fn) for keys, fn in actions if selected.intersection(keys.split())]
    if not todo:
        return
    pages = []
    try:
        x, y = lab.tag + "-deskA", lab.tag + "-deskB"
        for key in [x, y]:
            p = await guest(lab.browser)
            pages.append(p)
            await accept(lab, p, key)
        for keys, fn in todo:
            if keys == "CHAT-02" and not lab.scope["controlled"]:
                lab.missing(keys, "未启用受控失败", "BLOCKED_PERMISSION")
                continue
            await lab.attempt(keys, lambda action=fn: action(lab, pages[0], x, pages[1], y))
    finally:
        await lab.finish_guests()
        for p in pages:
            await p.context.close()

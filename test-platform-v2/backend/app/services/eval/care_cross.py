"""Member recovery and cross-context tests, bounded to the two project fixtures."""

import asyncio
import re
import time

from app.services.eval.care_events import count, observe, project, same, series
from app.services.eval.care_journey import body, button, field, messages, send, settled
from app.services.eval.care_members import ENTRY, HOME, frame, identity, login, open_chat
from app.services.eval.care_archive import owned_history


async def together(*actions):
    gate = asyncio.Event()

    async def run(action):
        await gate.wait()
        start = time.monotonic_ns()
        await action()
        return start, time.monotonic_ns()

    tasks = [asyncio.create_task(run(a)) for a in actions]
    gate.set()
    times = await asyncio.gather(*tasks, return_exceptions=True)
    for item in times:
        if isinstance(item, BaseException):
            raise item
    return ["overlap", *times[0], *times[1]]


async def peer(lab, account, width=390):
    ctx = await lab.browser.new_context(viewport={"width": 1380, "height": 870})
    ctx.set_default_timeout(9500)
    try:
        home = await ctx.new_page()
        await home.goto(HOME + "/q/news", wait_until="domcontentloaded")
        await login(home, account)
        page = await ctx.new_page()
        await page.set_viewport_size({"width": width, "height": 844})
        await page.goto(ENTRY, wait_until="domcontentloaded")
        return ctx, await open_chat(page)
    except BaseException:
        await ctx.close()
        raise


async def simultaneous(lab, account):
    from app.services.eval.care_journey import HAND

    ctx, f = await peer(lab, account, 1380)
    tag = lab.tag + "-parallel"
    try:
        if not await f.get_by_role("button", name=HAND).first.is_visible() or await field(f).input_value():
            lab.missing("MC-19", "主体非空闲，保留原接待", "BLOCKED_RESOURCE")
            return
        # The member widget hides the anonymous visitor prefix. Bind to a unique
        # message and verify the selected panel before accepting the handoff.
        await send(f, tag)
        if tag not in (await settled(lambda: messages(f), tag) or []):
            raise ValueError("missing member marker")
        lab.opened[tag] = ""
        await f.get_by_role("button", name=HAND).first.click()
        await asyncio.sleep(0.7)
        await lab.pick(tag)
        await lab.take(tag)
        if not (await identity(lab))["logged"]:
            raise ValueError("not a member")
        await parallel(lab, tag, f, account)
    finally:
        if tag in lab.opened:
            await lab.finish_guests()
        await ctx.close()


async def parallel(lab, tag, f, account):
    ctx, second = await peer(lab, account)
    try:
        f = await open_chat(f.page)
        if tag not in await messages(second) or tag not in await messages(f):
            raise ValueError("unbound session")
        tokens = [tag + s for s in ("-pc", "-mobile", "-response")]
        await asyncio.gather(field(f).fill(tokens[0]), field(second).fill(tokens[1]))
        span = await together(lambda: field(f).press("Enter"), lambda: field(second).press("Enter"))
        await settled(lambda: messages(lab.panel), tokens[0])
        await settled(lambda: messages(lab.panel), tokens[1])
        await lab.say(tag, tokens[2])
        evidence = {}
        for role, p in [("staff", lab.panel), ("pc", f), ("peer", second)]:
            rows = await settled(lambda panel=p: messages(panel), tokens[2])
            evidence[role] = project(rows, tokens)
        desk = evidence["staff"]
        ok = sorted(desk) == [0, 1, 2] and desk[-1] == 2
        observe(
            lab,
            "MC-19",
            dict(
                双端并发=span,
                三方顺序一致=same([evidence["pc"], evidence["peer"]], [desk, desk])
                if ok
                else same([sorted(desk), desk[-1:]], [list(range(3)), [2]]),
            ),
            details={"order": evidence, "peer": "mobile_viewport", "real_device": False},
        )
    finally:
        await ctx.close()


async def offline(lab, tag, f):
    ctx = f.page.context
    value = tag + "-pending"
    box = field(f)
    await box.fill(value)
    try:
        await ctx.set_offline(True)
        await asyncio.sleep(0.8)
        await box.press("Enter")
        await asyncio.sleep(0.9)
        status = await body(f)
        flags = len(re.findall(r"pending|offline|failed|retry|sending|待发|重试|离线|发送中|重连|失败", status, re.I))
        draft = await box.input_value()
    finally:
        await ctx.set_offline(False)
    await asyncio.sleep(2.5)
    f = await open_chat(f.page)
    rows = await settled(lambda: messages(lab.panel), value)
    own = await messages(f)
    observe(
        lab,
        "MC-15",
        dict(
            待发可辨=["present", [flags + int(draft == value)]],
            恢复一次=same([rows.count(value), own.count(value)], [1, 1]),
        ),
        details={"labels": flags, "draft": draft == value},
    )


async def ticket(lab, tag, page):
    from app.services.eval.care_host_checks import close, offline_retry

    await close(page)
    hits = []

    async def drop(route):
        hits.append(1)
        await route.abort("failed")

    pat = HOME + "/api/camel-care/ticket*"
    await page.route(pat, drop, times=1)
    try:
        await button(page, "Online support").first.click()
        retry = await offline_retry(page)
        stale = tag in await body(page) or bool(frame(page) and tag in await body(frame(page)))
    finally:
        await page.unroute(pat, drop)
    if not hits:
        lab.missing("MC-18", "未命中本页取票请求")
        return
    if retry:
        await retry.click()
    f = await open_chat(page)
    observe(
        lab,
        "MC-18",
        dict(
            取票失败=count(len(hits)),
            无旧号=count(int(stale), 0),
            可重试=count(int(bool(retry) and await field(f).is_editable())),
            单会话=count(len([c for c in page.frames if c.url.startswith(f.url.split("?")[0])])),
        ),
    )


async def archive_member(lab, tag, seq):
    hit = await owned_history(
        lab, seq[0], operator=lab.operator, authored=[(seq[2], lab.operator), (seq[4], lab.operator)]
    )
    if not hit:
        lab.missing("CHAT-04", "缺少会员归档与本轮标记关联")
        return
    rows = hit["words"]
    observe(
        lab,
        "CHAT-04",
        dict(
            合并后单轮=series(rows, seq),
            作者归属=count(sum(hit["authors"]), 2),
            无他人消息=count(sum(lab.tag + "-N" in v for v in rows), 0),
        ),
    )


async def merge(lab, tag, seq, account):
    ctx = await lab.browser.new_context(viewport={"width": 1380, "height": 870})
    ctx.set_default_timeout(9000)
    try:
        h = await ctx.new_page()
        await h.goto(HOME + "/q/news", wait_until="domcontentloaded")
        other = await ctx.new_page()
        await other.set_viewport_size({"width": 390, "height": 844})
        await other.goto(ENTRY, wait_until="domcontentloaded")
        f = await open_chat(other)
        fresh = tag + "-g3"
        late = tag + "-offline"
        await lab.say(tag, late)
        await send(f, fresh)
        if fresh not in await messages(f):
            raise ValueError("new guest")
        await login(h, account)
        f = await open_chat(other)
        rows = await settled(lambda: messages(f), late)
        who = await identity(lab)
        await lab.guard(tag)
        observe(
            lab,
            "MC-10",
            dict(
                七条有序=series(rows, [*seq, late, fresh]),
                原人接待=count(int(who["owner"] and who["logged"])),
                离线恢复=count(rows.count(late)),
            ),
            details={"peer": "mobile_viewport", "real_device": False},
        )
    finally:
        await ctx.close()


async def surface(f, page, tag):
    text = await body(page)
    content = await body(f)
    summary = await f.locator("[class*=summary],[class*=preview],input").all_text_contents()
    badges = await f.locator("[class*=unread],[aria-label*=unread i],[class*=badge]").all_text_contents()
    return dict(
        body=content.count(tag),
        summary=(text + "".join(summary) + await field(f).input_value()).count(tag),
        unread=sum(int(v) for v in badges if v.strip().isdigit()) if badges else None,
    )


async def switched(lab, tag, page, f, other, account, stale=None):
    base = await surface(f, page, tag)
    late = tag + "-late"
    await lab.say(tag, late)
    await asyncio.sleep(1.2)
    after = await surface(f, page, tag)
    if "MC-08" in lab.spec["journey"]:
        observe(
            lab,
            "MC-08",
            dict(
                本人可见=count((await messages(f)).count(other)),
                无旧正文=count(after["body"], 0),
                无旧摘要草稿=count(after["summary"], 0),
                无旧未读=count(abs(after["unread"] - base["unread"]), 0)
                if None not in [base["unread"], after["unread"]]
                else None,
            ),
        )
    if stale:

        async def previous():
            await stale.bring_to_front()
            await asyncio.sleep(0.8)
            old = frame(stale)
            exposed = old and await field(old).is_visible() and tag in await body(old)
            active = await open_chat(stale)
            visible = await surface(active, stale, tag)
            observe(
                lab,
                "HOST-03",
                dict(
                    旧页校验=count(int(not exposed and other in await body(active))),
                    迟到隔离=count(visible["body"] + after["body"], 0),
                    摘要草稿隔离=count(
                        visible["summary"] + after["summary"] + int(base["unread"] != after["unread"]), 0
                    )
                    if base["unread"] is not None
                    else None,
                ),
            )

        await lab.attempt("HOST-03", previous)
        await stale.close()
    if "INB-07" in lab.spec["journey"]:
        f = await open_chat(page)
        if other not in await body(f):
            raise ValueError("switched account marker missing")
        ctx, a = await peer(lab, account)
        try:
            avatar = await f.locator("img[class*=avatar]").evaluate_all("es=>es.map(e=>e.currentSrc).filter(Boolean)")
            old = await a.locator("img[class*=avatar]").evaluate_all("es=>es.map(e=>e.currentSrc).filter(Boolean)")
            observe(
                lab,
                "INB-07",
                dict(
                    迟到回复归原人=count((await messages(a)).count(late)),
                    换号无正文=count(after["body"], 0),
                    无草稿摘要头像=count(after["summary"] + len(set(avatar) & set(old)), 0)
                    if avatar and old and set(avatar) != set(old)
                    else None,
                ),
            )
        finally:
            await ctx.close()


async def go_back(lab, tag, page):
    await page.goto(HOME + "/q/news", wait_until="domcontentloaded")
    await page.go_back(wait_until="domcontentloaded")
    if not page.url.startswith(ENTRY):
        raise ValueError("history target")
    await asyncio.sleep(0.6)
    old = frame(page)
    first = (await body(page)).count(tag)
    if old:
        first += (await body(old)).count(tag)
    s = await surface(await open_chat(page), page, tag)
    observe(lab, "MC-25", dict(返回无泄露=count(first, 0), 重开无泄露=count(s["body"] + s["summary"], 0)))

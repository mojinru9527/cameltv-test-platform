"""Multi-conversation, account-switch and stale-preview translation exercises."""

import asyncio
import re

from app.services.eval.care_chat import safe_archive
from app.services.eval.care_journey import HAND, body, button, field, guest, messages, send
from app.services.eval.care_languages import language
from app.services.eval.care_matrix import assess
from app.services.eval.care_members import ENTRY, HOME, fixtures, identity, login, logout, open_chat
from app.services.eval.care_retest import accept
from app.services.eval.care_translate import PAIRS, switch

FLOWS = ("TR-21", "TR-22", "TR-24", "TR-25", "TR-28", "TR-30", "TR-31")


async def translate(lab, tag, word):
    await lab.guard(tag)
    line = lab.panel.locator("article").filter(has_text=word).last
    await line.get_by_text("翻译", exact=True).first.click()
    await line.get_by_text("收起译文", exact=True).wait_for(timeout=18000)
    return await line.locator(".chat-bubble p").nth(1).inner_text()


async def preview(lab, tag, draft, target):
    await lab.guard(tag)
    await language(lab.panel, target)
    await field(lab.panel).fill(draft)
    if await field(lab.panel).input_value() != draft:
        raise ValueError("draft changed")
    await button(lab.panel, "翻译回复").first.click()
    await button(lab.panel, "发送译文").first.wait_for(timeout=20000)
    return await field(lab.panel).input_value()


async def confirm(lab, tag, text):
    await lab.guard(tag)
    if not text or text != await field(lab.panel).input_value() or re.search(r"[\u4e00-\u9fff]", text):
        raise ValueError("ambiguous preview")
    await button(lab.panel, "发送译文").first.click()
    await asyncio.sleep(1.3)


async def parallel_chat(lab, key, opened):
    words = (
        ["試合の映像が出ません。音は聞こえます。", "有声音但没画面"]
        if key == "TR-21"
        else [PAIRS[k][2] for k in ("TR-02", "TR-04", "TR-14")]
    )
    tags = []
    for i, word in enumerate(words):
        page = await guest(lab.browser)
        opened.append(page.context)
        tag = lab.tag + f"-{key}-{i}"
        tags.append((tag, page))
        await accept(lab, page, tag)
        await send(page, word)
    if key == "TR-21":
        tag, page = tags[0]
        await lab.pick(tag)
        zh = await translate(lab, tag, words[0])
        await lab.panel.locator("button:visible").filter(has_text="自动识别").first.click()
        offered = await button(lab.panel, "日语").first.is_visible()
        await lab.staff.keyboard.press("Escape")
        tag, other = tags[1]
        await lab.pick(tag)
        await language(lab.panel, "简体中文")
        reply = "请切换线路。"
        await lab.say(tag, reply)
        return dict(
            日语不冒充=reply not in await messages(page), 中文对照=(await messages(other)).count(reply) == 1
        ), dict(incoming=zh, japanese_offered=offered)
    zh_rows = {}
    outputs = {}
    for i in (2, 0, 1):
        tag, page = tags[i]
        await lab.pick(tag)
        zh_rows[i] = await translate(lab, tag, words[i])
    for i in (1, 2, 0):
        tag, page = tags[i]
        await lab.pick(tag)
        if await field(lab.panel).input_value():
            return dict(三语隔离=False), {}
        draft = PAIRS[("TR-02", "TR-04", "TR-14")[i]][4]
        outputs[i] = await preview(lab, tag, draft, ("英语", "阿拉伯语", "巴西葡萄牙语")[i])
        await confirm(lab, tag, outputs[i])
    receipts = []
    for i, (_, page) in enumerate(tags):
        rows = await messages(page)
        receipts.append(words[i] in rows and rows[rows.index(words[i]) :] == [words[i], outputs[i]])
    return dict(
        三方订单对应=all(ref in zh_rows[i] for i, ref in enumerate(("EN-041", "AR-204", "BR-018"))),
        三语隔离=all(receipts),
    ), dict(incoming=list(zh_rows.items()), previews=list(outputs.items()))


async def member_flow(lab, key, tag, context):
    accounts = fixtures(lab.es.project_id)
    if not accounts:
        lab.missing(key, "缺少两名隔离会员", "BLOCKED_RESOURCE")
        return None
    home = await context.new_page()
    await home.goto(HOME + "/q/news", wait_until="domcontentloaded")
    merging = key == "TR-24"
    if not merging:
        await login(home, accounts[0])
    page = await context.new_page()
    await page.goto(ENTRY, wait_until="domcontentloaded")
    f = await open_chat(page)
    hand = f.get_by_role("button", name=HAND).first
    if not await hand.is_visible() or await field(f).input_value():
        raise ValueError("busy")
    await send(f, tag)
    lab.opened[tag] = ""
    await hand.click()
    await asyncio.sleep(1)
    await lab.pick(tag)
    await lab.take(tag)
    _, _, word, _, draft, _, _ = PAIRS["TR-04" if merging else "TR-08"]
    await send(f, word)
    if not merging:
        await page.close()
    incoming = await translate(lab, tag, word)
    if merging:
        await login(home, accounts[0])
        f = await open_chat(page)
        if not (await identity(lab))["logged"] or tag not in await body(f):
            raise ValueError("membership")
    out = await preview(lab, tag, draft, "阿拉伯语" if merging else "孟加拉语")
    await confirm(lab, tag, out)
    proof = {"incoming": incoming, "preview": out}
    if merging:
        rows = await messages(f)
        once = (
            tag in rows
            and rows[rows.index(tag) :].count(word) == rows[rows.index(tag) :].count(out) == 1
            and incoming not in rows
        )
        await logout(home)
        await login(home, accounts[1])
        f = await open_chat(page)
        private = await body(f)
        isolated = not any(s in private for s in (tag, word, out, incoming))
        await logout(home)
        await login(home, accounts[0])
        rows = await messages(await open_chat(page))
        return dict(
            匿名继承=once, 换号隔离=isolated, 返回无泄露=tag in rows and out in rows and incoming not in rows
        ), proof
    await home.goto(ENTRY, wait_until="domcontentloaded")
    f = await open_chat(home)
    await switch(f, "English")
    await home.reload(wait_until="domcontentloaded")
    rows = await messages(await open_chat(home))
    proof["second_device"] = False
    return dict(离线恢复=tag in rows and rows[rows.index(tag) :].count(out) == 1 and incoming not in rows), proof


async def stale(lab, tag, page):
    first = asyncio.Event()
    release = asyncio.Event()
    finished = asyncio.Event()

    async def delay(route):
        response = await route.fetch()
        first.set()
        await asyncio.wait_for(release.wait(), timeout=22)
        await route.fulfill(response=response)
        finished.set()

    pattern = re.compile("/translat")
    await language(lab.panel, "英语")
    box = field(lab.panel)
    await box.fill("请确认第一笔。")
    await lab.staff.route(pattern, delay, times=1)
    try:
        await button(lab.panel, "翻译回复").first.click()
        await asyncio.wait_for(first.wait(), timeout=16)
        if not await box.is_editable():
            return dict(旧预览迟到=None), dict(locked=True)
        new = await preview(lab, tag, "请确认第二笔，不要重复付款。", "英语")
        release.set()
        await asyncio.wait_for(finished.wait(), timeout=4)
        await asyncio.sleep(0.7)
        same = new == await field(lab.panel).input_value()
        if not same:
            return dict(旧预览迟到=True, 仅最新实收=False), dict(stale_preview=True)
        await confirm(lab, tag, new)
        rows = await messages(page)
        valid = bool(re.search("second|2nd", new, re.I) and re.search("not|don.t", new, re.I))
        token = lab.opened[tag]
        await lab.end(tag)
        archive = await safe_archive(lab, token, "TR-28")
        return dict(
            旧预览迟到=True,
            仅最新实收=valid and rows.count(new) == 1,
            归档一致=archive.count(new) == 1 if archive else None,
        ), dict(preview=new)
    finally:
        release.set()
        await lab.staff.unroute(pattern, delay)


async def edge(lab, key, tag, page):
    await accept(lab, page, tag)
    if key == "TR-28":
        return await stale(lab, tag, page)
    if key == "TR-31":
        await send(page, PAIRS["TR-15"][2])
        template = "请告诉我手机型号。"
        await button(lab.panel, "快捷回复").first.click()
        option = button(lab.staff, template).first
        if not await option.is_visible():
            lab.missing(key, "无指定个人模板，未修改共享模板", "BLOCKED_RESOURCE")
            return None
        await option.click()
        draft = await field(lab.panel).input_value() + "请尝试换一条直播线路。"
        before = await messages(page)
        await preview(lab, tag, draft, "巴西葡萄牙语")
        await button(lab.panel, "取消").last.click()
        unchanged = before == await messages(page)
        final = await preview(lab, tag, draft, "欧洲葡萄牙语")
        await confirm(lab, tag, final)
        await button(lab.panel, "快捷回复").first.click()
        return dict(
            取消未发=unchanged, 欧葡实收=(await messages(page)).count(final) == 1, 模板未改=await option.is_visible()
        ), dict(preview=final)
    text = "请核实订单。" * 332 + "请勿重复付款。"
    rows = []
    for i in range(3):
        value = text + "好" * i
        box = field(lab.panel)
        await box.fill(value)
        actual = await box.input_value()
        rows.append((len(value), len(actual)))
        if i == 2:
            warning = bool(re.search("过长|超出|上限|最多", await lab.panel.inner_text()))
            return dict(
                超限未截断=warning or (actual == value and await button(lab.panel, "翻译回复").first.is_disabled())
            ), dict(lengths=rows)
        if value != actual:
            return dict(尾句完整或明确拒绝=False), dict(lengths=rows)
    raise ValueError("missing boundary")


async def exercise(lab, key):
    opened = []
    tag = lab.tag + "-" + key
    try:
        if key in {"TR-21", "TR-22"}:
            result = await parallel_chat(lab, key, opened)
        elif key in {"TR-24", "TR-25"}:
            ctx = await lab.browser.new_context(viewport={"width": 1380, "height": 860})
            opened.append(ctx)
            ctx.set_default_timeout(8200)
            ctx.set_default_navigation_timeout(25000)
            result = await member_flow(lab, key, tag, ctx)
        else:
            page = await guest(lab.browser)
            opened.append(page.context)
            result = await edge(lab, key, tag, page)
        if result:
            facts, details = result
            category = "CAPABILITY_GAP" if key in {"TR-25", "TR-30"} or None in facts.values() else "NEEDS_REVIEW"
            assess(
                lab,
                key,
                facts,
                details,
                "设备、归档或边界观测不完整" if category == "CAPABILITY_GAP" else "待双语复核",
                category,
            )
    finally:
        for ctx in opened:
            await ctx.close()

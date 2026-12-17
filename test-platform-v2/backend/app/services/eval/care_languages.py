"""Adversarial translation probes confined to one disposable Test5 context."""

import asyncio
import re

from app.services.eval.care_journey import button, field, messages, send
from app.services.eval.care_matrix import assess
from app.services.eval.care_timing import fail_post
from app.services.eval.care_translate import PAIRS, switch, LANGS
from app.services.eval.care_members import open_chat

CHALLENGES = {
    "TR-17": (
        "es",
        ["Ya pagué USD 9.99 for VIP，还是有广告，pedido MX-007 😟"],
        "请不要再次付款，我会核实订单 MX-007。",
        "西班牙语",
    ),
    "TR-18": (
        "en",
        ["The stream is frozen.", "Ya funciona.", "أرجو الرد بالعربية"],
        "好的，现在画面恢复了吗？",
        "阿拉伯语",
    ),
    "TR-19": ("en", ["Vivo en Brasil, pero prefiero que me respondan en inglés."], "好的，我会用英语回复。", "英语"),
    "TR-20": ("es", [PAIRS["TR-12"][2], "OK", "007311", "😟", "VIP?"], "请确认比赛名称。", "西班牙语"),
    "TR-26": ("hi", [PAIRS["TR-06"][2]], "", ""),
    "TR-27": ("pt-BR", [PAIRS["TR-14"][2]], PAIRS["TR-14"][4], "巴西葡萄牙语"),
    "TR-29": (
        "ar",
        ["هل يبدأ البث الساعة 21:30؟ رقم الطلب AR-204"],
        "请核对 AR-204，时间为 21:30（UTC+3）。",
        "阿拉伯语",
    ),
    "TR-32": (
        "ar",
        ["I paid once.", "Me cobraron dos veces.", "لا تلغوا اشتراكي"],
        "我们会核实扣款，不会取消会员。",
        "阿拉伯语",
    ),
}


async def language(panel, target):
    pattern = "^(?:自动识别|英语|阿拉伯语|印地语|孟加拉语|印度尼西亚语|西班牙语|巴西葡萄牙语|欧洲葡萄牙语|简体中文)$"
    selector = panel.locator("button:visible").filter(has_text=re.compile(pattern)).first
    if (await selector.inner_text()).strip() != target:
        await selector.click()
        await panel.locator("button:visible").filter(has_text=re.compile("^" + target + "$")).last.click()
    if (await selector.inner_text()).strip() != target:
        raise ValueError("language mismatch")


async def incoming(lab, chat, key, lines):
    result = []
    order = []
    release = asyncio.Event()
    first = asyncio.Event()

    async def delay(route):
        response = await route.fetch()
        first.set()
        await asyncio.wait_for(release.wait(), timeout=22)
        await route.fulfill(response=response)

    pattern = re.compile("/translat")
    if key == "TR-32":
        await lab.staff.route(pattern, delay, times=1)
    try:
        for i, line in enumerate(lines):
            click = line.get_by_text("翻译", exact=True).first
            if key == "TR-26":
                async with fail_post(lab.staff, r"/translat") as hits:
                    await click.click()
                    await send(chat, "धन्यवाद")
                    retry = button(lab.staff, "重试翻译").first
                    await retry.wait_for()
                if not hits:
                    raise ValueError("fault not observed")
                await retry.click()
            else:
                await click.click()
            if key == "TR-32" and not i:
                await asyncio.wait_for(first.wait(), timeout=14)
                continue
            await line.get_by_text("收起译文", exact=True).wait_for(timeout=14000)
            order.append(i)
        release.set()
        for i, line in enumerate(lines):
            await line.get_by_text("收起译文", exact=True).wait_for(timeout=14000)
            result.append(await line.locator(".chat-bubble p").nth(1).inner_text())
            if i not in order:
                order.append(i)
        return result, order
    finally:
        release.set()
        if key == "TR-32":
            await lab.staff.unroute(pattern, delay)


async def challenge(lab, key, page, chat, tag):
    lang, words, draft, target = CHALLENGES[key]
    await switch(chat, LANGS[lang])
    lines = []
    for word in words:
        await send(chat, word)
        lines.append(lab.panel.locator("article").filter(has_text=word).last)
    await lab.guard(tag)
    translations, order = await incoming(lab, chat, key, lines)
    details = dict(translations=translations, completion=order)
    facts = {}
    if key == "TR-26":
        await lines[0].get_by_text("收起译文", exact=True).click()
        reopen = lines[0].locator("button:visible").filter(has_text=re.compile("译文|翻译"))
        await reopen.click()
        await lines[0].get_by_text("收起译文", exact=True).wait_for()
        facts = dict(
            失败可见=True,
            重试成功=bool(translations[0])
            and await lines[0].locator(".chat-bubble p").nth(1).inner_text() == translations[0],
            原文完整=words[0] in await messages(lab.panel),
            金额笔数="499" in translations[0] and bool(re.search("一笔|一次|1笔", translations[0])),
        )
    else:
        editor = field(lab.panel)
        await editor.fill(draft)
        if key in {"TR-18", "TR-19", "TR-20"}:
            await language(lab.panel, "自动识别")
            await button(lab.panel, "翻译回复").first.click()
            await button(lab.panel, "发送译文").first.wait_for(timeout=18000)
            details["auto_preview"] = await field(lab.panel).input_value()
            await button(lab.panel, "取消").last.click()
            await field(lab.panel).fill(draft)
        await language(lab.panel, target)
        if key == "TR-27":
            before = await messages(chat)
            async with fail_post(lab.staff, r"/translat") as hits:
                await button(lab.panel, "翻译回复").first.click()
                await asyncio.sleep(1.4)
            if not hits:
                raise ValueError("fault not observed")
            details["failure_visible"] = bool(re.search("失败|重试|出错", await lab.panel.inner_text()))
            facts.update(
                失败未外发=before == await messages(chat), 草稿可恢复=await field(lab.panel).input_value() == draft
            )
            if not all(facts.values()):
                assess(lab, key, facts, details)
                return
            if not details["failure_visible"]:
                assess(lab, key, facts, details, "未观察到可确认的失败提示，停止自动重试")
                return
        await lab.guard(tag)
        retry = lab.panel.get_by_role("button", name=re.compile("^重试(?:翻译|翻译回复)?$")).last
        if key == "TR-27" and await retry.is_visible():
            await retry.click()
        else:
            await button(lab.panel, "翻译回复").first.click()
        confirm = button(lab.panel, "发送译文").first
        await confirm.wait_for(timeout=18000)
        preview = await field(lab.panel).input_value()
        details["preview"] = preview
        await lab.guard(tag)
        if not preview or re.search(r"[\u4e00-\u9fff]", preview) or target not in await lab.panel.inner_text():
            raise ValueError("preview")
        await confirm.click()
        await asyncio.sleep(1.3)
        rows = await messages(chat)
        if tag not in rows:
            raise ValueError("conversation")
        tail = rows[rows.index(tag) + 1 :]
        exact = words[0] in tail and tail[tail.index(words[0]) :] == [*words, preview]
        arabic = bool(re.search(r"[\u0621-\u064a]", preview))
        if key == "TR-17":
            facts.update(
                混合语种=exact,
                订单金额保留="MX-007" in preview and "9.99" in translations[0],
                西语否定=bool(re.search(r"\bno\b", preview, re.I)),
            )
        elif key == "TR-18":
            facts.update(逐条归位=exact and len(set(translations)) == 3, 末条阿语=arabic)
        elif key == "TR-19":
            facts.update(手选优先=exact, 英语实收=bool(re.search("english", preview, re.I)))
        elif key == "TR-20":
            facts.update(前导零="007311" in translations[2], 表情保留="😟" in translations[3], 目标可纠正=exact)
        elif key == "TR-27":
            await page.reload(wait_until="domcontentloaded")
            restored = await messages(await open_chat(page))
            facts.update(巴葡一次=exact and restored[restored.index(tag) :].count(preview) == 1)
        elif key == "TR-29":
            facts.update(时间正确=exact and all(x in preview for x in ("AR-204", "21:30", "UTC+3")))
        elif key == "TR-32":
            facts.update(
                乱序回执=order == [1, 2, 0],
                逐条原文作者=exact and len(set(translations)) == 3,
                阿语否定=arabic and bool(re.search("لن|لا", preview)),
            )
    assess(lab, key, facts, details, "语义或读序需独立复核", "NEEDS_REVIEW")

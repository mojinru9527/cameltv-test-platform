"""Read-only controls. No password, configuration, role or transaction submissions."""

import asyncio
from decimal import Decimal, ROUND_HALF_UP
import re
from app.services.eval.care_events import observe, count, present, same
from app.services.eval.care_journey import button
from app.services.eval.change_sources import digest


async def passwords(lab, page):
    launch = button(page, "修改密码").first
    await launch.click()
    fields = page.locator("input[type=password]:visible")
    await fields.first.wait_for()
    if await fields.count() != 3:
        raise ValueError("password form")
    names = ["显示当前密码", "显示新密码", "显示确认新密码"]
    shown = []
    for label in names:
        await button(page, label).first.click()
        shown.append(await fields.count())
        await button(page, label.replace("显示", "隐藏")).first.click()
    values = ["ProbeOld12345678", "ProbeNew12345678", "ProbeBad12345678"]
    for i, v in enumerate(values):
        await fields.nth(i).fill(v)
    confirm = fields.nth(2)
    await confirm.blur()
    save = button(page, "保存新密码").first
    invalid = await confirm.evaluate("e=>!e.validity.valid||e.getAttribute('aria-invalid')==='true'")
    mismatch = await save.is_disabled()
    await confirm.fill(values[1])
    await confirm.blur()
    unmasked = await page.locator("body").inner_text()
    observe(
        lab,
        "PWD-03",
        dict(
            错误定位=count(int(invalid)) if invalid else None,
            纠正可续=count(int(await save.is_enabled())) if mismatch else None,
            无明文回显=count(sum(v in unmasked for v in values), 0),
        ),
    )
    if "PWD-02" in lab.spec["journey"]:
        samples = (
            ["Ab1" + "x" * (n - 3) for n in [14, 15, 128, 129]]
            + ["A1" * 9, "a2" * 9, "Aa" * 9]
            + [values[1] + t for t in ("!", "中", " ", "😀")]
        )
        results = []
        for v in samples:
            await fields.nth(1).fill(v)
            await confirm.fill(v)
            await confirm.blur()
            results.append(int(await save.is_enabled() and await fields.nth(1).input_value() == v))
        observe(
            lab,
            "PWD-02",
            dict(
                长度边界=same(results[:4], [0, 1, 1, 0]) if len(set(results)) > 1 else None,
                字符合法性=same(results[-4:], [1, 0, 0, 0]) if len(set(results)) > 1 else None,
            ),
            reason="仅测本地校验，未提交改密",
            category="BLOCKED_PERMISSION",
        )
    await button(page, "返回工作台").first.click()
    await launch.click()
    await fields.first.wait_for()
    observe(
        lab,
        "PWD-01",
        dict(
            默认遮挡=count(await fields.count(), 3),
            独立显隐=same(shown, [2, 2, 2]),
            取消清空=count(await fields.evaluate_all("els=>els.filter(e=>e.value).length"), 0),
        ),
    )


async def account_list(lab, page):
    await page.locator("tbody tr").first.wait_for()
    rows = await page.locator("tbody tr").evaluate_all("""rows=>rows.map(r=>[r.cells[0].innerText,
        /启用|停用|正常/.test(r.cells[1].innerText),/管理员|客服/.test(r.cells[2].innerText)])""")
    ids = [v[0] for v in rows]
    observe(
        lab,
        "ACC-16",
        dict(
            账号唯一=count(len(ids), len(set(ids))),
            状态独立=count(sum(1 for v in rows if all(v[1:])), len(rows)) if len(rows) > 1 else None,
        ),
        reason="列表只读，未变更账号生命周期",
        category="BLOCKED_PERMISSION",
    )


def rates(rows):
    clean = []
    for row in rows:
        if len(row) < 4 or not re.fullmatch(r"\d+", row[1]) or not re.fullmatch(r"\d+", row[2]):
            continue
        n, d = int(row[1]), int(row[2])
        if not n or not re.fullmatch(r"\d+(?:\.\d+)?%", row[3]):
            continue
        rate = Decimal(row[3][:-1])
        expected = (Decimal(d) * 100 / n).quantize(rate, rounding=ROUND_HALF_UP)
        clean.append((bool(re.search("总计|合计|全部", row[0])), n, d, rate == expected))
    groups = [r for r in clean if not r[0]]
    total = [r for r in clean if r[0]]
    return dict(
        显示精度一致=count(sum(r[3] for r in clean), len(clean)) if clean else None,
        按总人数计算=same(
            [sum(r[1] for r in groups), sum(r[2] for r in groups), 1], [total[0][1], total[0][2], int(total[0][3])]
        )
        if len(total) == 1 and len({r[1] for r in groups}) > 1
        else None,
    )


async def statistics(lab, page):
    await page.locator("table tbody tr").first.wait_for()
    rows = (
        await page.locator("table")
        .first.locator("tr")
        .evaluate_all("rr=>rr.map(r=>[...r.cells].map(c=>c.innerText.trim()))")
    )
    observe(lab, "KPI-05", rates(rows), reason="需同窗分组与非等量汇总数据", category="BLOCKED_RESOURCE")


async def history(lab, page):
    tab = page.locator("tbody tr")
    await tab.first.wait_for()

    async def snapshot():
        return await tab.evaluate_all(
            """rr=>rr.map(r=>[r.cells[0].innerText,r.cells[1].innerText,r.cells[2].innerText])"""
        )

    before = await snapshot()
    last = button(page, "上一页").first
    nxt = button(page, "下一页").first
    is_first = await last.is_disabled()
    if "ARC-02" in lab.spec["journey"]:
        text = await page.locator("thead").first.inner_text()
        # Only use the current test operator's rows. Other identifiers never leave the page sample.
        own = [s for s in before if lab.operator.lower() in s[1].lower()]
        observe(
            lab,
            "ARC-02",
            dict(本地时间=count(text.count("本地")), 结束人一致=present([len(own)]) if own else None),
            reason="需跨午夜同轮的双时区样本",
            category="BLOCKED_RESOURCE",
        )
    if "ARC-01" not in lab.spec["journey"] or not await nxt.is_enabled():
        return
    await nxt.click()
    await asyncio.sleep(1.1)
    second = await snapshot()
    times = [r[2] for r in before + second]
    ordered = all(re.fullmatch(r"\d{4}[-/]\d{2}[-/]\d{2} \d\d:\d\d:\d\d", v) for v in times)
    if not await last.is_enabled():
        return
    await last.click()
    await asyncio.sleep(1.1)
    stable = before == await snapshot()
    observe(
        lab,
        "ARC-01",
        dict(
            结束排序=same(times, sorted(times, reverse=True)) if ordered else None,
            边界正确=count(int(is_first and await last.is_disabled())),
            页间不重不漏=None,
        ),
        details={"stable": stable, "duplicates": len(before + second) - len({digest(r) for r in before + second})},
        reason="需要同一访客的可追溯跨页轮次，不按行数推断无漏轮",
        category="BLOCKED_RESOURCE",
    )


async def inspect(lab):
    from app.services.eval.care_admin import probe

    for keys, path, fn in [
        ("PWD-01 PWD-02 PWD-03", "inbox", passwords),
        ("ACC-16", "accounts", account_list),
        ("KPI-05", "statistics", statistics),
        ("ARC-01 ARC-02", "history", history),
    ]:
        if set(keys.split()) & set(lab.spec["journey"]):
            await lab.attempt(keys, lambda page=path, action=fn: probe(lab, page, action))

"""Two independent pre-provisioned test seats. The runner never creates or edits accounts."""

import asyncio
import os
import re
from app.services.eval.care_journey import Lab, guest, send, messages, field, button, issue
from app.services.eval.care_chat import queue, active
from app.services.eval.care import PORTAL
from app.services.eval.care_retest import DIALOG

KEYS = "NEXT-01 NEXT-02 SEAT-04"


async def seats(lab):
    chosen = set(lab.spec["journey"]) & set(KEYS.split())
    if not chosen or not lab.scope["smoke"]:
        return
    suffix = str(lab.es.project_id)
    accounts = [
        (os.getenv(f"QA_CARE_{k}_USER_{suffix}", ""), os.getenv(f"QA_CARE_{k}_PASSWORD_{suffix}", ""))
        for k in ("A", "B")
    ]
    if not all(u and p for u, p in accounts) or len({a[0].lower() for a in accounts}) != 2:
        lab.missing(KEYS, "缺少两个独立隔离坐席", "BLOCKED_RESOURCE")
        return
    actors = []
    try:
        for name, pwd in accounts:
            role = Lab(lab.es, {"care": {"scope": {"extended": False}, "journey": []}, "requested_clients": []}, {})
            role.tag = lab.tag
            role.browser = lab.browser
            actors.append(role)
            await role.login(name, pwd)
        a, b = actors
        x = lab.tag + "-seats"
        visitor = await guest(lab.browser)
        await send(visitor, x)
        key = await queue(lab, visitor, x)
        for role in actors:
            role.opened[x] = key
        await asyncio.gather(a.pick(x), b.pick(x))
        await asyncio.gather(a.guard(x), b.guard(x))
        controls = [button(r.staff, "接手会话").first for r in actors]
        if not all([await btn.is_enabled() for btn in controls]):
            raise ValueError("cannot compete")
        await asyncio.gather(*(btn.click(timeout=2000) for btn in controls), return_exceptions=True)
        await asyncio.sleep(1)
        owners = [r for r in actors if await button(r.staff, "结束接待").first.is_visible()]
        if len(owners) != 1:
            lab.record("NEXT-01", 同时抢接=True, 唯一归属=False, 独占回复=None)
            return
        owner = owners[0]
        other = b if owner is a else a
        other.opened.clear()
        await owner.say(x, x + "-winner")
        lab.record(
            "NEXT-01",
            同时抢接=True,
            唯一归属=await active(visitor),
            独占回复=(await messages(visitor)).count(x + "-winner") == 1 and not await field(other.panel).is_editable()
            if await field(other.panel).count()
            else (await messages(visitor)).count(x + "-winner") == 1,
        )
        if chosen - {"NEXT-01"}:
            previous = owner.staff
            owner.staff = await previous.context.new_page()
            owner.staff.set_default_timeout(4800)
            await owner.staff.goto(PORTAL + "staff/inbox/", wait_until="domcontentloaded")
            await owner.pick(x)
            old = previous.locator("section.agent-chat:visible").first
            await field(old).fill(x + "-old")
            await owner.guard(x)
            await button(owner.staff, "转接").first.click()
            dlg = owner.staff.locator(DIALOG).first
            label = dlg.locator("label").filter(has_text=accounts[actors.index(other)][0])
            await label.wait_for()
            lab.note("转接目标已匹配")
            await label.click()
            if not await label.locator("input").is_checked():
                raise RuntimeError("recipient mismatch")
            # The dialog can change its accessible name to include the selected operator.
            confirm = dlg.get_by_role("button", name=re.compile(r"^(?:确[认定].*转接|转接给|转给|转接$|确认$|确定$)"))
            if not await confirm.count():
                confirm = dlg.locator("button[type=submit]:visible")
            if await confirm.count() != 1 or not await confirm.is_enabled():
                lab.note("确认操作不可唯一识别")
                labels = await dlg.locator("button:visible").all_inner_texts()
                lab.note("可见操作 " + str([re.sub("[^确认定转接取消给交移发送]", "", v) for v in labels]))
                raise RuntimeError("ambiguous transfer")
            await confirm.wait_for()
            lab.note("转接确认按钮就绪")
            await owner.guard(x)
            # The confirmation belongs to the selected operator. Do not retry a transfer.
            await confirm.focus()
            if not await label.locator("input").is_checked():
                raise RuntimeError("recipient changed")
            await asyncio.gather(confirm.click(), send(visitor, x + "-during"))
            await asyncio.sleep(1)
            lab.note("已提交转接与来信")
            other.opened[x] = key
            await other.pick(x)
            await other.guard(x)
            if not await button(other.staff, "结束接待").first.is_visible():
                raise RuntimeError("transfer not confirmed")
            owner.opened.clear()
            await other.say(x, x + "-next")
            delivered = (await messages(visitor)).count(x + "-next") == 1
            lab.record(
                "NEXT-02",
                真实转接=not await button(owner.staff, "结束接待").first.is_visible(),
                来信一次=(await messages(other.panel)).count(x + "-during") == 1,
                乙接手回复=delivered,
            )
            if await field(old).is_visible() and await field(old).is_editable() and x in await old.inner_text():
                if await field(old).input_value() == x + "-old":
                    await field(old).press("Enter")
                    await asyncio.sleep(0.9)
            lab.record(
                "SEAT-04",
                旧页禁止发送=x + "-old" not in await messages(visitor)
                and x + "-old" not in await messages(other.panel),
                新坐席有效=delivered,
            )
            owner = other
        await owner.end(x)
        lab.opened.pop(x)
        await visitor.context.close()
    except Exception as exc:
        lab.missing(KEYS, issue(exc))
    finally:
        for role in actors:
            outstanding = list(role.opened)
            await role.cleanup()
            for tag in outstanding:
                if tag not in role.opened:
                    lab.opened.pop(tag, None)
            if role.snapshot.get("unsafe"):
                lab.snapshot["unsafe"] = True
            if role.staff:
                await role.staff.context.close()


async def navigation(lab):
    """Only read the logged-in operator's own menus. Do not submit settings."""
    page = await lab.staff.context.new_page()
    page.set_default_timeout(4500)
    try:
        await page.goto(PORTAL + "staff/inbox/", wait_until="domcontentloaded")
        await button(page, "退出登录").first.wait_for()
        links = await page.locator("a[href*='/staff/']:visible").evaluate_all(
            "es=>es.map(e=>[e.innerText.trim(),e.href])"
        )
        expected = ("在线访客", "会话", "已结束会话", "运营设置", "数据统计", "账号管理")
        targets = {
            k: next(
                (
                    href
                    for name, href in links
                    if name.split("\n")[0].strip() == k and href.startswith(PORTAL + "staff/")
                ),
                None,
            )
            for k in expected
        }
        if not all(targets.values()):
            lab.note("未匹配菜单 " + ",".join(k for k, url in targets.items() if not url))
            lab.missing("RBA-01", "当前工作台未确认管理员六项菜单", "BLOCKED_RESOURCE")
            return
        results = []
        history = []
        for key, url in targets.items():
            await page.keyboard.press("/")
            search = page.get_by_placeholder("输入页面名称…")
            await search.fill(key)
            await page.locator(DIALOG).first.get_by_text(key, exact=True).first.click()
            await asyncio.sleep(0.5)
            await page.reload(wait_until="domcontentloaded")
            await page.locator("main").first.wait_for()
            results.append(
                page.url.rstrip("/") == url.rstrip("/") and key in await page.locator("main").first.inner_text()
            )
            await page.go_back(wait_until="domcontentloaded")
            await page.go_forward(wait_until="domcontentloaded")
            history.append(page.url.rstrip("/") == url.rstrip("/"))
        lab.record(
            "RBA-01", 六项可见=len(set(targets.values())) == 6, 菜单与页面一致=all(results), 搜索与历史导航=all(history)
        )
    finally:
        await page.close()

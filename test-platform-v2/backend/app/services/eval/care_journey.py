"""Isolated browser roles. Every mutation targets a unique, owned conversation."""

from __future__ import annotations
import asyncio
import re
import secrets
import time
import traceback
from hashlib import sha256

from app.services.eval.care import PORTAL, WEB, result
from app.services.eval.care_scope import gap
from app.services.eval.evidence import check
from app.services.eval.planning import CHANNELS

HAND = re.compile(r"^(联系人工客服|人工客服|Talk to an agent|Contact human support)$", re.I)


def field(page):
    return page.locator("textarea:visible").last


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


async def body(page):
    return await page.locator("body").inner_text()


async def messages(page):
    return await page.locator("article").evaluate_all(
        """es=>es.map(e=>(e.querySelector('.chat-bubble p')||e.querySelector('.chat-bubble')||e).innerText)"""
    )


def ledger(rows, expected):
    # Compare occurrences, including intentional repeats, in visible order.
    return bool(expected) and [r for r in rows if r in expected] == expected


async def send(page, text):
    box = field(page)
    await box.fill(text)
    if await box.input_value() != text:
        raise ValueError("input mismatch")
    await box.press("Enter")
    await asyncio.sleep(0.42)


async def guest(browser, ctx=None):
    context = ctx or await browser.new_context(locale="zh-CN", viewport={"width": 390, "height": 844})
    page = await context.new_page()
    page.set_default_timeout(4800)
    await page.goto(PORTAL, wait_until="domcontentloaded")
    await field(page).wait_for()
    if not page.url.startswith(PORTAL):
        raise ValueError("origin")
    await asyncio.sleep(0.45)
    return page


async def prefix(page):
    return await page.evaluate("()=>(localStorage.getItem('care-activated')||'').slice(0,8)")


def issue(exc):
    frames = [f"{f.name}:{f.lineno}" for f in traceback.extract_tb(exc.__traceback__) if "care_" in f.filename]
    return f"{type(exc).__name__} {'/'.join(frames[-4:])}"


class Lab:
    def __init__(self, es, refs, snapshot):
        self.es = es
        self.spec = refs["care"]
        self.scope = self.spec["scope"]
        self.clients = self.scope.get("browsers", refs["requested_clients"])
        self.rows = snapshot.setdefault("journey", {})
        self.snapshot = snapshot
        self.start = time.monotonic()
        self.tag = "QA5-" + secrets.token_hex(6)
        snapshot["run"] = self.tag
        snapshot["batch"] = getattr(es, "eval_set_hash", None)
        self.pair_tag = "QA5-B-" + secrets.token_hex(6)
        self.opened = {}
        self.events = []
        self.staff = None

    def note(self, text):
        self.events.append(f"{round(time.monotonic() - self.start, 2)}s {text}")

    def record(self, key, *, client=WEB, details=None, reason="", **facts):
        if key not in self.spec["journey"] or client not in self.spec.get("targets", {}).get(key, [client]):
            return
        checks = [check(k, v[0], v[1]) if isinstance(v, tuple) else check(k, v, True) for k, v in facts.items()]
        if not checks:
            raise ValueError("missing observations")
        self.note(key)
        device = {"run": self.tag, "timeline": self.events[-8:], **(details or {})}
        from app.services.eval.care_contract import binding

        device["binding"] = binding(key, client, self.tag, self.snapshot["batch"])
        prior = self.rows.get((key, client), {})
        if prior.get("outcome") != "FAIL":
            row = result(client, checks, device, reason)
            if prior.get("reason") and row["outcome"] == "BLOCKED" and not reason:
                row.update(reason=prior["reason"], gap=prior.get("gap", "CAPABILITY_GAP"))
            self.rows[key, client] = row

    def missing(self, keys, reason, category="CAPABILITY_GAP", client=WEB):
        for key in keys.split():
            if key in self.spec["journey"] and client in self.spec.get("targets", {}).get(key, [client]):
                self.rows.setdefault((key, client), gap(client, category, reason))

    async def attempt(self, keys, fn, client=WEB):
        try:
            await asyncio.wait_for(
                fn(),
                timeout=360
                if len(keys.split()) > 10
                or client != WEB
                or set(keys.split()) & {"CARE-HOST", "SEAT-16", "SEAT-13", "TPL-02"}
                else 110,
            )
        except Exception as exc:
            self.note(issue(exc))
            self.missing(keys, issue(exc), client=client)

    @property
    def panel(self):
        return self.staff.locator("section.agent-chat:visible").first

    async def login(self, user, pw):
        self.operator = user
        ctx = await self.browser.new_context(locale="zh-CN", viewport={"width": 1440, "height": 900})
        page = self.staff = await ctx.new_page()
        page.set_default_timeout(5500)
        await page.goto(PORTAL + "staff/", wait_until="domcontentloaded")
        pwd = page.locator("input[type=password]")
        await pwd.wait_for()
        if not page.url.startswith(PORTAL + "staff/"):
            raise ValueError("origin")
        account = page.locator("input").first
        if self.scope["extended"] and not self.scope.get("standalone"):
            await page.locator("button[type=submit]").first.click()
            await asyncio.sleep(0.2)
            flags = await page.locator("input").evaluate_all(
                "es=>es.slice(0,2).map(e=>!e.validity.valid||e.getAttribute('aria-invalid')==='true')"
            )
            content = await body(page)
            self.record(
                "AUTH-01",
                账号密码错误提示=(all(flags) and len(flags) == 2)
                or all(s in content for s in ("请输入账号", "请输入密码")),
                仍需登录=await pwd.is_visible(),
            )
            await account.fill(user)
            await account.press("Enter")
            await asyncio.sleep(0.2)
            self.record(
                "AUTH-02",
                账号保留=await account.input_value() == user,
                密码必填=await pwd.evaluate("e=>!e.validity.valid||e.getAttribute('aria-invalid')==='true'")
                or "请输入密码" in await body(page),
            )
        await account.fill(user)
        await pwd.fill(pw)
        await page.evaluate(
            """()=>{window.__pending=false;
        new MutationObserver(()=>{
         if(document.querySelector('button[type=submit]:disabled'))window.__pending=true
        }).observe(document.body,{subtree:true,attributes:true})}"""
        )
        await pwd.press("Enter")
        await button(page, "退出登录").first.wait_for(timeout=16000)
        await asyncio.sleep(0.8)
        self.note("专属坐席登录")
        self.record(
            "AUTH-04",
            提交防重=await page.evaluate("window.__pending??null"),
            工作台唯一=(len(ctx.pages), 1),
            身份一致=True if user.lower() in (await body(page)).lower() else None,
        )

    async def guard(self, tag):
        if (
            (tag != self.pair_tag and not tag.startswith(self.tag + "-"))
            or not self.staff.url.startswith(PORTAL + "staff/")
            or tag not in await self.panel.inner_text()
        ):
            raise ValueError("unowned")

    async def pick(self, tag):
        token = self.opened[tag]
        page = self.staff
        if "/inbox" not in page.url:
            await page.goto(PORTAL + "staff/inbox/", wait_until="domcontentloaded")
        row = page.get_by_text(token, exact=True).first if token else page.get_by_text(tag, exact=False).first
        # Search results may still be rerendering. Retry only the read-only
        # selection and wait for our tag inside the panel before any mutation.
        for attempt in range(2):
            try:
                await row.click(timeout=3200)
                await self.panel.get_by_text(tag, exact=False).first.wait_for(state="attached", timeout=3600)
                await asyncio.sleep(0.5)
                await self.guard(tag)
                return
            except Exception:
                if attempt:
                    raise
                await page.reload(wait_until="domcontentloaded")

    async def take(self, tag):
        await self.guard(tag)
        await button(self.staff, "接手会话").first.click()
        await field(self.panel).wait_for()
        self.note(tag[-1] + " 接入")

    async def say(self, tag, text):
        await self.guard(tag)
        await send(self.panel, text)
        self.note("坐席回复 " + sha256(text.encode()).hexdigest()[:10])

    async def end(self, tag):
        await self.guard(tag)
        await button(self.staff, "结束接待").first.click()
        for _ in range(12):
            await asyncio.sleep(0.4)
            if not await button(self.staff, "结束接待").first.is_visible() or tag not in await self.panel.inner_text():
                break
        else:
            raise RuntimeError("close not confirmed")
        await asyncio.sleep(0.45)
        self.opened.pop(tag)
        self.note(tag[-1] + " 结束")

    async def finish_guests(self):
        for tag in list(self.opened):
            try:
                await self.pick(tag)
                if await button(self.staff, "接手会话").first.is_visible():
                    await self.take(tag)
                await self.end(tag)
            except Exception as exc:
                self.note(issue(exc))
        if self.opened:
            self.snapshot["unsafe"] = True

    async def cleanup(self):
        await self.finish_guests()
        if self.staff:
            try:
                await button(self.staff, "退出登录").first.click()
                await self.staff.locator("input[type=password]").wait_for()
            except Exception:
                self.snapshot["unsafe"] = True

    async def run(self, user, pw):
        from playwright.async_api import async_playwright
        from app.services.eval.care_chat import dialogue
        from app.services.eval.care_members import members
        from app.services.eval.care_phone import mobile

        async with async_playwright() as pwlib:
            self.browser = await pwlib.chromium.launch()
            try:
                if user:
                    await self.login(user, pw)
                if (
                    WEB in self.clients
                    and user
                    and self.scope["exchange"]
                    and ("CARE-E2E" in self.spec["journey"] or self.scope["full"])
                ):
                    await self.attempt(
                        "CARE-E2E OPEN-01 OPEN-03 OPEN-04 OPEN-05 WAIT-01 WAIT-02 WAIT-03 WAIT-04 WAIT-05 WAIT-06 "
                        "WAIT-08 FLOW-01 FLOW-02 FLOW-03 REST-02 REST-03 REST-04 REST-06 DESK-03 DESK-04 DESK-05 "
                        "DESK-06 IM-03 OPS-01 OPS-02 OPEN-02 REST-05",
                        lambda: dialogue(self),
                    )
                if self.opened:
                    await self.finish_guests()
                for ctx in self.browser.contexts:
                    if self.staff and ctx != self.staff.context:
                        await ctx.close()
                if WEB in self.clients and user and not self.opened and not self.snapshot.get("unsafe"):
                    from app.services.eval.care_retest import exercise

                    await exercise(self, user, pw)
                    if self.scope["smoke"] and not self.opened and not self.snapshot.get("unsafe"):
                        from app.services.eval.care_admin import forms

                        await forms(self)
                        from app.services.eval.care_desk import exercise as desk_checks
                        from app.services.eval.care_routes import DESK

                        if DESK.intersection(self.spec["journey"]):
                            await self.attempt(" ".join(sorted(DESK)), lambda: desk_checks(self))
                if (
                    user
                    and self.scope["controlled"]
                    and not self.opened
                    and set(self.spec["journey"]) & {"MSG-04", "MSG-05", "HIST-02", "REST-01"}
                ):
                    from app.services.eval.care_pair import KEYS, paired

                    await self.attempt(KEYS, lambda: paired(self), "api")
                if WEB in self.clients and user and not self.opened and not self.snapshot.get("unsafe"):
                    from app.services.eval.care_seats import navigation, seats

                    if "RBA-01" in self.spec["journey"]:
                        await self.attempt("RBA-01", lambda: navigation(self))
                    await seats(self)
                if WEB in self.clients and self.scope["host"] and not self.opened and not self.snapshot.get("unsafe"):
                    from app.services.eval.care_host_checks import host

                    if user and self.scope["member_write"]:
                        await host(self, pwlib)
                    await self.attempt(
                        "CARE-HOST " + " ".join(k for k in self.spec["journey"] if k.startswith("MEM")),
                        lambda: members(self),
                    )
                if self.opened and not self.snapshot.get("unsafe"):
                    await self.finish_guests()
                for client in CHANNELS[2:]:
                    if (
                        client in self.clients
                        and self.scope["mobile"]
                        and not self.opened
                        and not self.snapshot.get("unsafe")
                    ):
                        await self.attempt("CARE-E2E CARE-HOST", lambda c=client: mobile(self, c), client)
                if (
                    WEB in self.clients
                    and user
                    and self.scope["smoke"]
                    and not self.opened
                    and not self.snapshot.get("unsafe")
                ):
                    from app.services.eval.care_translate import translations

                    await translations(self)
            finally:
                await self.cleanup()
                await self.browser.close()


async def settled(read, expected, limit=12):
    """Observe delivery across render ticks without retrying a send."""
    last = None
    for _ in range(limit):
        current = await read()
        if current is not None and expected in current and current == last:
            return current
        last = current
        await asyncio.sleep(0.35)
    return last

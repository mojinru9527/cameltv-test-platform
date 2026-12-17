"""Project only rows carrying this run's random marker into the receipt."""

import asyncio
import re

from app.services.eval.care import PORTAL
from app.services.eval.care_journey import messages


async def owned_history(role, tag, token="", operator="", authored=()):
    if not tag.startswith(role.tag + "-"):
        raise ValueError("foreign marker")
    if not re.fullmatch("[a-zA-Z0-9-]{8}", token or ""):
        token = ""
    if not token and not operator:
        return None
    page = await role.staff.context.new_page()
    page.set_default_timeout(5800)
    found = []
    try:
        await page.goto(PORTAL + "staff/history/", wait_until="domcontentloaded")
        rows = page.locator("tbody tr")
        if token:
            rows = rows.filter(has_text=token)
        if operator:
            rows = rows.filter(has_text=operator)
        await rows.first.wait_for()
        await asyncio.sleep(0.45)
        n = await rows.count()
        for i in range(min(n, 6)):
            row = rows.nth(i)
            await row.get_by_text("查看记录").click()
            await page.locator("article").first.wait_for()
            await asyncio.sleep(0.45)
            words = await messages(page)
            if tag in words:
                authors = []
                for text, actor in authored:
                    line = page.locator("article").filter(has_text=text)
                    authors.append(await line.count() == 1 and actor.lower() in (await line.first.inner_text()).lower())
                found.append(
                    dict(words=words, authors=authors, readonly=not await page.locator("textarea:visible").count())
                )
                break
            await page.keyboard.press("Escape")
            await page.locator("article").first.wait_for(state="hidden")
        return found[0] if len(found) == 1 else None
    finally:
        await page.close()

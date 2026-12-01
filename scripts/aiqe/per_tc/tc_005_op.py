"""TC-AIQE-005 并发操作：同一 resource_key 下 create-or-update 同一轮播图。"""
from __future__ import annotations

import json
import os
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import pymysql
from playwright.sync_api import sync_playwright

BASE = "https://xinyuwadao.com"
CLIENT_ID = os.environ.get("FUTUREWAYU_CLIENT_ID", "e5cd7e4891bf95d1d19206ce24a7b32e")
IMAGE_ID = os.environ.get("FUTUREWAYU_BANNER_IMAGE_ID", "2079105695178194946")
TITLE = "AIQE-TC005-shared"


def captcha() -> str:
    with urllib.request.urlopen(os.environ.get("FUTUREWAYU_CAPTCHA_URL", "http://127.0.0.1:18081/captcha"), timeout=10) as r:
        return json.loads(r.read().decode())["code"]


def main() -> int:
    started = datetime.now(UTC).isoformat()
    db = pymysql.connect(
        host=os.environ["FUTUREWAYU_DB_HOST"],
        port=int(os.environ.get("FUTUREWAYU_DB_PORT", "3360")),
        user=os.environ["FUTUREWAYU_DB_USER"],
        password=os.environ["FUTUREWAYU_DB_PASSWORD"],
        database=os.environ.get("FUTUREWAYU_DB_NAME", "hz"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=15,
    )
    try:
        cur = db.cursor()
        cur.execute("select id,title,image,status,platform from hz_banner_activity where title=%s limit 1", (TITLE,))
        row = cur.fetchone()
    finally:
        db.close()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context()
        page = ctx.new_page()
        page.goto(BASE + "/login", wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(1200)
        page.locator('input[placeholder="用户名"]').fill(os.environ["FUTUREWAYU_ADMIN_USER"])
        page.locator('input[placeholder="密码"]').fill(os.environ["FUTUREWAYU_ADMIN_PASSWORD"])
        page.locator('input[placeholder="验证码"]').fill(captcha())
        page.get_by_role("button", name="登录").click(force=True)
        page.wait_for_timeout(3500)
        token = page.evaluate('localStorage.getItem("Admin-Token")')
        headers = {"Authorization": "Bearer " + token, "clientid": CLIENT_ID, "Content-Type": "application/json;charset=UTF-8"}
        payload = {
            "title": TITLE,
            "description": f"AIQE TC-005 update {started}",
            "image": IMAGE_ID,
            "sortOrder": 98,
            "targetType": 1,
            "targetUrl": "/pages/index/index",
            "targetParams": "{}",
            "status": 1,
            "startTime": None,
            "endTime": None,
            "platform": "mini_program",
        }
        if row:
            payload["id"] = row["id"]
            response = ctx.request.put(BASE + "/prod-api/system/bannerActivity", headers=headers, data=json.dumps(payload))
            action = "update"
            banner_id = row["id"]
        else:
            response = ctx.request.post(BASE + "/prod-api/system/bannerActivity", headers=headers, data=json.dumps(payload))
            action = "create"
            db = pymysql.connect(host=os.environ["FUTUREWAYU_DB_HOST"], port=int(os.environ.get("FUTUREWAYU_DB_PORT", "3360")), user=os.environ["FUTUREWAYU_DB_USER"], password=os.environ["FUTUREWAYU_DB_PASSWORD"], database=os.environ.get("FUTUREWAYU_DB_NAME", "hz"), charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor, connect_timeout=15)
            try:
                cur = db.cursor()
                cur.execute("select id from hz_banner_activity where title=%s order by id desc limit 1", (TITLE,))
                r2 = cur.fetchone()
                banner_id = r2["id"] if r2 else None
            finally:
                db.close()
        time.sleep(2)
        finished = datetime.now(UTC).isoformat()
        result = {
            "result": "PASS" if response.status == 200 and banner_id else "FAIL",
            "action": action,
            "http": response.status,
            "banner_id": banner_id,
            "started_at": started,
            "finished_at": finished,
        }
        out = Path(os.environ.get("AIQE_TC_RESULT_PATH", "work-logs/evidence/aiqe-v162/product/TC-AIQE-005/op.json"))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False))
        browser.close()
        return 0 if result["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

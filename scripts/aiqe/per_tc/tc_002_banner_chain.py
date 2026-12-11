"""TC-AIQE-002：未来娃屿后台发布轮播图 → DB 只读核验 → 公开 API 可见。

正式入口：
  - 后台 POST /prod-api/system/bannerActivity
  - C 端 GET /prod-api/client/bannerActivity/miniProgramEnabledList
  - MySQL 只读 SELECT hz_banner_activity
脚本只输出机器结果与 artifacts；Run/Job/Assertion 由外部 Runner 登记。

环境变量（不得写入仓库）：
  FUTUREWAYU_ADMIN_USER / FUTUREWAYU_ADMIN_PASSWORD
  FUTUREWAYU_DB_HOST / PORT / USER / PASSWORD / NAME
  FUTUREWAYU_CAPTCHA_URL（默认 http://127.0.0.1:18081/captcha）
"""
from __future__ import annotations

import argparse
import hashlib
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


def now() -> str:
    return datetime.now(UTC).isoformat()


def captcha() -> str:
    url = os.environ.get("FUTUREWAYU_CAPTCHA_URL", "http://127.0.0.1:18081/captcha")
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(response.read().decode())["code"]


def artifact(out_dir: Path, name: str, payload) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / name
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode()
    path.write_bytes(body)
    return {"name": name, "path": str(path), "sha256": hashlib.sha256(body).hexdigest(), "size_bytes": len(body)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="work-logs/evidence/aiqe-v162/product/TC-AIQE-002")
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    trace = [{"at": now(), "step": "start"}]
    title = f"AIQE-TC002-{int(time.time())}"
    banner_id = None
    created = {}
    public_rows = []
    db_row = {}
    error = ""
    result_status = "FAIL"

    db_config = {
        "host": os.environ["FUTUREWAYU_DB_HOST"],
        "port": int(os.environ.get("FUTUREWAYU_DB_PORT", "3360")),
        "user": os.environ["FUTUREWAYU_DB_USER"],
        "password": os.environ["FUTUREWAYU_DB_PASSWORD"],
        "database": os.environ.get("FUTUREWAYU_DB_NAME", "hz"),
        "charset": "utf8mb4",
        "cursorclass": pymysql.cursors.DictCursor,
        "connect_timeout": 15,
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.goto(BASE + "/login", wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(1200)
        page.locator('input[placeholder="用户名"]').fill(os.environ["FUTUREWAYU_ADMIN_USER"])
        page.locator('input[placeholder="密码"]').fill(os.environ["FUTUREWAYU_ADMIN_PASSWORD"])
        page.locator('input[placeholder="验证码"]').fill(captcha())
        page.get_by_role("button", name="登录").click(force=True)
        page.wait_for_timeout(3500)
        trace.append({"at": now(), "step": "login", "url": page.url})
        token = page.evaluate('localStorage.getItem("Admin-Token")')
        if not token:
            raise SystemExit("缺少 Admin-Token")
        headers = {
            "Authorization": "Bearer " + token,
            "clientid": CLIENT_ID,
            "Content-Type": "application/json;charset=UTF-8",
        }
        payload = {
            "title": title,
            "description": "AIQE TC-002 fixture",
            "image": IMAGE_ID,
            "sortOrder": 99,
            "targetType": 1,
            "targetUrl": "/pages/index/index",
            "targetParams": "{}",
            "status": 1,
            "startTime": None,
            "endTime": None,
            "platform": "mini_program",
        }
        try:
            response = ctx.request.post(BASE + "/prod-api/system/bannerActivity", headers=headers, data=json.dumps(payload))
            created = response.json()
            trace.append({"at": now(), "step": "admin_create", "status": response.status, "body": created})
            if response.status != 200 or created.get("code") != 200:
                error = f"admin create failed: {response.status} {created}"
            else:
                con = pymysql.connect(**db_config)
                try:
                    cur = con.cursor()
                    cur.execute(
                        "select id,title,status,platform,image from hz_banner_activity where title=%s order by id desc limit 1",
                        (title,),
                    )
                    db_row = cur.fetchone() or {}
                finally:
                    con.close()
                banner_id = db_row.get("id")
                public = ctx.request.get(BASE + "/prod-api/client/bannerActivity/miniProgramEnabledList")
                public_body = public.json()
                public_rows = public_body.get("data") or []
                public_titles = [row.get("title") for row in public_rows if isinstance(row, dict)]
                checks = {
                    "admin.create_banner_ok": bool(banner_id),
                    "business.banner_published": bool(db_row) and int(db_row.get("status") or 0) == 1,
                    "db.readonly_row_matches": bool(db_row)
                    and db_row.get("title") == title
                    and db_row.get("platform") == "mini_program",
                    "public_api.returns_banner": title in public_titles,
                }
                assertions = [
                    {"assertion_key": key, "status": "PASS" if value else "FAIL", "actual": value}
                    for key, value in checks.items()
                ]
                result_status = "PASS" if all(checks.values()) else "FAIL"
                artifacts = [
                    artifact(out_dir, "admin-create.json", created),
                    artifact(out_dir, "db-readonly.json", db_row),
                    artifact(out_dir, "public-api.json", {"status": public.status, "titles": public_titles}),
                    artifact(out_dir, "assertion-report.json", assertions),
                    artifact(out_dir, "execution-trace.json", trace),
                ]
                result = {
                    "schema_version": "1.0",
                    "tc_id": "TC-AIQE-002",
                    "status": result_status,
                    "runner": {"type": "external_runner", "entrypoint": "scripts/aiqe/per_tc/tc_002_banner_chain.py"},
                    "environment": os.environ.get("AIQE_TC_ENVIRONMENT", "isolated-test"),
                    "tested_commit_sha": os.environ.get("AIQE_TESTED_COMMIT_SHA", ""),
                    "started_at": trace[0]["at"],
                    "finished_at": now(),
                    "assertions": assertions,
                    "artifacts": artifacts,
                    "probe": {"banner_id": banner_id, "title": title, "db_row": db_row, "public_count": len(public_rows)},
                }
                if os.environ.get("AIQE_TC_RESULT_PATH"):
                    Path(os.environ["AIQE_TC_RESULT_PATH"]).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0 if result_status == "PASS" else 1
        finally:
            if banner_id:
                try:
                    delete = ctx.request.delete(BASE + f"/prod-api/system/bannerActivity/{banner_id}", headers=headers)
                    trace.append({"at": now(), "step": "admin_delete", "status": delete.status})
                except Exception as exc:  # noqa: BLE001
                    trace.append({"at": now(), "step": "admin_delete_error", "error": type(exc).__name__})
                try:
                    con = pymysql.connect(**db_config)
                    try:
                        cur = con.cursor()
                        cur.execute("delete from hz_banner_activity where id=%s and title=%s", (banner_id, title))
                        con.commit()
                    finally:
                        con.close()
                except Exception as exc:  # noqa: BLE001
                    trace.append({"at": now(), "step": "db_cleanup_error", "error": type(exc).__name__})
            browser.close()
    if error:
        print(json.dumps({"tc_id": "TC-AIQE-002", "status": "FAIL", "error": error}, ensure_ascii=False))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""TC-AIQE-003：HTTP 200 但业务失败，重试成功不得掩盖首次失败（未来娃屿轮播图）。"""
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
    with urllib.request.urlopen(os.environ.get("FUTUREWAYU_CAPTCHA_URL", "http://127.0.0.1:18081/captcha"), timeout=10) as r:
        return json.loads(r.read().decode())["code"]


def artifact(out_dir: Path, name: str, payload) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode()
    (out_dir / name).write_bytes(body)
    return {"name": name, "path": str(out_dir / name), "sha256": hashlib.sha256(body).hexdigest(), "size_bytes": len(body)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="work-logs/evidence/aiqe-v162/product/TC-AIQE-003")
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    title = f"AIQE-TC003-{int(time.time())}"
    trace = [{"at": now(), "step": "start"}]
    banner_id = None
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
        base_payload = {
            "title": title,
            "description": "AIQE TC-003 retry fixture",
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
        invalid = dict(base_payload, image="")
        try:
            r1 = ctx.request.post(BASE + "/prod-api/system/bannerActivity", headers=headers, data=json.dumps(invalid))
            b1 = r1.json()
            trace.append({"at": now(), "step": "attempt_1_invalid", "http": r1.status, "body": b1})
            con = pymysql.connect(**db_config)
            try:
                cur = con.cursor()
                cur.execute("select id,title,status from hz_banner_activity where title=%s", (title,))
                row1 = cur.fetchall()
            finally:
                con.close()
            r2 = ctx.request.post(BASE + "/prod-api/system/bannerActivity", headers=headers, data=json.dumps(base_payload))
            b2 = r2.json()
            trace.append({"at": now(), "step": "attempt_2_valid", "http": r2.status, "body": b2})
            con = pymysql.connect(**db_config)
            try:
                cur = con.cursor()
                cur.execute("select id,title,status,platform from hz_banner_activity where title=%s order by id desc limit 1", (title,))
                row2 = cur.fetchone() or {}
            finally:
                con.close()
            banner_id = row2.get("id")
            checks = {
                "transport.http_200_observed": r1.status == 200 and r2.status == 200,
                "business.assertion_failed_first_attempt": b1.get("code") != 200,
                "retry.attempt_2_passed": b2.get("code") == 200 and bool(row2),
                "failure.not_masked_by_retry": b1.get("code") != 200 and b2.get("code") == 200 and not row1,
            }
            assertions = [{"assertion_key": k, "status": "PASS" if v else "FAIL", "actual": v} for k, v in checks.items()]
            result_status = "PASS" if all(checks.values()) else "FAIL"
            artifacts = [
                artifact(out_dir, "attempt-1.json", {"http": r1.status, "body": b1, "db_rows": row1}),
                artifact(out_dir, "attempt-2.json", {"http": r2.status, "body": b2, "db_row": row2}),
                artifact(out_dir, "assertion-report.json", assertions),
                artifact(out_dir, "execution-trace.json", trace),
            ]
            result = {
                "schema_version": "1.0",
                "tc_id": "TC-AIQE-003",
                "status": result_status,
                "runner": {"type": "external_runner", "entrypoint": "scripts/aiqe/per_tc/tc_003_retry_chain.py"},
                "environment": os.environ.get("AIQE_TC_ENVIRONMENT", "isolated-test"),
                "tested_commit_sha": os.environ.get("AIQE_TESTED_COMMIT_SHA", ""),
                "started_at": trace[0]["at"],
                "finished_at": now(),
                "assertions": assertions,
                "artifacts": artifacts,
                "probe": {"title": title, "attempt_1_code": b1.get("code"), "attempt_2_code": b2.get("code"), "banner_id": banner_id},
            }
            if os.environ.get("AIQE_TC_RESULT_PATH"):
                Path(os.environ["AIQE_TC_RESULT_PATH"]).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result_status == "PASS" else 1
        finally:
            if banner_id:
                ctx.request.delete(BASE + f"/prod-api/system/bannerActivity/{banner_id}", headers=headers)
            try:
                con = pymysql.connect(**db_config)
                try:
                    cur = con.cursor()
                    cur.execute("delete from hz_banner_activity where title=%s", (title,))
                    con.commit()
                finally:
                    con.close()
            except Exception:  # noqa: BLE001
                pass
            browser.close()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

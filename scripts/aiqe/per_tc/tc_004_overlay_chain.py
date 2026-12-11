"""TC-AIQE-004：后台命令面板浮层打开时底层菜单不误触，Escape 关闭后导航恢复。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "https://xinyuwadao.com"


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
    parser.add_argument("--out-dir", default="work-logs/evidence/aiqe-v162/product/TC-AIQE-004")
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    trace = [{"at": now(), "step": "start"}]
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
        page.goto(BASE + "/home", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(1200)
        link = page.locator('a[href="/marketing/banner-activity"]').first
        link.wait_for(state="attached", timeout=10000)
        box = link.bounding_box()
        if not box:
            raise SystemExit("轮播图菜单不可见")
        url_before = page.url
        page.keyboard.press("Control+k")
        page.wait_for_timeout(700)
        dialog = page.locator('[role="dialog"].cmdk')
        overlay_opened = dialog.is_visible()
        trace.append({"at": now(), "step": "open_overlay", "visible": overlay_opened})
        if not overlay_opened:
            raise SystemExit("命令面板未打开")
        # 真实鼠标点击被浮层覆盖的底层菜单坐标
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.wait_for_timeout(700)
        url_after_click = page.url
        click_blocked = url_after_click == url_before
        trace.append({"at": now(), "step": "underlying_click", "url_before": url_before, "url_after": url_after_click, "blocked": click_blocked})
        page.keyboard.press("Escape")
        page.wait_for_timeout(700)
        escape_closed = page.locator('[role="dialog"].cmdk').count() == 0
        trace.append({"at": now(), "step": "escape", "closed": escape_closed})
        page.locator('a[href="/marketing/banner-activity"]').first.click()
        page.wait_for_timeout(1500)
        url_after_nav = page.url
        body_text = page.locator("body").inner_text()
        navigation_recovered = "/marketing/banner-activity" in url_after_nav and ("轮播图" in body_text or "新增" in body_text)
        trace.append({"at": now(), "step": "navigate", "url": url_after_nav, "recovered": navigation_recovered})
        out_dir.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(out_dir / "banner-page.png"), full_page=True)
        checks = {
            "overlay.opened": bool(overlay_opened),
            "underlying.click_blocked": bool(click_blocked),
            "escape.closed": bool(escape_closed),
            "navigation.recovered": bool(navigation_recovered),
        }
        assertions = [{"assertion_key": k, "status": "PASS" if v else "FAIL", "actual": v} for k, v in checks.items()]
        status = "PASS" if all(checks.values()) else "FAIL"
        artifacts = [
            artifact(out_dir, "underlying-click.json", {"url_before": url_before, "url_after_click": url_after_click, "dialog_visible": dialog.is_visible()}),
            artifact(out_dir, "navigation.json", {"url_after_nav": url_after_nav, "body_sample": body_text[:500]}),
            artifact(out_dir, "assertion-report.json", assertions),
            artifact(out_dir, "execution-trace.json", trace),
        ]
        result = {
            "schema_version": "1.0",
            "tc_id": "TC-AIQE-004",
            "status": status,
            "runner": {"type": "external_runner", "entrypoint": "scripts/aiqe/per_tc/tc_004_overlay_chain.py"},
            "environment": os.environ.get("AIQE_TC_ENVIRONMENT", "isolated-test"),
            "tested_commit_sha": os.environ.get("AIQE_TESTED_COMMIT_SHA", ""),
            "started_at": trace[0]["at"],
            "finished_at": now(),
            "assertions": assertions,
            "artifacts": artifacts,
            "probe": {"url_before": url_before, "url_after_click": url_after_click, "url_after_nav": url_after_nav},
        }
        if os.environ.get("AIQE_TC_RESULT_PATH"):
            Path(os.environ["AIQE_TC_RESULT_PATH"]).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        browser.close()
        return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())



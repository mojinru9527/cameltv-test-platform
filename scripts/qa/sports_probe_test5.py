"""Read-only discovery of the three documented Test5 pages; emits no credentials."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

TARGETS = {
    "web": "https://camelive-g3-test5.elelive.cn/",
    "admin": "https://camel-admintest5.elelive.cn/login",
    "konfi": "https://camel-web-konfi-test5.elelive.cn/admins",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=TARGETS, required=True)
    parser.add_argument("--output", type=Path, default=Path("artifacts/sports-qa"))
    parser.add_argument("--storage-state-file", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    requests = set()
    blocked = set()
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True)
        state = (
            json.loads(args.storage_state_file.read_text(encoding="utf-8"))
            if args.storage_state_file
            else None
        )
        context = browser.new_context(service_workers="block", storage_state=state)

        def route_request(route):
            parsed = urlsplit(route.request.url)
            host = parsed.hostname or ""
            safe = f"{parsed.scheme}://{host}{parsed.path}"
            if parsed.scheme in {"data", "blob", "about"}:
                route.continue_()
            elif host.endswith(".elelive.cn") and route.request.method in {
                "GET",
                "HEAD",
            }:
                requests.add(safe)
                route.continue_()
            else:
                blocked.add(safe)
                route.abort()

        context.route("**/*", route_request)
        page = context.new_page()
        try:
            target_url = (
                "https://camel-admintest5.elelive.cn/main"
                if state and args.target == "admin"
                else TARGETS[args.target]
            )
            response = page.goto(
                target_url, wait_until="domcontentloaded", timeout=30000
            )
            page.wait_for_timeout(3000)
            fields = page.locator("input").evaluate_all(
                "els => els.map(e => ({type:e.type,name:e.name,placeholder:e.placeholder}))"
            )
            result = {
                "kind": "OBSERVATION_ONLY",
                "target": args.target,
                "http_status": response.status if response else None,
                "title": page.title(),
                "inputs": fields,
                "headings": page.locator("h1,h2").all_text_contents()[:10],
                "page_url": page.url.split("?")[0],
                "links": page.locator("a").evaluate_all(
                    "els => els.slice(0,80).map(e => ({text:e.textContent.trim(),href:e.getAttribute('href')}))"
                ),
                "test_requests": sorted(requests),
                "blocked_requests": sorted(blocked),
            }
            page.screenshot(
                path=str(args.output / f"test5-{args.target}-discovery.png"),
                full_page=True,
            )
            (args.output / f"test5-{args.target}-discovery.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(json.dumps(result, ensure_ascii=False))
        finally:
            context.close()
            browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

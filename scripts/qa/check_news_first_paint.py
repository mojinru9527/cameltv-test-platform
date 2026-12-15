"""Read-only Test5 diagnostic. No login, server writes, article contents or saved cookies."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, UTC
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "test-platform-v2" / "backend"))
from app.qa_agent.pack_loader import discover_packs
from app.qa_agent.verification.checks import Unavailable, collect_parallel
from app.qa_agent.verification.news import LANGUAGES, VISIBLE_LIST, query_body, read_page, site_aliases, site_map
from app.qa_agent.verification.news_browser import visit_news
from app.qa_agent.verification.news_check import compare_keys


def _explain_missing(
    sport: str,
    first: dict[str, Any],
    missing: set[str],
    fetch: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    """Resolve one page of missing keys. A single-column page is still subject to manual scope review."""
    if len(missing) > 15 or any(len(key) > 240 for key in missing):
        return {"unresolved": len(missing)}
    other = "basketball" if sport == "football" else "football"
    absent: set[str] = set()
    found = unresolved = requests = 0
    for key in sorted(missing):
        if first["total"] > len(first["keys"]):
            try:
                requests += 1
                exact = fetch(sport, key)
                if exact["total"] > 1 or exact["keys"].difference({key}):
                    raise Unavailable("查询未按目标 ID 精确过滤")
                if key in exact["keys"]:
                    found += 1
                    continue
            except (Unavailable, httpx.HTTPError):
                unresolved += 1
                continue
        absent.add(key)
    matched_other = None
    if absent:
        try:
            requests += 1
            matched_other = len(absent & fetch(other)["keys"])
        except (Unavailable, httpx.HTTPError):
            matched_other = None
    return {
        "sport": sport,
        "outside_first": len(missing),
        "found_by_key": found,
        "unresolved": unresolved,
        "absent_from_sport": len(absent),
        "other_sport": other,
        "matched_other_first": matched_other,
        "extra_requests": requests,
    }


def diagnose(site_key: str = "g3_tv", *, explain_unmatched: bool = False) -> dict[str, Any]:
    pack = discover_packs()["cameltv-sports"]
    env = pack.environments["test"]
    sites = site_map(pack, env)
    site_key = site_aliases(sites).get(site_key.strip().lower(), "")
    site = sites.get(site_key)
    if (
        env.is_production
        or env.api_url != "https://camel-test5.elelive.cn"
        or site is None
        or not re.fullmatch(r"https://[a-z0-9-]+-test5\.elelive\.cn", site.test_url)
        or site.news_locale not in LANGUAGES
        or VISIBLE_LIST not in pack.target_boundary.allowed_read_post_paths
    ):
        raise Unavailable("请指定有效的 Test5 站点并核对环境映射")
    sports = list(site.news_sports)
    language = LANGUAGES[site.news_locale]
    clients = ["pc", "h5"]

    def fetch(sport: str, key: str = "") -> dict[str, Any]:
        with httpx.Client(timeout=12, trust_env=False, follow_redirects=False) as client:
            response = client.post(
                env.api_url + VISIBLE_LIST,
                headers={"node": site.node, "Accept-Language": site.news_locale},
                json=query_body(language, sport, key=key),
            )
        rows, total = read_page(response, pack.target_boundary.max_response_bytes, size=15)
        if not all(
            r.get("sportType") == sport and str(r.get("language")) == language and r.get("news_id") for r in rows
        ):
            raise Unavailable("无可比列表")
        identities = {str(r["news_id"]) for r in rows}
        if len(identities) != len(rows):
            raise Unavailable("公开页身份重复")
        return {"keys": identities, "total": total}

    jobs = {s: partial(fetch, s) for s in sports}
    url = site.test_url + site.news_path
    jobs.update(
        {
            c: partial(
                visit_news,
                url,
                api_origin=env.api_url,
                client=c,
                sports=sports,
                locale=site.news_locale,
                has_tabs=len(sports) > 1,
                timeout_seconds=30,
            )
            for c in clients
        }
    )
    results = collect_parallel(jobs)
    observations = []
    visible: dict[str, set[str]] = {}
    for client in clients:
        data = results[client]
        for view in [] if isinstance(data, Unavailable) else data["views"]:
            sport = view["sport"]
            keys = results[sport]
            other = results[sports[1 - sports.index(sport)]] if len(sports) == 2 else {"keys": set()}
            if (
                isinstance(keys, Unavailable)
                or isinstance(other, Unavailable)
                or view.get("url") not in (url, f"{url}#sport={sport}")
                or view.get("client") != client
                or view.get("locale") != site.news_locale
                or view.get("node") not in (None, site.node)
                or view.get("request_sport") not in (None, sport)
            ):
                continue
            if len(sports) == 1:
                visible[client] = {str(link["key"]) for link in view["links"]}
            observations.append(
                {
                    "client": client,
                    "phase": view["phase"],
                    "sport": sport,
                    "public": len(keys["keys"]),
                    "empty": view["empty"],
                    **compare_keys(view, keys["keys"], other["keys"]),
                }
            )
    status = "NO_MIX_DETECTED"
    phases = ["initial", "switched", "returned"] if len(sports) > 1 else ["initial"]
    if any([o["phase"] for o in observations if o["client"] == client] != phases for client in clients) or any(
        o["unmatched"] or o["visible"] != o["public"] or (not o["visible"] and not o["empty"]) for o in observations
    ):
        status = "INCOMPLETE"
    if any(o["mixed"] for o in observations):
        status = "MIXED_SPORTS"
    follow_up: dict[str, Any] = {}
    if explain_unmatched and len(sports) == 1 and set(visible) == set(clients):
        first = results[sports[0]]
        if isinstance(first, dict) and visible["pc"] == visible["h5"]:
            missing = visible["pc"] - first["keys"]
            if missing:
                follow_up = _explain_missing(sports[0], first, missing, fetch)
    return {
        "observed_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "environment": "test5",
        "site": site_key,
        "node": site.node,
        "locale": site.news_locale,
        "path": site.news_path,
        "status": status,
        "scope": "Anonymous web vs public first page by news_id. Admin selection unverified.",
        "observations": observations,
        **({"same_pc_h5": True, "follow_up": follow_up} if follow_up else {}),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test5", required=True, action="store_true", help="read public Test5 pages only")
    parser.add_argument("--site", default="g3_tv", help="site key or alias in the Test5 matrix, e.g. bball1")
    parser.add_argument("--explain-unmatched", action="store_true", help="check unmatched keys on single-column pages")
    args = parser.parse_args()
    try:
        report = diagnose(args.site, explain_unmatched=args.explain_unmatched)
    except Unavailable as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit({"NO_MIX_DETECTED": 0, "MIXED_SPORTS": 1, "INCOMPLETE": 2}[report["status"]])

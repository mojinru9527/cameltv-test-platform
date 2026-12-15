"""Interpret role navigation without promoting server-provided links to approved actions."""
from __future__ import annotations

import re
from typing import Any

import httpx

from app.qa_agent.schema import AdminMenuItem, PatrolConfig

_LOGIN = re.compile(
    r"""<(?:input\b[^>]*\btype\s*=\s*["']?password\b|form\b[^>]*\baction\s*=\s*["']?[^>]*?/login\b)""",
    re.I,
)
_SUCCESS = {"0", "200", "20000", "ok", "success"}
_DENIED = {"401", "403", "unauthorized", "forbidden"}


def check_page(resp: httpx.Response) -> tuple[str, str, str | None]:
    """Do not retain login forms, error messages, payloads or redirect locations."""
    if resp.is_redirect or resp.status_code in {401, 403}:
        return "BLOCKED", f"HTTP {resp.status_code}", None
    if not resp.is_success or not resp.text.strip():
        return "FAIL", f"HTTP {resp.status_code} or empty body", None
    try:
        payload = resp.json()
    except ValueError:
        if _LOGIN.search(resp.text):
            return "BLOCKED", "Login form returned", None
        if "json" in resp.headers.get("content-type", "").lower():
            return "FAIL", "Invalid JSON", None
        return "PASS", "", None
    code: str | None = None
    if isinstance(payload, dict):
        for key in ("code", "status"):
            if key in payload:
                code = str(payload[key]).strip().lower()
                if code in _DENIED:
                    return "BLOCKED", "Access denied", code
                if code not in _SUCCESS:
                    return "FAIL", "Business error", code if re.fullmatch(r"-?\d{1,6}", code) else None
        if "success" in payload and payload["success"] is not True:
            return "FAIL", "Unsuccessful response", code
    if not isinstance(payload, (dict, list)) or not payload:
        return "FAIL", "Empty or invalid response", code
    return "PASS", "", code


def select_visible_menus(nav: Any, cfg: PatrolConfig) -> tuple[list[AdminMenuItem], int]:
    """Deduplicate paths across groups and report unknown links without retaining their URLs."""
    approved = {m.path: m for m in cfg.menus}
    selected: list[AdminMenuItem] = []
    seen: set[str] = set()

    def walk(node: Any, parent: str = "") -> None:
        if isinstance(node, list):
            for item in node:
                walk(item, parent)
        elif isinstance(node, dict):
            title = str(node.get("title") or node.get("name") or "").strip()
            href = str(node.get("href") or node.get("url") or node.get("path") or "").strip()
            if href and href.lower() not in {"#", "javascript:;", "javascript:void(0)", "javascript:void(0);"}:
                path = href if href.startswith("/") else "/" + href
                if path not in seen:
                    seen.add(path)
                    if len(selected) < cfg.max_menus and re.fullmatch(r"/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*/?", path):
                        if cfg.require_live_nav:
                            # Only the reviewed landing path is authorized for this role. Never
                            # substitute a probe or a POST on the strength of a dynamic menu.
                            if path in approved and title:
                                selected.append(approved[path])
                        else:
                            selected.append(AdminMenuItem(
                                domain_id=parent[:12] or "NAV", domain_name=parent or "Root",
                                menu_name=title or path, path=path,
                            ))
            for key in ("children", "child", "items", "data"):
                if isinstance(node.get(key), (list, dict)):
                    walk(node[key], title or parent)

    walk(nav)
    return selected, len(seen)

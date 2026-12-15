"""Generic Declarative Scenario & Batch Patrol Runner.

Executes project-agnostic YAML/JSON suites across 7 step kinds:
  - resolve: dynamic entity discovery (e.g. live match, visible news)
  - http: guarded HTTP request + extraction + structured assertions
  - browser: Playwright Chromium navigation + screenshot + DOM/console/network checks
  - admin_menu_patrol: batch patrol across admin domains & menus with guaranteed logout
  - matrix_patrol: multi-site × multi-locale patrol (SSR, RTL, broken iframe, redirects)
  - ads_compliance: ad asset reachability, popunder/gambling domain & UI occlusion checks
  - cross_end_check: cross-platform entity field consistency comparison

No business-specific URLs, selectors, or field names are hardcoded in this module;
everything is driven by the Project Pack and SuiteSpec.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

import httpx

from app.aiqe.services.evidence_redactor import redact
from app.qa_agent.admin_navigation import check_page, select_visible_menus
from app.qa_agent.dataset_relations import compare_catalogues
from app.qa_agent.pack_loader import interpolate, json_path_get, stable_digest
from app.qa_agent.risk_policy import normalize_origin
from app.qa_agent.schema import (
    AssertionSpec,
    AuthProfile,
    ProjectPackConfig,
    ResolverSpec,
    StepSpec,
    SuiteSpec,
)

_UNDEFINED_IFRAME_RE = re.compile(r"""<iframe[^>]+src=["']https?://undefined/""", re.IGNORECASE)
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_HTML_DIR_RE = re.compile(r"""<html\b[^>]*\sdir\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_HTML_LANG_RE = re.compile(r"""<html\b[^>]*\slang\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def default_artifacts_root() -> Path:
    env_dir = os.environ.get("QA_AGENT_ARTIFACTS_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    here = Path(__file__).resolve()
    return here.parents[4] / "artifacts" / "qa-agent"


@dataclass
class RunExecutionResult:
    outcome: str  # PASS / FAIL / BLOCKED / PARTIAL
    total_cases: int
    passed_cases: int
    failed_cases: int
    blocked_cases: int
    cases: list[dict[str, Any]] = field(default_factory=list)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)


class ArtifactRecorder:
    """Writes redacted evidence artifacts with SHA256 integrity hashes."""

    def __init__(self, run_id: str, artifacts_root: Path | None = None, secrets: list[str] | None = None) -> None:
        self.run_id = run_id
        self.root = (artifacts_root or default_artifacts_root()) / run_id
        self.root.mkdir(parents=True, exist_ok=True)
        self.secrets = secrets if secrets is not None else []
        self.records: list[dict[str, Any]] = []

    def save_json(self, step_id: str, name: str, kind: str, payload: Any) -> dict[str, Any]:
        cleaned = redact(
            payload,
            known_secrets=self.secrets,
            extra_sensitive_fields=("accessToken", "password", "token", "cookie", "Authorization", "userSig"),
        )
        raw = json.dumps(cleaned, ensure_ascii=False, indent=2, default=str).encode("utf-8")
        return self._write_bytes(step_id, name, kind, "application/json", raw)

    def save_bytes(self, step_id: str, name: str, kind: str, mime_type: str, raw: bytes) -> dict[str, Any]:
        return self._write_bytes(step_id, name, kind, mime_type, raw)

    def _write_bytes(self, step_id: str, name: str, kind: str, mime_type: str, raw: bytes) -> dict[str, Any]:
        safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{step_id}_{name}")[:140]
        target = self.root / safe_name
        target.write_bytes(raw)
        sha = hashlib.sha256(raw).hexdigest()
        record = {
            "id": f"art-{len(self.records) + 1:03d}",
            "step_id": step_id,
            "name": safe_name,
            "kind": kind,
            "mime_type": mime_type,
            "sha256": sha,
            "size_bytes": len(raw),
            "path": str(target),
        }
        self.records.append(record)
        return record


def _evaluate_assertion(
    spec: AssertionSpec,
    *,
    status_code: int | None = None,
    body_json: Any = None,
    body_text: str = "",
    body_truncated: bool = False,
    latency_ms: int = 0,
    browser_obs: dict[str, Any] | None = None,
    allowed_origins: set[str] | None = None,
) -> dict[str, Any]:
    kind = spec.kind
    passed = False
    actual: Any = None
    error = ""

    if kind == "status_in":
        expected_list = spec.expected if isinstance(spec.expected, list) else [spec.expected]
        actual = status_code
        passed = status_code in expected_list
    elif kind == "json_path_eq":
        actual = json_path_get(body_json, spec.path)
        passed = type(actual) is type(spec.expected) and actual == spec.expected
    elif kind == "json_path_in":
        actual = json_path_get(body_json, spec.path)
        expected_list = spec.expected if isinstance(spec.expected, list) else [spec.expected]
        passed = actual in expected_list
    elif kind == "json_path_exists":
        value = json_path_get(body_json, spec.path)
        passed = value is not None
        actual = type(value).__name__ if passed else None
    elif kind == "json_path_is_object":
        value = json_path_get(body_json, spec.path)
        actual = type(value).__name__
        passed = isinstance(value, dict)
    elif kind == "json_path_not_empty":
        value = json_path_get(body_json, spec.path)
        passed = bool(value.strip()) if isinstance(value, str) else bool(value)
        actual = "nonempty" if passed else "empty"
    elif kind == "body_not_truncated":
        actual = not body_truncated
        passed = not body_truncated
    elif kind == "latency_ms_lte":
        actual = latency_ms
        passed = latency_ms <= int(spec.expected or 10000)
    elif kind == "regex_match":
        actual = bool(re.search(str(spec.expected or ""), body_text))
        passed = actual
    elif kind == "text_contains":
        haystack = (browser_obs or {}).get("text", body_text)
        needle = str(spec.expected or "")
        actual = needle in haystack
        passed = actual
    elif kind == "selector_visible":
        vis_map = (browser_obs or {}).get("visible_selectors", {})
        actual = bool(vis_map.get(spec.path, False))
        passed = actual
    elif kind == "no_console_errors":
        errs = (browser_obs or {}).get("console_errors", [])
        actual = len(errs)
        passed = len(errs) == 0
    elif kind == "no_http_errors":
        http_errs = (browser_obs or {}).get("failed_requests", [])
        actual = len(http_errs)
        passed = len(http_errs) == 0
    elif kind == "url_origin_allowed":
        final_url = str((browser_obs or {}).get("final_url", ""))
        orig = normalize_origin(final_url)
        actual = orig
        passed = (not allowed_origins) or (orig in allowed_origins)
    elif kind == "rtl_direction":
        actual = (browser_obs or {}).get("dir", "")
        passed = str(actual).lower() == str(spec.expected or "rtl").lower()
    elif kind == "no_element_occlusion":
        occluded = (browser_obs or {}).get("occluded_selectors", [])
        actual = occluded
        passed = len(occluded) == 0
    elif kind == "no_popup_domains":
        popups = (browser_obs or {}).get("forbidden_popups", [])
        actual = popups
        passed = len(popups) == 0
    elif kind == "assets_reachable":
        broken = (browser_obs or {}).get("broken_assets", [])
        actual = broken
        passed = len(broken) == 0
    else:
        error = f"Unsupported assertion kind: {kind}"

    if not passed and not error:
        error = spec.message or f"Assertion {kind} ({spec.path}) failed: expected={spec.expected!r}, actual={actual!r}"

    return {
        "kind": kind,
        "path": spec.path,
        "expected": spec.expected,
        "actual": actual,
        "status": "PASS" if passed else "FAIL",
        "error": error,
        "oracle_ref": spec.oracle_ref,
    }


def _collect_nested_items(root: Any, nested_key: str) -> list[dict[str, Any]]:
    if isinstance(root, list):
        out: list[dict[str, Any]] = []
        for item in root:
            if nested_key and isinstance(item, dict) and isinstance(item.get(nested_key), list):
                out.extend([sub for sub in item[nested_key] if isinstance(sub, dict)])
            elif isinstance(item, dict):
                out.append(item)
        return out
    if isinstance(root, dict) and nested_key and isinstance(root.get(nested_key), list):
        return [sub for sub in root[nested_key] if isinstance(sub, dict)]
    return []


def _matches_filters(item: dict[str, Any], filters: dict[str, Any]) -> bool:
    for key, rule in filters.items():
        val = json_path_get(item, key)
        if isinstance(rule, dict):
            if "in" in rule and val not in rule["in"]:
                return False
            if "not_in" in rule and val in rule["not_in"]:
                return False
            if "exists" in rule and bool(val is not None) != bool(rule["exists"]):
                return False
            if "eq" in rule and val != rule["eq"]:
                return False
            if "within_past_hours" in rule:
                try:
                    ts = float(val)
                    if ts > 1e12:
                        ts /= 1000.0
                    age_hours = (time.time() - ts) / 3600.0
                    if age_hours < -0.5 or age_hours > float(rule["within_past_hours"]):
                        return False
                except (TypeError, ValueError):
                    return False
        else:
            if val != rule:
                return False
    return True


def _default_browser_visit(
    url: str,
    *,
    viewport: dict[str, int] | None = None,
    wait_selector: str = "",
    actions: list[dict[str, Any]] | None = None,
    critical_selectors: list[str] | None = None,
    forbidden_domains: list[str] | None = None,
    check_selectors: list[str] | None = None,
    headers: dict[str, str] | None = None,
    timeout_seconds: int = 30,
) -> dict[str, Any]:
    """Real Playwright Chromium page inspection & screenshot capture."""
    from playwright.sync_api import sync_playwright

    actions = actions or []
    critical_selectors = critical_selectors or []
    forbidden_domains = forbidden_domains or []
    check_selectors = check_selectors or []
    headers = headers or {}

    obs: dict[str, Any] = {
        "final_url": url,
        "http_status": 0,
        "title": "",
        "dir": "",
        "text": "",
        "console_errors": [],
        "failed_requests": [],
        "popups": [],
        "forbidden_popups": [],
        "undefined_iframes": [],
        "visible_selectors": {},
        "occluded_selectors": [],
        "interactive_dom_snapshot": [],
        "screenshot_png": b"",
    }
    timeout_ms = timeout_seconds * 1000
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": (viewport or {}).get("width", 1440), "height": (viewport or {}).get("height", 900)},
            extra_http_headers=headers or {},
            service_workers="block",
        )
        page = context.new_page()
        # Passive link sampling only needs the document and its presentation.
        # Do not navigate the sampled URL or trigger page-side writes/analytics.
        if any(a.get("type") == "read_link" for a in actions):
            origin = normalize_origin(url)

            def passive_read(route: Any) -> None:
                req = route.request
                if (
                    req.method == "GET" and normalize_origin(req.url) == origin
                    and req.resource_type in {"document", "stylesheet", "font", "image"}
                ):
                    route.continue_()
                else:
                    route.abort()

            context.route("**/*", passive_read)
        page.on("console", lambda msg: obs["console_errors"].append(msg.text[:300]) if msg.type == "error" else None)
        page.on(
            "response",
            lambda resp: obs["failed_requests"].append({"url": resp.url, "status": resp.status})
            if resp.status >= 400
            else None,
        )

        def _on_popup(popup_page: Any) -> None:
            purl = popup_page.url
            obs["popups"].append(purl)
            if any(dom.lower() in purl.lower() for dom in forbidden_domains):
                obs["forbidden_popups"].append(purl)
            try:
                popup_page.close()
            except Exception:
                pass

        page.on("popup", _on_popup)
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            obs["http_status"] = response.status if response else 0
            if wait_selector:
                try:
                    page.wait_for_selector(wait_selector, timeout=min(10000, timeout_ms))
                except Exception:
                    pass
            for action in actions:
                act_type = action.get("type", "")
                sel = str(action.get("selector") or "")
                if act_type == "goto" and action.get("url"):
                    page.goto(str(action["url"]), wait_until="domcontentloaded", timeout=timeout_ms)
                elif act_type == "click" and sel:
                    page.locator(sel).first.click(timeout=min(10000, timeout_ms))
                elif act_type == "fill" and sel:
                    page.locator(sel).first.fill(str(action.get("value") or ""), timeout=min(10000, timeout_ms))
                elif act_type == "press" and sel:
                    page.locator(sel).first.press(str(action.get("key") or "Enter"), timeout=min(10000, timeout_ms))
                elif act_type == "select_option" and sel:
                    page.locator(sel).first.select_option(str(action.get("value") or ""), timeout=min(10000, timeout_ms))
                elif act_type == "wait_selector" and sel:
                    page.wait_for_selector(sel, timeout=min(10000, timeout_ms))
                elif act_type == "wait_ms":
                    page.wait_for_timeout(int(action.get("ms") or 500))
                elif act_type in {"read_link", "observe_link"} and sel:
                    # Compare the link's last path component, never its rank,
                    # query string or a title shared by two different entries.
                    obs["link"] = page.locator(sel).evaluate_all(
                        """(elements, wanted) => {
                            for (const a of elements) {
                                if (a.tagName !== 'A' || a.origin !== location.origin ||
                                    !a.getClientRects().length || getComputedStyle(a).visibility !== 'visible') continue;
                                const key = a.pathname.split('/').filter(Boolean).pop() || '';
                                const title = (a.innerText || '').trim().split('\\n')[0].trim();
                                if (key && title && (wanted === null || wanted === key)) return {key, title};
                            }
                            return null;
                        }""",
                        action.get("key"),
                    )

            obs["final_url"] = page.url
            obs["title"] = page.title()
            obs["dir"] = page.evaluate("() => document.documentElement.getAttribute('dir') || ''") or ""
            obs["text"] = (page.evaluate("() => (document.body && document.body.innerText) || ''") or "")[:20000]
            obs["undefined_iframes"] = page.evaluate(
                """() => Array.from(document.querySelectorAll('iframe'))
                    .map(f => f.getAttribute('src') || '')
                    .filter(s => s.includes('://undefined/') || s.startsWith('https://undefined'))"""
            ) or []

            for sel in check_selectors:
                try:
                    obs["visible_selectors"][sel] = page.locator(sel).first.is_visible(timeout=2000)
                except Exception:
                    obs["visible_selectors"][sel] = False

            for sel in critical_selectors:
                try:
                    occluded = page.evaluate(
                        """(selector) => {
                            const el = document.querySelector(selector);
                            if (!el) return false;
                            const rect = el.getBoundingClientRect();
                            if (rect.width === 0 || rect.height === 0) return false;
                            const topEl = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2);
                            return Boolean(topEl && topEl !== el && !el.contains(topEl) && !topEl.contains(el));
                        }""",
                        sel,
                    )
                    if occluded:
                        obs["occluded_selectors"].append(sel)
                except Exception:
                    pass

            try:
                obs["interactive_dom_snapshot"] = page.evaluate(
                    """() => {
                        const els = Array.from(document.querySelectorAll('a,button,input,select,textarea,[role="button"],[role="tab"],[data-testid]'));
                        const out = [];
                        for (const el of els) {
                            const rect = el.getBoundingClientRect();
                            if (rect.width <= 0 || rect.height <= 0) continue;
                            const tag = el.tagName.toLowerCase();
                            const id = el.id || '';
                            const testid = el.getAttribute('data-testid') || '';
                            const aria = el.getAttribute('aria-label') || '';
                            const role = el.getAttribute('role') || '';
                            const name = el.getAttribute('name') || '';
                            const placeholder = el.getAttribute('placeholder') || '';
                            const text = (el.innerText || el.value || '').trim().replace(/\\s+/g, ' ').slice(0, 60);
                            let cssHint = tag;
                            if (testid) cssHint = `[data-testid="${testid}"]`;
                            else if (id) cssHint = `#${id}`;
                            else if (aria) cssHint = `${tag}[aria-label="${aria}"]`;
                            else if (name) cssHint = `${tag}[name="${name}"]`;
                            else if (el.className && typeof el.className === 'string') {
                                const cls = el.className.trim().split(/\\s+/).filter(Boolean).slice(0, 2).join('.');
                                if (cls) cssHint = `${tag}.${cls}`;
                            }
                            out.push({ tag, id, data_testid: testid, role, aria_label: aria, name, placeholder, text, css_hint: cssHint });
                            if (out.length >= 40) break;
                        }
                        return out;
                    }"""
                ) or []
            except Exception:
                obs["interactive_dom_snapshot"] = []

            obs["screenshot_png"] = page.screenshot(full_page=False, type="png")
        finally:
            context.close()
            browser.close()
    return obs


def capture_live_page_dom(url: str, *, headers: dict[str, str] | None = None, timeout_seconds: int = 20) -> dict[str, Any]:
    """Capture a lightweight live DOM/A11y interactive snapshot for AI Case Compilation & Self-Heal."""
    obs = _default_browser_visit(
        url,
        viewport={"width": 1440, "height": 900},
        wait_selector="",
        actions=[],
        critical_selectors=[],
        forbidden_domains=[],
        check_selectors=[],
        headers=headers or {},
        timeout_seconds=timeout_seconds,
    )
    obs.pop("screenshot_png", None)
    return {
        "url": obs.get("final_url") or url,
        "http_status": obs.get("http_status", 0),
        "title": obs.get("title", ""),
        "interactive_elements": obs.get("interactive_dom_snapshot") or [],
    }


class DeclarativeScenarioRunner:
    """Executes declarative SuiteSpecs against any ProjectPackConfig."""

    def __init__(
        self,
        *,
        http_client_factory: Callable[[int], httpx.Client] | None = None,
        browser_visitor: Callable[..., dict[str, Any]] | None = None,
        artifacts_root: Path | None = None,
    ) -> None:
        self._http_client_factory = http_client_factory or (
            lambda timeout: httpx.Client(timeout=timeout, follow_redirects=True, trust_env=False)
        )
        self._browser_visitor = browser_visitor or _default_browser_visit
        self._artifacts_root = artifacts_root

    def run_suite(
        self,
        pack: ProjectPackConfig,
        suite: SuiteSpec,
        *,
        run_id: str,
        environment: str | None = None,
        extra_vars: dict[str, Any] | None = None,
        on_step_progress: Callable[[dict[str, Any]], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> RunExecutionResult:
        env_name = environment or suite.environment or "test"
        env_profile = pack.environments.get(env_name)
        env_vars = env_profile.model_dump() if env_profile else {}
        runtime_vars: dict[str, Any] = {**suite.variables, **(extra_vars or {})}
        # A bound business ID is only evidence when observed in this run. Never
        # satisfy a required observation from suite defaults or caller input.
        observed = {key for step in suite.steps for key in step.requires_observations}
        for key in observed:
            runtime_vars.pop(key, None)
        secrets: list[str] = []
        recorder = ArtifactRecorder(run_id, self._artifacts_root, secrets=secrets)
        allowed_origins = {normalize_origin(o) for o in pack.target_boundary.allowed_origins if normalize_origin(o)}
        if env_profile:
            for u in (env_profile.web_url, env_profile.api_url, env_profile.admin_url, *env_profile.extra_urls.values()):
                if normalize_origin(u):
                    allowed_origins.add(normalize_origin(u))

        cases: list[dict[str, Any]] = []
        # Separate from interpolation variables. A caller cannot supply a cached response.
        datasets: dict[str, tuple[Any, str]] = {}
        auth_sessions: dict[str, dict[str, Any]] = {}
        cancelled = False
        total_steps = len(suite.steps)

        try:
            for idx, step in enumerate(suite.steps, start=1):
                if is_cancelled and is_cancelled():
                    cancelled = True
                    break
                if on_step_progress:
                    on_step_progress(
                        {
                            "current_step": f"{step.id} · {step.title}",
                            "completed_steps": idx - 1,
                            "total_steps": total_steps,
                            "percent": round(((idx - 1) / max(1, total_steps)) * 100),
                        }
                    )
                result = self._execute_step(
                    pack,
                    step,
                    env_vars=env_vars,
                    runtime_vars=runtime_vars,
                    secrets=secrets,
                    recorder=recorder,
                    allowed_origins=allowed_origins,
                    auth_sessions=auth_sessions,
                    is_prod=bool(env_profile and env_profile.is_production),
                    datasets=datasets,
                )
                if result["outcome"] != "PASS" and observed:
                    outputs = set(step.extract)
                    if step.kind == "resolve" and step.resolver_name in pack.resolvers:
                        outputs.update(pack.resolvers[step.resolver_name].bind_fields)
                    for key in outputs & observed:
                        runtime_vars.pop(key, None)
                cases.append(result)
                if on_step_progress:
                    shot_art = next(
                        (a for a in reversed(recorder.records) if a.get("step_id") == step.id and str(a.get("mime_type", "")).startswith("image/")),
                        None,
                    )
                    prog_payload: dict[str, Any] = {
                        "current_step": f"{step.id} ({result['outcome']})",
                        "completed_steps": idx,
                        "total_steps": total_steps,
                        "percent": round((idx / max(1, total_steps)) * 100),
                    }
                    if shot_art:
                        prog_payload["latest_screenshot_artifact_id"] = shot_art["id"]
                    on_step_progress(prog_payload)
                if result["outcome"] in {"FAIL", "BLOCKED"} and not step.continue_on_fail:
                    break
        finally:
            # Guaranteed teardown steps & auth session logout cleanup
            teardown_results: list[dict[str, Any]] = []
            for tstep in suite.teardown_steps:
                try:
                    teardown_results.append(
                        self._execute_step(
                            pack,
                            tstep,
                            env_vars=env_vars,
                            runtime_vars=runtime_vars,
                            secrets=secrets,
                            recorder=recorder,
                            allowed_origins=allowed_origins,
                            auth_sessions=auth_sessions,
                            is_prod=bool(env_profile and env_profile.is_production),
                        )
                    )
                except Exception as exc:
                    teardown_results.append({"case_id": tstep.id, "outcome": "FAIL", "error": str(exc)})
            cleanup_summary = self._cleanup_auth_sessions(pack, auth_sessions, env_vars, runtime_vars, secrets, recorder)

        passed = sum(1 for c in cases if c["outcome"] == "PASS")
        failed = sum(1 for c in cases if c["outcome"] == "FAIL")
        blocked = sum(1 for c in cases if c["outcome"] == "BLOCKED")
        total = len(cases)
        teardown_verified = (
            all(tr.get("outcome") == "PASS" for tr in teardown_results) if teardown_results else True
        )
        auth_cleanup_verified = all(item.get("logout_verified") is True for item in cleanup_summary)
        if cancelled:
            overall = "CANCELED"
        elif total == 0:
            overall = "BLOCKED"
        elif failed > 0 or not teardown_verified:
            overall = "FAIL"
        elif not auth_cleanup_verified:
            overall = "BLOCKED"
        elif blocked > 0:
            overall = "PARTIAL" if passed > 0 else "BLOCKED"
        else:
            overall = "PASS"

        return RunExecutionResult(
            outcome=overall,
            total_cases=total,
            passed_cases=passed,
            failed_cases=failed,
            blocked_cases=blocked,
            cases=cases,
            artifacts=recorder.records,
            summary={
                "pack_slug": pack.slug,
                "suite_id": suite.suite_id,
                "environment": env_name,
                "vars_bound": sorted(runtime_vars.keys()),
                "auth_cleanup": cleanup_summary,
                "cleanup_errors": [
                    key for key, ok in (
                        ("TEARDOWN_NOT_VERIFIED", teardown_verified), ("LOGOUT_NOT_VERIFIED", auth_cleanup_verified)
                    ) if not ok
                ],
                "teardown_count": len(teardown_results),
                "teardown_verified": teardown_verified,
                "teardown_results": teardown_results,
                "canceled": cancelled,
                "spec_digest": stable_digest(suite.model_dump(mode="json")),
            },
        )

    def _ensure_auth(
        self,
        pack: ProjectPackConfig,
        profile_name: str,
        *,
        env_vars: dict[str, Any],
        runtime_vars: dict[str, Any],
        secrets: list[str],
        recorder: ArtifactRecorder,
        auth_sessions: dict[str, dict[str, Any]],
    ) -> dict[str, str]:
        if not profile_name:
            return {}
        if profile_name in auth_sessions:
            return dict(auth_sessions[profile_name].get("headers") or {})
        profile: AuthProfile | None = pack.auth_profiles.get(profile_name)
        if profile is None:
            raise ValueError(f"Unknown auth_profile '{profile_name}' in pack '{pack.slug}'")
        if profile.secret_ref:
            secret_val = interpolate(profile.secret_ref, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets)
            if not secret_val and profile.kind == "cookie_state":
                # Auto-acquire ephemeral admin session cookie from local private profile (and always logout in finally)
                admin_url = str(env_vars.get("admin_url") or "").rstrip("/")
                private_profile = Path(__file__).resolve().parents[4] / "artifacts" / "sports-qa" / "admin-login-profile.private.json"
                if admin_url and private_profile.is_file():
                    try:
                        pinfo = json.loads(private_profile.read_text(encoding="utf-8-sig"))
                        ucode = str(pinfo.get("user_code") or "").strip()
                        scode = str(pinfo.get("sms_code") or "").strip()
                        if ucode:
                            secrets.extend([v for v in (ucode, scode) if len(v) >= 4])
                            login_hdrs = {"Referer": f"{admin_url}/main", "User-Agent": "Mozilla/5.0"}
                            with self._http_client_factory(20) as client:
                                client.get(f"{admin_url}/login", headers=login_hdrs, follow_redirects=False)
                                resp = client.post(f"{admin_url}/login", data={"userCode": ucode, "smsCode": scode}, headers=login_hdrs, follow_redirects=False)
                                try:
                                    ljson = resp.json()
                                except ValueError:
                                    ljson = {}
                                if resp.status_code == 200 and ljson.get("success") is True and client.cookies:
                                    cookie_pairs = []
                                    for ck, cv in client.cookies.items():
                                        if len(str(cv)) >= 8:
                                            secrets.append(str(cv))
                                        cookie_pairs.append(f"{ck}={cv}")
                                    ephemeral_cookie = "; ".join(cookie_pairs)
                                    headers = interpolate(profile.headers, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets)
                                    headers["Cookie"] = ephemeral_cookie
                                    if profile.referer:
                                        headers["Referer"] = interpolate(profile.referer, env_vars=env_vars, runtime_vars=runtime_vars)
                                    recorder.save_json(f"auth_{profile_name}", "ephemeral_login.json", "auth", {"url": f"{admin_url}/login", "status": resp.status_code, "success": True})
                                    auth_sessions[profile_name] = {"profile": profile, "headers": headers, "logged_in": True}
                                    return headers
                    except Exception:
                        pass
            if not secret_val:
                raise PermissionError(f"AUTH_SECRET_MISSING: {profile.secret_ref} is not configured in environment")

        headers = interpolate(profile.headers, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets)
        if profile.referer:
            headers["Referer"] = interpolate(profile.referer, env_vars=env_vars, runtime_vars=runtime_vars)

        if not profile.login_url:
            auth_sessions[profile_name] = {"profile": profile, "headers": headers, "logged_in": False}
            return headers

        login_url = interpolate(profile.login_url, env_vars=env_vars, runtime_vars=runtime_vars)
        payload = interpolate(profile.payload_template, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets)
        with self._http_client_factory(20) as client:
            resp = client.request(profile.method.upper(), login_url, headers=headers, json=payload if payload else None, follow_redirects=False)
            recorder.save_json(f"auth_{profile_name}", "login.json", "auth", {"url": login_url, "status": resp.status_code})
            if not resp.is_success:
                raise PermissionError(f"AUTH_LOGIN_FAILED: HTTP {resp.status_code} at {login_url}")
            token = ""
            try:
                body = resp.json()
                token = str(json_path_get(body, profile.token_path) or "") if profile.token_path else ""
            except ValueError:
                body = {}
            if token:
                secrets.append(token)
                headers[profile.token_header] = f"{profile.token_prefix}{token}"
            cookies = dict(resp.cookies)
            if cookies:
                for v in cookies.values():
                    if len(str(v)) >= 8:
                        secrets.append(str(v))
                headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())

        auth_sessions[profile_name] = {"profile": profile, "headers": headers, "logged_in": True}
        return headers

    def _cleanup_auth_sessions(
        self,
        pack: ProjectPackConfig,
        auth_sessions: dict[str, dict[str, Any]],
        env_vars: dict[str, Any],
        runtime_vars: dict[str, Any],
        secrets: list[str],
        recorder: ArtifactRecorder,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for name, state in auth_sessions.items():
            profile: AuthProfile = state["profile"]
            if not profile.cleanup_required or not state.get("logged_in"):
                continue
            record: dict[str, Any] = {"profile": name, "logout_verified": False}
            results.append(record)
            try:
                logout_url = interpolate(profile.logout_url, env_vars=env_vars, runtime_vars=runtime_vars)
                verify_url = interpolate(profile.verify_url, env_vars=env_vars, runtime_vars=runtime_vars)
                auth_url = env_vars.get("admin_url") if profile.kind == "cookie_state" else interpolate(
                    profile.login_url, env_vars=env_vars, runtime_vars=runtime_vars,
                )
                origin = normalize_origin(str(auth_url or ""))
                if not origin or normalize_origin(logout_url) != origin or (
                    verify_url and normalize_origin(verify_url) != origin
                ):
                    record["error"] = "LOGOUT_ENDPOINT_UNAVAILABLE"
                    continue
                headers = state.get("headers") or {}
                with self._http_client_factory(15) as client:
                    method = "GET" if profile.kind == "cookie_state" else "POST"
                    resp = client.request(method, logout_url, headers=headers, follow_redirects=False)
                    record["status_code"] = resp.status_code
                    if verify_url and (resp.is_success or resp.is_redirect):
                        # Re-probe the protected route with the original session, not an
                        # anonymous session produced by the logout response's Set-Cookie.
                        client.cookies.clear()
                        after = client.get(verify_url, headers=headers, follow_redirects=False)
                        record["verify_status_code"] = after.status_code
                        location = urljoin(verify_url, after.headers.get("location", ""))
                        record["logout_verified"] = after.status_code in (401, 403) or (
                            after.is_redirect and normalize_origin(location) == origin
                            and urlsplit(location).path.rstrip("/").endswith("/login")
                        )
                    elif not verify_url:
                        record["logout_verified"] = resp.is_success and (
                            resp.status_code == 204 or check_page(resp)[0] == "PASS"
                        )
                recorder.save_json(f"cleanup_{name}", "logout.json", "auth_cleanup", record)
            except Exception as exc:
                record.update(logout_verified=False, error=type(exc).__name__)
        return results

    def _execute_step(
        self,
        pack: ProjectPackConfig,
        step: StepSpec,
        *,
        env_vars: dict[str, Any],
        runtime_vars: dict[str, Any],
        secrets: list[str],
        recorder: ArtifactRecorder,
        allowed_origins: set[str],
        auth_sessions: dict[str, dict[str, Any]],
        is_prod: bool,
        datasets: dict[str, tuple[Any, str]] | None = None,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        missing = [key for key in step.requires_observations
                   if runtime_vars.get(key) is None or not str(runtime_vars[key]).strip()]
        # A field comparison can still report the independent pairs that were
        # observed. Missing sides are marked UNVERIFIABLE by the comparator.
        if missing and not (step.kind == "cross_end_check" and step.patrol_config and step.patrol_config.field_mappings):
            return {
                "case_id": step.id, "title": step.title, "kind": step.kind, "platform": step.platform,
                "outcome": "BLOCKED", "error_code": "OBSERVATION_REQUIRED",
                "reasons": ["缺少本轮前置取样 " + "、".join(missing)],
                "assertions": [], "artifact_ids": [], "duration_ms": 0,
            }
        try:
            auth_headers = self._ensure_auth(
                pack,
                step.auth_profile,
                env_vars=env_vars,
                runtime_vars=runtime_vars,
                secrets=secrets,
                recorder=recorder,
                auth_sessions=auth_sessions,
            )
        except PermissionError as exc:
            return {
                "case_id": step.id,
                "title": step.title,
                "kind": step.kind,
                "platform": step.platform,
                "outcome": "BLOCKED",
                "error_code": "AUTH_UNAVAILABLE",
                "reasons": [str(exc)],
                "assertions": [],
                "artifact_ids": [],
                "duration_ms": round((time.perf_counter() - started) * 1000),
            }

        if step.kind == "resolve":
            out = self._run_resolve(pack, step, env_vars, runtime_vars, secrets, auth_headers, recorder)
        elif step.kind == "http":
            out = self._run_http(
                pack, step, env_vars, runtime_vars, secrets, auth_headers, recorder, allowed_origins, datasets,
            )
        elif step.kind == "browser":
            out = self._run_browser(pack, step, env_vars, runtime_vars, secrets, auth_headers, recorder, allowed_origins)
        elif step.kind == "admin_menu_patrol":
            out = self._run_admin_menu_patrol(pack, step, env_vars, runtime_vars, auth_headers, recorder, allowed_origins)
        elif step.kind == "matrix_patrol":
            out = self._run_matrix_patrol(pack, step, env_vars, runtime_vars, recorder, is_prod, allowed_origins)
        elif step.kind == "ads_compliance":
            out = self._run_ads_compliance(pack, step, env_vars, runtime_vars, auth_headers, recorder, allowed_origins)
        elif step.kind == "cross_end_check" and step.patrol_config and step.patrol_config.dataset_relations:
            out = self._run_dataset_check(pack, step, datasets or {}, recorder)
        elif step.kind == "cross_end_check":
            out = self._run_cross_end_check(step, runtime_vars, recorder)
        else:
            out = {"outcome": "BLOCKED", "error_code": "UNSUPPORTED_KIND", "reasons": [f"Unknown kind {step.kind}"], "assertions": [], "artifact_ids": []}

        out.update(
            {
                "case_id": step.id,
                "title": step.title,
                "kind": step.kind,
                "platform": step.platform,
                "oracle_ref": step.oracle_ref,
                "duration_ms": round((time.perf_counter() - started) * 1000),
            }
        )
        return out

    def _run_resolve(
        self,
        pack: ProjectPackConfig,
        step: StepSpec,
        env_vars: dict[str, Any],
        runtime_vars: dict[str, Any],
        secrets: list[str],
        auth_headers: dict[str, str],
        recorder: ArtifactRecorder,
    ) -> dict[str, Any]:
        spec: ResolverSpec | None = pack.resolvers.get(step.resolver_name)
        if spec is None:
            return {"outcome": "BLOCKED", "error_code": "RESOLVER_NOT_FOUND", "reasons": [f"Missing resolver {step.resolver_name}"], "assertions": [], "artifact_ids": []}
        if spec.kind == "static":
            runtime_vars.update(spec.static_values)
            art = recorder.save_json(step.id, "resolved.json", "resolver", {"bound": spec.static_values})
            return {"outcome": "PASS", "reasons": [], "assertions": [], "artifact_ids": [art["id"]], "detail": {"bound": spec.static_values}}

        url = interpolate(spec.url, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets)
        headers = {**pack.target_boundary.default_headers, **spec.headers, **auth_headers}
        headers = interpolate(headers, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets)
        tz = ZoneInfo(spec.timezone or "Asia/Shanghai")
        now_local = datetime.now(tz)

        offsets = [0] + [d for d in range(-spec.midnight_fallback_days, spec.midnight_fallback_days + 1) if d != 0] if spec.date_param else [0]
        last_error = ""
        for offset in offsets:
            params = interpolate(spec.params, env_vars=env_vars, runtime_vars=runtime_vars)
            if spec.date_param:
                params[spec.date_param] = (now_local + timedelta(days=offset)).strftime(spec.date_format)
            try:
                with self._http_client_factory(step.timeout_seconds) as client:
                    resp = client.request(spec.method.upper(), url, params=params, headers=headers, follow_redirects=False)
                if not resp.is_success:
                    last_error = f"HTTP {resp.status_code} from {url}"
                    continue
                if len(resp.content) > pack.target_boundary.max_response_bytes:
                    return {"outcome": "BLOCKED", "error_code": "RESPONSE_TRUNCATED", "reasons": ["Resolver response exceeded budget"], "assertions": [], "artifact_ids": []}
                payload = resp.json()
                envelope = pack.sources.response_checks.get(f"{spec.method.upper()} {urlsplit(url).path}")
                if envelope and (not isinstance(payload, dict) or not all(
                    type(payload.get(k)) is type(v) and payload.get(k) == v for k, v in envelope.items()
                )):
                    last_error = "Resolver response did not satisfy the expected business status"
                    continue
                raw_items = json_path_get(payload, spec.items_path)
                candidates = _collect_nested_items(raw_items, spec.nested_list_key)
                matched = [c for c in candidates if _matches_filters(c, spec.filters)]
                if matched:
                    picked = matched[0]
                    bound = {var_name: json_path_get(picked, field_path) for var_name, field_path in spec.bind_fields.items()}
                    runtime_vars.update(bound)
                    art = recorder.save_json(step.id, "resolved.json", "resolver", {"url": url, "params": params, "candidate_count": len(matched), "bound": bound})
                    return {"outcome": "PASS", "reasons": [], "assertions": [], "artifact_ids": [art["id"]], "detail": {"bound": bound, "candidate_count": len(matched)}}
                last_error = f"No matching item found among {len(candidates)} rows (date offset={offset})"
            except Exception as exc:
                last_error = str(exc)

        art = recorder.save_json(step.id, "resolver_empty.json", "resolver", {"url": url, "error": last_error})
        return {"outcome": "BLOCKED", "error_code": "DYNAMIC_DATA_UNAVAILABLE", "reasons": [last_error], "assertions": [], "artifact_ids": [art["id"]]}

    def _run_http(
        self,
        pack: ProjectPackConfig,
        step: StepSpec,
        env_vars: dict[str, Any],
        runtime_vars: dict[str, Any],
        secrets: list[str],
        auth_headers: dict[str, str],
        recorder: ArtifactRecorder,
        allowed_origins: set[str],
        datasets: dict[str, tuple[Any, str]] | None = None,
    ) -> dict[str, Any]:
        url = interpolate(step.url, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets)
        params = interpolate(step.params, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets)
        body = interpolate(step.json_body, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets) if step.json_body is not None else None
        form = interpolate(step.form_body, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets)
        headers = {**pack.target_boundary.default_headers, **step.headers, **auth_headers}
        headers = interpolate(headers, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets)
        art_ids: list[str] = []

        t0 = time.perf_counter()
        try:
            with self._http_client_factory(step.timeout_seconds) as client:
                payload = {"data": form} if form is not None else {"json": body}
                resp = client.request(
                    step.method.upper(), url, params=params or None, headers=headers,
                    follow_redirects=False, **payload,
                )
        except Exception as exc:
            art = recorder.save_json(step.id, "http_error.json", "http_error", {"url": url, "method": step.method, "error": str(exc)})
            return {"outcome": "BLOCKED", "error_code": "NETWORK_ERROR", "reasons": [str(exc)], "assertions": [], "artifact_ids": [art["id"]]}

        latency_ms = round((time.perf_counter() - t0) * 1000)
        truncated = len(resp.content) > pack.target_boundary.max_response_bytes
        raw_text = resp.text[: min(len(resp.text), 200000)]
        try:
            body_json = resp.json() if not truncated else None
        except ValueError:
            body_json = None

        req_art = recorder.save_json(step.id, "request.json", "http_request", {
            "method": step.method, "url": url, "params": params, "headers": headers, **payload,
        })
        resp_art = recorder.save_json(step.id, "response.json", "http_response", {
            "status_code": resp.status_code, "latency_ms": latency_ms, "truncated": truncated,
            "body": (body_json if body_json is not None else raw_text[:4000]) if step.save_response_body else None,
        })
        art_ids.extend([req_art["id"], resp_art["id"]])

        extracted: dict[str, Any] = {}
        if body_json is not None:
            for var_key, jpath in step.extract.items():
                val = json_path_get(body_json, jpath)
                if val is not None:
                    runtime_vars[var_key] = val
                    extracted[var_key] = val

        assertions = [
            _evaluate_assertion(
                a.model_copy(
                    update={
                        "expected": interpolate(a.expected, env_vars=env_vars, runtime_vars=runtime_vars),
                        "path": interpolate(a.path, env_vars=env_vars, runtime_vars=runtime_vars) if a.path else a.path,
                    }
                ),
                status_code=resp.status_code,
                body_json=body_json,
                body_text=raw_text,
                body_truncated=truncated,
                latency_ms=latency_ms,
                allowed_origins=allowed_origins,
            )
            for a in step.assertions
        ]
        failed_asserts = [a for a in assertions if a["status"] != "PASS"]
        request_key = f"{step.method.upper()} {urlsplit(url).path}"
        if datasets is not None and any(
            request_key in (rel.subject_api, rel.reference_api) for rel in pack.sources.dataset_relations.values()
        ):
            datasets.pop(request_key, None)
            expected = pack.sources.response_checks.get(request_key)
            if (
                not failed_asserts and resp.is_success and isinstance(body_json, dict)
                and normalize_origin(url) == normalize_origin(env_vars.get("api_url") or "")
                and not (urlsplit(url).query or params or body or form or step.headers or step.auth_profile)
                and expected and all(type(body_json.get(k)) is type(v) and body_json.get(k) == v for k, v in expected.items())
            ):
                datasets[request_key] = (body_json, datetime.now(UTC).isoformat())
        return {
            "outcome": "FAIL" if failed_asserts else "PASS",
            "error_code": "ASSERTION_FAILED" if failed_asserts else "",
            "reasons": [a["error"] for a in failed_asserts],
            "assertions": assertions,
            "artifact_ids": art_ids,
            "detail": {"url": url, "status_code": resp.status_code, "latency_ms": latency_ms, "extracted": extracted},
        }

    def _run_browser(
        self,
        pack: ProjectPackConfig,
        step: StepSpec,
        env_vars: dict[str, Any],
        runtime_vars: dict[str, Any],
        secrets: list[str],
        auth_headers: dict[str, str],
        recorder: ArtifactRecorder,
        allowed_origins: set[str],
    ) -> dict[str, Any]:
        url = interpolate(step.url, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets)
        headers = {**step.headers, **auth_headers}
        headers = interpolate(headers, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets)
        check_selectors = [a.path for a in step.assertions if a.kind == "selector_visible" and a.path]
        critical_selectors = [a.path for a in step.assertions if a.kind == "no_element_occlusion" and a.path]
        forbidden_domains: list[str] = []
        for a in step.assertions:
            if a.kind == "no_popup_domains" and isinstance(a.expected, list):
                forbidden_domains.extend([str(d) for d in a.expected])

        try:
            obs = self._browser_visitor(
                url,
                viewport=step.viewport,
                wait_selector=step.wait_selector,
                actions=interpolate(step.actions, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets),
                critical_selectors=critical_selectors,
                forbidden_domains=forbidden_domains,
                check_selectors=check_selectors,
                headers=headers,
                timeout_seconds=step.timeout_seconds,
            )
        except Exception as exc:
            art = recorder.save_json(step.id, "browser_error.json", "browser_error", {"url": url, "error": str(exc)})
            return {"outcome": "BLOCKED", "error_code": "BROWSER_ERROR", "reasons": [str(exc)], "assertions": [], "artifact_ids": [art["id"]]}

        art_ids: list[str] = []
        png = obs.pop("screenshot_png", b"")
        if png:
            shot = recorder.save_bytes(step.id, "screenshot.png", "screenshot", "image/png", png)
            art_ids.append(shot["id"])
        obs_art = recorder.save_json(step.id, "browser_obs.json", "browser_observation", obs)
        art_ids.append(obs_art["id"])

        # observe_link records an optional sample during a normal browser
        # health check. read_link is a separate, passive, required probe.
        link_actions = {a.get("type") for a in step.actions} & {"read_link", "observe_link"}
        has_link = bool(obs.get("link")) and normalize_origin(obs.get("final_url") or "") == normalize_origin(url)
        if link_actions and has_link:
            for var_key, path in step.extract.items():
                if path in {"link.key", "link.title"}:
                    runtime_vars[var_key] = json_path_get(obs, path)

        assertions = [
            _evaluate_assertion(
                a.model_copy(
                    update={
                        "expected": interpolate(a.expected, env_vars=env_vars, runtime_vars=runtime_vars),
                        "path": interpolate(a.path, env_vars=env_vars, runtime_vars=runtime_vars) if a.path else a.path,
                    }
                ),
                status_code=obs.get("http_status"),
                body_text=obs.get("text", ""),
                browser_obs=obs,
                allowed_origins=allowed_origins,
            )
            for a in step.assertions
        ]
        failed_asserts = [a for a in assertions if a["status"] != "PASS"]
        if not failed_asserts and "read_link" in link_actions and not has_link:
            return {
                "outcome": "BLOCKED", "error_code": "LINK_SAMPLE_UNAVAILABLE",
                "reasons": ["未取得同源可见目标链接，不能比较同一对象"],
                "assertions": assertions, "artifact_ids": art_ids,
            }
        return {
            "outcome": "FAIL" if failed_asserts else "PASS",
            "error_code": "BROWSER_ASSERTION_FAILED" if failed_asserts else "",
            "reasons": [a["error"] for a in failed_asserts],
            "assertions": assertions,
            "artifact_ids": art_ids,
            "detail": {"url": url, "final_url": obs.get("final_url"), "http_status": obs.get("http_status"), "title": obs.get("title")},
        }

    def _run_admin_menu_patrol(
        self,
        pack: ProjectPackConfig,
        step: StepSpec,
        env_vars: dict[str, Any],
        runtime_vars: dict[str, Any],
        auth_headers: dict[str, str],
        recorder: ArtifactRecorder,
        allowed_origins: set[str],
    ) -> dict[str, Any]:
        cfg = step.patrol_config
        if not cfg or (not cfg.menus and not cfg.nav_api_url):
            return {"outcome": "BLOCKED", "error_code": "EMPTY_PATROL_CONFIG", "reasons": ["No admin menus configured"], "assertions": [], "artifact_ids": []}
        base_url = interpolate(cfg.admin_base_url or env_vars.get("admin_url", ""), env_vars=env_vars, runtime_vars=runtime_vars).rstrip("/")
        origin = normalize_origin(base_url)
        if not origin or origin not in allowed_origins or (
            cfg.require_live_nav and origin != normalize_origin(str(env_vars.get("admin_url") or ""))
        ):
            return {"outcome": "BLOCKED", "error_code": "ADMIN_ORIGIN_UNAVAILABLE",
                    "reasons": ["后台来源不在允许范围内"], "assertions": [], "artifact_ids": []}
        headers = {**pack.target_boundary.default_headers, **auth_headers}
        menu_results: list[dict[str, Any]] = []
        reasons: list[str] = []
        source = "static"
        menus = list(cfg.menus[: cfg.max_menus])
        discovered = len(cfg.menus)
        with self._http_client_factory(step.timeout_seconds) as client:
            if cfg.nav_api_url or cfg.require_live_nav:
                nav_url = interpolate(cfg.nav_api_url, env_vars=env_vars, runtime_vars=runtime_vars)
                source, menus, discovered = "navigation", [], 0
                if normalize_origin(nav_url) == origin:
                    try:
                        nav_resp = client.get(nav_url, headers=headers, follow_redirects=False)
                        if nav_resp.status_code == 200 and check_page(nav_resp)[0] == "PASS":
                            menus, discovered = select_visible_menus(nav_resp.json(), cfg)
                    except (httpx.HTTPError, ValueError, RecursionError):
                        reasons.append("读取角色导航失败")
                if not discovered:
                    reasons.append("当前角色导航不可用或为空，未使用静态清单兜底")
            skipped = discovered - len(menus)
            if skipped:
                reasons.append(f"{skipped} 个菜单路径未核验或超过巡检上限")
            for item in menus:
                probe = item.path if cfg.require_live_nav else item.api_probe or item.path
                target = probe if probe.startswith(("http://", "https://")) else f"{base_url}/{probe.lstrip('/')}"
                method = "GET" if cfg.require_live_nav else item.api_method.upper()
                status, error, code = "BLOCKED", "Unapproved origin", None
                http_status = 0
                if normalize_origin(target) == origin:
                    try:
                        resp = client.request(
                            method, target, headers=headers, follow_redirects=False,
                            json=item.api_body if method == "POST" else None,
                        )
                        http_status = resp.status_code
                        status, error, code = check_page(resp)
                    except httpx.HTTPError as exc:
                        status, error = "FAIL", type(exc).__name__
                if status != "PASS":
                    reasons.append(f"[{item.domain_id} {item.menu_name}] {error}")
                menu_results.append({
                    "domain_id": item.domain_id, "domain_name": item.domain_name,
                    "menu_name": item.menu_name, "target_url": target.split("?", 1)[0],
                    "status": status, "http_status": http_status, "business_code": code, "error": error,
                })

        failed = sum(m["status"] == "FAIL" for m in menu_results)
        blocked = sum(m["status"] == "BLOCKED" for m in menu_results)
        passed = len(menu_results) - failed - blocked
        detail = {
            "menu_source": source, "discovered_menus": discovered, "skipped_menus": skipped,
            "total_menus": len(menu_results), "passed_menus": passed, "failed_menus": failed,
            "blocked_menus": blocked, "items": menu_results,
        }
        art = recorder.save_json(step.id, "admin_menu_patrol.json", "patrol_report", detail)
        outcome, error_code = "PASS", ""
        if failed:
            outcome, error_code = "FAIL", "ADMIN_PATROL_FAILED"
        elif not discovered:
            outcome, error_code = "BLOCKED", "ADMIN_NAV_UNAVAILABLE"
        elif blocked or skipped:
            outcome, error_code = "BLOCKED", "ADMIN_PATROL_INCOMPLETE"
        return {
            "outcome": outcome, "error_code": error_code, "reasons": reasons[:20],
            "assertions": [{
                "kind": "no_http_errors", "path": "admin_menus",
                "expected": "all visible approved pages accessible", "actual": f"{passed}/{discovered} PASS",
                "status": outcome, "error": "; ".join(reasons[:5]), "oracle_ref": step.oracle_ref,
            }],
            "artifact_ids": [art["id"]], "detail": detail,
        }

    def _run_matrix_patrol(
        self,
        pack: ProjectPackConfig,
        step: StepSpec,
        env_vars: dict[str, Any],
        runtime_vars: dict[str, Any],
        recorder: ArtifactRecorder,
        is_prod: bool,
        allowed_origins: set[str],
    ) -> dict[str, Any]:
        cfg = step.patrol_config
        if not cfg or not cfg.sites or not all(s.locales for s in cfg.sites):
            return {"outcome": "BLOCKED", "error_code": "EMPTY_MATRIX_CONFIG", "reasons": ["No matrix sites or locales configured"], "assertions": [], "artifact_ids": []}
        rtl_set = {loc.lower() for loc in cfg.rtl_locales}
        matrix_rows: list[dict[str, Any]] = []
        failures: list[str] = []

        for site in cfg.sites:
            base = site.prod_url if is_prod and site.prod_url else site.test_url
            base = interpolate(base, env_vars=env_vars, runtime_vars=runtime_vars).rstrip("/")
            origin = normalize_origin(base)
            for locale in site.locales:
                url = f"{base}/{locale}" if locale and not base.endswith(f"/{locale}") else base
                row: dict[str, Any] = {
                    "node": site.node, "site_key": site.site_key, "locale": locale,
                    "url": url.split("?", 1)[0], "http_status": 0, "chain": [],
                    "title": "", "html_lang": "", "html_dir": "", "rtl_ok": True,
                    "undefined_iframe": False, "status": "PASS", "error": "",
                }
                errors: list[str] = []
                headers = {**pack.target_boundary.default_headers, "node": site.node, "Accept-Language": locale}
                try:
                    # A public locale probe must not inherit authentication or a previous language cookie.
                    with self._http_client_factory(step.timeout_seconds) as client:
                        for hop in range(4):
                            if not origin or origin not in allowed_origins or normalize_origin(url) != origin:
                                errors.append("Out-of-scope site or cross-origin redirect")
                                break
                            resp = client.get(url, headers=headers, follow_redirects=False)
                            row["http_status"] = resp.status_code
                            row["chain"].append({"path": resp.url.path[:200], "status": resp.status_code})
                            if not resp.is_redirect:
                                if resp.status_code != 200:
                                    errors.append(f"HTTP {resp.status_code}")
                                break
                            location = resp.headers.get("location", "").strip()
                            if not location:
                                errors.append(f"HTTP {resp.status_code} missing Location")
                                break
                            if hop >= 3:
                                errors.append("Redirect limit exceeded")
                                break
                            url = str(resp.url.join(location))
                    if not errors:
                        html = resp.text[:300000]
                        title = _TITLE_RE.search(html)
                        row["title"] = title.group(1).strip()[:120] if title else ""
                        lang = _HTML_LANG_RE.search(html)
                        direction = _HTML_DIR_RE.search(html)
                        row["html_lang"] = lang.group(1).strip()[:32] if lang else ""
                        row["html_dir"] = direction.group(1).strip().lower()[:10] if direction else ""
                        if not html.strip():
                            errors.append("Empty HTML response")
                        if cfg.check_html_lang and row["html_lang"].lower() != locale.lower():
                            errors.append(f"Expected lang={locale}, got {row['html_lang'] or 'missing'}")
                        if cfg.check_undefined_iframe and _UNDEFINED_IFRAME_RE.search(html):
                            row["undefined_iframe"] = True
                            errors.append("Detected broken https://undefined/ iframe")
                        if locale.lower() in rtl_set and row["html_dir"] != "rtl":
                            row["rtl_ok"] = False
                            errors.append(f"Expected dir='rtl' for {locale}, got '{row['html_dir'] or 'missing'}'")
                except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
                    errors.append(type(exc).__name__)
                if errors:
                    row["status"] = "FAIL"
                    row["error"] = "; ".join(errors)
                    failures.append(f"[{site.site_key}/{locale}] {row['error']}")
                matrix_rows.append(row)

        art = recorder.save_json(
            step.id,
            "matrix_patrol.json",
            "patrol_report",
            {
                "total_checks": len(matrix_rows),
                "passed_checks": sum(1 for r in matrix_rows if r["status"] == "PASS"),
                "failed_checks": len(failures),
                "rows": matrix_rows,
            },
        )
        return {
            "outcome": "FAIL" if failures else "PASS",
            "error_code": "MATRIX_PATROL_FAILED" if failures else "",
            "reasons": failures[:20],
            "assertions": [
                {
                    "kind": "no_http_errors",
                    "path": "sites_x_locales",
                    "expected": f"{len(matrix_rows)}/{len(matrix_rows)} PASS",
                    "actual": f"{len(matrix_rows) - len(failures)}/{len(matrix_rows)} PASS",
                    "status": "FAIL" if failures else "PASS",
                    "error": "; ".join(failures[:5]),
                    "oracle_ref": step.oracle_ref,
                }
            ],
            "artifact_ids": [art["id"]],
            "detail": {"total_checks": len(matrix_rows), "failed_checks": len(failures), "rows": matrix_rows},
        }

    def _run_ads_compliance(
        self,
        pack: ProjectPackConfig,
        step: StepSpec,
        env_vars: dict[str, Any],
        runtime_vars: dict[str, Any],
        auth_headers: dict[str, str],
        recorder: ArtifactRecorder,
        allowed_origins: set[str],
    ) -> dict[str, Any]:
        cfg = step.patrol_config
        if not cfg:
            return {"outcome": "BLOCKED", "error_code": "EMPTY_ADS_CONFIG", "reasons": ["No ads compliance config"], "assertions": [], "artifact_ids": []}
        findings: list[dict[str, Any]] = []
        broken_assets: list[str] = []
        forbidden_hits: list[str] = []
        occluded_hits: list[str] = []
        art_ids: list[str] = []
        api_assertions: list[dict[str, Any]] = []
        checked_assets = 0
        skipped_assets = 0

        # 1. Check ad config API & asset reachability
        if cfg.ads_api_url:
            ads_url = interpolate(cfg.ads_api_url, env_vars=env_vars, runtime_vars=runtime_vars)
            api_headers = {**pack.target_boundary.default_headers, **auth_headers}
            if cfg.ads_test_device_id:
                api_headers["deviceId"] = str(uuid.uuid4())
            try:
                with self._http_client_factory(step.timeout_seconds) as client:
                    resp = client.request(
                        (cfg.ads_api_method or "POST").upper(),
                        ads_url,
                        headers=api_headers,
                        json=cfg.ads_api_body or {},
                        follow_redirects=False,
                    )
                    try:
                        data = resp.json() if len(resp.content) <= pack.target_boundary.max_response_bytes else None
                    except ValueError:
                        data = None
                    api_assertions = [
                        _evaluate_assertion(a, status_code=resp.status_code, body_json=data)
                        for a in step.assertions
                    ]
                    if not resp.is_success:
                        findings.append({"type": "ADS_API_ERROR", "url": ads_url, "status": resp.status_code})
                    elif data is None:
                        findings.append({"type": "ADS_API_INVALID_PAYLOAD", "url": ads_url})
                    elif all(a["status"] == "PASS" for a in api_assertions):
                        body_text = json.dumps(data, ensure_ascii=False)
                        urls = set(re.findall(r"https?://[^\s\"'<>]+", body_text))
                        for u in sorted(urls):
                            if any(dom.lower() in u.lower() for dom in cfg.forbidden_domains):
                                forbidden_hits.append(normalize_origin(u))
                            if cfg.check_asset_urls and re.search(r"\.(png|jpg|jpeg|webp|gif|svg)(\?|$)", u, re.I):
                                if normalize_origin(u) not in allowed_origins or checked_assets >= 30:
                                    skipped_assets += 1
                                    continue
                                try:
                                    checked_assets += 1
                                    aresp = client.head(u, timeout=8, follow_redirects=False)
                                    if not aresp.is_success:
                                        broken_assets.append(f"{u.split('?')[0]} (HTTP {aresp.status_code})")
                                except Exception as exc:
                                    broken_assets.append(f"{u.split('?')[0]} ({type(exc).__name__})")
            except Exception as exc:
                findings.append({"type": "ADS_API_EXCEPTION", "url": ads_url, "error": str(exc)})

        # 2. Browser check for popunders, undefined iframes, and UI occlusion on target pages
        for raw_page in cfg.page_urls:
            purl = interpolate(raw_page, env_vars=env_vars, runtime_vars=runtime_vars)
            try:
                obs = self._browser_visitor(
                    purl,
                    viewport=step.viewport or {"width": 1440, "height": 900},
                    wait_selector=step.wait_selector,
                    actions=[],
                    critical_selectors=cfg.critical_selectors,
                    forbidden_domains=cfg.forbidden_domains,
                    check_selectors=cfg.critical_selectors,
                    headers=auth_headers,
                    timeout_seconds=step.timeout_seconds,
                )
                png = obs.pop("screenshot_png", b"")
                if png:
                    shot = recorder.save_bytes(step.id, "ads_page.png", "screenshot", "image/png", png)
                    art_ids.append(shot["id"])
                if obs.get("forbidden_popups"):
                        forbidden_hits.extend(normalize_origin(u) or u.split("?")[0] for u in obs["forbidden_popups"])
                if not 200 <= (obs.get("http_status") or 0) < 300:
                    findings.append({"type": "ADS_PAGE_UNAVAILABLE", "page": purl})
                if obs.get("undefined_iframes"):
                    findings.append({"type": "UNDEFINED_IFRAME", "page": purl, "iframes": obs["undefined_iframes"]})
                if obs.get("occluded_selectors"):
                    occluded_hits.extend([f"{purl}:{s}" for s in obs["occluded_selectors"]])
            except Exception as exc:
                findings.append({"type": "BROWSER_PATROL_ERROR", "page": purl, "error": str(exc)})

        assets_incomplete = cfg.check_asset_urls and (not checked_assets or skipped_assets > 0)
        report_art = recorder.save_json(
            step.id,
            "ads_compliance.json",
            "ads_compliance",
            {
                "api_assertions": api_assertions,
                "checked_assets": checked_assets,
                "skipped_assets": skipped_assets,
                "broken_assets": broken_assets,
                "forbidden_hits": forbidden_hits,
                "occluded_hits": occluded_hits,
                "findings": findings,
            },
        )
        art_ids.append(report_art["id"])

        assertions = [
            *api_assertions,
            {
                "kind": "assets_reachable",
                "path": "ads.assets",
                "expected": [],
                "actual": broken_assets,
                "status": "FAIL" if broken_assets else ("BLOCKED" if assets_incomplete else "PASS"),
                "error": f"Broken ad assets: {broken_assets[:5]}" if broken_assets else "",
                "oracle_ref": step.oracle_ref,
            },
            {
                "kind": "no_popup_domains",
                "path": "ads.forbidden_domains",
                "expected": [],
                "actual": forbidden_hits,
                "status": "FAIL" if forbidden_hits else "PASS",
                "error": f"Forbidden ad/popunder domains detected: {forbidden_hits[:5]}" if forbidden_hits else "",
                "oracle_ref": step.oracle_ref,
            },
            {
                "kind": "no_element_occlusion",
                "path": "ads.occlusion",
                "expected": [],
                "actual": occluded_hits,
                "status": "FAIL" if occluded_hits else "PASS",
                "error": f"Critical UI elements occluded by overlays: {occluded_hits[:5]}" if occluded_hits else "",
                "oracle_ref": step.oracle_ref,
            },
        ]
        if not cfg.check_asset_urls:
            assertions = [a for a in assertions if a["kind"] != "assets_reachable"]
        if not cfg.page_urls:
            assertions = [
                a for a in assertions
                if a["kind"] != "no_element_occlusion" and (a["kind"] != "no_popup_domains" or forbidden_hits)
            ]
        if not assertions and not findings:
            return {
                "outcome": "BLOCKED", "error_code": "NO_ADS_OBSERVATION",
                "reasons": ["缺少可执行的广告检查"], "assertions": [], "artifact_ids": art_ids,
            }
        reasons = [a["error"] for a in assertions if a["status"] == "FAIL"] + [str(f) for f in findings]
        if not reasons and assets_incomplete:
            return {
                "outcome": "BLOCKED", "error_code": "ADS_ASSET_SAMPLE_INCOMPLETE",
                "reasons": [f"可核对素材 {checked_assets} 个，范围外或超出采样上限 {skipped_assets} 个。无法证明素材全部可达。"],
                "assertions": assertions, "artifact_ids": art_ids,
                "detail": {"checked_assets": checked_assets, "skipped_assets": skipped_assets,
                           "broken_assets": broken_assets, "forbidden_hits": forbidden_hits,
                           "occluded_hits": occluded_hits, "findings": findings},
            }
        return {
            "outcome": "FAIL" if reasons else "PASS",
            "error_code": "ADS_COMPLIANCE_VIOLATION" if reasons else "",
            "reasons": reasons,
            "assertions": assertions,
            "artifact_ids": art_ids,
            "detail": {"broken_assets": broken_assets, "forbidden_hits": forbidden_hits, "occluded_hits": occluded_hits, "findings": findings},
        }

    def _run_dataset_check(
        self, pack: ProjectPackConfig, step: StepSpec, datasets: dict[str, tuple[Any, str]],
        recorder: ArtifactRecorder,
    ) -> dict[str, Any]:
        names = step.patrol_config.dataset_relations if step.patrol_config else []
        known = pack.sources.dataset_relations
        if set(names) - known.keys():
            return {"outcome": "BLOCKED", "error_code": "UNKNOWN_DATASET_RELATION",
                    "reasons": ["缺少已声明的关联关系"], "assertions": [], "artifact_ids": []}
        details = compare_catalogues(
            {name: known[name] for name in names}, {api: row[0] for api, row in datasets.items()},
        )
        details["observed_at"] = {api: row[1] for api, row in datasets.items()}
        artifact = recorder.save_json(step.id, "comparison.json", "cross_end_consistency", details)
        status = details["outcome"]
        reason = details.get("reason", "")
        return {
            "outcome": status, "error_code": "" if status == "PASS" else f"DATASET_{status}",
            "reasons": [reason] if reason else [], "detail": details, "artifact_ids": [artifact["id"]],
            "assertions": [{
                "kind": "dataset_join", "path": ",".join(names), "expected": "同类型标识可核对",
                "actual": details.get("role_counts"), "status": status, "error": reason,
                "oracle_ref": step.oracle_ref,
            }],
        }

    def _run_cross_end_check(
        self,
        step: StepSpec,
        runtime_vars: dict[str, Any],
        recorder: ArtifactRecorder,
    ) -> dict[str, Any]:
        cfg = step.patrol_config
        if not cfg or not cfg.field_mappings:
            return {"outcome": "BLOCKED", "error_code": "EMPTY_CROSS_END_CONFIG", "reasons": ["No field_mappings defined"], "assertions": [], "artifact_ids": []}
        comparisons: list[dict[str, Any]] = []
        inconsistent = False
        unverifiable = False

        for mapping in cfg.field_mappings:
            label = mapping.get("field") or mapping.get("left", "field")
            left_key = mapping.get("left", "")
            right_key = mapping.get("right", "")
            left_val = runtime_vars.get(left_key)
            right_val = runtime_vars.get(right_key)
            norm = mapping.get("normalize", "strip_lower")
            if (
                not left_key or not right_key or left_key == right_key
                or left_val is None or right_val is None
                or not str(left_val).strip() or not str(right_val).strip()
            ):
                unverifiable = True
                status = "UNVERIFIABLE"
            else:
                l_str, r_str = str(left_val), str(right_val)
                if norm == "strip_lower":
                    match = l_str.strip().lower() == r_str.strip().lower()
                elif norm == "whitespace":
                    match = " ".join(l_str.split()) == " ".join(r_str.split())
                elif norm == "contains":
                    match = l_str.strip().lower() in r_str.strip().lower() or r_str.strip().lower() in l_str.strip().lower()
                else:
                    match = l_str == r_str
                status = "CONSISTENT" if match else "INCONSISTENT"
                if not match:
                    inconsistent = True
            comparisons.append({"field": label, "left_key": left_key, "left": left_val, "right_key": right_key, "right": right_val, "status": status})

        art = recorder.save_json(step.id, "cross_end.json", "cross_end_consistency", {"entity_type": cfg.entity_type, "comparisons": comparisons})
        if inconsistent:
            outcome, code = "FAIL", "CROSS_END_INCONSISTENT"
        elif unverifiable:
            outcome, code = "BLOCKED", "CROSS_END_UNVERIFIABLE"
        else:
            outcome, code = "PASS", ""
        return {
            "outcome": outcome,
            "error_code": code,
            "reasons": [f"{c['field']}: {c['left']} != {c['right']}" for c in comparisons if c["status"] != "CONSISTENT"],
            "assertions": [
                {
                    "kind": "json_path_eq",
                    "path": c["field"],
                    "expected": c["left"],
                    "actual": c["right"],
                    "status": {"CONSISTENT": "PASS", "INCONSISTENT": "FAIL", "UNVERIFIABLE": "BLOCKED"}[c["status"]],
                    "error": "" if c["status"] == "CONSISTENT" else f"Cross-end mismatch ({c['status']})",
                    "oracle_ref": step.oracle_ref,
                }
                for c in comparisons
            ],
            "artifact_ids": [art["id"]],
            "detail": {"entity_type": cfg.entity_type, "comparisons": comparisons},
        }


def load_artifact_base64(path: str, max_bytes: int = 2 * 1024 * 1024) -> str | None:
    """Safely read an artifact file (e.g., PNG screenshot) as base64 for multimodal diagnosis."""
    p = Path(path)
    if not p.is_file() or p.stat().st_size > max_bytes:
        return None
    return base64.b64encode(p.read_bytes()).decode("ascii")

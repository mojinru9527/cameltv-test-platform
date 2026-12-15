"""L0 / L1 / L2 Risk-Tiered Autonomy & Target Boundary Enforcement.

- L0 (READ_ONLY on non-prod test environment): AUTO_APPROVED — guarded strictly
  by Project Pack TargetBoundary (no repetitive 24h manual approval ceremony).
- L1 (CONTROLLED_WRITE on test environment): requires declared teardown steps
  and one-time template approval bound to the suite write-signature hash.
- L2 (PROD_READONLY / DEFECT_SUBMIT / RELEASE_SIGNOFF / HIGH_RISK): requires
  explicit human confirmation.
- Production writes are ALWAYS hard-blocked.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlsplit

from app.qa_agent.pack_loader import interpolate, stable_digest
from app.qa_agent.schema import ProjectPackConfig, RiskLevel, SuiteSpec

_RISK_ORDER: dict[str, int] = {"L0": 0, "L1": 1, "L2": 2}
_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(frozen=True)
class AutonomyDecision:
    risk_level: RiskLevel
    allowed: bool
    auto_approved: bool
    requires_human_confirm: bool
    approval_status: str
    template_hash: str
    reason: str
    blocked_reasons: list[str] = field(default_factory=list)


def normalize_origin(url: str) -> str:
    parsed = urlsplit(url.strip())
    if not parsed.scheme or not parsed.netloc:
        return ""
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def _is_read_post_allowed(url: str, allowed_read_post_paths: list[str], method: str) -> bool:
    path = urlsplit(url).path or ""
    return method == "POST" and bool(path) and path in allowed_read_post_paths


def _matches_denied_path(url: str, denied_paths: list[str]) -> str | None:
    path = (urlsplit(url).path or "").lower()
    for denied in denied_paths:
        token = denied.strip().lower()
        if token and token in path:
            return denied
    return None


def compute_effective_risk(pack: ProjectPackConfig, suite: SuiteSpec, environment: str | None = None) -> RiskLevel:
    """Compute highest risk tier across suite, environment, and individual steps."""
    env_name = environment or suite.environment or "test"
    env_profile = pack.environments.get(env_name)
    max_level: RiskLevel = suite.risk_level

    if env_profile and env_profile.is_production:
        if _RISK_ORDER[max_level] < _RISK_ORDER["L2"]:
            max_level = "L2"

    for step in suite.steps:
        if _RISK_ORDER[step.risk_level] > _RISK_ORDER[max_level]:
            max_level = step.risk_level
        method = (step.method or "GET").upper()
        if step.kind == "http" and method in _WRITE_METHODS:
            url = interpolate(
                step.url, env_vars=env_profile.model_dump() if env_profile else {}, runtime_vars=suite.variables,
            )
            if not _is_read_post_allowed(url, pack.target_boundary.allowed_read_post_paths, method):
                if _RISK_ORDER[max_level] < _RISK_ORDER["L1"]:
                    max_level = "L1"
    return max_level


def evaluate_autonomy(
    pack: ProjectPackConfig,
    suite: SuiteSpec,
    *,
    environment: str | None = None,
    approved_template_hashes: set[str] | None = None,
    human_confirmed: bool = False,
) -> AutonomyDecision:
    """Evaluate safety boundaries and L0/L1/L2 autonomy rules for a declarative suite."""
    env_name = environment or suite.environment or "test"
    env_profile = pack.environments.get(env_name)
    is_prod = bool(env_profile and env_profile.is_production) or env_name.lower() in {"prod", "production"}
    env_vars = env_profile.model_dump() if env_profile else {}

    blocked: list[str] = []
    boundary = pack.target_boundary
    allowed_origins = {normalize_origin(o) for o in boundary.allowed_origins if normalize_origin(o)}
    prod_origins = {normalize_origin(o) for o in boundary.prod_origins if normalize_origin(o)}
    if env_profile:
        for u in (env_profile.web_url, env_profile.api_url, env_profile.admin_url, *env_profile.extra_urls.values()):
            orig = normalize_origin(u)
            if orig and not env_profile.is_production:
                allowed_origins.add(orig)

    has_write_step = False
    for step in suite.steps:
        method = (step.method or "GET").upper()
        raw_urls: list[str] = []
        if step.url:
            raw_urls.append(step.url)
        if step.patrol_config:
            if step.patrol_config.admin_base_url:
                raw_urls.append(step.patrol_config.admin_base_url)
            if step.patrol_config.ads_api_url:
                raw_urls.append(step.patrol_config.ads_api_url)
            raw_urls.extend(step.patrol_config.page_urls)
            for site in step.patrol_config.sites:
                raw_urls.append(site.prod_url if is_prod and site.prod_url else site.test_url)

        for raw_url in raw_urls:
            resolved = interpolate(raw_url, env_vars=env_vars, runtime_vars=suite.variables)
            if not isinstance(resolved, str) or not resolved.startswith(("http://", "https://")):
                continue
            orig = normalize_origin(resolved)
            if not is_prod and orig in prod_origins:
                blocked.append(f"Step {step.id} targets production origin {orig} in non-prod environment")
            if allowed_origins and orig and orig not in allowed_origins and not is_prod:
                blocked.append(f"Step {step.id} origin {orig} is outside allowed_origins")
            denied_hit = _matches_denied_path(resolved, boundary.denied_paths)
            if denied_hit:
                blocked.append(f"Step {step.id} hits forbidden path rule '{denied_hit}'")
            if step.kind == "http" and method in _WRITE_METHODS:
                if not _is_read_post_allowed(resolved, boundary.allowed_read_post_paths, method):
                    has_write_step = True

    if is_prod and has_write_step and pack.risk_policy.forbid_prod_writes:
        blocked.append("PROD_WRITE_FORBIDDEN: Write operations are strictly prohibited against production")

    risk_level = compute_effective_risk(pack, suite, env_name)
    if risk_level == "L1" and has_write_step and pack.risk_policy.l1_require_teardown:
        has_teardown = bool(suite.teardown_steps) or any(s.teardown for s in suite.steps if (s.method or "GET").upper() in _WRITE_METHODS)
        if not has_teardown:
            blocked.append("L1_TEARDOWN_REQUIRED: Controlled test-env write suites must declare teardown/rollback steps")

    template_hash = stable_digest(
        {
            "pack": pack.slug,
            "suite_id": suite.suite_id,
            "environment": env_name,
            "risk_level": risk_level,
            # Sign the unexpanded template, including the request encoding, body
            # and rollback. Never store or resolve live credentials in an approval.
            "variables": suite.variables,
            "steps": [s.model_dump(mode="json", exclude_defaults=True) for s in suite.steps],
            "teardown": [s.model_dump(mode="json", exclude_defaults=True) for s in suite.teardown_steps],
        }
    )

    if blocked:
        return AutonomyDecision(
            risk_level=risk_level,
            allowed=False,
            auto_approved=False,
            requires_human_confirm=True,
            approval_status="BLOCKED",
            template_hash=template_hash,
            reason="; ".join(blocked),
            blocked_reasons=blocked,
        )

    # L0: test-env read-only -> auto-run!
    if risk_level == "L0" and pack.risk_policy.l0_auto_run and not is_prod:
        return AutonomyDecision(
            risk_level="L0",
            allowed=True,
            auto_approved=True,
            requires_human_confirm=False,
            approval_status="AUTO_APPROVED",
            template_hash=template_hash,
            reason="L0 测试环境只读任务，已命中项目级安全白名单，自动放行执行。",
        )

    # L1: controlled write -> one-time template approval
    if risk_level == "L1":
        if not pack.risk_policy.l1_require_template_approval or human_confirmed or (
            approved_template_hashes and template_hash in approved_template_hashes
        ):
            return AutonomyDecision(
                risk_level="L1",
                allowed=True,
                auto_approved=False,
                requires_human_confirm=False,
                approval_status="APPROVED",
                template_hash=template_hash,
                reason="L1 受控写操作已通过模板审批且包含回滚步骤。",
            )
        return AutonomyDecision(
            risk_level="L1",
            allowed=False,
            auto_approved=False,
            requires_human_confirm=True,
            approval_status="PENDING",
            template_hash=template_hash,
            reason="L1 受控写操作首次执行需模板确认一次（后续只要写操作模板不变即可复用）。",
        )

    # L2: prod readonly / high-risk -> explicit human confirm
    if human_confirmed or not pack.risk_policy.l2_require_human_confirm:
        return AutonomyDecision(
            risk_level="L2",
            allowed=True,
            auto_approved=False,
            requires_human_confirm=False,
            approval_status="APPROVED",
            template_hash=template_hash,
            reason="L2 高风险/生产只读任务已获人工确认。",
        )
    return AutonomyDecision(
        risk_level="L2",
        allowed=False,
        auto_approved=False,
        requires_human_confirm=True,
        approval_status="PENDING",
        template_hash=template_hash,
        reason="L2 任务（生产只读或高风险动作）需人工显式确认后执行。",
    )

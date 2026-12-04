"""Intersect a server TargetPolicy with the sports session's approved scope."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import select
from app.core.exceptions import APIException

from app.aiqe.security.target_policy import PolicyDecision, TargetPolicy
from app.models.sports_qa import SportsQaSession
from app.services.sports_qa_service import digest, enabled
from app.services.sports_qa_queries import READ_POST_URLS, query_target


def narrow_policy(db, run, policy: TargetPolicy) -> TargetPolicy:
    row = db.scalar(select(SportsQaSession).where(SportsQaSession.execution_run_id == run.id))

    def denied(reason):
        return TargetPolicy.deny_all(project_id=run.project_id, environment_id=run.environment_id, reason=reason)

    if row is None or row.project_id != run.project_id or not enabled(run.project_id):
        return denied("SPORTS_SESSION_REQUIRED")
    if digest(row.manifest_json.get("suite_definition") or {}) != row.suite_checksum:
        return denied("SPORTS_SESSION_CHANGED")
    recurring_id = row.manifest_json.get("recurring_template_id")
    if recurring_id:
        from app.services import sports_qa_schedule as recurring

        try:
            template = recurring.get(db, run.project_id, recurring_id)
            if (
                template.state not in {"ACTIVE", "PAUSED"}
                or not template.approved_until
                or recurring.utc(template.approved_until) <= datetime.now(UTC)
                or recurring.snapshot(db, template, template.approved_by) != template.snapshot
            ):
                return denied("SPORTS_RECURRING_AUTH_CHANGED")
            if datetime.fromisoformat(row.manifest_json["recurring_until"]) <= datetime.now(UTC):
                return denied("SPORTS_RECURRING_BUDGET_EXPIRED")
        except (APIException, ValueError, TypeError, KeyError):
            return denied("SPORTS_RECURRING_AUTH_INVALID")
    effective = row.manifest_json["suite_definition"]
    if effective.get("match_selection"):
        from app.aiqe.services.workflow_validator import workflow_checksum
        from app.schemas.sports_qa import SportsSuiteIn
        from app.services.sports_qa_match_selection import bind_definition
        from app.services.sports_qa_validation import validate_suite

        selection = row.manifest_json.get("match_selection") or {}
        try:
            bound = bind_definition(effective, selection)
            graph = validate_suite(SportsSuiteIn.model_validate(bound))
            if (
                digest(selection) != row.manifest_json.get("selection_checksum")
                or digest(bound) != digest(row.manifest_json.get("runtime_definition") or {})
                or workflow_checksum(graph) != workflow_checksum(run.workflow_snapshot_json)
            ):
                return denied("SPORTS_SELECTION_CHANGED")
        except (ValueError, TypeError, KeyError, APIException):
            return denied("SPORTS_SELECTION_CHANGED")
        effective = bound
    expiry = datetime.fromisoformat(row.manifest_json["approval_expires_at"])
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)
    if recurring_id:
        expiry = min(expiry, datetime.fromisoformat(row.manifest_json["recurring_until"]))
    fixture_expiry = effective.get("fixture_expires_at")
    if fixture_expiry:
        until = datetime.fromisoformat(fixture_expiry.replace("Z", "+00:00"))
        until = until.replace(tzinfo=UTC) if until.tzinfo is None else until
        if until <= datetime.now(UTC):
            return denied("SPORTS_FIXTURE_EXPIRED")
        expiry = min(expiry, until)
    if expiry <= datetime.now(UTC):
        return denied("SPORTS_APPROVAL_EXPIRED")
    if policy.decision is not PolicyDecision.ALLOW:
        return policy
    targets = [urlsplit(value) for value in row.manifest_json["suite_definition"]["origins"]]
    if any(
        not policy.allows_host(target.hostname or "")
        or (target.port or (443 if target.scheme == "https" else 80)) not in policy.allowed_ports
        or target.scheme not in policy.allowed_schemes
        for target in targets
    ):
        return denied("SPORTS_TARGET_NOT_AUTHORIZED")
    read_posts = {
        query_target(case["node"]["input"]["url"])
        for case in row.manifest_json["suite_definition"]["cases"]
        if case["node"]["input"].get("method", "GET").upper() == "POST"
    } | {query_target(value) for value in row.manifest_json["suite_definition"].get("read_query_urls", [])}
    read_posts = read_posts & READ_POST_URLS & set(policy.read_post_urls)
    return replace(
        policy,
        allowed_hosts=tuple(sorted({target.hostname for target in targets})),
        allowed_ports=tuple(sorted({target.port or (443 if target.scheme == "https" else 80) for target in targets})),
        allowed_schemes=tuple(sorted({target.scheme for target in targets})),
        allowed_methods=tuple(
            method
            for method in policy.allowed_methods
            if method in {"GET", "HEAD"} or (method == "POST" and read_posts)
        ),
        read_post_urls=tuple(sorted(read_posts)),
        max_redirects=0,
        allow_cross_host_redirect=False,
        expires_at=min(policy.expires_at, expiry) if policy.expires_at else expiry,
        policy_hash="",
    )

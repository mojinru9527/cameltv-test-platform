"""Exclusive Test5 admin leases: normal login, read checks, verified logout in finally."""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path

import httpx

from app.aiqe.security.safe_target import SafeTargetValidator

ADMIN_ORIGIN = "https://camel-admintest5.elelive.cn"
ADMIN_HEADERS = {"Referer": ADMIN_ORIGIN + "/main", "User-Agent": "Mozilla/5.0"}


class SportsAuthError(RuntimeError):
    pass


def _authenticated(response):
    if response.status_code != 200:
        return False
    try:
        payload = response.json()
    except ValueError:
        return False
    return isinstance(payload, (dict, list)) and not (
        isinstance(payload, dict)
        and (payload.get("success") is False or str(payload.get("code")) in {"-1", "401", "403"})
    )


def _state(client):
    return {
        "cookies": [
            {
                "name": c.name,
                "value": c.value,
                "domain": c.domain,
                "path": c.path,
                "expires": -1,
                "httpOnly": True,
                "secure": c.secure,
                "sameSite": "Lax",
            }
            for c in client.cookies.jar
        ],
        "origins": [],
    }


@contextmanager
def admin_session(inputs, policy, *, client_factory=httpx.Client):
    """Own only sessions created here. Never log out a supplied personal/shared state."""
    needed = (
        str(inputs.get("url", "")).startswith(ADMIN_ORIGIN + "/") and inputs.get("sports_storage_state")
    ) or inputs.get("sports_business_check") in {"admin_news", "news_mapping", "admin_session_access"}
    proof = {"required": bool(needed), "login_succeeded": False, "logout_verified": False}
    if not needed:
        yield inputs, None, proof
        return
    path = os.environ.get("SPORTS_QA_ADMIN_PROFILE", "")
    if not path:
        raise SportsAuthError("AUTH_PROFILE_REQUIRED: 后台互斥账号需要本机专用登录资料；不复用他人的持久会话")
    profile = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if profile.get("origin") != ADMIN_ORIGIN or profile.get("project_id") != policy.project_id:
        raise SportsAuthError("AUTH_PROFILE_SCOPE_MISMATCH: 登录资料不属于体育Test5项目")
    validator = SafeTargetValidator()
    for endpoint in ("/login", "/nav", "/logout"):
        validator.validate(ADMIN_ORIGIN + endpoint, policy, method="GET")
    with client_factory(timeout=15, trust_env=False, follow_redirects=False, headers=ADMIN_HEADERS) as client:
        owned = False
        try:
            client.get(ADMIN_ORIGIN + "/login")
            response = client.post(
                ADMIN_ORIGIN + "/login", data={"userCode": profile["user_code"], "smsCode": profile["sms_code"]}
            )
            owned = response.status_code == 200 and response.json().get("success") is True
            if not owned:
                raise SportsAuthError("AUTH_ACCOUNT_UNAVAILABLE: 专用后台账号已占用或登录被拒绝；未强制接管")
            proof["login_succeeded"] = True
            if not _authenticated(client.get(ADMIN_ORIGIN + "/nav")):
                raise SportsAuthError("AUTH_REFRESH_FAILED: 登录后受保护菜单未通过校验")
            yield {**inputs, "sports_storage_state": json.dumps(_state(client))}, client, proof
        finally:
            if owned:
                try:
                    response = client.get(ADMIN_ORIGIN + "/logout")
                    check = client.get(ADMIN_ORIGIN + "/main")
                    proof.update(
                        logout_http=response.status_code,
                        protected_http=check.status_code,
                        logout_verified=check.status_code in {301, 302, 303, 307, 308}
                        and "/login" in check.headers.get("location", ""),
                    )
                except httpx.HTTPError:
                    proof["logout_verified"] = False
                if not proof["logout_verified"]:
                    raise SportsAuthError(
                        "AUTH_LOGOUT_UNVERIFIED: 后台退出未确认，需核对账号占用状态，不能将本次标为通过"
                    )

"""Runner-owned Test5 admin fixture: validate server session, optionally renew it.

Only the explicitly configured Test5 login fixture may POST /login. Business
TargetPolicy remains GET/HEAD and suite input cannot choose a login endpoint.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx

from app.aiqe.security.safe_target import SafeTargetValidator

ADMIN_ORIGIN = "https://camel-admintest5.elelive.cn"


class SportsAuthError(RuntimeError):
    pass


def _authenticated(response):
    if response.status_code != 200:
        return False
    try:
        payload = response.json()
        if isinstance(payload, dict) and (
            payload.get("success") is False or str(payload.get("code")) in {"-1", "401", "403"}
        ):
            return False
        return isinstance(payload, (dict, list))
    except ValueError:
        return False


def prepare_admin_state(inputs: dict, policy, *, client_factory=httpx.Client) -> dict:
    if not inputs.get("sports_storage_state") or not str(inputs.get("url", "")).startswith(ADMIN_ORIGIN + "/"):
        return inputs
    validator = SafeTargetValidator()
    validator.validate(ADMIN_ORIGIN + "/main", policy, method="GET")
    state = json.loads(inputs["sports_storage_state"])
    cookies = httpx.Cookies()
    for cookie in state.get("cookies", []):
        cookies.set(cookie["name"], cookie["value"], domain=cookie["domain"], path=cookie.get("path", "/"))
    with client_factory(timeout=15, trust_env=False, follow_redirects=False, cookies=cookies) as client:
        response = client.get(ADMIN_ORIGIN + "/nav")
        # /main can return a shell while its menu API redirects to login; check
        # the actual account menu as well, using the known admin read endpoint.
        valid = _authenticated(response)
        if valid:
            return inputs
        profile_path = os.environ.get("SPORTS_QA_ADMIN_PROFILE", "")
        if not profile_path:
            raise SportsAuthError("AUTH_SESSION_EXPIRED: 后台会话已失效，请配置Test5专用登录资料后重试")
        profile = json.loads(Path(profile_path).read_text(encoding="utf-8-sig"))
        if profile.get("origin") != ADMIN_ORIGIN or profile.get("project_id") != policy.project_id:
            raise SportsAuthError("AUTH_PROFILE_SCOPE_MISMATCH: 登录资料不属于当前体育测试项目")
        validator.validate(ADMIN_ORIGIN + "/login", policy, method="GET")
        client.get(ADMIN_ORIGIN + "/login")
        authenticated = False
        for user_code in profile.get("user_codes", [profile.get("user_code")])[:3]:
            result = client.post(
                ADMIN_ORIGIN + "/login",
                data={
                    "userCode": user_code,
                    "smsCode": profile["sms_code"],
                },
            )
            if result.status_code == 200 and result.json().get("success") is True:
                authenticated = True
                break
            if "已经登录" not in result.json().get("msg", ""):
                break
        if not authenticated:
            raise SportsAuthError(
                "AUTH_ACCOUNT_UNAVAILABLE: 配置的Test5账号已被占用、停用或不可用；未接管他人会话，未继续业务检查"
            )
        check = client.get(ADMIN_ORIGIN + "/nav")
        if not _authenticated(check):
            raise SportsAuthError("AUTH_REFRESH_FAILED: 登录后仍未获得后台会话")
        renewed = {
            "cookies": [
                {
                    "name": cookie.name,
                    "value": cookie.value,
                    "domain": cookie.domain,
                    "path": cookie.path,
                    "expires": -1,
                    "httpOnly": True,
                    "secure": cookie.secure,
                    "sameSite": "Lax",
                }
                for cookie in client.cookies.jar
            ],
            "origins": [],
        }
        serialized = json.dumps(renewed)
        os.environ["AIQE_SECRET_SPORTS_ADMIN_STATE"] = serialized
        state_path = Path(profile_path).parent / "admin-storage-state.private.json"
        temporary = state_path.with_suffix(".pending")
        temporary.write_text(serialized, encoding="utf-8")
        temporary.replace(state_path)
        return {**inputs, "sports_storage_state": serialized}

"""Declarative QA Agent schemas: Project Pack, Risk Policy, Scenarios, and Patrols."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

RiskLevel = Literal["L0", "L1", "L2"]
StepKind = Literal[
    "resolve",
    "http",
    "browser",
    "admin_menu_patrol",
    "matrix_patrol",
    "ads_compliance",
    "cross_end_check",
]
AssertionKind = Literal[
    "status_in",
    "json_path_eq",
    "json_path_exists",
    "json_path_is_object",
    "json_path_not_empty",
    "json_path_in",
    "body_not_truncated",
    "latency_ms_lte",
    "regex_match",
    "selector_visible",
    "text_contains",
    "no_console_errors",
    "no_http_errors",
    "url_origin_allowed",
    "rtl_direction",
    "no_element_occlusion",
    "no_popup_domains",
    "assets_reachable",
]


class RiskPolicyConfig(BaseModel):
    """L0/L1/L2 risk-tiered autonomy policy."""

    l0_auto_run: bool = True
    l1_require_template_approval: bool = True
    l1_require_teardown: bool = True
    l2_require_human_confirm: bool = True
    forbid_prod_writes: bool = True


class TargetBoundaryConfig(BaseModel):
    """Project-level security boundary replacing repetitive manual approvals for L0."""

    allowed_origins: list[str] = Field(default_factory=list)
    prod_origins: list[str] = Field(default_factory=list)
    denied_paths: list[str] = Field(
        default_factory=lambda: [
            "/pay",
            "/payment",
            "/recharge",
            "/withdraw",
            "/refund",
            "/transfer",
            "/delete",
            "/drop",
        ]
    )
    allowed_read_post_paths: list[str] = Field(default_factory=list)
    allow_private_cidrs: list[str] = Field(default_factory=list)
    max_response_bytes: int = Field(default=4 * 1024 * 1024, ge=65536, le=16 * 1024 * 1024)
    default_headers: dict[str, str] = Field(default_factory=dict)


class EnvironmentProfile(BaseModel):
    name: str
    is_production: bool = False
    web_url: str = ""
    api_url: str = ""
    admin_url: str = ""
    swagger_url: str = ""
    extra_urls: dict[str, str] = Field(default_factory=dict)


class AuthProfile(BaseModel):
    name: str
    kind: Literal["anonymous_http", "http_login", "browser_login", "cookie_state"] = "anonymous_http"
    login_url: str = ""
    logout_url: str = ""
    verify_url: str = ""
    referer: str = ""
    method: str = "POST"
    secret_ref: str = ""
    headers: dict[str, str] = Field(default_factory=dict)
    payload_template: dict[str, Any] = Field(default_factory=dict)
    token_path: str = ""
    token_header: str = "Authorization"
    token_prefix: str = ""
    cleanup_required: bool = False


class ResolverSpec(BaseModel):
    name: str
    kind: Literal["http_list_pick", "static"] = "http_list_pick"
    url: str = ""
    method: str = "GET"
    params: dict[str, Any] = Field(default_factory=dict)
    headers: dict[str, str] = Field(default_factory=dict)
    items_path: str = "data"
    nested_list_key: str = ""
    filters: dict[str, Any] = Field(default_factory=dict)
    bind_fields: dict[str, str] = Field(default_factory=dict)
    date_param: str = ""
    date_format: str = "%Y%m%d"
    timezone: str = "Asia/Shanghai"
    midnight_fallback_days: int = 1
    static_values: dict[str, Any] = Field(default_factory=dict)


class BusinessScenario(BaseModel):
    """Curated planning input. No credentials, executable steps or grants."""

    model_config = {"extra": "forbid", "str_strip_whitespace": True, "str_min_length": 1}

    id: str = Field(pattern=r"^[A-Z0-9-]{2,64}$")
    title: str
    oracle_layer: Literal["REQ", "STD", "PATTERN"]
    scope: Literal["read_only", "review"]
    keywords: list[str] = Field(min_length=1)
    exclude_terms: list[str] = Field(default_factory=list)
    keyword_pairs: list[tuple[str, str]] = Field(default_factory=list)
    precondition: str
    detail: str
    negative: str
    boundary: str
    cross_end: str
    refs: list[str] = Field(min_length=1)
    case_refs: list[str] = Field(default_factory=list)
    apis: list[str] = Field(default_factory=list)
    admin: list[str] = Field(default_factory=list)
    konfi: list[str] = Field(default_factory=list)
    related_suites: list[str] = Field(default_factory=list)
    primary_intent_only: bool = False
    dispatch_terms: list[str] = Field(default_factory=list)
    suite_variants: dict[str, list[str]] = Field(default_factory=dict)


class DatasetRelation(BaseModel):
    """An explicit join of public entity rows to one reference catalogue."""

    model_config = {"extra": "forbid", "str_strip_whitespace": True, "str_min_length": 1}

    subject_api: str
    subject_path: str
    subject_rows: str | None = None
    subject_id: str = "id"
    reference_api: str
    reference_path: str
    reference_rows: str | None = None
    reference_id: str = "id"
    roles: dict[str, list[str]] = Field(min_length=1)


class SourceConfig(BaseModel):
    dataset_relations: dict[str, DatasetRelation] = Field(default_factory=dict)
    response_checks: dict[str, dict[str, int | bool | str]] = Field(default_factory=dict)
    openapi_files: list[str] = Field(default_factory=list)
    swagger_urls: list[str] = Field(default_factory=list)
    lanhu_project: str = ""
    knowledge_docs: list[str] = Field(default_factory=list)
    business_rules: list[dict[str, Any]] = Field(default_factory=list)


class AssertionSpec(BaseModel):
    kind: AssertionKind
    path: str = ""
    expected: Any = None
    message: str = ""
    oracle_ref: str = ""


class AdminMenuItem(BaseModel):
    domain_id: str
    domain_name: str
    menu_name: str
    path: str = ""
    api_probe: str = ""
    api_method: str = "GET"
    api_body: dict[str, Any] | None = None
    expected_selector: str = ""


class MatrixSiteItem(BaseModel):
    node: str
    site_key: str
    test_url: str
    prod_url: str = ""
    default_locale: str = "en"
    locales: list[str] = Field(default_factory=lambda: ["en"])


class PatrolConfig(BaseModel):
    """Configuration payload for batch patrol step kinds."""

    # admin_menu_patrol
    admin_base_url: str = ""
    nav_api_url: str = ""
    require_live_nav: bool = False
    menus: list[AdminMenuItem] = Field(default_factory=list)
    max_menus: int = Field(default=100, ge=1, le=200)
    # matrix_patrol
    sites: list[MatrixSiteItem] = Field(default_factory=list)
    rtl_locales: list[str] = Field(default_factory=lambda: ["ar"])
    check_html_lang: bool = False
    check_undefined_iframe: bool = True
    check_browser_sample: bool = False
    # ads_compliance
    ads_api_url: str = ""
    ads_api_method: str = "POST"
    ads_api_body: dict[str, Any] = Field(default_factory=dict)
    ads_test_device_id: bool = False
    page_urls: list[str] = Field(default_factory=list)
    forbidden_domains: list[str] = Field(default_factory=list)
    critical_selectors: list[str] = Field(default_factory=list)
    check_asset_urls: bool = True
    # cross_end_check
    entity_type: str = ""
    sources: dict[str, dict[str, str]] = Field(default_factory=dict)
    field_mappings: list[dict[str, str]] = Field(default_factory=list)
    dataset_relations: list[str] = Field(default_factory=list)


class StepSpec(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    kind: StepKind
    platform: Literal["api", "web", "admin", "cross_end"] = "api"
    risk_level: RiskLevel = "L0"
    auth_profile: str = ""
    resolver_name: str = ""
    url: str = ""
    method: str = "GET"
    headers: dict[str, str] = Field(default_factory=dict)
    params: dict[str, Any] = Field(default_factory=dict)
    json_body: dict[str, Any] | None = None
    form_body: dict[str, Any] | None = None
    save_response_body: bool = True
    requires_observations: list[str] = Field(default_factory=list)
    extract: dict[str, str] = Field(default_factory=dict)
    assertions: list[AssertionSpec] = Field(default_factory=list)
    viewport: dict[str, int] | None = None
    wait_selector: str = ""
    actions: list[dict[str, Any]] = Field(default_factory=list)
    patrol_config: PatrolConfig | None = None
    teardown: dict[str, Any] | None = None
    oracle_ref: str = ""
    timeout_seconds: int = Field(default=30, ge=3, le=300)
    continue_on_fail: bool = True

    @model_validator(mode="after")
    def _validate_body(self) -> StepSpec:
        if self.form_body is not None and (self.json_body is not None or self.kind != "http"):
            raise ValueError("form_body is only valid for an HTTP step without json_body")
        return self


class SuiteSpec(BaseModel):
    suite_id: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    category: Literal["smoke", "patrol", "regression", "ads", "i18n", "cross_end", "generated"] = "smoke"
    risk_level: RiskLevel = "L0"
    environment: str = "test"
    tags: list[str] = Field(default_factory=list)
    variables: dict[str, Any] = Field(default_factory=dict)
    steps: list[StepSpec] = Field(min_length=1)
    teardown_steps: list[StepSpec] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_unique_step_ids(self) -> SuiteSpec:
        ids = [s.id for s in self.steps]
        if len(ids) != len(set(ids)):
            raise ValueError("Suite step ids must be unique")
        return self


class ProjectPackConfig(BaseModel):
    slug: str = Field(min_length=1, max_length=80)
    display_name: str = Field(min_length=1, max_length=160)
    description: str = ""
    platforms: list[str] = Field(default_factory=lambda: ["api", "web", "admin"])
    environments: dict[str, EnvironmentProfile] = Field(default_factory=dict)
    target_boundary: TargetBoundaryConfig = Field(default_factory=TargetBoundaryConfig)
    risk_policy: RiskPolicyConfig = Field(default_factory=RiskPolicyConfig)
    auth_profiles: dict[str, AuthProfile] = Field(default_factory=dict)
    resolvers: dict[str, ResolverSpec] = Field(default_factory=dict)
    sources: SourceConfig = Field(default_factory=SourceConfig)
    suites: dict[str, SuiteSpec] = Field(default_factory=dict)
    pack_dir: str = ""

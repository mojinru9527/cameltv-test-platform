"""Project Pack loader, YAML parser, secret-safe interpolation, and persistence helpers."""
from __future__ import annotations

import hashlib
import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.qa_agent.schema import (
    AuthProfile,
    BusinessScenario,
    EnvironmentProfile,
    ProjectPackConfig,
    ResolverSpec,
    RiskPolicyConfig,
    SourceConfig,
    SuiteSpec,
    TargetBoundaryConfig,
)

_VAR_PATTERN = re.compile(r"\$\{([A-Za-z0-9_.:-]+)\}")


def default_packs_root() -> Path:
    """Resolve the repository-level `packs/` directory."""
    env_override = os.environ.get("QA_AGENT_PACKS_DIR", "").strip()
    if env_override:
        return Path(env_override)
    # backend/app/qa_agent/pack_loader.py -> parents[4] is repo root
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "packs"
        if candidate.is_dir():
            return candidate
    return here.parents[4] / "packs"


def stable_digest(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _load_yaml_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"YAML file must contain a mapping: {path}")
    return data


@lru_cache(maxsize=32)
def _scenario_bundle(text: str) -> tuple[BusinessScenario, ...]:
    # Content-keyed so replacing a file never leaves an old rule in memory.
    raw = yaml.safe_load(text)
    if not isinstance(raw, dict) or not isinstance(raw.get("business_rules"), list):
        raise ValueError("Expected business_rules list in knowledge/rules")
    return tuple(BusinessScenario.model_validate(item) for item in raw["business_rules"])


def _load_sources(pack_dir: Path) -> SourceConfig:
    sources = SourceConfig.model_validate(_load_yaml_file(pack_dir / "sources.yaml"))
    root = pack_dir / "knowledge"
    if not (root / "rules").resolve().is_relative_to(pack_dir.resolve()):
        raise ValueError("Business scenarios must remain inside the pack")
    seen = {r.get("id") for r in sources.business_rules}
    by_id: dict[str, dict[str, Any]] = {}
    for path in sorted((root / "rules").glob("*.yaml")):
        if path.is_symlink():
            raise ValueError("Business scenarios must be local files")
        for rule in _scenario_bundle(path.read_text(encoding="utf-8")):
            if rule.id in seen:
                raise ValueError(f"Duplicate business rule {rule.id} in {path.name}")
            seen.add(rule.id)
            by_id[rule.id] = rule.model_dump(exclude_defaults=True)
            sources.business_rules.append(by_id[rule.id])
    links = pack_dir / "knowledge" / "case_links.json"
    if links.is_file() and not links.is_symlink():
        for ref, rule_id in json.loads(links.read_text(encoding="utf-8")).items():
            if rule_id not in by_id or not re.fullmatch(
                r"(?:C:[\w/-]+#[\w-]+|[LV]:TC\d+-[\w-]+|F:FINAL-[\w-]+)", ref,
            ):
                raise ValueError(f"Invalid business case link {ref} -> {rule_id}")
            by_id[rule_id].setdefault("case_refs", []).append(ref)
    return sources


def load_pack_from_dir(pack_dir: Path) -> ProjectPackConfig:
    """Load one standardized Project Pack directory into a validated ProjectPackConfig."""
    project_raw = _load_yaml_file(pack_dir / "project.yaml")
    if not project_raw:
        raise FileNotFoundError(f"Missing project.yaml in {pack_dir}")

    auth_raw = _load_yaml_file(pack_dir / "auth.yaml")
    resolvers_raw = _load_yaml_file(pack_dir / "resolvers.yaml")

    environments: dict[str, EnvironmentProfile] = {}
    for env_key, env_val in (project_raw.get("environments") or {}).items():
        if isinstance(env_val, dict):
            environments[env_key] = EnvironmentProfile(name=env_key, **env_val)

    auth_profiles: dict[str, AuthProfile] = {}
    for key, val in (auth_raw.get("profiles") or auth_raw or {}).items():
        if isinstance(val, dict):
            auth_profiles[key] = AuthProfile(name=key, **val)

    resolvers: dict[str, ResolverSpec] = {}
    for key, val in (resolvers_raw.get("resolvers") or resolvers_raw or {}).items():
        if isinstance(val, dict):
            resolvers[key] = ResolverSpec(name=key, **val)

    suites: dict[str, SuiteSpec] = {}
    suites_dir = pack_dir / "suites"
    if suites_dir.is_dir():
        for suite_file in sorted(list(suites_dir.glob("*.yaml")) + list(suites_dir.glob("*.yml"))):
            suite_raw = _load_yaml_file(suite_file)
            if not suite_raw:
                continue
            suite_raw.setdefault("suite_id", suite_file.stem)
            suite = SuiteSpec.model_validate(suite_raw)
            suites[suite.suite_id] = suite

    return ProjectPackConfig(
        slug=str(project_raw.get("slug") or pack_dir.name),
        display_name=str(project_raw.get("display_name") or pack_dir.name),
        description=str(project_raw.get("description") or ""),
        platforms=list(project_raw.get("platforms") or ["api", "web", "admin"]),
        environments=environments,
        target_boundary=TargetBoundaryConfig.model_validate(project_raw.get("target_boundary") or {}),
        risk_policy=RiskPolicyConfig.model_validate(project_raw.get("risk_policy") or {}),
        auth_profiles=auth_profiles,
        resolvers=resolvers,
        sources=_load_sources(pack_dir),
        suites=suites,
        pack_dir=str(pack_dir),
    )


def discover_packs(packs_root: Path | None = None) -> dict[str, ProjectPackConfig]:
    """Discover all valid Project Packs under `packs/`."""
    root = packs_root or default_packs_root()
    packs: dict[str, ProjectPackConfig] = {}
    if not root.is_dir():
        return packs
    for child in sorted(root.iterdir()):
        if child.is_dir() and (child / "project.yaml").is_file():
            pack = load_pack_from_dir(child)
            packs[pack.slug] = pack
    return packs


def parse_suite_yaml(yaml_text: str) -> SuiteSpec:
    raw = yaml.safe_load(yaml_text)
    if not isinstance(raw, dict):
        raise ValueError("Suite YAML must parse to a YAML object/mapping")
    return SuiteSpec.model_validate(raw)


def dump_suite_yaml(suite: SuiteSpec) -> str:
    return yaml.safe_dump(
        suite.model_dump(mode="json", exclude_none=True),
        allow_unicode=True,
        sort_keys=False,
    )


def json_path_get(data: Any, path: str) -> Any:
    """Lightweight dot/index JSONPath subset (`a.b[0].c` or `$.a.b`)."""
    if not path or path in {"$", "."}:
        return data
    cleaned = path[2:] if path.startswith("$.") else path.lstrip("$")
    current = data
    tokens = re.findall(r"[^.\[\]]+|\[\d+\]", cleaned)
    for token in tokens:
        if token.startswith("[") and token.endswith("]"):
            idx = int(token[1:-1])
            if isinstance(current, list) and 0 <= idx < len(current):
                current = current[idx]
            else:
                return None
        elif isinstance(current, dict) and token in current:
            current = current[token]
        else:
            return None
    return current


def interpolate(
    value: Any,
    *,
    env_vars: dict[str, Any],
    runtime_vars: dict[str, Any],
    secrets_collector: list[str] | None = None,
) -> Any:
    """Resolve `${env.*}`, `${vars.*}`, and `${SECRET:ENV_KEY}` recursively."""
    if isinstance(value, dict):
        return {
            k: interpolate(v, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets_collector)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [
            interpolate(item, env_vars=env_vars, runtime_vars=runtime_vars, secrets_collector=secrets_collector)
            for item in value
        ]
    if not isinstance(value, str):
        return value

    def _replace(match: re.Match[str]) -> str:
        expr = match.group(1)
        if expr.startswith("SECRET:"):
            key = expr.split(":", 1)[1].strip()
            secret = os.environ.get(key) or os.environ.get(f"AIQE_SECRET_{key}") or ""
            if not secret:
                env_file = Path(__file__).resolve().parents[2] / ".env"
                if env_file.is_file():
                    for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                        if "=" in line and not line.strip().startswith("#"):
                            ek, ev = line.split("=", 1)
                            if ek.strip() in (key, f"AIQE_SECRET_{key}"):
                                secret = ev.strip()
                                break
            if secret and secrets_collector is not None and secret not in secrets_collector:
                secrets_collector.append(secret)
            return secret
        if expr.startswith("env."):
            sub = expr[4:]
            found = json_path_get(env_vars, sub)
            return "" if found is None else str(found)
        if expr.startswith("vars."):
            sub = expr[5:]
            found = json_path_get(runtime_vars, sub)
            return "" if found is None else str(found)
        if expr in runtime_vars:
            return str(runtime_vars[expr])
        if expr in env_vars:
            return str(env_vars[expr])
        return match.group(0)

    return _VAR_PATTERN.sub(_replace, value)

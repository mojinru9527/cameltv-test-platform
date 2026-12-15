"""Join only declared, type-compatible API snapshots. No fuzzy names or discovery calls."""
from __future__ import annotations

from collections import Counter
from typing import Any

from app.qa_agent.pack_loader import json_path_get
from app.qa_agent.schema import DatasetRelation

Rows = list[tuple[dict, dict]]


def _rows(payload: Any, path: str, nested: str | None) -> Rows | None:
    root = json_path_get(payload, path)
    if not isinstance(root, list):
        return None
    rows = []
    for group in root:
        if not isinstance(group, dict):
            return None
        items = json_path_get(group, nested) if nested else [group]
        if not isinstance(items, list):
            return None
        for item in items:
            if not isinstance(item, dict):
                return None
            rows.append((group, item))
    return rows


def _key(item: dict, path: str) -> str:
    value = json_path_get(item, path)
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return ""
    return str(value).strip()


def compare_catalogues(
    relations: dict[str, DatasetRelation], snapshots: dict[str, Any],
) -> dict[str, Any]:
    """Use the whole response for counts. Limit only the evidence examples.

    Missing data is distinct from an observed zero. Disagreeing copies of the
    same key indicate inconsistent evidence, never a reason to take the first.
    """
    def stop(reason: str, *, conflict: bool = False) -> dict:
        return {"outcome": "FAIL" if conflict else "BLOCKED", "reason": reason, "has_match": None}

    if not relations:
        return stop("未声明数据关联")
    first = next(iter(relations.values()))
    subject = (first.subject_api, first.subject_path, first.subject_rows, first.subject_id)
    rows = _rows(snapshots.get(first.subject_api), first.subject_path, first.subject_rows)
    if rows is None:
        return stop("缺少目标响应或分组结构不符合约定")
    if not rows:
        return {**stop("目标分组为空，只能核实空态，缺少可对照的实体"), "left_count": 0}
    references = {}
    roles = {}
    for name, spec in relations.items():
        if (spec.subject_api, spec.subject_path, spec.subject_rows, spec.subject_id) != subject:
            return stop("目标来源不同，不能在同一次对账中合并")
        source_rows = _rows(snapshots.get(spec.reference_api), spec.reference_path, spec.reference_rows)
        if not source_rows:
            return stop(f"{name} 未取得有效参照目录，不能推断零命中")
        ids = {_key(item, spec.reference_id) for _, item in source_rows}
        if "" in ids:
            return stop(f"{name} 参照项缺少标识")
        references[name] = ids
        for role, paths in spec.roles.items():
            if not paths or role in roles:
                return stop(f"{name} 关联角色缺失或重复")
            roles[role] = (name, paths)
    entities: dict[str, dict[str, str]] = {}
    for parent, item in rows:
        key = _key(item, first.subject_id)
        if not key:
            return stop("目标行缺少实体标识")
        fields = {}
        for role, (_, paths) in roles.items():
            values = {
                _key(parent, path[6:]) if path.startswith("group:") else _key(item, path) for path in paths
            }
            values.discard("")
            if not values:
                return stop(f"{role} 缺少用于对账的标识")
            if len(values) > 1:
                return stop(f"{role} 在同一实体上的标识冲突", conflict=True)
            fields[role] = values.pop()
        if key in entities and entities[key] != fields:
            return stop("同一实体在不同分组中对应不同的关联键", conflict=True)
        entities[key] = fields

    matches = []
    counts = Counter({role: 0 for role in roles})
    combinations: Counter = Counter()
    for key, fields in entities.items():
        hit = {role: value for role, value in fields.items() if value in references[roles[role][0]]}
        counts.update(hit.keys())
        combinations["+".join(sorted(hit)) or "none"] += 1
        if hit:
            matches.append({"subject_id": key, "matched_by": hit})
    return {
        "outcome": "PASS", "relations": list(relations), "raw_rows": len(rows),
        "left_count": len(entities), "duplicates": len(rows) - len(entities),
        "reference_counts": {name: len(ids) for name, ids in references.items()},
        "role_counts": dict(counts), "combinations": dict(combinations),
        "matched_count": len(matches), "has_match": bool(matches),
        "matched_items": matches[:25], "examples_limited": len(matches) > 25,
        "scope": "仅核对本次响应内的已声明字段，命中与否均不代表推荐排序正确。",
    }

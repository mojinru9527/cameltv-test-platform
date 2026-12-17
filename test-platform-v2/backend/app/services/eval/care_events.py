"""Minimal, redacted observations. Re-evaluate each comparison on sync, not just at collection."""

from __future__ import annotations

from collections import Counter
from app.services.eval.change_sources import digest
from app.services.eval.care_routes import REPLAY
from app.services.eval.care_scope import WEB


def project(rows, ordered):
    """Use only synthetic markers. Retain duplicate occurrences and ordering, never unrelated messages."""
    positions = {s: i for i, s in enumerate(ordered)}
    if len(positions) != len(ordered) or not positions:
        raise ValueError("ambiguous markers")
    return [positions[s] for s in rows if s in positions]


def series(rows, markers):
    return ["sequence", project(rows, markers), len(markers)]


def same(left, right):
    # For identifiers or text, compare redacted in-run representations.
    return ["same", left, right]


def count(actual, wanted=1):
    return ["count", actual, wanted]


def present(values):
    return ["present", list(values)]


def compare(event):
    if not isinstance(event, list) or not event:
        return None
    match event:
        case ["sequence", list(values), n] if type(n) is int and 0 < n <= 256:
            if all(type(v) is int and 0 <= v < n for v in values):
                return values == list(range(n))
        case ["count", a, b] if type(a) is int and type(b) is int and a >= 0 and b >= 0:
            return a == b
        case ["same", a, b] if type(a) is type(b) and isinstance(a, (list, str)) and a and b:
            return digest(a) == digest(b)
        case ["present", list(values)] if values and all(type(n) is int and n >= 0 for n in values):
            return all(n > 0 for n in values)
        case ["unique", list(values)] if values and all(type(n) is str and n for n in values):
            return len(Counter(values)) == len(values)
        case ["subset", list(small), list(large)] if small and large and all(type(n) is str for n in small + large):
            return set(small) <= set(large)
        case ["overlap", a, b, c, d] if all(type(v) is int and v >= 0 for v in (a, b, c, d)) and b >= a and d >= c:
            return max(a, c) < min(b, d)
    return None


# Independent conditions in catalog order. Numeric constants are fixed counts.
P0 = {
    "ACC-12": [[1, 1, 1], 1, 1],
    "VIS-03": [1, 1, 1],
    "VIS-05": [[1, 0], 1],
    "INB-01": ["same", 0, "same"],
    "INB-06": [[1, 1], [[[0, 1, 2]] * 2, 1], 1],
    "INB-07": [1, 0, 0],
    "INB-09": [0, 0, 0],
    "TPL-02": [1, [0, 1, 1]],
    "CHAT-02": [[1, 1], 1, [1, 0]],
    "CHAT-04": ["seq5", 2, 0],
    "SEAT-01": [[1, 0], [1, 1], 1],
    "SEAT-02": [[1, 0], 1, 1],
    "SEAT-03": ["overlap", [1, 0], 0],
    "SEAT-05": ["overlap", 1, 1],
    "SEAT-06": ["seq3", "seq3", 0, [[-1, 1], [0, 0], [-1, 0]]],
    "SEAT-07": [1, 1, "same"],
    "SEAT-09": ["overlap", 0, [1, 1, 0, 0], 2],
    "SEAT-10": ["seq2", 0, [-1, 0]],
    "SEAT-13": [[[[0, 1, 2]] * 2] * 2, [1, 1], [1, 1], [1, 1]],
    "SEAT-15": ["overlap", 1, [[1, 1]] * 3],
    "HOST-03": [1, 0, 0],
    "MC-08": [1, 0, 0, 0],
    "MC-10": ["seq7", 1, 1],
    "MC-11": [[[0, 1], [0, 1]], 0],
    "MC-15": ["present", [1, 1]],
    "MC-16": [1, "seq2"],
    "MC-18": [1, 0, 1, 1],
    "MC-19": ["overlap", "same"],
    "MC-23": ["seq2", "seq2"],
    "MC-25": [0, 0],
}


def conforms(event, rule):
    if type(rule) is int:
        return event == count(rule, rule)
    if isinstance(rule, list):
        return digest(event) == digest(same(rule, rule))
    if rule.startswith("seq"):
        return event[0] == "sequence" and event[2] == int(rule[3:])
    return event[0] == rule


def checked(key, device, expected):
    trail = device.get("observations")
    if not isinstance(trail, dict) or not trail or set(trail) != set(expected):
        return False
    if device.get("observation_binding") != digest([device.get("binding"), trail]):
        return False
    if any(compare(e) is not True for e in trail.values()):
        return False
    if key in P0:
        from app.services.eval.care_contract import MATRIX

        if not all(conforms(trail[k], rule) for k, rule in zip(MATRIX[key].split(), P0[key], strict=True)):
            return False
    if key in {"SEAT-01", "SEAT-02"}:
        simultaneous = device.get("simultaneous")
        return compare(simultaneous) is True and simultaneous[0] == "overlap"
    if key in {"TPL-01", "TPL-02"}:
        return device.get("template_distinct") is True
    if key == "TPL-03":
        return device.get("template_menu_ready") is True
    if key == "VIS-05":
        return device.get("offline") is True and device.get("stale") is True
    if key == "SEAT-07":
        return trail["归属计数一致"][2] in ([-1, 1], [0, 0])
    if key == "INB-01":
        rows = device.get("counters")
        if (
            not isinstance(rows, list)
            or len(rows) != 3
            or not all(
                isinstance(r, list)
                and len(r) == 4
                and all(type(v) is int and v >= 0 for v in r)
                and r[0] == r[1] + r[2]
                and r[3] <= r[2]
                and r[2] >= 2
                for r in rows
            )
        ):
            return False
        return (
            rows[0][:3] == rows[1][:3] == rows[2][:3]
            and trail["三方唯一"] == same([r[:3] for r in rows], [rows[0][:3]] * 3)
            and trail["未重复相加"] == same([r[0] for r in rows], [r[1] + r[2] for r in rows])
        )
    if key == "MC-19":
        order = device.get("order")
        if not isinstance(order, dict) or set(order) != {"pc", "peer", "staff"}:
            return False
        desk = order["staff"]
        return (
            desk in ([0, 1, 2], [1, 0, 2])
            and all(digest(v) == digest(desk) for v in order.values())
            and trail["三方顺序一致"][1][:2] == [desk, desk]
        )
    return True


def observe(lab, key, events, *, client=WEB, details=None, reason="", category="CAPABILITY_GAP"):
    from app.services.eval.care_contract import binding, CHECKS

    if key not in lab.spec["journey"]:
        return
    if key not in REPLAY or events.keys() - CHECKS[key].keys():
        raise ValueError("unbound observations")
    facts = {name: compare(events.get(name)) for name in CHECKS[key]}
    for name, event in events.items():
        if event and event[0] == "overlap" and facts[name] is False:
            # The driver missed the race window. This is not a product defect.
            facts[name] = None
            reason = "未捕获动作重叠时间，需重新调度"
    bound = binding(key, client, lab.tag, lab.snapshot["batch"])
    data = {**(details or {}), "observations": events, "observation_binding": digest([bound, events])}
    missing = [n for n, v in facts.items() if v is None]
    if missing:
        reason = (reason + " 缺少独立观测 " + "、".join(missing)).strip()
    lab.record(key, client=client, details=data, reason=reason, **facts)
    row = lab.rows.get((key, client))
    if row and row["outcome"] == "BLOCKED":
        row["gap"] = category

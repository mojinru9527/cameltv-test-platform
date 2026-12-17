"""Compare frozen cases across independent batches. Never write verdicts back to an eval set."""

from __future__ import annotations

from collections import Counter
from app.services.eval.care_contract import complete
from app.services.eval.news_evidence import digest

RISKS = {
    "ACC-03": "超限明示",
    "VIS-04": "超限明示",
    "INB-02": "超限明示",
    "SET-07": "超限明示",
    "INB-03": "头像对应",
    "INB-04": "有效头像",
    "SEAT-14": "双头像",
    "ARC-03": "双作者可追溯",
    "NEXT-02": "访客可辨",
    "MC-29": "保留或明确放弃",
    "VIEW-04": "Español 320px 越界控件数",
}


def verify(item, batch):
    """Recompute coverage from the per-client receipts, rejecting duplicate or substituted evidence."""
    spec = item["executable_spec"]
    key = spec["case"]
    summary = item.get("execution_summary") or {}
    records = summary.get("records", [])
    clients = item["target_clients"]
    if not batch or summary.get("verified_hash") != batch or key != item["source_trace"]["care_id"]:
        return "BLOCKED", "UNBOUND"
    if not records or Counter(r["client"] for r in records) != Counter(clients):
        return "BLOCKED", "MISSING_TARGET"
    gaps = set()
    outcomes = []
    for row in records:
        payload = {k: v for k, v in row.items() if k != "proof"}
        if row.get("proof") != digest([batch, item["item_code"], payload]):
            return "BLOCKED", "RECEIPT_MISMATCH"
        status = row["outcome"]
        if status == "PASS" and not complete(row, key, row["client"], spec["care"], batch):
            return "BLOCKED", "INCOMPLETE"
        if status == "FAIL" and not any(a["status"] == "FAIL" for a in row.get("assertions", [])):
            return "BLOCKED", "NO_COUNTEREXAMPLE"
        if row.get("gap"):
            gaps.add(row["gap"])
        outcomes.append(status)
    result = "FAIL" if "FAIL" in outcomes else "PASS" if set(outcomes) == {"PASS"} else "BLOCKED"
    return result, ",".join(sorted(gaps))


def compare(detail, baseline):
    """baseline maps case IDs to independent PASS/FAIL references for the specified build."""
    batch = detail.get("eval_set_hash")
    items = {}
    for item in detail["items"]:
        key = item["source_trace"].get("care_id")
        if not key:
            continue
        if key in items:
            raise ValueError("duplicate case " + key)
        items[key] = item
    report = []
    for key, reference in baseline.items():
        if reference not in ("PASS", "FAIL"):
            raise ValueError("reference must be conclusive")
        item = items.get(key)
        outcome, gap = verify(item, batch) if item else ("BLOCKED", "NOT_SELECTED")
        difference = "NO_EVIDENCE" if outcome == "BLOCKED" else "AGREE" if outcome == reference else "RECHECK"
        report.append(
            dict(
                case=key,
                priority=item.get("priority") if item else None,
                reference=reference,
                observed=outcome,
                comparison=difference,
                risk=RISKS.get(key),
                gap=gap,
            )
        )
    return {"batch": batch, "summary": dict(Counter(x["comparison"] for x in report)), "cases": report}

"""Reproduce the offline routing comparison against a trusted local checkout.

Run once per checkout to keep its app modules and sports pack together. No model,
database or runner is invoked. Inputs and optional snapshots come from this script's tree.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "docs/sports-qa/fixtures"


def summarize(rows: list[dict]) -> dict:
    counts = Counter(s for row in rows for s in row["suites"])
    return {
        "samples": len(rows),
        "action": sum(bool(r["suites"] or r["explore"]) for r in rows),
        "suite_suggestions": sum(counts.values()),
        "mock": sum(r["mock"] for r in rows),
        "declared_steps": sum(r["steps"] for r in rows),
        "by_suite": dict(counts),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT, help="Trusted checkout whose planner and pack to import")
    parser.add_argument("--compare", choices=["control", "current"], help="Check 2026-12-15 fixture hashes and totals")
    args = parser.parse_args()
    root = args.repo.resolve(strict=True)
    backend = root / "test-platform-v2/backend"
    if not (backend / "app/qa_agent/nl_planner.py").is_file():
        parser.error("Expected a checkout containing the QA Agent planner")
    sys.path.insert(0, str(backend))
    from app.qa_agent import nl_planner, pack_loader

    if not all(Path(m.__file__).resolve().is_relative_to(backend) for m in (nl_planner, pack_loader)):
        parser.error("Planner and loader must come from the selected checkout")
    pack = pack_loader.load_pack_from_dir(root / "packs/cameltv-sports")
    snapshot = None
    if args.compare:
        snapshot = json.loads((FIXTURES / "camel-business-results-20261215.json").read_text("utf-8"))

    rows = []
    for name in ("challenge", "holdout"):
        path = FIXTURES / f"camel-business-{name}.json"
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        if snapshot and hashlib.sha256(raw).hexdigest() != snapshot["sources"][path.relative_to(ROOT).as_posix()]:
            parser.error(f"{path.name} differs from the measured questions")
        for case in json.loads(raw):
            plan = nl_planner._deterministic_nl_plan(pack, case["query"])
            suites = [pack.suites[sid] for sid in plan["selected_suite_ids"]]
            rows.append({
                "ref": case["ref"], "business": bool(case["required"]),
                "suites": [s.suite_id for s in suites], "explore": bool(plan["explore_url"]),
                "mock": sum("local-mock-only" in s.tags for s in suites),
                "steps": sum(len(s.steps) for s in suites),
            })
    if len({r["ref"] for r in rows}) != len(rows):
        parser.error("Question IDs must be unique")
    totals = {
        name: summarize([row for row in rows if row["business"] == relevant])
        for name, relevant in (("business", True), ("unrelated", False))
    }
    match = totals == snapshot["planner"][args.compare] if snapshot else None
    print(json.dumps({"totals": totals, "snapshot_matches": match, "plans": rows}, ensure_ascii=False, indent=2))
    return int(match is False)


if __name__ == "__main__":
    raise SystemExit(main())

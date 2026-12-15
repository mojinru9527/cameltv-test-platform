"""CamelTv relevance and reference checks. No test execution or remote model calls.

The questions and archived titles are regression examples, not independent
estimates of production accuracy. Only text is given to the ranker.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sqlite3
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "test-platform-v2" / "backend"))

from app.qa_agent.business_knowledge import scenario_matches
from app.qa_agent.pack_loader import load_pack_from_dir
from app.qa_agent.schema import ProjectPackConfig

PACK = ROOT / "packs" / "cameltv-sports"
KNOWLEDGE = PACK / "knowledge"
CASES = ROOT / "test-platform-v2" / "work-logs" / "evidence" / "batch-122" / "cases"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def archived_cases() -> dict[str, str]:
    result = {}
    for path in sorted(CASES.rglob("*.json")):
        for row in read_json(path):
            ref = f"C:{path.relative_to(CASES).with_suffix('').as_posix()}#{row['case_id']}"
            if ref in result or not row["title"]:
                raise ValueError(f"Invalid case {ref}")
            result[ref] = row["title"]
    for prefix, filename, marker, title_column in (
        ("V", "体育平台-16.0.0-测试用例.md", "TC16-", 1),
        ("L", "体育平台-1.0.0-15.0.0-版本测试用例.md", "TC", 2),
        ("F", "体育平台-最终测试用例.md", "FINAL-", 1),
    ):
        path = ROOT / "tests" / "exploration" / filename
        for line in path.read_text(encoding="utf-8").splitlines():
            cells = [value.strip() for value in line.strip("| ").split("|")]
            if not cells[0].startswith(marker):
                continue
            # The final API table has an endpoint column before its title.
            column = 2 if cells[0].startswith("FINAL-API-") else title_column
            ref = prefix + ":" + cells[0]
            if ref in result or len(cells) <= column + 1 or not cells[column] or cells[column + 1] not in {"P0", "P1", "P2"}:
                raise ValueError(f"Invalid case {ref}")
            result[ref] = cells[column]
    return result


def validate(pack: ProjectPackConfig, titles: dict[str, str]) -> dict:
    scenarios = [x for x in pack.sources.business_rules if x.get("oracle_layer")]
    evidence = read_json(KNOWLEDGE / "evidence" / "test5-20261214.json")
    valid = set(titles)
    valid.update("T:" + name for name in evidence["queries"])
    for key, location in evidence["history_sources"].items():
        name, _, pointer = location.partition("#")
        if not (ROOT / name).is_file():
            raise ValueError(f"Missing evidence {location}")
        if pointer:
            obj = read_json(ROOT / name)
            for segment in pointer.split("/"):
                obj = obj[segment]
        valid.add("H:" + key)
    for key, doc in [("U", "用户端原型"), ("A", "运营后台")]:
        text = (ROOT / f"产品需求/更新日志-{doc}-结构化.md").read_text(encoding="utf-8")
        valid.update(f"{key}:{v}" for v in re.findall(r"^\|\s*(\d+\.\d+\.\d+)\s*\|", text, flags=re.MULTILINE))
    prototypes = ROOT / "tests" / "exploration" / "lanhu-assets"
    valid.update("P:" + path.stem for path in prototypes.glob("*.txt") if path.read_text(encoding="utf-8").strip())
    apis = {row["method"].upper() + " " + row["path"] for row in read_json(PACK / "api_catalog.json")["endpoints"]}
    menus = {row[1] for row in evidence["admin"]["nav"]}
    patrol = pack.suites["admin-66-menus"].steps[0].patrol_config
    if not patrol or not patrol.require_live_nav or [
        [m.domain_name, m.menu_name, m.path] for m in patrol.menus
    ] != evidence["admin"]["nav"]:
        raise ValueError("Admin path inventory differs from the reviewed navigation snapshot")
    konfi = {row[1] for row in evidence["konfi_history"]}
    lookup = (KNOWLEDGE / "06_admin_konfi_lookup.md").read_text(encoding="utf-8")
    for field, expected, columns in (("admin", menus, 5), ("konfi", konfi, 4)):
        seen: set[str] = set()
        for line in lookup.splitlines():
            cells = [v.strip().strip("`") for v in line.strip("|").split("|")]
            if not line.startswith("|") or len(cells) != columns or "CT-" not in cells[-1]:
                continue
            label = cells[1]
            linked = {r["id"] for r in scenarios if label in r.get(field, [])}
            if label in seen or linked != set(re.findall(r"CT-[A-Z0-9-]+", cells[-1])):
                raise ValueError(f"Stale or duplicate {field} lookup for {label}")
            seen.add(label)
        if seen != expected:
            raise ValueError(f"Incomplete {field} lookup: {expected ^ seen}")
    fields = {"refs": valid, "case_refs": set(titles), "apis": apis, "admin": menus,
              "konfi": konfi, "related_suites": set(pack.suites)}
    used = {key: set() for key in fields}
    for rule in scenarios:
        if rule.get("related_suites") and rule["scope"] == "read_only" and not rule.get("dispatch_terms"):
            raise ValueError(f"{rule['id']} lacks dispatch anchors")
        for key, choices in fields.items():
            values = set(rule.get(key, []))
            if values - choices:
                raise ValueError(f"{rule['id']} unresolved {key}: {sorted(values - choices)}")
            used[key].update(values)
        for sid in rule.get("related_suites", []):
            suite = pack.suites[sid]
            if "local-mock-only" in suite.tags or suite.risk_level != "L0":
                raise ValueError(f"Not an automatic read-only template: {sid}")
    if used["case_refs"] != set(titles):
        raise ValueError("Some archived cases have no mapping")
    for doc in pack.sources.knowledge_docs:
        if not (PACK / doc).is_file() or "learned_memory" in doc:
            raise ValueError(f"Invalid shared document: {doc}")
    return {
        "scenarios": len(scenarios), "scope": dict(Counter(r["scope"] for r in scenarios)),
        "layer": dict(Counter(r["oracle_layer"] for r in scenarios)),
        "references": dict(Counter(ref.split(":")[0] for ref in used["refs"])),
        "mapped": {key: len(items) for key, items in used.items() if key != "refs"},
        "batch_122_files": len({key.partition("#")[0] for key in titles if key.startswith("C:")}),
        "distinct_case_ids": len({key.partition(":")[-1].split("#")[-1] for key in titles}),
    }


def evaluate(
    pack: ProjectPackConfig, samples: list[dict], rank: Callable[[str], list[str]] | None = None,
) -> dict:
    known = {r["id"] for r in pack.sources.business_rules if r.get("oracle_layer")}
    counters: Counter = Counter()
    mismatches = []
    durations = []
    for index, sample in enumerate(samples, 1):
        required = set(sample["required"])
        if required - known or not sample["query"].strip():
            raise ValueError(f"Invalid example #{index}")
        start = perf_counter()
        top = rank(sample["query"]) if rank else [
            r["id"] for r in scenario_matches(pack, sample["query"], limit=3)
        ]
        durations.append((perf_counter() - start) * 1000)
        if len(required) == 1:
            counters["single"] += 1
            counters["top1"] += int(required == set(top[:1]))
            counters["top3"] += int(required <= set(top))
        elif required:
            counters["multiple"] += 1
            counters["all_in_top3"] += int(required <= set(top))
        else:
            counters["negative"] += 1
            counters["no_result"] += int(not top)
        if (required and not required <= set(top)) or (not required and top):
            mismatches.append({"sample": sample.get("ref", index), "expected": sorted(required), "actual": top})
    return {**counters, "mismatches": mismatches,
            "p95_ms": round(sorted(durations)[math.ceil(len(durations) * .95) - 1], 2)}


def report() -> dict:
    pack = load_pack_from_dir(PACK)
    titles = archived_cases()
    links = read_json(KNOWLEDGE / "case_links.json")
    questions = read_json(KNOWLEDGE / "intent_benchmark.json")
    tested = {r["required"][0] for r in questions if len(r["required"]) == 1}
    if tested != {r["id"] for r in pack.sources.business_rules if r.get("oracle_layer")}:
        raise ValueError("Each scenario needs at least one single-intent regression question")
    for ref, rule_id in links.items():
        results = scenario_matches(pack, ref, limit=1)
        if not results or results[0]["id"] != rule_id:
            raise ValueError(f"Case reference {ref} does not resolve to {rule_id}")
    return {
        "coverage": validate(pack, titles), "questions": evaluate(pack, questions),
        "exact_case_refs": len(links),
        **{group: evaluate(pack, [
            {"ref": key, "query": title, "required": [links[key]]} for key, title in titles.items()
            if key.startswith(prefix)
        ]) for group, prefix in [
            ("archived_titles", "C:"), ("sport_v16_titles", "V:"),
            ("legacy_titles", "L:"), ("final_titles", "F:"),
        ]},
    }


def challenge_report(filename: str) -> dict:
    """Evaluate separate language examples with no network, model or suite execution."""
    from app.qa_agent.nl_planner import plan_natural_language_task

    pack = load_pack_from_dir(PACK)
    cases = read_json(ROOT / "docs/sports-qa/fixtures" / filename)
    result = evaluate(pack, cases)
    plans = []
    for case in cases:
        plan = plan_natural_language_task(None, 1, pack, instruction=case["query"])
        plans.append({
            "ref": case["ref"], "required": case["required"],
            "top3": [r["id"] for r in plan["knowledge_refs"]],
            "coverage": plan["coverage"], "suites": plan["selected_suite_ids"],
            "explore": bool(plan["explore_url"]),
        })
    return {
        "retrieval": result,
        "coverage": dict(Counter(p["coverage"] for p in plans)),
        "unrelated_actions": [p["ref"] for p in plans if not p["required"] and (p["suites"] or p["explore"])],
        "plans": plans,
    }


def compare_index(path: Path, project_id: int) -> dict:
    """Optional read-only comparison against the same edition in an isolated SQLite project."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    from app.models.knowledge import KnowledgeChunk, KnowledgeSource, KnowledgeVector
    from app.qa_agent.knowledge_index import sync_scenarios
    from app.qa_agent.project_knowledge import rag_hits
    from app.services.knowledge.embedding_service import embedding_service
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    path = path.resolve(strict=True)
    if not path.is_file() or str(path).startswith("\\\\"):
        raise ValueError("Expected a local SQLite file")
    pack = load_pack_from_dir(PACK)
    uri = path.as_uri() + "?mode=ro"
    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    with Session(engine) as db:
        db.connection().exec_driver_sql("PRAGMA query_only=ON")
        edition = sync_scenarios(db, project_id=project_id, pack=pack)
        if edition["action"] != "unchanged":
            raise ValueError("The isolated index must match this pack edition")
        rows = db.execute(
            select(KnowledgeChunk.source_id, KnowledgeChunk.embedding_id, KnowledgeVector.model, KnowledgeVector.id)
            .join(KnowledgeSource, KnowledgeSource.id == KnowledgeChunk.source_id)
            .outerjoin(KnowledgeVector, KnowledgeVector.chunk_id == KnowledgeChunk.id)
            .where(KnowledgeChunk.project_id == project_id, KnowledgeChunk.status == "active",
                   KnowledgeChunk.is_deleted.is_(False), KnowledgeSource.is_deleted.is_(False),
                   KnowledgeSource.status.in_(("parsed", "indexed")))
        ).all()
        if len(rows) != edition["chunks"] or any(
            source != edition["source_id"] or model != embedding_service.model_name or str(vid) != embedding
            for source, embedding, model, vid in rows
        ):
            raise ValueError("Use a dedicated project with only this scenario pack and its current vectors")
        if embedding_service.embed_query("业务场景") is None:
            raise RuntimeError("Cached local embedding unavailable")

        def rank(query: str) -> list[str]:
            hits = rag_hits(db, project_id, query, 3, pack_slug=pack.slug)
            return [hit["title"].split("]", 1)[0].removeprefix("[") for hit in hits]

        fixtures = ROOT / "docs" / "sports-qa" / "fixtures"
        return {
            "hash": edition["hash"], "vectors": len(rows), "model": embedding_service.model_name,
            "questions": evaluate(pack, read_json(KNOWLEDGE / "intent_benchmark.json"), rank),
            **{key: evaluate(pack, read_json(fixtures / f"camel-business-{key}.json"), rank)
               for key in ("challenge", "holdout")},
        }


def compare_retrieval_policies(result: dict) -> list[dict]:
    """Replay plan-independent top-three decisions, not model calls or live runs."""
    plans = [p for key in ("challenge", "holdout") for p in result[key]["plans"]]
    refs = {p["ref"] for p in plans}
    business = {p["ref"] for p in plans if p["required"]}
    if len(refs) != len(plans):
        raise ValueError("Evaluation questions must have unique references")
    missed_rules = {
        row["sample"] for key in ("challenge", "holdout")
        for row in result[key]["retrieval"]["mismatches"]
    }
    missed_hybrid = {
        row["sample"] for key in ("challenge", "holdout")
        for row in result["project_rag"][key]["mismatches"]
    }
    if (missed_rules | missed_hybrid) - refs:
        raise ValueError("A retrieval mismatch refers to an unknown question")
    rows = []
    for maximum in (None, 0, 1, 2, 3):
        use = {p["ref"] for p in plans if maximum is not None and len(p["top3"]) <= maximum}
        misses = (missed_rules - use) | (missed_hybrid & use)
        rows.append({
            "use_hybrid_if_at_most": maximum, "questions": len(plans), "hybrid_queries": len(use),
            "business": len(business), "all_targets_top3": len(business - misses),
            "unrelated": len(refs - business), "unrelated_empty": len(refs - business - misses),
            "recovered": sorted(missed_rules - misses), "regressed": sorted(misses - missed_rules),
        })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail on unmatched examples or incorrect top-1 intents")
    parser.add_argument("--challenge", action="store_true", help="Include the paraphrase regression and held-out audit")
    parser.add_argument("--compare-index", type=Path, help="Read a dedicated project with cached local vectors")
    parser.add_argument("--project-id", type=int)
    args = parser.parse_args()
    if bool(args.compare_index) != (args.project_id is not None):
        parser.error("--compare-index and --project-id must be used together")
    result = report()
    if args.compare_index:
        result["project_rag"] = compare_index(args.compare_index, args.project_id)
    if args.challenge:
        result["challenge"] = challenge_report("camel-business-challenge.json")
        result["holdout"] = challenge_report("camel-business-holdout.json")
        if args.compare_index:
            result["policy_replay"] = compare_retrieval_policies(result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    q = result["questions"]
    regression = result.get("challenge", {})
    paraphrases = regression.get("retrieval", {})
    failed = (
        q["top1"] != q["single"] or result["archived_titles"]["top1"] < 180
        or result["sport_v16_titles"]["top1"] < 57
        or result["legacy_titles"]["top3"] < 196 or result["final_titles"]["top3"] < 138
        or any(result[group]["mismatches"] for group in ("questions", "archived_titles", "sport_v16_titles"))
        or paraphrases.get("mismatches") or paraphrases.get("top1") != paraphrases.get("single")
        or regression.get("unrelated_actions") or result.get("holdout", {}).get("unrelated_actions")
    )
    return int(args.check and bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())

"""TC-AIQE-006 聚合校验：上游 504 归因 BLOCKED、不误判产品失败、不建 Bug。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path


def artifact(out_dir: Path, name: str, payload) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode()
    (out_dir / name).write_bytes(body)
    return {"name": name, "path": str(out_dir / name), "sha256": hashlib.sha256(body).hexdigest(), "size_bytes": len(body)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="work-logs/evidence/aiqe-v162/product/TC-AIQE-006")
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    run_id = os.environ["AIQE_TC006_RUN_ID"]
    con = sqlite3.connect("file:" + os.environ["AIQE_PLATFORM_DB"] + "?mode=ro", uri=True)
    try:
        cur = con.cursor()
        run = cur.execute("select id,status,outcome,started_at,finished_at from test_runs where id=?", (run_id,)).fetchone()
        node = cur.execute("select id,node_key,status,error_class from node_runs where run_id=?", (run_id,)).fetchone()
        assertion = cur.execute(
            "select id,assertion_key,status from run_assertion_results where step_attempt_id in "
            "(select id from step_attempts where node_run_id in (select id from node_runs where run_id=?))",
            (run_id,),
        ).fetchone()
        defects = cur.execute("select count(*) from defect where aiqe_run_id=?", (run_id,)).fetchone()[0]
    finally:
        con.close()
    checks = {
        "upstream.5xx_returns_blocked": bool(node and node[2] == "BLOCKED" and node[3] == "UPSTREAM_5XX"),
        "assertion.status_blocked": bool(assertion and assertion[2] == "BLOCKED"),
        "run.no_false_product_fail": bool(run and run[1] == "COMPLETED" and run[2] != "FAIL"),
        "bug.not_created": defects == 0,
    }
    assertions = [{"assertion_key": k, "status": "PASS" if v else "FAIL", "actual": v} for k, v in checks.items()]
    result = {
        "result": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "run": run,
        "node": node,
        "assertion": assertion,
        "defect_count": defects,
        "finished_at": datetime.now(UTC).isoformat(),
    }
    result["artifacts"] = [
        artifact(out_dir, "run.json", {"run": run}),
        artifact(out_dir, "node.json", {"node": node}),
        artifact(out_dir, "assertion.json", {"assertion": assertion}),
        artifact(out_dir, "defect-count.json", {"count": defects}),
        artifact(out_dir, "assertion-report.json", assertions),
    ]
    if os.environ.get("AIQE_TC_RESULT_PATH"):
        Path(os.environ["AIQE_TC_RESULT_PATH"]).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

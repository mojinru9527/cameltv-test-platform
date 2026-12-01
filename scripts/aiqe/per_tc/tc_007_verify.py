"""TC-AIQE-007 聚合校验：Runner 失败不产生假 PASS，trace 保留。"""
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
    parser.add_argument("--out-dir", default="work-logs/evidence/aiqe-v162/product/TC-AIQE-007")
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    run_id = os.environ["AIQE_TC007_RUN_ID"]
    con = sqlite3.connect("file:" + os.environ["AIQE_PLATFORM_DB"] + "?mode=ro", uri=True)
    try:
        cur = con.cursor()
        run = cur.execute("select id,status,outcome from test_runs where id=?", (run_id,)).fetchone()
        node = cur.execute("select id,status,error_class from node_runs where run_id=?", (run_id,)).fetchone()
        assertion = cur.execute(
            "select id,assertion_key,status from run_assertion_results where step_attempt_id in "
            "(select id from step_attempts where node_run_id in (select id from node_runs where run_id=?))",
            (run_id,),
        ).fetchone()
        artifacts = cur.execute("select id,artifact_type,sha256 from run_artifacts where run_id=?", (run_id,)).fetchall()
    finally:
        con.close()
    checks = {
        "runner.failure_detected": bool(node and node[1] == "FAILED" and node[2] == "EXTERNAL_E2E_FAILED"),
        "run.status_error_or_blocked": bool(run and run[1] == "COMPLETED" and run[2] != "PASS"),
        "artifact.trace_preserved": bool(artifacts),
        "run.no_false_pass": bool(run and run[2] != "PASS"),
    }
    assertions = [{"assertion_key": k, "status": "PASS" if v else "FAIL", "actual": v} for k, v in checks.items()]
    result = {
        "result": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "run": run,
        "node": node,
        "assertion": assertion,
        "artifacts": artifacts,
        "finished_at": datetime.now(UTC).isoformat(),
    }
    result["artifact_files"] = [
        artifact(out_dir, "run.json", {"run": run}),
        artifact(out_dir, "node.json", {"node": node}),
        artifact(out_dir, "assertion.json", {"assertion": assertion}),
        artifact(out_dir, "artifact-list.json", {"artifacts": artifacts}),
        artifact(out_dir, "assertion-report.json", assertions),
    ]
    if os.environ.get("AIQE_TC_RESULT_PATH"):
        Path(os.environ["AIQE_TC_RESULT_PATH"]).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

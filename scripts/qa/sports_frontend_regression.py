"""Run all Vitest include files in small serial batches without changing test expectations."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node", required=True)
    parser.add_argument("--batch-size", type=int, default=15)
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 50:
        parser.error("batch-size must be between 1 and 50")
    root = Path(__file__).resolve().parents[2]
    frontend = root / "test-platform-v2/frontend"
    output = root / "artifacts/sports-qa/frontend-regression"
    output.mkdir(parents=True, exist_ok=True)
    files = sorted(
        path.relative_to(frontend).as_posix()
        for path in (frontend / "src").rglob("*.test.ts*")
        if path.suffix in {".ts", ".tsx"}
    )
    batches = []
    for offset in range(0, len(files), args.batch_size):
        number = offset // args.batch_size + 1
        selected = files[offset : offset + args.batch_size]
        report = output / f"batch-{number}.json"
        with (output / f"batch-{number}.log").open("w", encoding="utf-8") as log:
            result = subprocess.run(
                [
                    args.node,
                    str(frontend / "node_modules/vitest/vitest.mjs"),
                    "run",
                    *selected,
                    "--maxWorkers=1",
                    "--pool=forks",
                    "--reporter=json",
                    f"--outputFile={report.as_posix()}",
                ],
                cwd=frontend,
                check=False,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        data = json.loads(report.read_text(encoding="utf-8")) if report.exists() else {}
        batches.append(
            {
                "batch": number,
                "files": selected,
                "return_code": result.returncode,
                "tests": data.get("numTotalTests", 0),
                "failed": data.get("numFailedTests", 0),
                "pending": data.get("numPendingTests", 0),
            }
        )
        (output / "summary.json").write_text(
            json.dumps({"file_count": len(files), "batches": batches}, indent=2),
            encoding="utf-8",
        )
        print(
            json.dumps(
                {key: value for key, value in batches[-1].items() if key != "files"}
            ),
            flush=True,
        )
    return 0 if all(batch["return_code"] == 0 for batch in batches) else 1


if __name__ == "__main__":
    raise SystemExit(main())

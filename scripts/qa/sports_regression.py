"""Run the existing backend suite in bounded serial processes on memory-limited Windows hosts."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-size", type=int, default=40)
    parser.add_argument("--start-batch", type=int, default=1, help="Resume without replacing earlier evidence")
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 100 or args.start_batch < 1:
        parser.error("batch-size must be between 1 and 100")
    root = Path(__file__).resolve().parents[2]
    backend = root / "test-platform-v2/backend"
    output = root / "artifacts/sports-qa/backend-regression"
    output.mkdir(parents=True, exist_ok=True)
    files = sorted(
        path.relative_to(backend).as_posix()
        for path in (backend / "tests").rglob("test_*.py")
    )
    summary_path = output / "summary.json"
    previous = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
    batches = [item for item in previous.get("batches", []) if item["batch"] < args.start_batch]
    # Keep preview-only switches out of the existing regression fixtures.
    test_env = {
        **os.environ,
        "WORKER_EXECUTION_ENABLED": "true",
        "AIQE_RECONCILER_ENABLED": "false",
        "SEED_DEMO_USERS": "true",
        "SECRET_KEY": "",
        "PYTHONIOENCODING": "utf-8",
        "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", ""),
    }
    for offset in range(0, len(files), args.batch_size):
        number = offset // args.batch_size + 1
        if number < args.start_batch:
            continue
        selected = files[offset : offset + args.batch_size]
        junit = output / f"batch-{number}.xml"
        with (output / f"batch-{number}.log").open("w", encoding="utf-8") as log:
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    *selected,
                    "-q",
                    "-p",
                    "no:cacheprovider",
                    "--tb=short",
                    f"--junitxml={junit.as_posix()}",
                ],
                cwd=backend,
                env=test_env,
                check=False,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        counts = {key: 0 for key in ("tests", "failures", "errors", "skipped")}
        if junit.exists():
            try:
                suites = list(ET.parse(junit).getroot().iter("testsuite"))
            except ET.ParseError:
                suites = []
                if result.returncode == 0:
                    result.returncode = 2
            for suite in suites:
                for key in counts:
                    counts[key] += int(suite.get(key, "0"))
        batches.append(
            {
                "batch": number,
                "files": selected,
                "return_code": result.returncode,
                **counts,
            }
        )
        (output / "summary.json").write_text(
            json.dumps({"file_count": len(files), "batches": batches}, indent=2),
            encoding="utf-8",
        )
        print(
            json.dumps({"batch": number, "return_code": result.returncode, **counts}),
            flush=True,
        )
    return 0 if all(batch["return_code"] == 0 for batch in batches) else 1


if __name__ == "__main__":
    raise SystemExit(main())

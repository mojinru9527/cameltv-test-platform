"""TC-AIQE-007 故障注入：启动子进程后强制 kill，Runner 必须以非 0 退出。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

out = Path(os.environ.get("AIQE_TC_RESULT_PATH", "work-logs/evidence/aiqe-v162/product/TC-AIQE-007/runner-trace.json"))
out.parent.mkdir(parents=True, exist_ok=True)
child = subprocess.Popen(
    [
        sys.executable,
        "-c",
        "import time, pathlib; pathlib.Path(r'" + str(out.parent / "child.pid") + "').write_text(str(__import__('os').getpid())); time.sleep(60)",
    ]
)
time.sleep(1)
child.kill()
code = child.wait()
trace = {
    "result": "FAIL",
    "injected": "child_process_killed",
    "child_pid": child.pid,
    "child_exit": code,
    "trace_file": str(out),
    "killed_at": time.time(),
}
out.write_text(json.dumps(trace, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(trace, ensure_ascii=False))
raise SystemExit(1)

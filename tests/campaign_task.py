"""Offline job adapter used to exercise recovery in a separate process."""

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from replay import payload


def verify():
    return len(payload(0)["messages"][1]["content"]) > 250000


folder = Path(os.environ["JOB_DIR"])
mode = sys.argv[1]
(folder / "evidence.txt").write_text("test data")
if mode == "invalid":
    print("{}")
    sys.exit()
if mode == "timeout":
    time.sleep(10)
if mode == "transient":
    sys.exit(75)
if mode == "oom" and sys.argv[-1] != "smaller":
    sys.exit(42)
if mode == "wait" and not (folder.parents[2] / "released").exists():
    (folder / "progress").touch()

    for _ in range(450):
        if (folder.parents[2] / "released").exists():
            break

        time.sleep(0.1)
ok = mode != "bad"
print(
    json.dumps(
        {
            "passed": ok,
            "checks": {"fixture": ok and verify()},
            "decode_tps": 10,
            "elapsed_s": 1,
            "argv": sys.argv[1:],
        }
    )
)

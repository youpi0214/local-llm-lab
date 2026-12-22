"""Emit the reference Basalt campaign as editable JSON."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build():
    model = json.loads((ROOT / "configs/assets.json").read_text())["model"]
    data = "~/.local/share/basalt-local/"

    executable = data + "runtime/bin/basalt"
    common = {
        "script": "benchmarks/trial.py",
        "files": [
            "configs/assets.json",
            "configs/basalt.json",
            "benchmarks/replay.py",
            "benchmarks/fixtures.py",
            data + "runtime/uv.lock",
        ],
        "weights": {
            data + model["file"]: model["sha256"],
            executable: "9f9d68c2c240eda08e487700414e8cc1d847e246f4e3be6ff6a292a618785fc7",
        },
        "vram_mib": 12000,
        "ram_mib": 17500,
        "timeout": 1800,
        "stall": 300,
    }

    # Each 128K screen changes only the cache precision or drafter.
    jobs = []

    for kv, draft in [
        ("int8", "dflash2"),
        ("int8", "mtp"),
        ("nvfp4", "dflash2"),
        ("nvfp4", "mtp"),
    ]:
        jobs.append(
            dict(
                common,
                name=f"basalt-128k-{kv}-{draft}",
                args=["0"],
                runtime=[kv, draft],
            )
        )

    # Both larger cases inherit the same passing configuration.
    screens = [j["name"] for j in jobs]

    for case in [1, 2]:
        jobs.append(
            dict(
                common,
                name=f"basalt-232k-{case}",
                args=[str(case)],
                needs=screens,
                select=True,
            )
        )

    return {"jobs": jobs}


MODES = {
    "skip": "Do not create a campaign or contact a model.",
    "quick": "One small patch-selection tool call on the running local Qwen4 service.",
    "standard": "Reserve the GPU for four sequential cold 128K configuration screens.",
    "comprehensive": "Run Standard plus two 232K checks on the fastest passing screen.",
}


def mode_plan(mode: str) -> dict:
    if mode == "skip":
        jobs = []
    elif mode == "quick":
        jobs = [
            {
                "name": "basalt-quick",
                "script": "benchmarks/quick.py",
                "files": ["lab/adapters.py", "lab/planner.py", "configs/catalog.json"],
                "timeout": 180,
                "stall": 150,
            }
        ]
    elif mode in ("standard", "comprehensive"):
        jobs = build()["jobs"]

        if mode == "standard":
            jobs = [job for job in jobs if not job.get("select")]
    else:
        raise ValueError("Unknown benchmark mode")

    for job in jobs:
        job["files"] = [*job.get("files", []), "orchestrator/sampling.py"]

    return {"benchmark_mode": mode, "jobs": jobs}


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))

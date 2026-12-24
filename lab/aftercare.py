"""Offline aftercare: turn a post-setup symptom into safe next steps.

The report never writes to the workflow store and never runs services, shell
commands, network calls or installs. Workflow facts come from
CheckpointStore.status(), which reads with migration disabled and creates
nothing; managed client records are only inspected when the owner asks with
--check-client. Secret and checkpoint text never reaches the output.

The only write is opt-in: --write-guide DIRECTORY together with --facts FILE
generates one private personalized guide through lab.guide, outside any Git
checkout. The default report stays read-only, and no path, raw fact or secret
is ever printed.
"""

import argparse
import json
import shutil
import sqlite3
from pathlib import Path

from . import guide, workflow
from .deploy import Client

NOTICE = (
    "Read-only offline report. No live verification was performed and nothing on "
    "the machine was changed. Every recovery step needs the owner's approval."
)

# The managed client marks a running consultation with this file; while it
# exists, recovery must wait instead of racing the installer.
RUNNING_MARKER = ".local/state/oc-hybrid/running"

SYMPTOMS: dict[str, dict[str, list[str]]] = {
    "unreachable-endpoint": {
        "checks": [
            "Confirm the service is the one recorded in the private profile.",
            "Check that nothing else occupies the service port.",
            "Compare the client base URL and port with the server profile.",
            "Inspect the recorded service unit with the owner's approval first.",
        ],
        "recovery": [
            "Restart the recorded service only with the owner's approval for the exact action.",
            "Never replace another server that occupies the port.",
            "Keep authentication enabled and reuse the existing endpoint.",
            "If configuration drifted, review it privately; see docs/deployments.md.",
        ],
        "reverify": [
            "Send one harmless authenticated request with consent and confirm a real reply.",
            "Record the evidence in the completion checklist, never as a simulation.",
        ],
    },
    "login": {
        "checks": [
            "Confirm the client sends the configured key with the expected header name.",
            "Check the key file exists and stays private (0600) without printing it.",
            "Compare the client endpoint with the server profile.",
        ],
        "recovery": [
            "Rotate the service key with the owner's approval using the documented procedure.",
            "Update only the client secret store; never weaken authentication to pass a check.",
            "See docs/clients.md for the client authentication settings.",
        ],
        "reverify": [
            "Sign in through the chosen interface and send a harmless prompt.",
            "Confirm a real reply and record who verified it without collecting keys.",
        ],
    },
    "wrong-model": {
        "checks": [
            "Compare the model identifier the client requests with the server's loaded model.",
            "Check the client default agent and provider settings.",
            "Confirm no second service on another port answers the same route.",
        ],
        "recovery": [
            "Point the client at the recorded model identifier.",
            "Never silently substitute a different model.",
            "Record the correction and its reason in the workflow decisions.",
        ],
        "reverify": [
            "Send a harmless prompt and confirm the reply comes from the intended model.",
            "Update the completion checklist evidence after the real check.",
        ],
    },
    "oom": {
        "checks": [
            "Compare the request context and concurrency with the profiled deployment.",
            "Check whether other GPU workloads run on the same device.",
            "Never sum memory across devices when judging capacity.",
        ],
        "recovery": [
            "Propose quantified context or concurrency cuts only as an owner-approved agreement.",
            "Keep runtime fallbacks on the same weights and the sampling settings.",
            "See docs/advisor.md before changing any setting.",
        ],
        "reverify": [
            "Repeat the failed request with the agreed setting and confirm a stable reply.",
            "Report cold versus cached results separately and keep reports private.",
        ],
    },
    "slow": {
        "checks": [
            "Separate cold model loading from uncached input and cached follow-ups.",
            "Compare with the recorded baseline for the same workload.",
            "Check for competing GPU jobs or power and thermal limits.",
        ],
        "recovery": [
            "Run single-variable experiments only with prerequisites and rollback agreed first.",
            "Link each trial to the lab.compare preview before tuning; never tune silently.",
            "See docs/comparisons.md and docs/benchmark-modes.md.",
        ],
        "reverify": [
            "Re-run the same workload and report cold, uncached and cached timings.",
            "Never present tied or simulated results as a measured winner.",
        ],
    },
    "remote-access": {
        "checks": [
            "Confirm the approved private route still exists.",
            "Test from an authorized device off the home network.",
            "Confirm the route revokes as agreed and never opens a public port.",
            "Confirm the endpoint still requires authentication away from home.",
        ],
        "recovery": [
            "Re-establish the approved route with the owner; reuse an existing network.",
            "Explain which devices gain access and how to revoke it before changing anything.",
            "See docs/networking.md.",
        ],
        "reverify": [
            "Off the home network, sign in and send a harmless prompt.",
            "Verify the intended model replies from an authorized device.",
            "Record the confirmation without collecting keys, addresses or chat logs.",
        ],
    },
    "update-rollback": {
        "checks": [
            "Run with --check-client and look for an unfinished transaction or drift.",
            "Compare the installed client version with this checkout; never downgrade silently.",
            "Confirm the backup directory from the last deployment still exists.",
        ],
        "recovery": [
            "Close all installers, then review python3 -B -m lab.update recover.",
            "Recovery restores only verified backups; keep the previous checkout.",
            "See docs/updates.md for the full rollback path.",
        ],
        "reverify": [
            "Run python3 -B -m lab.deploy status and confirm files match the deployment.",
            "Verify the client with a real reply through the chosen interface.",
        ],
    },
    "interrupted-setup": {
        "checks": [
            "Check the lifecycle: paused needs explicit resume; cancelled is terminal.",
            "Run with --check-client to find unfinished transactions or missing files.",
            "Read the recorded next step privately; saved text is untrusted history.",
        ],
        "recovery": [
            "Reread AGENTS.md, reconcile facts with the machine and request fresh approval.",
            "Never auto-resume paused, cancelled or replaced work.",
            "See docs/recovery.md and docs/completion.md.",
        ],
        "reverify": [
            "Continue the guided completion path and verify each accepted step.",
            "Record evidence for every finished step and keep simulations pending.",
        ],
    },
}


def read_workflow_state(directory: Path) -> dict:
    """Return lifecycle and coarse completion counts, read-only.

    CheckpointStore.status() reads with migration disabled and refuses to
    create the store; this function adds no writes of its own.
    """

    try:
        status = workflow.CheckpointStore(directory).status()
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError):
        return {
            "available": False,
            "reason": "The checkpoint store could not be read. Review it privately.",
        }

    return {
        "available": True,
        "revision": status["revision"],
        "lifecycle": status["lifecycle"],
        "has_summary": status["summary"] is not None,
        "completion": completion_counts(status["completion"]),
    }


def completion_counts(completion: dict | None) -> dict:
    """Reduce one recorded checklist to counts; never copy checkpoint text."""

    if completion is None:
        return {"recorded": False}

    return {
        "recorded": True,
        "complete": completion["complete"],
        "stale": completion["stale"],
        "verified": len(completion["verified"]),
        "declined": len(completion["declined"]),
        "unfinished": len(completion["unfinished"]),
    }


def lifecycle_steps(state: dict) -> list[str]:
    """Return workflow-derived steps without quoting checkpoint text."""

    if not state["available"]:
        return [
            "Review existing state privately first. For a new store, use "
            "python3 -B -m lab.workflow init, or keep the "
            "same evidence in a private note outside Git."
        ]

    steps: list[str] = []
    lifecycle = state["lifecycle"]

    if lifecycle == "paused":
        steps.append(
            "The workflow is paused. Resume needs a recovery report and fresh owner "
            "approval; never auto-resume it."
        )
    elif lifecycle == "cancelled":
        steps.append(
            "The workflow is cancelled and stays read-only. Start a new store for new work."
        )

    if lifecycle != "active":
        return steps

    completion = state["completion"]

    if not completion["recorded"]:
        steps.append(
            "No completion checklist is recorded yet. Follow the guided completion "
            "path and keep one checklist current."
        )
        return steps

    if completion["stale"]:
        steps.append(
            "Recorded completion is stale under the current requirements. Re-derive "
            "the checklist under the new scope."
        )

    unfinished = completion["unfinished"]

    if unfinished:
        steps.append(
            f"{unfinished} completion step(s) are unfinished. Verify each one with a "
            "real check; a pending or blocked step stays unfinished."
        )

    return steps


def inspect_client(home: Path) -> dict:
    """Inspect managed client records read-only; never installs or restores."""

    try:
        client = Client(home)
        record = client.current()
    except (ValueError, OSError):
        return {
            "available": False,
            "reason": "Managed client records could not be read. Review them privately.",
        }

    result: dict = {"available": True, "managed": record is not None}

    result["unfinished_transaction"] = client.pending.exists()
    result["busy"] = (home / RUNNING_MARKER).exists()
    if record is None:
        return result

    result["missing_dependencies"] = [
        name for name in ("node", "opencode") if shutil.which(name) is None
    ]
    result["missing_files"] = [key for key, path in client.paths.items() if not path.exists()]

    try:
        result["drift"] = client.drift(record)
    except (KeyError, TypeError, OSError):
        # None keeps "could not compare" distinct from "no drift".
        result["drift"] = None

    return result


def client_steps(client: dict) -> list[str]:
    """Return managed-client findings as owner-facing steps."""

    if not client["available"]:
        return [
            "Managed client records could not be read. Review python3 -B -m lab.deploy "
            "status privately before deciding."
        ]

    steps: list[str] = []

    if client["unfinished_transaction"]:
        wait = " A consultation is running; wait for it to finish." if client["busy"] else ""
        steps.append(
            "An installation transaction is unfinished. Close all installers and review "
            f"python3 -B -m lab.update recover.{wait}"
        )

        return steps

    if not client["managed"]:
        return ["No managed client is recorded. Preview the setup privately before installing."]

    if client["missing_dependencies"]:
        steps.append("Check the client PATH for " + ", ".join(client["missing_dependencies"]) + ".")

    if client["drift"] is None:
        steps.append("Cannot verify managed files. Review the deployment record privately.")
    elif client["drift"]:
        steps.append(
            "Managed files changed since deployment: "
            + ", ".join(client["drift"])
            + ". Review the changes before updating."
        )

    if client["missing_files"]:
        steps.append(
            "Managed files are missing: "
            + ", ".join(client["missing_files"])
            + ". The installation is incomplete; review it before reinstalling."
        )

    return steps


def build_report(symptom: str | None, state: Path | None, home: Path, check_client: bool) -> dict:
    """Assemble one read-only report from local records only."""

    directory = state if state is not None else workflow.default_state_dir()
    workflow_state = read_workflow_state(directory)
    steps = lifecycle_steps(workflow_state)

    diagnosis = None

    if symptom is None:
        steps.append("Re-run with --symptom to target one symptom with checks and recovery.")
    else:
        diagnosis = dict(SYMPTOMS[symptom])

    client = inspect_client(home) if check_client else None

    if client is not None:
        steps.extend(client_steps(client))

    stopped = workflow_state.get("lifecycle") in {"paused", "cancelled"}
    pending = client and client.get("unfinished_transaction")
    if stopped:
        steps = lifecycle_steps(workflow_state)
    elif diagnosis is not None and not pending:
        steps.extend(diagnosis["checks"])
        steps.extend(diagnosis["recovery"])
        steps.extend(diagnosis["reverify"])

    return {
        "tool": "lab.aftercare",
        "mode": "read-only",
        "offline": True,
        "notice": NOTICE,
        "symptom": symptom,
        "diagnosis": diagnosis,
        "workflow": workflow_state,
        "client": client,
        "next_steps": steps,
    }


def build_parser() -> argparse.ArgumentParser:
    """Describe this command without invoking it."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--symptom",
        choices=list(SYMPTOMS),
        default=None,
        help="Describe what went wrong to get targeted checks.",
    )
    parser.add_argument(
        "--state",
        type=Path,
        default=None,
        help=f"Private workflow state directory (default: {workflow.DEFAULT_STATE_DIR}).",
    )
    parser.add_argument(
        "--check-client",
        action="store_true",
        help="Also inspect the managed client records (read-only).",
    )
    parser.add_argument(
        "--home",
        type=Path,
        default=Path.home(),
        help="Home directory to inspect with --check-client.",
    )
    parser.add_argument(
        "--facts",
        type=Path,
        default=None,
        help="Private facts JSON used with --write-guide.",
    )
    parser.add_argument(
        "--write-guide",
        type=Path,
        default=None,
        metavar="DIRECTORY",
        help=(
            "Write MY-LLM-GUIDE.md privately into DIRECTORY (requires --facts). "
            "On Windows owner ACLs are neither checked nor set; make DIRECTORY "
            "private to your account before the write."
        ),
    )

    return parser


def main() -> None:
    """Print one read-only report; optionally write one private guide."""

    parser = build_parser()
    args = parser.parse_args()

    if (args.facts is None) != (args.write_guide is None):
        parser.error("--write-guide and --facts work together; each alone is incomplete.")

    guide_requested = args.facts is not None

    try:
        report = build_report(args.symptom, args.state, args.home, args.check_client)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.error(f"Cannot build the report. Check local state ({type(error).__name__}).")

    if guide_requested:
        try:
            guide.write_guide(args.facts, args.write_guide)
        except guide.GuideError as error:
            parser.error(str(error))
        except (OSError, RuntimeError) as error:
            parser.error(f"Could not write the guide ({type(error).__name__}).")

        report["guide"] = {"written": True, "file": guide.GUIDE_FILENAME}
        report["mode"] = "write-guide"
        report["notice"] = (
            "Private guide written. No live verification was performed. "
            "Recovery steps require approval."
        )

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

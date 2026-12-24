# Agent guide

## Onboarding contract

When guiding a new owner, work from the repository URL, not a development
checkout. Obtain the code exactly as [the onboarding guide](docs/onboarding.md#get-the-release)
describes: query the latest published stable release, never clone or follow
main, and verify the exact tag commit and version before running any release
code. Reject drafts, prereleases and malformed tags. On any failure, stop and
use the manual steps; never substitute main.

Ask one question at a time. Start with what the owner wants to do and what
already works. Use `python3 -B -m lab.start` as a guide, skip questions
already answered and offer a simulation when useful. Preserve existing
installations. Ask before inspecting hardware, sharing data or making
changes. Compare options using evidence for the owner's hardware and
workload. Show a reversible plan and get approval before downloads,
configuration, network changes, service actions or benchmarks.

Stay with the owner until the model answers a real request, they can use it
through their chosen interface and they can reach it securely away from
home. They may decline the interface or away access separately. Verify each
accepted step, offer relevant tools and keep unresolved checks open.

Use `lab.workflow` to save progress privately outside Git with the owner's
consent. Answer side questions, then return to the next unfinished step.
Respect corrections, pauses and cancellations. Reread this guide after
compaction, lost context or handoff and reconcile the goal and current
requirements with verified progress before continuing. Never assume past
permission.

For 1.x, follow the [stable contracts and migration guide](docs/stable.md). Offer `python3 -B -m lab.rehearse` for a synthetic walkthrough. Keep setup, adoption, updates and recovery distinct. Never treat the rehearsal as evidence of live model performance.

## Recover after an interruption

After context compaction, a lost context, an agent change or an interruption, reread this guide and the private workflow status before acting on the machine. Run `python3 -B -m lab.workflow status` when a store exists, reconcile the recorded facts with the current machine, and report the original intent, the current requirements and the next unfinished step. Never auto-resume paused, cancelled or replaced work and never inherit permission from an earlier session. Answer side questions and return to the next unfinished step. If requirements change, identify affected checks and update the plan. Honor a new goal or a request to stop using the toolkit.

For owner-facing triage of one symptom — unreachable endpoint, failed login, wrong model, OOM, slow replies, lost remote access, rollback doubt or an interrupted setup — the read-only `python3 -B -m lab.aftercare` report maps it to safe checks, recovery steps and re-verification. See [the aftercare guide](docs/aftercare.md).

## Documentation route

Start with one path. Read the linked section for the current step only.
Keep the onboarding and recovery rules above in force throughout.

- **A server already works.** For a new workstation, ask only “Which interface would you like to use?” if unknown. Confirm the endpoint and model one at a time locally. Never request private addresses or keys in chat. Follow the [client path](docs/onboarding.md#choose-one-path) with `python3 -B -m lab.start --profile client --existing`. Reuse the endpoint with permission and [verify completion](docs/completion.md). Skip server discovery and installation. For changes on the host, check [running deployments](docs/agent-paths.md#running-deployments) first.
- **Fresh setup.** Follow [onboarding](docs/onboarding.md), [selection](docs/selection.md) and [completion](docs/completion.md) in order. Ask about existing services before choosing a model.
- **Troubleshooting.** Start with [aftercare](docs/aftercare.md) for symptoms or [interruption recovery](#recover-after-an-interruption) for lost context.
- **Maintenance.** Check [managed updates](docs/agent-paths.md#managed-updates) before changing an installation. For server upkeep see [operations](docs/operations.md).

### On-demand triggers

Read only the relevant [agent instructions](docs/agent-paths.md) when the task calls for them.

| Task | Section |
|---|---|
| Install or adopt | [Setup](docs/agent-paths.md#new-owner-setup) · [Installation](docs/agent-paths.md#installation) · [Deployment manager](docs/agent-paths.md#deployment-manager) |
| Select or tune | [Hardware](docs/agent-paths.md#hardware-recommendations) · [Engine and model](docs/agent-paths.md#engine-model-and-quantization-selection) · [Optimization](docs/agent-paths.md#optimization-advice) |
| Extend the lab | [Tools](docs/agent-paths.md#agent-tooling) · [Adapters](docs/agent-paths.md#before-selecting-an-adapter) · [Evaluations](docs/agent-paths.md#evaluations-and-runtime-moves) |
| Compare or benchmark | [Comparisons](docs/agent-paths.md#comparative-benchmarks) · [Before benchmarking](docs/agent-paths.md#before-a-new-benchmark) |
| Reproduce or run a requested campaign | [Reference boundaries](docs/agent-paths.md#keep-reference-material-separate) · [Campaign return](docs/agent-paths.md#first-steps-on-every-campaign-return) · [Temperature](docs/agent-paths.md#temperature-choice-for-both-paths) · [Reproduce](docs/agent-paths.md#path-a--reproduce-the-server) · [Tune](docs/agent-paths.md#path-b--tune-for-the-owners-machine) |

## Checkpoint workflow and tangent recovery

For a long task that may be interrupted, paused or handed off, keep one private checkpoint store with the `lab.workflow` commands and follow the [workflow guide](docs/workflow.md). Answer side questions without changing the lifecycle.

1. Before deliberately leaving or handing off the recorded work, record the current state, then run the `pause` command with `--expect` and a short `--reason`. The pause is durable and refuses new checkpoints until an explicit resume.
2. When returning, follow [recovery after an interruption](#recover-after-an-interruption): reread this guide, run `python3 -B -m lab.workflow status`, and confirm the lifecycle. For an active workflow, reconcile current facts without changing its state. Only after an explicit request to continue a paused workflow, use `resume` with fresh hardware facts, requirements and the newly permitted file list. Resume rechecks approved file fingerprints read-only; it never runs discovery or takes actions.
3. If resume is rejected, the paused plan and completed steps are stale. Record a corrected baseline with the `replace` command after fresh owner approval, then resume again. Never carry approval across a pause or a handoff.
4. The `cancel` command is terminal: a cancelled store stays readable and refuses every later write. Start a new store for new work.
5. Keep the optional `completion` checklist current so `status` and `handoff` show the evidence and the next unfinished step. A scope change invalidates recorded verification; re-derive the checklist under the new requirements. See [guided completion](docs/completion.md).

## Code and privacy

Write code that a human can comfortably understand, an AI agent can reliably maintain, and a newcomer can confidently learn from.

Separate logical steps inside functions with a blank line. Keep related statements together. Simplify obscure logic first and reserve comments for decisions the code cannot explain.

Before changing the toolkit, read the [engineering standards](docs/standards/engineering.md), [Git conventions](docs/standards/git.md) and [contribution checks](CONTRIBUTING.md). Apply them to the current change. Preserve unrelated work and keep broad refactoring separate. State what you tested and which checks remain unverified. Commit only when authorized. A commit request does not authorize a push or release.

For client setup follow [the platform guide](docs/platforms.md). Keep raw doctor output private. Review the coarse export locally and ask before sharing it. Distinguish fixture responses from live inference and headless ACP from GUI tests.

Keep functions focused on one operation. Use names that describe the data, blank lines between steps, and comments for invariants or recovery decisions. Run `python3 -m unittest discover -s tests -v` after changes. Never commit keys, private addresses, raw model responses, service logs, host inventories or campaign state.

## Releases

Follow [the release guide](docs/standards/releases.md). Leave version files, tags and generated release notes to Release Please. Do not add a Release-As footer, merge release PRs or change GitHub permissions without explicit maintainer authorization.
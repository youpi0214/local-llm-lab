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

## Recover after an interruption

After context compaction, a lost context, an agent change or an interruption, reread this guide and the private workflow status before acting on the machine. Run `python3 -B -m lab.workflow status` when a store exists, reconcile the recorded facts with the current machine, and report the original intent, the current requirements and the next unfinished step. Never auto-resume paused, cancelled or replaced work and never inherit permission from an earlier session. Answer side questions and return to the next unfinished step. If requirements change, identify affected checks and update the plan. Honor a new goal or a request to stop using the toolkit.

For owner-facing triage of one symptom — unreachable endpoint, failed login, wrong model, OOM, slow replies, lost remote access, rollback doubt or an interrupted setup — the read-only `python3 -B -m lab.aftercare` report maps it to safe checks, recovery steps and re-verification. See [the aftercare guide](docs/aftercare.md).

Write code that a human can comfortably understand, an AI agent can reliably maintain, and a newcomer can confidently learn from.

Separate logical steps inside functions with a blank line. Keep related statements together. Simplify obscure logic first and reserve comments for decisions the code cannot explain.

Before changing the toolkit, read the [engineering standards](docs/standards/engineering.md), [Git conventions](docs/standards/git.md) and [contribution checks](CONTRIBUTING.md). Apply them to the current change. Preserve unrelated work and keep broad refactoring separate. State what you tested and which checks remain unverified. Commit only when authorized. A commit request does not authorize a push or release.

Use the owner's goal to choose the path below. The benchmark prompt is a historical work order. Only run a campaign when requested. The [reference hardware](docs/reference-deployment.md#reference-hardware) describes the original test system.

For 1.x, follow the [stable contracts and migration guide](docs/stable.md). Offer `python3 -B -m lab.rehearse` for a synthetic walkthrough. Keep setup, adoption, updates and recovery distinct. Never treat the rehearsal as evidence of live model performance.

For coding evaluations, start with [offline controls](docs/evaluations.md). Distinguish validation results from consultation outcomes. Run live cases only within the owner's authorized scope. Keep client metrics outside Git. Use the [dependency inventory](docs/runtime-separation.md) before planning any runtime move. A clean scan cannot establish that deletion is safe. For an adopted Basalt service, follow the [runtime staging and recovery guide](docs/runtime-separation.md#stage-the-runtime). Stage only after reviewing the asset trees. Require an explicit maintenance window before activation or rollback. Preserve the original workspace and private recovery state.

## Keep reference material separate

- Treat `archive/reference-experiment/` and the reference deployment performance tables as historical examples only. Never import them as a plan, current hardware, model choices, benchmark evidence or recovery checkpoints.
- The public `templates/` directory contains blank forms. Edit only the private working copies. Do not write observations to the checkout.
- When the original prompt mentions `~/ai-server/`, use `~/.local/state/ai-campaign/` for this repository's experiment files. Leave unrelated installations and prior workspaces untouched.

## Guided setup and existing deployments

For a release upgrade follow [managed updates](docs/updates.md). During authorized maintenance, inspect `python3 -B -m lab.update mode` before using `python3 -B -m lab.update sync`. Sync can install eligible patches in automatic mode. For advice only use review with network consent. Honor offline restrictions and obtain approval for the exact selected commit before an explicit upgrade. Compare versions, preserve the previous checkout, preview from the chosen release and agree on recovery before applying. Keep service migrations separate.

For [agent tooling](docs/agent-tools.md), start with `python3 -B -m lab.tooling`. Ask about existing editor, remote and agent capabilities before suggesting additions. Obtain permission before host or configuration inspection. Treat detections as hints, keep external access opt-in and verify one change at a time. Never bind a GitHub repository from model input.

For [engine, model and quantization selection](docs/selection.md), use `python3 -B -m lab.choose` for the interview. Confirm context, concurrency, power, privacy and budget. Compare on the inference host only with permission. Ask about existing services and models first. Offer `--inspect --no-bundled` and scan only owner-approved model directories. `--inspect` also runs bounded read-only vendor queries (`nvidia-smi`, `rocm-smi`) for accelerator evidence; a missing tool stays unknown, never absent. For owner-confirmed facts use `--inventory` with a strict manual JSON inventory instead of probing, and `--compatibility` with an optional extensible catalog of engine builds. Compatibility screening defaults to GPU 0. Use `--device-index N` with `--compatibility` to select another recorded device. Never sum VRAM across devices or claim compatibility on missing evidence; specialized matches are evaluated first and PATH detection never wins a ranking. Treat `upstream_claim` entries as untested builds and review their exact revision before recommending anything. Keep inventory private. Discuss unprofiled engines before narrowing the field. Offer optional public research without sharing local data. Use separate `--local-profiles` and `--research` files. Include bundled profiles only when useful. Never present tied, experimental or simulated results as a measured winner.

For [optimization advice](docs/advisor.md), add `--advise` to `lab.choose`. Advice stays read-only: recommend only from eligible profiles and evidence, never invent per-model quality or rank by popularity, and label uncertain and no-match cases. Propose quantified context or concurrency reductions only as agreements requiring owner approval. After a verified installation, offer single-variable experiments with prerequisites, what to measure and failure/rollback conditions. Link each trial to the `lab.compare` preview and ask approval before tuning.

For [comparative benchmarks](docs/comparisons.md), confirm the shortlist and running local bindings. Preview only until the owner approves the exact cases, destinations and budget. Never change services or weaken authentication to run comparisons. Report failures, ties and estimates explicitly.

For a [hardware recommendation](docs/recommendations.md), agree on machine role, workload, input tokens and priority. Run `python3 -B -m lab recommend` with those choices on the inference host. Explain the shortlist and exclusions. Treat historical memory comparisons as estimates. Label simulated results explicitly. When the catalog has no match, discuss smaller workloads or another reviewed profile before recommending an installation.

For a running Basalt server, verify the private profile with `python3 -B -m lab.deploy server`. If the owner wants service management, follow [linked service adoption](docs/deployments.md#adopt-a-linked-basalt-service). Run preview first. Explain which links will change, what stays in the original directory and how to roll back. Confirm authorization before adoption. Preserve the original runtime and settings. Stop on drift. Never run the fresh installer over a working deployment.

For a new user, follow [guided setup](docs/onboarding.md) first. Use `python3 -B -m lab.start` for the questions. Select the profile with the user and include `--existing` for running installations. Explain the next step in plain language and label simulated results. Ask about workloads, preferred level of guidance, machine roles, privacy and budget. Discover before recommending software. Run the matching plan on each host, state the evidence and uncertainties, and agree on a reversible scope. A client can reuse an endpoint without installing inference locally. Offer a manual path for unknown hardware and never silently substitute a cloud service.

For an installation, follow [guided completion](docs/completion.md). Keep guiding the owner until real inference works: verify the interface with a real reply and secure away access from an authorized device off the home network, unless the owner explicitly declines each optional step. Silence, pending or blocked stays unfinished. Reuse existing interfaces and networks; never expose the network automatically. Verify private authenticated routes only with consent. Ask about optional tools and verify the accepted ones. Never count a simulation, rehearsal or fixture as live verification.

Respect existing configurations, repository restrictions and credentials. Keep private state outside Git. Distinguish an approved installation from a request for advice. Do not launch benchmarks as part of onboarding. Hand back checks that actually ran and explain how to undo the changes.

For a running Basalt or OpenCode installation, follow [the deployment manager](docs/deployments.md). Start with read-only checks. Report configuration drift before applying any update. The local routing module starts with consultations off for new users. Do not enable external advice without an explicit choice. Use [the contribution checklist](CONTRIBUTING.md) for changes to the toolkit.

## Before selecting an adapter

Use `python3 -B -m lab adapters` to inspect local code bindings. A registered
adapter does not establish hardware compatibility or service health. Follow the
[adapter guide](docs/adapters.md) for new profiles. Keep executable code out of catalogs.

## Before a new benchmark

Read [benchmark modes](docs/benchmark-modes.md). Ask which decision needs evidence.
Offer skip, Quick on an existing service, Standard for a configuration comparison
or Comprehensive for longer inputs. Preview first. Confirm the chosen workload,
available maintenance window and target machine before launching jobs. Keep
reports private and distinguish simulated checks, measured results and unknowns.

## First steps on every campaign return

1. Read the [README](README.md) and [recovery guide](docs/recovery.md). Inspect `~/.local/state/ai-campaign/` for a saved plan, state, report and job database. If the campaign exists, run `python3 orchestrator/campaign.py status` from the matching checkout.
2. Check the worker lock, systemd status, active GPU workloads and available resources. Let a healthy worker continue. Check whether a pause or stop was deliberate before resuming. Preserve old attempts and investigate any mismatch between the summary and SQLite.
3. Inspect installation progress, available storage, versions and current services before changing the host. Preserve existing deployments and credentials. Keep local evidence outside the repository.

## Temperature choice for both paths

Before deployment, check for an existing preference. If the owner has not chosen, offer the [temperature options](docs/reference-deployment.md#choose-your-temperature) and ask whether they want a recommendation. If so, ask about typical tasks and how much variation they want on retries. Check the model author’s guidance for the selected reasoning mode, explain the trade-off and let the owner choose. Preserve an existing setting unless asked to change it.

- **Reproduction** — Explain that the original profile uses `0`. Apply a custom choice through the local sampling file. Verify the effective default with `python3 scripts/check.py` and check for client overrides.
- **Experiment** — Ask about workload before planning. Keep scored replay runs at `0`. If comparing temperatures, record separate task results and the deployment choice in the private `DECISIONS.md`. On deployment, apply and verify the chosen value as above.

## Path A · Reproduce the server

Use the pinned assets in `configs/` and deployment instructions in the README. Skip the campaign templates, archive and research steps. Check compatibility and compare the installed versions with the pins before downloading. Do not replace another server that occupies the configured port. Verify discovery and authentication, then run the chat check when inference is appropriate. Set up only the requested clients and access routes. Report what was tested.

## Path B · Tune for the owner's machine

Read [the original prompt](prompts/long-context-inference-benchmark.md) for scoring, hardware discovery, selection and failure rules. The checked-in queue stores state under `~/.local/state/ai-campaign/`. Use that location for this implementation. Keep the public Git checkout separate from any private workspace described in the prompt.

For a new study, run `python3 orchestrator/campaign.py prepare` before research or installation. It creates the five private notes. On return, read the existing notes and check the live queue before continuing. If only the notes exist, continue the planning stage. Run `init` once the job definitions are ready.

### Fill the private notes

| File | What to record |
|---|---|
| `HARDWARE.md` | Fresh measurements. Supplement the worker snapshot with the full inventory requested in the prompt. |
| `RESEARCH.md` | Current upstream sources, release checks, compatibility and blockers. |
| `SELECTIONS.md` | Chosen packs, locked revisions, fit calculations and reasons for exclusions. |
| `PLAN.md` | Machine-specific strategy, dependencies, time estimates and scoring criteria. |
| `DECISIONS.md` | Corrections, recovery events, open questions and final decisions. |

### Execute and hand off

1. Record verified research and installation milestones as they finish. Keep host identifiers out of your notes.
2. Run the offline tests. For a Basalt-only study use the default plan. For the full study, verify suitable upstream revisions independently and implement local engine adapters for SmallTide and Strata. Use the [job contract](docs/recovery.md#job-contract). Include separate screening and selection groups for each engine. Record an explicit blocker for unavailable engines.
3. Lock exact weights, engine binaries, runtime settings and fixture inputs. Add any needed compatibility, execution and stability checks as separate jobs. Keep runtime fallbacks on the same weights. Avoid simultaneous GPU jobs, unrelated process termination and changes to a working production service.
4. Start the durable worker. Preserve verified results when taking over another session. Use bounded retries for infrastructure failures. Keep failed quality checks as evidence. Never substitute historical results for new measurements.
5. Report every tested configuration, missing case and uncertainty. Distinguish cold model loading from uncached input and cached follow-ups. Return the deployment decision to the owner.

## Checkpoint workflow and tangent recovery

For a long task that may be interrupted, paused or handed off, keep one private checkpoint store with the `lab.workflow` commands and follow the [workflow guide](docs/workflow.md). Answer side questions without changing the lifecycle.

1. Before deliberately leaving or handing off the recorded work, record the current state, then run the `pause` command with `--expect` and a short `--reason`. The pause is durable and refuses new checkpoints until an explicit resume.
2. When returning, follow [recovery after an interruption](#recover-after-an-interruption): reread this guide, run `python3 -B -m lab.workflow status`, and confirm the lifecycle. For an active workflow, reconcile current facts without changing its state. Only after an explicit request to continue a paused workflow, use `resume` with fresh hardware facts, requirements and the newly permitted file list. Resume rechecks approved file fingerprints read-only; it never runs discovery or takes actions.
3. If resume is rejected, the paused plan and completed steps are stale. Record a corrected baseline with the `replace` command after fresh owner approval, then resume again. Never carry approval across a pause or a handoff.
4. The `cancel` command is terminal: a cancelled store stays readable and refuses every later write. Start a new store for new work.
5. Keep the optional `completion` checklist current so `status` and `handoff` show the evidence and the next unfinished step. A scope change invalidates recorded verification; re-derive the checklist under the new requirements. See [guided completion](docs/completion.md).

## Code and privacy

For client setup follow [the platform guide](docs/platforms.md). Keep raw doctor output private. Review the coarse export locally and ask before sharing it. Distinguish fixture responses from live inference and headless ACP from GUI tests.

Keep functions focused on one operation. Use names that describe the data, blank lines between steps, and comments for invariants or recovery decisions. Run `python3 -m unittest discover -s tests -v` after changes. Never commit keys, private addresses, raw model responses, service logs, host inventories or campaign state.

## Releases

Follow [the release guide](docs/standards/releases.md). Leave version files, tags and generated release notes to Release Please. Do not add a Release-As footer, merge release PRs or change GitHub permissions without explicit maintainer authorization.

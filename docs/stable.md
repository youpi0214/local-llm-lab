# Local LLM Lab 1.x compatibility guide

The stable release covers a way to plan, install and recover a local setup.
Start with your own goals and equipment. The reference tower is one example.
You can use the planner with any coding agent or on its own.

## First ten minutes

Use a [published release](https://github.com/youpi0214/local-llm-lab/releases)
for repeatable results. Replace TAG with the full published tag, including
the leading v. Keep each release in its own folder. Use Git and Python 3.12+
with the standard library. On Windows use `py -3` in place of `python3`.

```sh
git clone --branch TAG --depth 1 https://github.com/youpi0214/local-llm-lab.git lab-release
cd lab-release
git describe --tags --exact-match
python3 -B -m lab --version
python3 -B -m lab.start
python3 -B -m lab.start --profile single --simulate examples/hardware/low-vram.json
python3 -B -m lab.rehearse
```

The clone needs network access. The Python commands work offline. The version
should match the tag without its leading v. The interview prints questions.
Discuss them with your agent. The fictional 8 GiB GPU should route to
`review-constraints`. Try `examples/hardware/reference.json` to see
`review-candidates`. Neither result authorizes an installation.

The rehearsal creates two temporary homes. It uses the real client manager
with synthetic OpenCode settings, installs the module, checks repeat
installation and rolls back. It then models the older hash-tracked layout,
checks that normal installation refuses it, adopts it and compares restored
files with their original bytes. Look for `"simulation": true`,
`"status": "ok"` and a final step of `restoration`. No account, OpenCode
binary, GPU or running server is needed. A failure is a reason to stop
and check the checkout, Python version and temporary storage first.

## Choose a real path

| Starting point | Next step | Evidence to collect before continuing |
|---|---|---|
| No working inference service | [Guided setup](onboarding.md) and [model comparison](selection.md) | Owner-approved host inventory, workload, license, available memory and verified runtime support |
| Existing endpoint | [Client setup](clients.md) | Confirm the actual server, selected model, authentication and data destination privately |
| Existing OpenCode, new hybrid module | [Managed installation](deployments.md#client) | Preview the exact files, verify the default agent and provider, then approve installation while idle |
| Earlier tracked module | [Adoption](deployments.md#client) | Verify the original ledger and every managed file before using the adoption flag |
| Managed 0.x client | [Major migration](#move-from-0x-to-1x) | Review the release, status and backup first |
| Working Basalt service | [Linked service adoption](deployments.md#adopt-a-linked-basalt-service) | Verify service links and recovery state. Schedule changes separately from client work |
| Another engine or editor | [Adapter contract](adapters.md) and [optional tools](agent-tools.md) | Check capabilities independently and keep a manual path for unbound profiles |

### Install or adopt a client

The manager adds the local-first module to an **existing working OpenCode
client**. First save the current configuration and check private backups.
For a fresh module use `python3 -B -m lab.deploy preview`. If the owner
accepts the plan, run `python3 -B -m lab.deploy install` while idle.
For a verified predecessor alone, use the following pair instead. Stop
between commands for review.

```sh
python3 -B -m lab.deploy preview --adopt
python3 -B -m lab.deploy install --adopt
```

A missing or mismatched ledger requires manual reconciliation. Never invent
a ledger to force adoption. Reload OpenCode when idle and run
`python3 -B -m lab.deploy status`. Check providers, agent instructions,
permissions and MCP entries privately. A fresh module starts in local mode.
Adoption can retain automatic consultations. Check all independent tools and
auxiliary providers before sending data.

### Move from 0.x to 1.x

1. Keep the old checkout and its private state. Confirm the current managed
   client matches its receipt with `python3 -B -m lab.deploy status` from the
   old checkout. Stop on drift. Finish or recover pending transactions first.
2. Obtain a separate clean published 1.x checkout as above. Read the
   changelog between the installed version and the target. The online
   updater treats a major transition as manual even in automatic mode.
3. In the new folder, check [platform prerequisites](platforms.md).
   Run `python3 -B -m lab.update preview` offline. An unchanged payload can
   still require a version receipt update. Review any policy and provider
   differences. Unmanaged files require the install or adoption path.
4. Only after approval, close active clients and run
   `python3 -B -m lab.update apply` in the new folder. Reload when idle.
   Check status and run a small authorized task. If you only use planning
   commands, switch folders and skip client deployment entirely.

### Verify and recover

| Goal | Procedure |
|---|---|
| Test the installed OpenCode executable safely | [Terminal and ACP fixture](platforms.md#opt-in-manual-validation) with synthetic replies and disposable settings |
| Test code correctness | [Offline controls](evaluations.md#start-offline) on Linux. Count unavailable validators separately from passes |
| Compare already running local models | [Private comparison](comparisons.md) after approving exact prompts and resource limits |
| Undo the latest installation or adoption | While idle run `python3 -B -m lab.deploy rollback` and reload. Verify the prior files and routes |
| Undo the latest update | From the new checkout run `python3 -B -m lab.update rollback`, reload and verify from the old checkout |
| Interrupted operation or drift | [Recovery guide](updates.md#recover). Preserve edits. Do not delete receipts or run a second installer |
| Server changes | Use the separate [runtime recovery procedure](runtime-separation.md). Client rollback has no effect on inference services |

## Supported platforms and evidence

| Scope | Evidence | Boundary |
|---|---|---|
| Linux x86-64 client and server | Physical Intel integrated client and NVIDIA RTX 5070 Ti reference tower, plus native Ubuntu CI | Live server procedures target the documented Linux Basalt and Qwen4 deployment |
| Windows and macOS clients | Native CI runs Python discovery, client installation, CLI and ACP prompts, and rollback with synthetic responses | Live inference, OS-specific GPU performance and GUI behavior remain unverified |
| CPU-only, low VRAM, AMD and Apple Silicon | [Offline fixtures](../examples/hardware) exercise compatibility planning | A fixture cannot prove a driver works, a model fits under load or a speed target is attainable |
| OpenCode 2.6.6 | Pinned CLI and ACP v1 checks, explicit JSON provider and primary agent | Other versions and JSONC require manual verification. Zed GUI behavior needs an interactive check |
| Additional engines | Private profiles and opt-in loopback comparisons for compatible streaming services | A selection entry does not supply an installer or production adapter |
| Frontier advice | Routing and failure fixtures | No subscription, external provider response or remaining quota is guaranteed |

See [platform checks](platforms.md#verification-levels) and
[deployment evidence](deployments.md#support-matrix) before expanding scope.
The example hardware and historical memory peaks are not universal minimums.

## Stable interfaces

Use the following contracts for 1.x automation. Ignore additional JSON fields,
handle unknown values conservatively and check the process exit status before
consuming a report. Do not parse human status messages.

| Surface | Compatibility promise within 1.x |
|---|---|
| Checkout identity | `python3 -B -m lab --version` prints the numeric version in `version.txt`. It identifies this checkout, independently of the managed client |
| Guided planning | `lab.start` without arguments returns JSON questions. A selected route returns `path`, `guide`, `steps` and `simulated`. New route values may appear |
| Discovery and plans | Documented `lab discover`, `plan`, `catalog`, `recommend`, `doctor` and `adapters` invocations keep their purposes. Recommendations retain `recommendations` and `not_recommended` |
| Client lifecycle | `lab.deploy` preview, install, status, rollback and verified adoption. `lab.update` review, stage, preview, apply, rollback and recovery retain their approval boundaries |
| Release bootstrap | `lab.bootstrap` check, preview and acquire. Both network steps refuse `LAB_OFFLINE=1`; acquire writes only into a new folder with explicit consent |
| Profiles | UTF-8 JSON objects with integer `schema` 1 and a `models` array. [Deployment](recommendations.md) and [selection](selection.md#catalog-schema) entries have distinct requirements. Keep private files separate |
| Extensions | [Adapter API v1](adapters.md) and the `api_version` reported by `lab adapters`. Unknown versions and duplicate registrations are rejected |

Run modules with `python3 -B -m`. The managed client expects the
[documented OpenCode layout](platforms.md#prerequisites). Treat receipts,
journals, backup paths, internal Python helpers, example plugins and raw
evaluation logs as implementation details. Keep backups intact. Recheck
provider-specific settings and supported versions before changing clients.
Profiles, scores, rankings, optional example behavior and detected hardware
can change as evidence improves.

## Release policy

The toolkit uses one version. Patch releases correct compatible behavior.
Minor releases add compatible features. Removing a stable command, changing
a required field's meaning or dropping a supported input format requires a
major release and migration instructions. New optional fields can appear
without a major bump. Invalid inputs are outside the contract. For example,
JSON true and 1.0 are rejected as schema versions even though earlier
readers accepted them as integer 1.

A new toolkit release does not update engines, models or clients on its own.
See [update modes](updates.md#update-modes) for the narrow opt-in automatic
patch path and [maintainer release steps](standards/releases.md) for publication.

# Start with your own machine

Local LLM Lab guides a newcomer from an empty folder to a verified local
setup. Prefer a capable terminal agent; every step also works manually with
Python 3.12 or newer and the standard library. The [README prompt](../README.md)
is the one copyable starting point. It asks the agent to clone the latest
published stable release, never main, and to read AGENTS.md before setup.

## What your agent must do

[AGENTS.md](../AGENTS.md) owns the full contract at the top of the file. In
short, the agent must:

- Ask one question at a time, starting with your goals and what already works.
- Preserve existing installations. Ask before inspecting hardware, sharing
  data or making changes.
- Show a reversible plan and get approval before downloads, configuration,
  network changes, service actions or benchmarks.
- Stay until a real request is answered through the chosen interface and away
  access is verified, unless you decline each optional step separately.
- Verify each accepted step, offer relevant tools and keep unresolved checks
  open. Record progress privately with `lab.workflow` after your consent.
- Reread AGENTS.md and the workflow status after compaction or handoff and
  never assume past permission.

## Get the release

The agent obtains the code from the repository URL without a local checkout.
From any trusted checkout you can preview and acquire the same release:

```sh
python3 -B -m lab.bootstrap check
python3 -B -m lab.bootstrap preview
python3 -B -m lab.bootstrap acquire --destination PATH --version VERSION --commit COMMIT --consent
```

`check` verifies prerequisites offline, asks the short interview questions
and suggests safe alternatives when a tool is missing. `preview` reports the
newest published stable version and its exact commit without writing
anything. `acquire` downloads and verifies that release into a new folder
only with `--consent`, and never touches existing folders. Both network
steps refuse `LAB_OFFLINE=1` and use the shared [release primitives](../lab/releases.py).

An agent working from the URL alone should perform the same verification by
hand:

1. Query the GitHub latest-release endpoint, not the newest tag. Reject
   drafts, prereleases and malformed version tags.
2. Confirm the exact `refs/tags/` ref. A branch may share the tag name, so
   never resolve a bare name.
3. Clone or fetch only that ref into a new folder. Keep every existing
   installation untouched.
4. Compare the peeled remote SHA with the local HEAD and the manifest and
   version files before running any release code.
5. On any failure, stop and use the manual steps below. Never fall back to
   main.

### Manual steps

Read the [latest release](https://github.com/youpi0214/local-llm-lab/releases/latest)
or query `https://api.github.com/repos/youpi0214/local-llm-lab/releases/latest`.
Check the publication date and stable `vMAJOR.MINOR.PATCH` tag. Replace TAG
below with that full tag. Use a fresh directory and stop if any command fails.
If Git or GitHub access is unavailable, ask for help installing Git or use
a previously verified checkout for offline planning. Do not overwrite existing work.

```sh
git ls-remote --tags https://github.com/youpi0214/local-llm-lab.git "refs/tags/TAG" "refs/tags/TAG^{}"
mkdir lab-release
cd lab-release
git init
git fetch --depth=1 --no-tags https://github.com/youpi0214/local-llm-lab.git refs/tags/TAG:refs/tags/TAG
git checkout --detach "refs/tags/TAG^{commit}"
git rev-parse HEAD
```

Compare HEAD with the remote peeled commit (the line ending in `^{}` if
present, otherwise the single tag line). Read `version.txt` and the `.` field
in `.release-please-manifest.json`. Both must equal TAG without the leading v.
Stop on a mismatch. Open `AGENTS.md` in the verified folder.

[First ten minutes](stable.md#first-ten-minutes) continues
with the offline rehearsal, and `python3 -B -m lab.rehearse` demonstrates
installation and rollback in disposable homes.

## First run

A beginner can ask their agent to explain one question at a time. An
experienced user can jump straight to the matching command. Start in the
checkout root. Replace `python3` with `py -3` on Windows.

```sh
python3 -B -m lab.start
python3 -B -m lab.start --profile single --simulate examples/hardware/low-vram.json
```

The first command lists questions. The second tries a fictional computer
without inspecting yours. Expect `review-constraints`. The example has too
little dedicated GPU memory for the bundled profile. The agent should
explain why and offer a trusted remote endpoint or a reviewed alternative.

For optional editor, search and repository integrations, follow the [agent tool planner](agent-tools.md). Start offline and review existing tools before adding services.

### Choose one path

- **Use a working server from another computer.** Run
  `python3 -B -m lab.start --profile client --existing` on the workstation.
  Expect `verify-endpoint`. No hardware probe runs. Follow the
  [client guide](clients.md#opencode) and then the
  [portable installation guide](platforms.md) for optional routing.
- **Keep inference on an existing host.** With permission to inspect that
  host, run `python3 -B -m lab.start --profile server --existing --inspect`.
  Expect `inspect-existing`. Check its actual engine and provider before
  considering [service adoption](deployments.md). For a toolkit upgrade,
  use [managed updates](updates.md).
- **Build on one computer.** After agreeing to discovery, run
  `python3 -B -m lab.start --profile single --inspect --role agent --context 32000`.
  For a new dedicated host use `--profile server` instead. A
  `review-candidates` result means the catalog has a possible match. Check
  the exact runtime, hardware and prerequisites before following the
  [reference setup](reference-deployment.md#quick-start).

If a computer already runs inference, include `--existing` even on a single
machine. The command relies on the owner's description. It cannot detect
every installation. All paths are advisory and leave the machine unchanged.
Keep results private, especially when using a custom catalog.

### Finish with evidence

Ask the agent to list what changed and where the backups are. For a real
connection, confirm the expected model answers a short approved prompt.
For an isolated OpenCode rehearsal, run `python3 -B scripts/client_smoke.py`
with the [supported CLI](platforms.md). This uses a disposable profile and
synthetic replies. It cannot prove that a real model works.

Record the result for each selected component as live, simulated, skipped
or failed. Include a recovery command and the next unresolved decision.
Keep that handoff outside Git. For a longer installation, record durable
progress with [workflow checkpoints](workflow.md) and follow
[guided completion](completion.md) for what counts as a finished setup.
If a check fails, stop before replacing working settings and review the
relevant guide.

## Decide where inference belongs

Ask what the person wants to run, how much context they need, what already works and whether any data can leave their machines. Record a preference for local processing unless they opt in to external services. Explain trade-offs one decision at a time for beginners. Experienced users can specify the target profile and skip unrelated modules.

| Command from the repository root | Use |
|---|---|
| `python3 -B -m lab discover` | Inspect the **current** machine. Keep this output private. |
| `python3 -B -m lab plan --profile single` | Editor and inference on the same machine |
| `python3 -B -m lab plan --profile server` | Dedicated inference host |
| `python3 -B -m lab plan --profile client` | Use an existing inference endpoint without downloading weights |
| `python3 -B -m lab recommend --profile server --role agent --context 32000` | Rank eligible profiles for a coding agent and show memory margins |
| `python3 -B -m lab catalog` | Inspect known model profiles without probing hardware |

On Windows use `py -3` in place of `python3`. For two machines run server discovery on the server and client discovery on the workstation. Nothing here starts a service, contacts a provider, sends telemetry or writes an inventory. The commands use local system utilities on the current PATH. Hardware and software details may still identify a system.

## Turn goals into a shortlist

Run `python3 -B -m lab.choose` to discuss workload priorities before
[comparing engines, models and quantizations](selection.md). Compare on the
inference host. A client-only machine can skip this step.
Ask which services already work, including remote and containerized engines.
Start with `--inspect --no-bundled` on the approved host. Discuss missing
profiles and whether the owner wants research or offline examples.

Ask how much input the user needs, including tool results, and whether memory or a longer context matters more. Use the [recommendation guide](recommendations.md) to compare models. Discuss what the host can support, where a smaller input could help and which checks remain. An empty shortlist means the catalog lacks a confirmed match for this request. Preserve existing services while investigating alternatives.

## Read the result

- **candidate** means the declared checks matched. Confirm available memory, GPU selection, drivers, runtime libraries, model license, free ports and required tools manually. The planner compares total device memory, while the reference service waits for enough free memory.
- **inspect** means evidence is missing. An empty GPU list can mean missing utilities. Check the driver before drawing conclusions.
- **incompatible** lists failed rules. A different GPU or OS may be a good fit for another engine. Skip the pinned installer and discuss an existing endpoint, another reviewed profile, or a separate experiment.
- **research** means a simulated or planned profile has no established deployment path. A catalog entry alone never installs an engine.

The current installer targets the [reference Linux server](reference-deployment.md#quick-start). Use the [portable client guide](platforms.md) for native Windows, macOS and Linux checks. Run `python3 -m lab doctor` for local diagnostics. Review `python3 -m lab doctor --export` privately before sharing. Linux falls back to DRM vendor detection if NVIDIA discovery fails. Shared memory is never counted as dedicated VRAM. Mixed GPU systems need manual review.

## Agree on the smallest deployment

1. Describe the selected machine roles, modules, downloads, disk requirements, network exposure and costs. For existing installations, check the live service names, key **locations**, endpoint and model list. Avoid reinstalling working components.
2. Get approval for the proposed changes. Save private backups and a rollback procedure. Follow only the selected [server](reference-deployment.md#quick-start), [client](clients.md), [network](networking.md) or [experiment](recovery.md) path. Never automatically download the reference weights after discovery.
3. Verify authenticated discovery, then a small inference request when allowed. Test chat, coding tools and each chosen integration separately. Document actual results, unknowns, recovery and next steps outside the checkout. [Operations](operations.md) covers removal.

## Add a model

Copy [the catalog](../configs/catalog.json) to a private file. Add a unique provider/model ID, engine, roles, context, review checklist, evidence status and explicit requirements. Use `experimental` for a candidate awaiting hardware validation. Use `reference` only with a documented test record. Specify OS, architecture and compute capability as lists, memory and disk thresholds as positive MiB integers, vendor as text and AVX2 as true when required. Omit unnecessary rules. Include a CPU or RAM requirement for a CPU-only candidate.

Run `python3 -B -m lab catalog --catalog PATH`, then `python3 -B -m lab plan --catalog PATH --role coding`. Verify upstream requirements independently. Pin the candidate in a separate adapter and test it before proposing any switch. The original Basalt asset lock and benchmark queue remain independent.

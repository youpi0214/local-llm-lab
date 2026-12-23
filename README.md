<div align="center">

# Local LLM Lab

**Run a local language model for chat or coding on the hardware you have.**

Local LLM Lab helps you check hardware, compare models and inference engines,
connect a client and verify a real reply. Start fresh or keep a setup that works.

[![Latest release](https://img.shields.io/github/v/release/youpi0214/local-llm-lab)](https://github.com/youpi0214/local-llm-lab/releases)
[![Tests on main](https://github.com/youpi0214/local-llm-lab/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/youpi0214/local-llm-lab/actions/workflows/tests.yml)

[1.x guide](docs/stable.md) · [Get started](#start-with-your-own-agent) · [Compatibility](#what-can-my-machine-run) · [Guides](#more-guides) · [Benchmarks](docs/benchmark-modes.md) · [Update](docs/updates.md) · [Contribute](CONTRIBUTING.md)

</div>

## Find your starting point

| I want to… | Start here |
|---|---|
| Set up my first model | [Use my agent](#start-with-your-own-agent) or [follow the manual guide](docs/onboarding.md) |
| See what fits my computer | [Compare hardware and models](#what-can-my-machine-run) |
| Use a model I already run | [Connect an interface and verify away access](docs/completion.md) |
| Maintain an installation | [Review updates and recovery](#updates-and-maintenance) |

For planning and offline examples you need Python 3.12 or newer. On Windows
use `py -3` in place of `python3`. The automated inference installer targets
the [reference Linux server](docs/reference-deployment.md#quick-start).
The planner supports other hardware and existing engines.

## Start with your own agent

Use one computer or connect a workstation to an existing inference server.
Your coding agent can guide you through the choices. You can also follow the
[manual setup guide](docs/onboarding.md) with Python 3.12 or newer.

```sh
git clone https://github.com/youpi0214/local-llm-lab.git
cd local-llm-lab
```

The commands above follow development on main. For a repeatable setup,
choose a [published tag](docs/stable.md#first-ten-minutes). The
[support matrix](docs/stable.md#supported-platforms-and-evidence) separates
physical tests, native CI and simulated hardware.

Open the folder in your coding agent. Check its data-sharing settings before
giving it access to private files. Then paste this prompt.

```text
Read AGENTS.md and guide me through Local LLM Lab. Ask one question at a
time. Start with what I want to do and what already works. Use python3 -B -m lab.start
as a guide, skip questions I’ve answered and offer a simulation if useful.

Preserve my setup. Ask before inspecting hardware, sharing data or making
changes. Compare options using evidence for my hardware and workload.
Show a reversible plan and get approval before downloads, configuration,
network changes, service actions or benchmarks.

Stay with me until my model answers a real request, I can use it through
my chosen interface, and I can reach it securely away from home. I can
decline the interface or away access separately. Verify each accepted
step, offer relevant tools and keep unresolved checks open.

Use lab.workflow to save progress privately outside Git with my consent.
Answer side questions, then return to
the next unfinished step. Respect corrections, pauses and cancellations.
After compaction, lost context or handoff, reread AGENTS.md and check the
private workflow status. Reconcile my goal and current requirements with
verified progress before continuing. Never assume past permission.
```

### Try installation and recovery offline

```sh
python3 -B -m lab --version
python3 -B -m lab.rehearse
```

The rehearsal installs the OpenCode module in a disposable home, restores
the original files, then adopts and restores a simulated legacy setup.
Look for `"status": "ok"`. Your own profile stays untouched.
[Install, migrate or recover a real client](docs/stable.md#choose-a-real-path).

### Try it without a GPU

Run this from the repository root with Python 3.12+. It reads a fictional
machine profile without probing your computer or downloading weights.

```sh
python3 -B -m lab recommend --simulate examples/hardware/low-vram.json
```

The JSON report marks the result as simulated. Look under `not_recommended`.
The example GPU has 8,192 MiB of VRAM. The bundled profile requires 12,000 MiB.
Try `examples/hardware/reference.json` to see a candidate instead.

### Which tools does my agent need?

Start with [the tool planner](docs/agent-tools.md). It checks what you already use
and suggests what to verify, discuss or hold based on your workload and privacy needs.

```sh
python3 -B -m lab.tooling --simulate examples/hardware/cpu-only.json --workload coding
```

## What can my machine run?

Use the [engine and model comparison](docs/selection.md) to explore
what you already run and alternatives suited to your workload. You can
supply your own profiles and skip the bundled examples entirely.
Start with an offline example.

```sh
python3 -B -m lab.choose --simulate examples/hardware/low-vram.json --priority memory
```

For specialized builds, see [accelerator screening](docs/selection.md) and
[engine research](docs/engine-evidence.md). These are candidates for review.

The deployment catalog ships one profile, **Basalt with Qwen4-35B-A3B**.
An empty shortlist means the catalog has no verified match for your request.
Other models may still fit. [See how recommendations work](docs/recommendations.md).

| Evidence | Hardware or platform | What was checked |
|---|---|---|
| Live deployment | Linux x86-64, NVIDIA Blackwell sm_120 | Inference, clients and benchmark replay on the reference system |
| Upstream claims | NVIDIA Ada and AMD RDNA 4 | Basalt-Ada and Caldera compatibility screening only |
| Simulated hardware | Low VRAM, AMD, Apple silicon, CPU-only and reference fixtures | Planner decisions only |
| [Native client CI](docs/platforms.md) | Ubuntu, Windows and macOS | Discovery, install, terminal and ACP with synthetic replies, rollback |

To see which profiles have runnable adapters, use `python3 -B -m lab adapters`.
This checks the installed code without contacting a provider.
[Try a model and engine in memory](docs/adapters.md#copyable-demo).

## How it works

```mermaid
flowchart TD
    A[Choose a workload] --> B{Where should inference run?}
    B -->|Existing server| C[Verify endpoint and access]
    B -->|New host| D[Discover hardware and compare profiles]
    D -->|Candidate| E[Review and approve installation]
    D -->|No match| F[Revisit workload or add a profile]
    E --> C
    C --> G[OpenCode or Open WebUI]
    G --> H[Local inference]
```

Already have two shortlisted models running locally? [Compare them on your own tasks](docs/comparisons.md) with a bounded preview and a private report.

## Choose a benchmark

Preview the options on the Linux inference host. This command creates no campaign.

```sh
python3 -B orchestrator/campaign.py preview
```

**Quick** checks a patch choice and tool call on your running server.
**Standard** compares four configurations. **Comprehensive** adds two
long-context checks. **Skip** leaves the system alone. The larger modes need
a reserved GPU. [Choose a mode and read your private reports](docs/benchmark-modes.md).

### Read a sample report

In this **simulated** comparison, the fastest setup returns the wrong patch.
The report selects the fastest one that passes every check.
[View the Markdown report](examples/reports/standard.md) or open
[the HTML charts](examples/reports/standard.html) locally after cloning.
Both examples use fictional data. [Reproduce the demo](docs/benchmark-modes.md#offline-report-demo).

## More guides

| You are | Go to |
|---|---|
| New to local AI | [Guided setup](docs/onboarding.md) |
| Finishing an installation with evidence | [Guided completion](docs/completion.md) |
| Reproducing the reference server | [Quick start](docs/reference-deployment.md#quick-start) |
| Connecting a workstation | [Clients](docs/clients.md) · [Networking](docs/networking.md) |
| Running a benchmark campaign | [Checkpointed campaign](docs/reference-deployment.md#checkpointed-campaign) · [Recovery](docs/recovery.md) |
| Maintaining the server | [Operations](docs/operations.md) · [Private search](docs/search.md) |
| Adopting a linked Basalt service | [Preview, verify and roll back](docs/deployments.md#adopt-a-linked-basalt-service) |
| Reusing a running installation | [Deployment manager](docs/deployments.md) |
| Keeping coding local with optional advice | [OpenCode routing](modules/opencode/README.md) |
| Evaluating results and routing | [Offline controls and live exercises](docs/evaluations.md) |
| Migrating an adopted runtime | [Audit, stage, activate and recover](docs/runtime-separation.md) |
| Connecting another model or engine | [Adapter API v1](docs/adapters.md) |
| Adding hardware or model profiles | [Contributing](CONTRIBUTING.md) |

## Updates and maintenance

Already installed? Follow the [release update guide](docs/updates.md) to
compare versions and preview changes while keeping your current setup.
From v0.10.0, `python3 -B -m lab.update review` checks the latest release
on GitHub. You can stage a separate toolkit folder or upgrade a compatible
managed OpenCode client. Automatic patch installation is opt-in.

Ask your agent to review updates and wait for your approval, or run
`python3 -B -m lab.update review` yourself. For startup notices, launch
OpenCode with `python3 -B -m lab.maintenance opencode`. Other clients can
run `python3 -B -m lab.maintenance launch` manually. It never installs anything, and
`python3 -B -m lab.maintenance inventory` reviews your checkout, managed
client and recorded services offline. See [startup notices](docs/updates.md#startup-notices)
for the cadence, locks and offline rules. Both maintenance paths are side by
side in the [update guide](docs/updates.md#agent-or-manual-maintenance):

| Step | Agent path | Manual path |
|---|---|---|
| Approve | Review the evidence, then confirm the exact version | Run `python3 -B -m lab.update review VERSION` and read the notes |
| Backup | Keep private transaction backups and the old checkout | Preserve the same folders yourself |
| Verify | Report status and reload results back to you | Run `python3 -B -m lab.deploy status` and `opencode reload` |
| Roll back | Propose with evidence, then wait for approval | Run `python3 -B -m lab.update rollback` |
| Unsupported | Stop and report the blocker | Follow the release notes or a manual migration |

## Reference deployment

A dedicated tower serves one model to OpenCode on a laptop and Open WebUI in
a browser. The [architecture guide](docs/architecture.md) shows the network layout.

| Historical synthetic coding tasks | Results across two runs |
|---|---|
| Uncached input per request | 232,000 tokens |
| Time to first token with the model loaded | 12.9–13.0 seconds |
| Generation speed | 316–386 tokens per second |

The earlier screening run compared four settings on one shorter task.

![Historical Basalt screen. NVFP4 and DFlash 2 reached 346.03 tokens per second and 6.78 seconds to first token.](docs/assets/basalt-screen.svg)

These measurements describe one system. See the [full comparison](benchmarks/README.md)
for test conditions and failures.

<details>
<summary>Reproduce the original setup</summary>

- <a name="reference-hardware"></a>[Reference hardware](docs/reference-deployment.md#reference-hardware)
- <a name="how-the-model-fits"></a>[How the model fits](docs/reference-deployment.md#how-the-model-fits)
- <a name="results-at-a-glance"></a>[Results at a glance](docs/reference-deployment.md#results-at-a-glance)
- <a name="quick-start"></a>[Quick start](docs/reference-deployment.md#quick-start)
- <a name="choose-your-temperature"></a>[Choose your temperature](docs/reference-deployment.md#choose-your-temperature)
- <a name="checkpointed-campaign"></a>[Checkpointed campaign](docs/reference-deployment.md#checkpointed-campaign)
- <a name="reproduce-the-benchmark"></a>[Reproduce the benchmark](docs/reference-deployment.md#reproduce-the-benchmark)
- <a name="scope-and-attribution"></a>[Scope and attribution](docs/reference-deployment.md#scope-and-attribution)

</details>

## Common questions

**Can I keep my existing setup?** Yes. Start with the [deployment preview](docs/deployments.md)
and review any differences before applying changes.

**Does the planner send data to a provider?** Discovery and planning run locally.
Your coding agent and optional external consultations have their own data-sharing
settings. Review [OpenCode routing](modules/opencode/README.md) before enabling advice.

**Can I contribute another model?** Yes. Follow the [profile checklist](CONTRIBUTING.md)
and include test cases for unsupported and unknown hardware. Check the
[upstream terms](docs/reference-deployment.md#scope-and-attribution) before redistributing assets.

[Release history](CHANGELOG.md) · [Back to top](#local-llm-lab)

# Local LLM Lab

Use your own coding agent to discover your hardware, select a deployment and validate local AI for coding and chat. You can start with a single computer or connect a workstation to an existing server.

**[Start with guided setup](docs/onboarding.md)** or paste this into your agent in the repository root.

> Read AGENTS.md, inspect my hardware and existing environment, discuss my requirements with me, and help me build my own local-first AI development infrastructure.

For a read-only first look run `python3 -B -m lab discover` and `python3 -B -m lab plan`. No GPU or model download is required for these commands.

## Pick a module

| Goal | Guide |
|---|---|
| Rank models by workload, context and memory | [Hardware recommendations](docs/recommendations.md) |
| Choose a client, single computer or dedicated server | [Discovery and model catalog](docs/onboarding.md) |
| Adopt a linked Basalt user service without restarting inference | [Preview, verify and roll back](docs/deployments.md#adopt-a-linked-basalt-service) |
| Reuse a running installation and detect drift | [Deployment manager and support matrix](docs/deployments.md) |
| Keep coding local with optional specialist advice | [OpenCode routing](modules/opencode/README.md) |
| Evaluate coding results and specialist routing | [Offline controls and live exercises](docs/evaluations.md) |
| Move an adopted Basalt runtime out of a legacy workspace | [Audit, stage, activate and recover](docs/runtime-separation.md) |
| Add and verify a different hardware or model profile | [Contributing](CONTRIBUTING.md) |

## Reference deployment

See [tower and laptop architecture](docs/architecture.md) for networking, startup and verification. The following figures describe the original experiment.

A self-hosted [Basalt](https://github.com/jesdga95/basalt/tree/v0.10.0) setup for coding and everyday chat. One Qwen4-35B-A3B model serves OpenCode and Open WebUI through an authenticated, OpenAI-compatible API. The server can run without a desktop session.

**232,000 uncached input tokens** · **12.9–13.0 s to first token** · **316–386 generated tokens/s** across two synthetic coding tasks with the model loaded.

[Quick start](#quick-start) · [Benchmark results](benchmarks/README.md) · [Original benchmark prompt](prompts/long-context-inference-benchmark.md) · [Clients and remote access](docs/clients.md) · [Operations](docs/operations.md)

## Choose a path

| Goal | Start here |
|---|---|
| Reproduce the deployed server | [Quick start](#quick-start) installs the selected Basalt profile. No tuning campaign is required. |
| Tune Basalt on another machine | [Checkpointed campaign](#checkpointed-campaign) screens four profiles at 128K and tests the fastest passing one on two 232K cases. |
| Repeat the wider three-engine experiment with an agent | [Agent instructions](AGENTS.md) and the [original prompt](prompts/long-context-inference-benchmark.md). SmallTide and Strata need local adapters. |

## Choose your temperature

Both paths let you choose how much the model varies its answers. You can also ask your agent, “I mainly use this model for ___. Which temperature would you recommend and why?”

| Goal | Starting point | Trade-off |
|---|---|---|
| Reproduce the original coding setup or compare benchmark runs | `0` | Picks the most likely next token. Repeated attempts can follow the same wrong path. |
| Use Qwen4 in thinking mode for coding, debugging or chat | `1.0` | Samples among likely tokens. Retries can explore different solutions and results can vary. |

[Qwen’s model card](https://huggingface.co/Qwen/Qwen4-35B-A3B#best-practices) recommends `1.0` with `top_p=0.95` and `top_k=20` for thinking mode. Check the model card again if you change models or disable thinking. The published benchmarks used `0`. They do not establish which value solves more coding tasks.

- **Reproduction** — Keep the service default of `0` for the original profile or [set your preference](#2-start-the-service) before starting it.
- **Experiment** — The bundled replay explicitly sends `0` regardless of the service default. Compare candidate temperatures separately on the same real tasks across several attempts. For coding, compare passing tests and successful tool calls before speed. Use your preferred value when deploying the winner.

## Experiment files

| Location | Purpose |
|---|---|
| [Templates](templates/) | Blank forms for hardware, research, selections, planning and decisions |
| [Reference archive](archive/reference-experiment/) | Sanitized notes, software versions and all 17 historical benchmark runs |
| `~/.local/state/ai-campaign/` | Your private notes, job plan, checkpoints and measurements |

Reproduction uses the pinned files in `configs/`. The experiment worker reads its own private state. Neither path uses the reference archive to decide what has already run.

## Reference hardware

This is the machine used for the measurements. The figures describe one tested configuration. Minimum hardware and performance on other systems have not been established.

| Component | Test system |
|---|---|
| GPU | 1 × NVIDIA GeForce RTX 5070 Ti, 16 GB |
| CPU | Intel Core i5-12600KF, 10 cores / 16 threads |
| Board | ASUS TUF Gaming H670-PRO WiFi D4 |
| Memory | 32 GB DDR4 |
| Storage | 2 TB T-FORCE NVMe SSD |
| OS | Omarchy on Arch Linux, Linux 7.3.10 |
| NVIDIA driver | 620.85.02 |

## How the model fits

Basalt keeps expert weights in host memory, caches experts on the GPU and reads a 10.73 GiB n-gram table from NVMe. The expert cache changes with the workload. During the two 232K cases, sampled system-wide peaks reached **14.91 GiB VRAM** and **27.13 GiB RAM**.

| Setting | Deployed profile |
|---|---|
| [Model pack](https://huggingface.co/jesdga/Qwen4-35B-A3B-Basalt) | Qwen4-35B-A3B-NVFP4.basalt · 32.02 GiB |
| Weight formats | Calibrated NVFP4 experts, INT8 dense projections and output head, FP8 hyper-connections, IQ4_NL n-gram table |
| KV cache | NVFP4, dynamic allocation |
| Context | 262,144 tokens including output and tools |
| Speculative decoding | DFlash 2, verification window 8 |
| Reasoning and sampling | High reasoning effort, temperature 0 by default |
| Storage and vision | Direct SSD lookup, dynamic image encoding |
| Scheduling | One active generation, additional requests queue |
| Startup | Load on first inference, unload after 10 idle minutes |

## Results at a glance

| Input | Output incl. reasoning | First token | Prefill tok/s | Stream decode tok/s | Task checks |
|---|---:|---:|---:|---:|---|
| 128,000 | 553 | 6.78 s | 19,226 | 346.03 | Pass |
| 232,000 A | 962 | 12.96 s | 18,160 | 316.46 | Pass |
| 232,000 B | 1,428 | 12.93 s | 18,175 | 385.54 | Pass |

Each case used one stream and zero cached prompt tokens. Cold model loading took another 11–33 seconds. Tests involved constrained patch selection in synthetic repositories. They predate dynamic vision and Open WebUI. The [full comparison](benchmarks/README.md) includes alternative cache formats, draft models, SmallTide, Strata, and the failed case.

## Quick start

Run these commands from the repository root as a regular user on a compatible **Linux x86-64** system. The pinned Basalt release targets NVIDIA Blackwell sm_120. Check [upstream platform support](https://github.com/jesdga95/basalt/blob/v0.10.0/docs/platforms.md) before downloading.

- Use Python 3.12–3.14, curl, [uv](https://docs.astral.sh/uv/), systemd user services and an AVX2-capable CPU.
- Make CUDA 13 runtime libraries and cuBLAS available to the system loader. The release specifies an R580 or later driver, glibc 2.38 and GLIBCXX_3.4.32.
- Allow about 40 GiB of free space for the engine, model and environment. Open WebUI uses additional storage.
- Check that port 18730 is free. This profile waits for 12,000 MiB of free VRAM before loading. The threshold is configurable in the [service file](services/basalt-local.service).

### 1. Prepare the runtime

```bash
python3 scripts/setup.py
```

The installer downloads the pinned archive and weights, verifies [SHA-256 digests](configs/assets.json), prepares the upstream Python environment and creates a random API key. All runtime files go under `~/.local/share/basalt-local/`. Existing keys and generated model configurations are preserved. Only run this on a machine where you want to install the server.

### 2. Start the service

Skip this first block for the reference temperature of `0` on a fresh install. To choose another value, replace `1.0` below with your preferred nonnegative number. This command replaces your local temperature setting.

```bash
mkdir -p ~/.config/basalt-local
echo 'BASALT_TEMPERATURE=1.0' > ~/.config/basalt-local/sampling.env
```

Install the service unit below. If upgrading an existing installation, reinstall the unit once to enable this setting.

```bash
install -Dm644 services/basalt-local.service ~/.config/systemd/user/basalt-local.service
systemctl --user daemon-reload
systemctl --user enable --now basalt-local.service
systemctl --user status basalt-local.service --no-pager
```

If the service was already running, wait for requests to finish and run `systemctl --user restart basalt-local.service`. For later changes, edit the file and restart. Set the value to `0` to restore the reference profile.

### 3. Check the API

```bash
python3 scripts/check.py
python3 scripts/check.py --chat
```

The first check verifies access controls and model discovery and prints the server temperature. A temperature sent by OpenCode, Open WebUI or another client takes precedence. Omit it in the client to inherit the server setting. The second loads the model and checks reasoning, streaming and tool calls. Allow time for the service to start.

| Interface | Value |
|---|---|
| Dashboard | [http://127.0.0.1:18730/](http://127.0.0.1:18730/) |
| API base | `http://127.0.0.1:18730/v1` |
| Model ID | `qwen4` |
| Private API key file | `~/.local/share/basalt-local/api.key` |

The server listens on loopback. Follow the [client guide](docs/clients.md) for optional private HTTPS, Open WebUI and OpenCode. See [operations](docs/operations.md) for headless startup, troubleshooting and removal.

## Checkpointed campaign

**Returning to an existing run?** Start with `python3 orchestrator/campaign.py status`. A healthy worker can finish without an agent or open terminal. If it stopped, resume it after checking the reason. A restarted worker verifies saved results and reruns only incomplete or invalidated jobs.

For a new study, optionally run `python3 orchestrator/campaign.py prepare` before research. Fill in the working copies of the five templates with your own observations or follow the [agent guide](AGENTS.md). This command starts no jobs. The `init` command also creates any missing forms and preserves your edits.

For a new Basalt run, complete step 1 of the quick start. Reserve the GPU for testing. The campaign starts its own temporary servers. Leave the regular inference service stopped or idle with the weights unloaded, and keep clients from starting new work during the experiment.

Run from a trusted checkout that will stay at the same path. The following commands initialize the local plan, register the systemd user service and begin the benchmark.

```bash
python3 orchestrator/campaign.py init
ln -sT "$PWD" ~/.local/state/ai-campaign/source
install -Dm644 services/ai-campaign.service ~/.config/systemd/user/ai-campaign.service
systemctl --user daemon-reload
python3 orchestrator/campaign.py start
```

| Action | Command |
|---|---|
| Inspect current state and lock | `python3 orchestrator/campaign.py status` |
| Finish current job, then pause | `python3 orchestrator/campaign.py pause` |
| Interrupt current job | `python3 orchestrator/campaign.py stop` |
| Revalidate and continue | `python3 orchestrator/campaign.py resume` |
| Authorize a failed infrastructure job to run again | `python3 orchestrator/campaign.py retry-failed JOB_ID_PREFIX`, then `resume` |
| View the local report | `python3 orchestrator/campaign.py report` |

Use `start --foreground` or `resume --foreground` without systemd. See [recovery and agent handoff](docs/recovery.md) for reboot persistence, offline tests and custom plans. Checkpoints cover individual jobs. Interrupted model generations restart from the beginning of that case.

## Reproduce the benchmark

The [original prompt](prompts/long-context-inference-benchmark.md) describes the wider three-engine experiment. Read it before giving it to an agent. It calls for system inspection, downloads, service management and extended GPU workloads. The installer does not execute it.

Run these offline checks without a model or GPU.

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/replay.py 0 --dry-run
```

For one request against an existing local service, the [replay guide](benchmarks/README.md) explains how to run the synthetic Basalt cases. The repository includes selected measurements from 17 runs. It excludes weights, binaries, credentials, chat history, personal usage counters, raw event streams and host inventories.

## Scope and attribution

Independent deployment and benchmark project. Basalt, Qwen, Open WebUI and the comparison engines are separate projects with their own licenses. Review the terms for the [model](https://huggingface.co/Qwen/Qwen4-35B-A3B), [pack](https://huggingface.co/jesdga/Qwen4-35B-A3B-Basalt) and software before use or redistribution.

See [Private web search](docs/search.md) to connect Open WebUI and OpenCode to one SearXNG instance.

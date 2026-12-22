# Benchmark modes

Choose the smallest test that answers your question. Use Linux with Python
3.12+ on the inference host. Run commands from a trusted checkout that stays
at the same path. A plan can execute local code. Inspect it before starting.
Start with `python3 -B orchestrator/campaign.py preview`.

To compare existing shortlisted models independently of the reference campaign, use the [comparison guide](comparisons.md).

## Modes

| Mode | What it does |
|---|---|
| `skip` | Do not create a campaign or contact a model. |
| `quick` | One small patch-selection tool call on the running local Qwen4 service. |
| `standard` | Reserve the GPU for four sequential cold 128K configuration screens. |
| `comprehensive` | Standard plus two 232K checks on the fastest passing screen. |

Use `python3 -B orchestrator/campaign.py init --mode skip` to return a
no-op summary. Skip leaves an existing campaign alone. Preview and skip
create no workspace and contact no provider. To inspect one preset, use
`python3 -B orchestrator/campaign.py preview --mode standard`.

## Check for earlier work

If `~/.local/state/ai-campaign/` exists, check
`python3 orchestrator/campaign.py status` before doing anything else.
Leave a running worker alone. Resume an existing plan after checking the
reason for any interruption. To change modes follow the
[archive procedure](recovery.md) first. A resume verifies saved results and
only reruns missing or invalidated work. Start a new campaign for a fresh
Quick measurement after changing your server.

## Initialize and start

On a fresh workspace choose one mode. Replace `quick` below only after
checking the requirements. Initialization writes a plan. Review it before
running the last command. Bare `init` retains the original six-job workflow
without the new comparison exports.

```bash
python3 orchestrator/campaign.py prepare             # optional: seed five private notes
python3 orchestrator/campaign.py init --mode quick   # write plan.json, JOBS.md, STATE.json
python3 orchestrator/campaign.py start --foreground  # run the worker in this terminal
```

`prepare` only creates missing notes. `start` without `--foreground` starts the
systemd user service `ai-campaign.service` if [installed](reference-deployment.md#checkpointed-campaign).

To continue after a pause, stop, crash or reboot:

```bash
python3 orchestrator/campaign.py status  # state, worker lock, per-job outcomes
python3 orchestrator/campaign.py resume --foreground  # clear pause/stop flags and run again
```

Use `pause` to finish the active job or `stop` to interrupt it. See
[recovery](recovery.md) for manual retries and exit codes.

## Safe with an existing deployment

`quick` adds a small inference request and can load an idle model.
It reads `key_file` from `~/.config/local-llm-lab/server.json` if present.
Otherwise it uses `~/.local/share/basalt-local/api.key`. Only an owner-private
key file is accepted. Quick sends one synthetic coding request to
`127.0.0.1:18730` and checks that the model makes exactly one well-formed
`submit_patch` call with the right answer. It changes no deployment settings.

`standard` and `comprehensive` launch their own temporary servers against the
pinned runtime in `~/.local/share/basalt-local/`. Reserve the GPU: leave the
regular inference service stopped or idle with weights unloaded, and keep
clients from starting new work. Do not run these modes on an active GPU, and
never tune a live service in place.

## Requirements

| Mode | Needs |
|---|---|
| `quick` | Running local Basalt service (`qwen4` on port 18730) and its API key file |
| `standard` / `comprehensive` | Pinned Basalt runtime and weights, reserved GPU, Python 3.12+ |

Both cold modes require 12000 MiB VRAM and 17500 MiB RAM per job. The worker
checks free memory before launch and blocks GPU jobs when evidence is missing.

## Reports

The scheduler writes `report.md` plus, for built-in modes, `comparison.md` and
`comparison.html` in the same private folder. Open the HTML file locally or read the Markdown.
Ordinary custom plans keep their existing `report.md`.

- **Measured vs unknown.** Reports contain validated scheduler metrics only.
  `unknown` marks a metric that was not measured, absent or invalid; it is
  never zero. No planner estimates are included.
- **Peak sampling.** A background sampler records host RAM and GPU 0 VRAM
  every second during each guarded attempt and seals the peaks into the
  validated result. Sampling is system-wide and can miss short spikes.
  Standard and comprehensive reports show peak RAM/VRAM columns and charts;
  quick reports tool checks, elapsed time and input tokens only.
- **Stability attempts.** Each job identity gets at most two automatic
  attempts in total for transient errors, timeouts, stalls or interruptions;
  out-of-memory triggers a memory-recovery check before declared fallbacks.
  `retry-failed` authorizes one manual retry without deleting records. The
  Stability section reports attempt and pass counts only — no rates.

Standard compares INT8 and NVFP4 with DFlash 2 and MTP on a 128,000-token
synthetic patch-selection task. Comprehensive runs two 232,000-token tasks
on the fastest passing screen. The worker never applies the result to your
deployment. Review tool formatting, patch choices and completion alongside speed.
A single pass provides limited evidence about repeatability or real project quality.

## Privacy

Reports are private and offline: `comparison.html` embeds its CSS, runs no
scripts and loads no remote resources. Keep state and raw results out of Git.

## Offline report demo

Run from the repository root. Both commands use fixed synthetic inputs.
They read no campaign files and contact no services.

```sh
python3 -B examples/report_demo.py
python3 -B examples/report_demo.py --format html
```

The [sample Markdown](../examples/reports/standard.md) and
[standalone HTML](../examples/reports/standard.html) show the same decision.
A valid tool call can still select a wrong patch. The 160 tokens/s fixture
fails the answer check, leaving the 140 tokens/s configuration first.
Unknown timings stay blank or marked unknown.

## See also

- [Recovery and handoff](recovery.md)
- [Reference deployment](reference-deployment.md) — campaign walkthrough and reference hardware

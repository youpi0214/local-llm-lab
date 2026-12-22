# Choosing options without installing

`python3 -B -m lab.choose` compares engine, model, quantization and backend
options for one workload. It is read-only. It never installs, starts or
modifies anything, and a shortlist is never permission to deploy.

## Questions first

Run the command with no flags to see what it needs to know.

```sh
python3 -B -m lab.choose
```

The JSON reply lists the guiding questions and points here. Answer them with
flags, then run again.

## Goals and flags

- `--inspect` probes this inference host. It is mutually exclusive with
  `--simulate`.
- `--simulate PATH` uses a hardware fixture instead of probing.
- `--role` picks the workload. Choices are `coding`, `chat` and `agent`.
  The default is `coding`.
- `--priority` picks the ranking goal. Choices are `balanced` (default),
  `quality`, `speed`, `latency` and `memory`.
- `--backend` restricts the comparison to one backend. The other backends of
  every profile are excluded with a `backend` conflict.
- `--context` is the input tokens per request. The default is 16384.
- `--concurrency` is the number of simultaneous sessions. The default is 1.
- `--privacy` is `local` (default) or `allow-external`.
- `--budget-usd` is the API cost allowed per request. The default is 0.
- `--min-quality`, `--min-speed`, `--max-latency-ms` and `--max-watts` are
  optional task limits.
- `--catalog` points at an alternative selection catalog. The default is
  `configs/selection.json`.
- `--evidence` adds private observations for this workload.

Malformed goals, catalogs, fixtures or evidence abort with a usage error that
points back to this guide. Nothing partial is printed.

## Reproducible demo

The bundled fixtures describe synthetic machines. The demo evidence is
marked `synthetic` and is accepted only with `--simulate`. The workload keys
in the evidence file must match the goals exactly.

```sh
python3 -B -m lab.choose --simulate examples/hardware/cpu-only.json --role chat --evidence examples/selection/demo.json
python3 -B -m lab.choose --simulate examples/hardware/cpu-only.json --role chat --evidence examples/selection/demo.json --priority quality
```

The reply reports `simulated: true` and `synthetic_evidence: true`. It also
reports `leaders`, a `next_step` and a `memory_basis` note. Each shortlist row
carries `rank`, `score`, `rationale` and `confidence`. Excluded rows list
their `conflicts` and `unknown` fields.

With these fictional numbers the 4B Q4_K_M leads on balance and the 8B
Q4_K_M leads on quality. Replace cpu-only.json with reference.json and
additional GPU options lack observations. The candidates then tie.
This demo illustrates the scoring policy. It is not a model benchmark.

For a real comparison run on the inference host after approval.

```sh
python3 -B -m lab.choose --inspect --role coding --context 8192 --priority memory
```

The `memory` priority is the exception. It always ranks by estimated
footprint, smallest first, with or without evidence.

## How this differs from lab recommend

`lab recommend` (see [recommendations](recommendations.md)) ranks the
deployment catalog for one machine. It is hardware-first. It compares
declared minimums and historical working-set samples, and it uses machine
profiles.

`lab.choose` is workload-first. It compares engine, model, quantization and
backend combinations against the selection catalog. It adds context size,
concurrency, privacy, budget and task limits, and it folds in private task
evidence. These are planning tools. Only the existing Basalt profile has a deployment path here.

The two catalogs stay separate. The selection catalog never changes the
deployment catalog, and the deployment manager never reads it.

## Capacity assumptions

Every request reserves 4096 output tokens on top of `--context`. The
total reserved token count is `(context + 4096) * concurrency`.

The estimated footprint is `base_mib` plus the session tokens times `kv_kib`,
rounded up to whole MiB. The result is reported as `footprint_mib`.

For the `cuda` and `vulkan` backends, weights and KV cache must fit on GPU 0.
The required VRAM is the larger of the declared `vram_mib` and the footprint.
System RAM then needs 8192 MiB or the declared amount, whichever is larger.

CPU and Metal reserve the footprint plus 4096 MiB of system memory, or
the profile minimum if larger. For GGUF and MLX profiles the base is the
pinned artifact size rounded up to MiB plus 1024 MiB for runtime overhead.
The KV allowances of 32, 64 and 160 KiB per token are conservative planning
inputs for the 1.5B Coder, 7B Coder and Qwen3 profiles respectively. Actual
cache format, batch size, driver allocation and buffer reuse can change fit.
The disk allowance includes 2048 MiB beyond the artifact.

The hybrid Basalt profile uses [recorded system-wide peaks](reference-deployment.md)
instead of estimating GPU offload. It requires 27777 MiB of RAM plus 2048 MiB
of margin and 15269 MiB of dedicated VRAM. Its footprint adds the two peaks
for comparison only. These are different memory pools. Beyond 232000 input
tokens it requires new measurements. Its kv_kib is zero because the
measurements already include cache. A separate peak_source and peak_input
are required for hybrid profiles.

Screening uses GPU 0 only. Memory is never added across GPUs. Capacity rules
are inclusive minimums, and free memory under load can be lower than the
totals. The report always says the capacity is an estimate.

## Start with the existing setup

After the interview, ask the owner for permission to inspect the inference host.

```sh
python3 -B -m lab.choose --inspect --no-bundled
```

This skips the bundled profiles. Check `inventory` and `unprofiled_engines`
with the owner. An empty list can miss services running outside PATH,
including containers. A detected command or file alone proves neither
compatibility nor performance. Ask about the running configuration too.

For example, substitute an approved directory, executable name and private
schema-1 files in this command. Omit any inputs you do not need.

```sh
python3 -B -m lab.choose --inspect --no-bundled --command my-runner --model-dir MODELS --local-profiles LOCAL.json --research RESEARCH.json
```

- Repeat `--command` to check extra names on PATH. Use `--installed-only`
  to require engine detection. This does not verify model availability.
  Use `--engine NAME` to focus on a specific engine.
- Repeat `--model-dir` only for approved directories. Inventory lists up
  to 100 distinct direct file names ending in .gguf, .safetensors or .basalt.
  It skips file symlinks and reads no weights. Treat names as untrusted,
  potentially sensitive data. Keep the output private.
- Repeat `--local-profiles` for documented local configurations and
  `--research` for agent-prepared alternatives. Both accept the schema
  below. Give each profile a distinct ID across files. Omit `--no-bundled`
  to include offline examples too. Source labels describe provenance only.
  The comparison itself performs no web research or installations.

With two or more eligible local services, offer a [private comparison](comparisons.md) before recommending a change.

## Catalog schema

A catalog is a schema-1 JSON object with a `models` array. Every entry needs the following fields.

- A namespaced `id`, an `engine`, the `model` name and the `quantization`.
- A `source` link and a `license` string.
- Positive integers `base_mib`, `kv_kib` (except hybrid) and `concurrency`.
- A non-empty list of unique `backends`. Presets include `cpu`, `cuda`,
  `vulkan`, `metal` and `hybrid`. For a new backend, specify `memory_pool`
  as `system` or `dedicated` on the profile and include `os` and `arch` in
  `requirements`. Dedicated memory also requires `gpu_vendor`. Use separate
  profiles for different memory pools. Confirm driver support independently.
- The `roles` it serves, its `context` window, `privacy` (`local` or
  `external`) and `api_usd`.
- Explicit hardware `requirements` and `review` notes.

Backend presets add requirements. `cpu` needs Linux or Windows on x86_64 with
AVX2. `cuda` needs Linux or Windows on x86_64 with an NVIDIA GPU. `vulkan`
needs Linux or Windows on x86_64 with an AMD GPU. `metal` needs Darwin on
arm64. `hybrid` adds nothing. Profile requirements must not contradict a
preset.

A `status` of `reference` or `experimental` can become a candidate. A
`status` of `simulated` or `planned` stays research and is never
recommended.

## Evidence schema

Evidence is a private JSON object. Its `role`, `context` and `concurrency`
must match the goals exactly, including types. Its `results` object maps a
catalog id plus backend, such as `llama.cpp/qwen3-4b-q4_k_m/cpu`, to one row.

Include the following fields in each row.

- A `suite` name and a `source` attribution as non-empty strings.
- An `evidence` class of `measured`, `published` or `estimated`.
- A `quality_pct` between 0 and 100.
- Positive `tokens_per_second` and `ttft_ms`.
- An optional positive `watts`.

Use a suite identifier that fixes hardware, engine builds, model revisions,
sampling, cache state and scoring procedure. Only combine measurements
with matching conditions. This tool trusts those labels. Review published
numbers against your hardware before using them. Quality is the percentage
of representative tasks passed. Latency is time to first token in ms,
speed is generated tokens per second, and power is system draw in watts.

Keys must reference profiles in the catalog. Unknown keys abort the run. The
`synthetic` flag is true only for fixture demonstrations.

## Limitations

The footprint estimates capacity. It does not reserve memory. Check available
memory under load before deploying.

Only the `balanced` priority produces a numeric score. It weights quality at
50 percent, speed at 25 percent and inverse latency at 25 percent, each as a
ratio to the best comparable row. The other priorities order by one metric.

Scoring requires every eligible row to report the same suite and one strong
evidence class. `estimated` evidence never supports comparison. Otherwise
rows tie in id order and the report states that no winner exists.

Missing or estimated measurements make a limit unknown. Unknown limits move
a row to `inspect`, never to a pass. A requested power cap requires a wattage observation.

All bundled profiles assume one session. A two-session request needs a
separately reviewed profile. Backend labels express the tested or proposed
scope of the catalog. They do not indicate a detected driver. The
[llama.cpp project](https://github.com/ggml-org/llama.cpp) supports multiple
backends. [MLX LM](https://github.com/ml-explore/mlx-lm) is included for
Apple silicon. Check the pinned model source and its current license before
downloading. A zero API price excludes electricity, hardware and network costs.

The bundled catalog is small and mostly experimental. A shortlist is a
starting point, and every candidate still needs runtime, memory and task
verification.

## Privacy

`--privacy local` is the default and excludes models that call external
services. `allow-external` opts in. `--budget-usd` defaults to 0, so any
model with an API cost is excluded.

`--inspect` runs discovery locally, but hardware details can still identify a
machine. Keep host inventories private and never commit raw discovery output.

Evidence files hold private observations. Keep them outside Git. `lab.choose`
makes no network calls and uploads nothing.

## Agent research

The guide asks whether an agent may research public model cards and engine
documentation. Research is optional and needs explicit owner approval first.

Approved research may read public sources only. Never upload host data,
evidence files, logs or private notes anywhere. Record findings with their
sources in a private file, and label anything unverified. Pass a standalone
file with `--research PATH` after the owner reviews it. Compare licenses, specific engine builds, device support,
context and quantization. Prefer primary sources. Keep untested claims out
of the measured category and review candidates before any live trial.

## Maintenance

Add catalog entries with pinned sources, licenses, quantization and capacity
numbers. Write the capacity assumptions down. Include one unsupported case
and one unknown case. Never bundle weights. See [CONTRIBUTING](../CONTRIBUTING.md).

Keep the demo evidence synthetic and its keys in sync with catalog ids. When
the catalog changes, re-run the demo commands above and confirm the tie or
score behavior still matches this guide.

Maintainers run the offline checks after edits:

```sh
python3 -m unittest discover -s tests -v
```

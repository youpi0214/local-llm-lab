# Long-context benchmark

[Reference machine](../docs/reference-deployment.md#reference-hardware) · [17 measured runs](../archive/reference-experiment/benchmark-results.json) · [Version pins](../archive/reference-experiment/versions.json) · [Original task specification](../prompts/long-context-inference-benchmark.md)

For new measurements, [choose a benchmark mode](../docs/benchmark-modes.md). The tables below describe the original experiment.

## Single-stream results

The first screen used the same uncached 128,000-token Basalt request once per setting. The weight pack stayed fixed. Output lengths varied, so small differences need more runs.

| Basalt variant | KV | Drafter | First token | Decode tok/s | Output tokens |
|---|---|---|---:|---:|---:|
| baseline | INT8 | DFlash 2 | 8.82 s | 242.62 | 642 |
| mtp | INT8 | MTP | 8.01 s | 316.86 | 779 |
| kv4mtp | NVFP4 | MTP | 7.20 s | 340.34 | 915 |
| **kv4** | **NVFP4** | **DFlash 2** | **6.78 s** | **346.03** | **553** |

All four passed the task checks. The selected profile was kv4. Two subsequent Basalt stability runs each lasted about 15 minutes with zero recorded errors.

| Engine and selected variant | 128K tok/s | 232K A tok/s | 232K B tok/s | 232K passes |
|---|---:|---:|---:|---:|
| Basalt v0.10.0 · kv4 | 346.03 | 316.46 | 385.54 | 2/2 |
| SmallTide v0.4.3 · chunkram | 143.80 | 118.75 | 119.87 | 2/2 |
| Strata v0.2.36 · baseline | 106.27 | 97.25 | 110.53 | 1/2 |

Strata failed the tool check in case A. The engines used different weight packs, templates and cache strategies. These measurements describe tested configurations. They cannot isolate the effect of the inference engine alone.

## Replaying Basalt

Use an idle test instance with the pinned model, alias and template. From the repository root, run one case at a time. The unload step clears the loaded model and interrupts its availability to other clients.

```bash
python3 scripts/check.py --unload
python3 benchmarks/replay.py 0
```

Repeat both commands for cases 1 and 2. On a lazy server the first request includes model loading. For comparable first-token timing use a freshly started, eagerly loaded benchmark instance with the same model and flags, omitting `--lazy` and `--idle-unload 600`. Wait until the health endpoint reports loaded before replay. The historical tests ran with vision off. To compare variants on a separate test system, change the model entry's `kv` to `int8` or `nvfp4` and `drafter` to `mtp` or `dflash2`, then restart that test service before each case.

| Case | Input | Task |
|---|---:|---|
| 0 | 128,000 | Tenant-specific SQL migration and billing worker |
| 1 | 232,000 | Consistent interval logic across Java and TypeScript |
| 2 | 232,000 | Signed deployment policy and pinned base image |

The fixture generator uses seed 232012, temperature 0, high reasoning, up to 4,096 output tokens and an exact tool schema. Records at the beginning, middle and end are separated by deterministic filler. The model must return ordered receipts, a revision and two patch indices. The replay checks the answer without running generated code. It exits nonzero for a wrong answer, missing reasoning, incomplete stream, wrong token count or cache reuse.

The original campaign also ran fixed candidate snippets in an isolated environment and sampled system memory and GPU sensors about every two seconds. Those extra checks and the SmallTide and Strata launchers are historical only. The replay covers the three Basalt prompts and streaming scores.

## Reading the data

- `first` measures seconds until the first nonempty reasoning, text or tool delta. `elapsed` includes the full request. `load_s` was measured separately.
- `rate` divides output tokens minus one by seconds between the first and last deltas. Local buffering affects this rate. Engine decode rates for the selected runs were 336.1, 312.7 and 381.0 tok/s.
- `cached` counts reused input tokens. `output` includes reasoning. An unavailable metric is null.
- `peak_vram_MiB` and `peak_system_MiB` are system-wide samples. Power and temperature are GPU readings.
- `passed` requires all recorded checks. The reasoning check verifies the presence of reasoning output. It does not score the quality of that reasoning.

The largest tested input was 232,000 tokens. Concurrent throughput, chat quality, complete application builds and the full 262,144-token ceiling remain unmeasured.

# Model recommendations

`python3 -m lab recommend` ranks the models in the catalog for one machine. It is
read-only: nothing is installed, started or modified, and a recommendation is never
permission to install. The command reuses the planner's screening, compares hardware
totals against the catalog's declared minimums, checks the context window against the
request, and consults optional historical working-set samples. The JSON report ends
with the next safe steps for the chosen profile.

## Shortest safe path

From the repository root, discover this machine and rank coding models for a
16384-token input:

```sh
python3 -B -m lab recommend
```

Discovery runs locally. Hardware details can still identify a machine. Keep host
inventories private. To rehearse on example hardware instead of probing, pass a fixture to
`--simulate`. The flag applies only to `recommend`: `discover`, `plan` and `catalog`
reject it with a usage error and exit status 2. The bundled fixtures are synthetic
and describe no real machine:

```sh
python3 -B -m lab recommend --simulate examples/hardware/reference.json
python3 -B -m lab recommend --simulate examples/hardware/low-vram.json
```

## Goals and choices

`--profile` decides what the machine is for. `single` (the default) ranks one
computer that both runs and serves. `server` ranks a dedicated inference machine.
`client` keeps inference on a server: it recommends no local model, never probes the
local machine and returns endpoint verification steps instead (see
[clients](clients.md)).

`--role` selects the workload: `coding`, `chat` or `agent`. Only models that declare
the role are screened. `--context` is the prompt input in tokens, default 16384. The
report always adds a fixed 4096-token reply reserve on top, so the request must fit
`context + 4096` inside the model window. A request larger than every window in the
catalog is reported under `unmet_goals` rather than silently dropped.

`--priority` decides the ranking goal. `balanced` (the default) prefers documented
reference evidence first, then historical sample coverage of the request, then
memory headroom, then context headroom.

`context` prefers the largest remaining window and uses memory as a tiebreaker.
`memory` prefers the largest surplus on the most constrained declared memory
resource, then the largest remaining window. Both use model ID for final ties.

`--catalog` points at an alternative catalog file; the default is
`configs/catalog.json`. A malformed catalog or fixture aborts the report with an
error instead of partial output.

## Example hardware

The five fixtures in `examples/hardware/` exercise the report's main paths. The
reference fixture (Linux x86-64, 65536 MiB RAM, an NVIDIA GPU with 32768 MiB VRAM
and compute capability 12.0) recommends `basalt/qwen4`. The low-VRAM fixture has
the same GPU class with only 8192 MiB VRAM, so it conflicts with the catalog's
12000 MiB `vram_mib` minimum. The AMD fixture conflicts on `gpu_vendor`, and the
Apple Silicon fixture conflicts on `os` and `arch`. The CPU-only fixture detects no
GPU at all, which leaves the GPU fields unknown rather than conflicting: an empty
GPU list means "not detected", never proven absence.

## Per-device memory

Screening and headroom use GPU 0 only. The pinned runtime selects device zero, and
memory is never added across GPUs: a host whose second GPU would satisfy the
requirement is still a conflict while GPU 0 falls short. Total RAM and free disk
are host totals. Note two different thresholds: the catalog declares a 12000 MiB
VRAM minimum that the report compares against the GPU's total VRAM, while the
deployed service waits for genuinely free VRAM at load time
(`--min-free-vram-mib 12000` in `services/basalt-local.service`). Free memory under
load can be lower than the totals the report sees.

## Reading the estimate

The planner selects the smallest sample covering the requested input. For example,
an input of 128001 tokens uses the 232000-token sample. The JSON reports its input
size in `comparison_input_tokens` and both historical peaks in `estimated_system_peak_mib`.
The sample’s own `headroom_mib` compares totals with those peaks. The entry’s
`headroom_mib` compares totals with declared minimums. With no samples, a model
may qualify on declared requirements alone and the peak estimate stays null.

## Limitations

Headroom is a signed comparison of totals against declared minimums, not a runtime
reservation. Unknown measurements never count as a match: missing probe results put
an entry under inspection, not under recommendations. Working-set samples are
historical system-wide peaks, not minimums, free-memory figures or capacity
promises. The estimate stops at the largest sample that fits both total RAM and
GPU 0 VRAM; there is no extrapolation. A request whose input exceeds the largest
covered sample stays `inspect` even when the context window would hold it. The
report never contains host identifiers, and the client profile never recommends a
local model.

## Extending the catalog

A catalog is a schema-1 JSON object with a `models` array. Each entry needs a
namespaced `id` such as `basalt/qwen4`, an `engine`, an evidence `status`
(`reference`, `experimental`, `simulated` or `planned`), the `roles` it serves, its
`context` window, explicit hardware `requirements` and `review` notes. Capacity
rules (`free_disk_mib`, `ram_mib`, `vram_mib`) are inclusive minimums; `os`,
`arch` and `compute_cap` are lists of accepted choices; `avx2` is an exact boolean;
`gpu_vendor` matches case-insensitively. Unknown or invalid requirement keys are
rejected, as are duplicate or malformed ids.

`samples` are optional but must be honest numeric records: a list of objects with
positive integer `tokens`, `ram_mib` and `vram_mib` values, `tokens` inside the
model's own context window, no repeated sample size, and a non-empty `source`
string describing where the measurement came from. Entries marked `simulated` or
`planned` are research: they are flagged as hypothetical and never recommended.
[Contributing](../CONTRIBUTING.md) asks new profiles to document capacity
assumptions, quantization and licensing, include an unsupported case and an
unknown case, and never bundle weights.

## Provenance and thresholds

Every entry declares its evidence status, and every sample carries its source. The
shipped `basalt/qwen4` samples are historical Basalt kv4 benchmark results from
[archive/reference-experiment/benchmark-results.json](../archive/reference-experiment/benchmark-results.json),
aggregated as rounded-up peaks. The 128000-token sample records kv4 case 0: a
system-wide peak of 27185.6953125 MiB rounded up to 27186 MiB RAM, and 15174 MiB
VRAM. The 232000-token sample records the maximum across kv4 cases 1 and 2:
27776.453125 MiB rounded up to 27777 MiB RAM, and 15269 MiB VRAM. These figures
describe the archived reference machine under one pinned runtime. They are not
current hardware data, not minimum requirements and not a capacity promise for any
other machine; the archive stays historical and is never imported as a plan or as
evidence of new measurements.

The fixed numbers that shape the report are the 4096-token reply reserve
(`OUTPUT_RESERVE_TOKENS`), the default 16384-token input, and the catalog's
declared minimums — for `basalt/qwen4`, 40960 MiB of free disk, 12000 MiB of VRAM
on GPU 0, an AVX2-capable CPU and an NVIDIA GPU with compute capability 12.0. Each
sample comparison reports a `fits`, `exceeds` or `unknown` verdict with separate
RAM and VRAM headroom; when no historical peak covers the requested input, the
entry moves to inspection instead of ranking. For the hardware behind the archived
measurements, see [reference hardware](reference-deployment.md#reference-hardware); for what
to do after a recommendation, see [deployments](deployments.md) and
[operations](operations.md).

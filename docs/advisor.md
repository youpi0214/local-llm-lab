# Optimization advice

`python3 -B -m lab.choose --advise` adds a read-only optimization advisor to
a comparison. It shipped with v1.2.0. It never installs, starts, stops or
modifies anything, never executes a model, and never prints host values. A
shortlist is never permission to deploy, and advice is never permission to
tune.

## Run it

Answer the [selection interview](selection.md) first, then add `--advise`.
The bundled fixtures are synthetic and the reply reports `simulated: true`.

```sh
python3 -B -m lab.choose --simulate examples/hardware/cpu-only.json --role chat --advise
python3 -B -m lab.choose --simulate examples/hardware/cpu-only.json --role chat --concurrency 2 --advise
```

The second example requests two sessions against single-session profiles, so
the shortlist is empty and the advice explains the no-match case with
quantified alternatives.

## What the advice contains

The `advice` object carries:

- `status`: `ok`, `uncertain` or `no_match`, with reasons in `uncertain`.
  Tied leaders, weak evidence and unknown memory stay open questions. No
  winner is fabricated, per-model quality is never invented and popularity
  never adds rank.
- `recommendation`: the leading eligible profile with model, quantization,
  engine, backend, footprint and rationale. Ranking comes from the
  [selection priorities](selection.md) and evidence only.
- `estimate`: a conservative breakdown. Weights and runtime overhead
  (`base_mib`) plus KV cache for `(context + 4096) * concurrency` tokens at
  the profile `kv_kib`, per-pool required MiB and headroom as `adequate`,
  `tight`, `insufficient` or `unknown`. A unified-memory device is one
  shared pool: the GPU share counts once and the driver aperture never adds
  capacity beyond system RAM.
- `tradeoffs`: rank, footprint difference and measured quality per row.
  Without a matching measurement the quality stays `unknown`; nothing is
  claimed.
- `alternatives`: quantified context or concurrency reductions that still
  fit, each with `requires_agreement: true`. They are proposals only.
  Rerun the selection command with the agreed goals; nothing is applied
  automatically and unknown availability yields no proposal.
- `experiments`: single-variable trials for a verified installation, below.
- `baseline`: the matched [baseline gate](selection.md#evidence-schema)
  reference when one was requested. Gated candidates never reach advice.

## Experiments after a verified installation

Only after the owner verifies the installation, offer one-variable
experiments. Each trial changes one fact at a time and lists prerequisites,
what to measure, the failure condition and the rollback. The variable maps
to a [configuration record](comparisons.md#configuration-records-and-baseline)
in the comparison spec.

| Variable | Record | Typical trigger |
|---|---|---|
| Engine | `engine_build` | Another eligible engine exists for this role |
| Quantization | `quant` | The same model has another quantization |
| GPU/CPU offload | `offload` | The profile offers more than one backend |
| MoE expert placement | `expert_placement` | The profile is a reviewed mixture-of-experts model |
| NVMe streaming | `nvme_streaming` | The GPU pool is tight or unknown |
| KV precision | `kv_cache` | A KV budget and a long input context |
| Speculative decoding | `speculation` | A speed or latency priority |
| MTP | `mtp` | A speed or latency priority |
| Prefix caching | `prefix_cache` | Multiple sessions or an agent role |
| Concurrency | none | Always, with a reviewed multi-session profile |

Unknown engine support stays a prerequisite, never an assumption. Every
trial needs explicit owner approval. Preview it with `lab.compare` and the
approval fingerprint before any run; see [comparisons](comparisons.md).

## Limits

The estimate is a planning capacity, not a reservation. Check available
memory under load before deploying. Alternatives never expand a profile's
declared context or session limits. The advisor keeps host inventories,
device values and evidence private; keep the reply outside Git. See
[selection limits](selection.md#limitations).

## Maintenance

Keep advice decisions pure and offline. New experiment variables need a
reviewed trigger, prerequisites, measurement and rollback, plus a fixture
test in `tests/test_advisor.py`. Maintainers run the offline checks after
edits:

```sh
python3 -B scripts/check_docs.py
python3 -m unittest discover -s tests -v
```
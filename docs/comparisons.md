# Compare shortlisted models

Use this optional check to compare **already running** local combinations
on the same tasks. Begin with a preview. Python 3.12+ is sufficient.
The following example uses a fictional host and cannot start inference.

```sh
python3 -B -m lab.choose --simulate examples/hardware/cpu-only.json --role chat
python3 -B -m lab.compare SHORTLIST.json examples/selection/comparison.json
```

Save the first command's JSON privately as `SHORTLIST.json` before the second.
The example schedules eight requests. Its model names and ports are placeholders.

## Prepare a real comparison

1. On the inference host, agree on workload, priority, privacy and resource
   limits. Follow [selection](selection.md) with `--inspect`, concurrency one
   and owner-approved profiles. Save the JSON outside Git. Retain the original
   settings for reuse. Rerun selection after changing hardware or software.
2. Copy [the example](../examples/selection/comparison.json) outside Git.
   Replace both IDs with exact shortlist IDs and set the model names and
   ports of trusted local servers. Confirm each engine build, quantization,
   backend and loaded model with the owner. Record these privately alongside
   the inputs, or directly in the optional `configurations` records and
   `baseline` key described below. Confirm no proxy, forwarding, paid
   service or automatic model loading is involved. A loopback address alone
   cannot guarantee this.
3. Replace the example cases with representative, non-sensitive tasks with
   unambiguous answers. For coding, try asking for the output of a short
   function on an edge case. For extraction, ask for a field from a synthetic
   document. Include realistic prompt lengths. Keep open-ended coding, tool
   execution and subjective evaluations separate. Outputs are never executed.
4. Run the preview and review **both input files** with the owner. The preview
   omits prompts. Check the total budget, services, availability of memory
   and the plan fingerprint. Stop here unless the owner approves that run.

```sh
python3 -B -m lab.compare SHORTLIST.json WORKLOAD.json
```

Use the preview's full `approval` value in place of APPROVAL. Choose a fresh
directory outside Git under a private parent that already exists. On Windows
use a directory with a private ACL. The fingerprint detects input changes.
It cannot authenticate the person running the command.

```sh
python3 -B -m lab.compare SHORTLIST.json WORKLOAD.json --approve APPROVAL --out PRIVATE_RUN
```

## Configuration records and baseline

The spec accepts two optional keys beyond the required ones. Both stay
inside the spec and are therefore bound into the `approval` fingerprint:
any change to them requires a new approval.

`configurations` maps a candidate ID to the reviewed facts about that
combination. Record what the owner confirmed; an omitted fact stays
unknown. Text fields are short non-empty strings and the feature flags are
booleans. Unknown fields or candidate IDs abort the preview.

```json
{
  "configurations": {
    "llama.cpp/qwen3-4b-q4_k_m/cpu": {
      "model_revision": "bc640142c66e1fdd12af0bd68f40445458f3869b",
      "engine_build": "b6420",
      "quant": "Q4_K_M",
      "cpu": "Zen 4, 16 threads",
      "ram_bandwidth": "83.2 GB/s",
      "ram": "64 GiB DDR5",
      "storage": "NVMe PCIe 4.0",
      "gpu": "none",
      "kv_cache": "Q8_0",
      "offload": "none",
      "expert_placement": "not applicable",
      "caching": "warm, weights pinned",
      "nvme_streaming": false,
      "speculation": false,
      "mtp": false,
      "prefix_cache": false,
      "kernels": "AVX2"
    }
  }
}
```

`baseline` names one candidate ID as the reference combination. With a
baseline, the report adds:

- Quality gate. A candidate with a lower total score, one that loses a case the baseline fully passed
  (every repeat correct), or that fails stability (errors or an incomplete
  grid), cannot lead and is withheld from `evidence.json`, so it cannot
  leak into a later [selection](selection.md) run. The unchanged rule that
  any failed slot suppresses leadership still applies.
  `uncertainty.gated` lists the withheld IDs.
- `tradeoffs`: per-goal speed, latency, quality and memory shifts of every
  other candidate against the baseline medians. Each shift reports its
  value, its change and a `better`, `worse`, `equal` or `unknown` status,
  plus whether the candidate is gated.
- `negative_findings`: regressions, stability errors, incomplete grids and
  unmet or unverifiable goal limits, per candidate.

`comparison_kind` separates an equal-model precision engine comparison
from a configuration tradeoff and a model comparison. Varying an engine and another recorded setting together gives a mixed comparison. Missing controls still limit attribution.

- `engine`: one model revision and quantization with several engine builds.
- `configuration`: one engine build and one model revision and
  quantization, differing runtime knobs.
- `model`: differing model revisions or quantizations.
- `mixed`: more than one dimension differs.
- `unknown`: records do not cover every candidate, an identity field
  (`model_revision`, `engine_build` or `quant`) is missing or blank, or all
  records are identical.

## Bounds and compatibility

- Two to four distinct local, zero-cost shortlist entries. Each uses a
  distinct model and port pair on 127.0.0.1, ports 1024–65535. The runner
  sends unauthenticated streaming POST requests to `/v1/chat/completions`.
  It requires an exact model echo, text deltas, a stop event, usage and
  the final DONE marker. It follows no redirects. Keep authentication enabled
  on protected servers and skip this mode if incompatible.
- One to six cases and one to five repeats, at most 36 requests. One at a
  time with rotating order and no retries. One to 512 requested output tokens
  per call at temperature zero. Prompt bytes are capped at the smaller of
  65,536 and the requested context as a conservative input check. The server
  reports actual prompt tokens including its template.
- One to 600 seconds per comparison, at most 60 seconds per child process,
  15 seconds of socket inactivity and 1 MiB of stream data per request.
  Process startup and cleanup can add time. Client cancellation cannot
  guarantee the server stops generation. No server or GPU limits are changed.
  Check load before continuing or retrying.

## Interpret results

`report.json` records settings, a suite fingerprint, request order, errors,
observed input tokens, timing ranges, medians and rankings. The settings
block keeps the whole spec minus prompts, including the optional
`configurations` and `baseline`, next to the suite fingerprint and the
approval, so a private run stays reproducible and auditable. Keep the two
original files to reproduce a run. Reports omit prompts and answers but
include private model names and ports. Do not publish them automatically.

- Quality is exact case-sensitive agreement after trimming outer whitespace,
  among completed responses. Reliability is the completed fraction of
  scheduled samples, including skipped slots in the denominator.
- Latency is time to the first nonempty content fragment. Speed is server
  completion tokens divided by total request time including prefill.
  Tokenizers and hidden reasoning may differ. Review end-to-end time too.
- Footprint is the selection estimate in MiB. Observed context is the largest
  prompt token count. Neither measures peak memory or maximum supported
  context. No power sensor is read.
- A failed stream stops further requests to that candidate. Missing samples,
  any failed slot or zero correct answers for a candidate suppress leadership
  and evidence. Otherwise the [selection priorities](selection.md) apply to
  candidates meeting the measured limits. Unknown power blocks a power cap.
  Ties remain ties. Ranges describe this small sample only. Repeat under
  similar load and check quality before adopting any result.
- With a baseline, gated candidates are absent from `leaders`, `ranking` and
  `evidence`; `tradeoffs`, `negative_findings` and `uncertainty.gated`
  explain why. Review the negative findings before adopting any faster
  option.

When available, pass `--evidence PRIVATE_RUN/evidence.json` to the original
selection command with the same role, context, concurrency and profiles.
A broader shortlist with unmeasured entries can remain tied. To keep a
measured reference from being undercut, add `--baseline SHORTLIST_ID`
there; the matched gate is described in [selection](selection.md).

## Troubleshooting and cleanup

Exit 2 means check inputs, approval and destination. Exit 1 with a report
means inspect sample errors, including model mismatch, usage, timeouts or
incomplete output. Check the actual service and prompt budget before a new
preview. An interruption can leave an empty directory. Use a fresh directory
for the next authorized run. Delete only the private outputs you no longer
need. There is no service installation to undo.

See [specialized engine evidence](engine-evidence.md) for candidate research and controlled trials.

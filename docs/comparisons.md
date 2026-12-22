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
   the inputs. Confirm no proxy, forwarding, paid service or automatic model
   loading is involved. A loopback address alone cannot guarantee this.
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
observed input tokens, timing ranges, medians and rankings. Keep the two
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

When available, pass `--evidence PRIVATE_RUN/evidence.json` to the original
selection command with the same role, context, concurrency and profiles.
A broader shortlist with unmeasured entries can remain tied.

## Troubleshooting and cleanup

Exit 2 means check inputs, approval and destination. Exit 1 with a report
means inspect sample errors, including model mismatch, usage, timeouts or
incomplete output. Check the actual service and prompt budget before a new
preview. An interruption can leave an empty directory. Use a fresh directory
for the next authorized run. Delete only the private outputs you no longer
need. There is no service installation to undo.

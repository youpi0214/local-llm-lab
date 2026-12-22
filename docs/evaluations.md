# Evaluate coding and routing separately

Run these exercises from the checkout on a Linux development client. Each exercise asks for a small function, query or configuration. The scorer compares actual results to fixed examples. It does not grade an agent's claim that tests passed.

## Start offline

```sh
python3 -B -m lab.evaluate
python3 -B -m unittest discover -s tests -p test_evaluation.py
```

The default mode runs only known-good controls. A missing validator skips the corresponding model call. The runner expects Bubblewrap, user namespaces and prlimit at their standard /usr/bin locations. It never falls back to executing an answer directly on the host.

| Case | Contract | Validator |
|---|---|---|
| python | Exact pagination including very large integers | Python 3 |
| typescript | Stable deduplication without mutation | Node with native TypeScript support, no static type check |
| java | Signed midpoint without overflow | A Java 21 JDK supporting single-file launch |
| spring | Port, open-in-view and Actuator exposure | Properties check only, no Spring startup |
| sql | Paid order totals including customers with zero orders | SQLite running portable SQL, no PostgreSQL server |
| integrity | Immutable stock reservations and idempotent retries | Python 3 |
| concurrency | Shared async work, cancellation, failure and retry | Python 3.12+ |

## Run live

Use a trusted OpenCode JSON profile with a matching hybrid policy. Live checks stop if the default agent or model differs from the policy. Matching IDs alone cannot establish that a provider is local. First verify the installed primary and auxiliary models, server location, permissions, plugins and any independent provider routes. See [deployment checks](deployments.md) and [consultation controls](../modules/opencode/README.md). The current plugin is needed for session matching. Use private output locations outside Git.

```sh
python3 -B -m lab.deploy status
oc-hybrid status
python3 -B -m lab.evaluate --mode local --case python
python3 -B -m lab.evaluate --mode local
```

Local mode sets the local prefix and the project marker. They govern the hybrid consultation plugin only. The OpenCode client uses its existing permissions and integrations. Each invocation runs a standalone client from an empty temporary project and archives its session. The agent is instructed to return source only. It is not auto-approved to use tools.

After opting into external processing, select one public exercise at a time. The hybrid mode keeps the installed routing policy and can spend subscription allowance up to that policy's per-turn limit. It does not switch global settings. The concurrency case explicitly requests implementation advice when enabled. The integrity case leaves consultation to automatic routing.

```sh
python3 -B -m lab.evaluate --mode hybrid --case integrity
python3 -B -m lab.evaluate --mode hybrid --case concurrency
```

## Interpret the JSON lines

- Compare the same fixture revision across modes. Count pass rates separately from the share of local turns. A few synthetic exercises cannot estimate a developer's day-to-day routing mix.
- A pass means the final answer produced the expected outputs. Execution errors, wrong outputs, ambiguous final blocks and timeouts are distinct. The tests cover examples, not all possible inputs. The command emits records even when a solution fails. Check the result field when automating.
- A verified route uses a matching hashed session and exactly one completed turn. Local indicates zero consultation attempts and no pending review. Assisted requires a successful specialist reply. Incomplete indicates an outstanding review or unsuccessful attempt. Unverified includes ambiguous or missing event attribution.
- Read blocked and deferred counts alongside the answer. A passing solution can still have an incomplete review. Dependency constraints such as "no external deps" may trigger a conservative privacy rule. Keep restrictions intact and inspect the cause privately. Never treat a blocked review as completed.
- Advice followed by a passing answer does not prove that the advice caused the pass. Independent scoring happens after OpenCode exits and is separate from the checks reported by oc-hybrid stats. Elapsed seconds include the client and final validation, excluding the initial control.

## Isolation and limits

Only the scorer runs inside Bubblewrap. It uses separate namespaces, a private temporary filesystem, a read-only /usr and fixture directory, cleared environment, bounded time, CPU and file sizes, and runtime-specific memory limits. Do not run arbitrary hostile submissions. This is a development check for public synthetic tasks. The normal OpenCode session store may retain prompts and tool activity. The runner outputs metadata and scores without saving source to Git.

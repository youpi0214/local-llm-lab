# Aftercare

`lab.aftercare` answers one question after a setup finished, stalled or broke: what should happen next? It reads the private workflow store and, only when the owner asks, the managed client records, then prints one read-only JSON report with symptom-specific checks, safe recovery steps and re-verification guidance. It never runs services, shell commands, network calls or installs, never prints secrets or checkpoint text, and makes no live verification claims.

## Shortest safe path

Use Python 3.12 or newer. The report is offline by default and never contacts a service.

```sh
python3 -B -m lab.aftercare
python3 -B -m lab.aftercare --symptom unreachable-endpoint
python3 -B -m lab.aftercare --check-client
```

Each invocation prints one JSON object: `workflow` facts, an optional `client` section, a `diagnosis` for the chosen `--symptom` and an ordered `next_steps` list. Pass `--state PATH` to read another private workflow store and `--home PATH` to inspect another home directory. Keep the output private.

## What the report reads

- The workflow store, read-only: the lifecycle (`active`, `paused`, `cancelled`), the revision and coarse completion counts. It never copies the goal, summary, evidence or checklist text. The store is read through `CheckpointStore.status()`, which opens it with migration disabled and creates nothing; the report adds no writes of its own. See [workflow checkpoints](workflow.md).
- The managed client, only with `--check-client`: whether an installation transaction is unfinished, whether files drifted since deployment, which managed files are missing whether a consultation is running and whether Node and OpenCode are visible on the current PATH. See [clients](clients.md) and [managed updates](updates.md).

## Completion states

The completion counts distinguish what the recorded checklist attests:

| Count | Meaning |
|---|---|
| `verified` | Finished with live evidence recorded |
| `declined` | An optional step the owner explicitly declined |
| `unfinished` | Pending or blocked steps; always unfinished work |
| `stale` | The checklist was recorded under different requirements |

A stale or unfinished checklist never counts as complete. Re-derive it under the current requirements instead of reusing old verification. See [guided completion](completion.md).

## Symptoms and safe recovery

Choose the `--symptom` that matches what happened. The `checks` are read-only observations; the `recovery` steps need the owner's approval before acting; the `reverify` steps close the loop with a real check.

| `--symptom` | Typical signs | Start from |
|---|---|---|
| `unreachable-endpoint` | Connection refused or timeout | [operations](operations.md) |
| `login` | Authentication rejected | [clients](clients.md) |
| `wrong-model` | A reply from the wrong model | [completion](completion.md) |
| `oom` | The engine dies on a long request | [advisor](advisor.md) |
| `slow` | Reply latency regressed | [comparisons](comparisons.md) |
| `remote-access` | Away access stopped working | [networking](networking.md) |
| `update-rollback` | An update or restore left doubt | [updates](updates.md) |
| `interrupted-setup` | A session ended mid-installation | [recovery](recovery.md) |

The report never acts on these findings itself. For an unfinished transaction, close all installers and review `python3 -B -m lab.update recover` before retrying. For drift, review the changed files before updating. While paused, cancelled or awaiting transaction recovery, treat symptom advice as background only. A paused workflow needs an explicit resume with a recovery report and fresh approval; never auto-resume it.

## Limits

- Read-only by design: the report cannot restart services, restore backups or install anything.
- Completion counts are attestations recorded in the store, not new evidence.
- The client section needs `--check-client`; without it the report never reads client records.
- Nothing here replaces [recovery after an interruption](recovery.md) or the [agent guide](../AGENTS.md).
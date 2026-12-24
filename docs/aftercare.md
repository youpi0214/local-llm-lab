# Aftercare

`lab.aftercare` answers one question after a setup finished, stalled or broke: what should happen next? It reads the private workflow store and, only when the owner asks, the managed client records, then prints one read-only JSON report with symptom-specific checks, safe recovery steps and re-verification guidance. It never runs services, shell commands, network calls or installs, never prints secrets or checkpoint text, and makes no live verification claims. The only write is opt-in: with `--facts` and `--write-guide` it can additionally generate one private personalized guide, described below.

## Shortest safe path

Use Python 3.12 or newer. The report is offline by default and never contacts a service.

```sh
python3 -B -m lab.aftercare
python3 -B -m lab.aftercare --symptom unreachable-endpoint
python3 -B -m lab.aftercare --check-client
```

Each invocation prints one JSON object: `workflow` facts, an optional `client` section, a `diagnosis` for the chosen `--symptom` and an ordered `next_steps` list. Pass `--state PATH` to read another private workflow store and `--home PATH` to inspect another home directory. Keep the output private. When the guide flags below are used, the report also carries a `guide` confirmation and the notice records the single file that was written.

## Personalized guide (opt-in)

The default report stays read-only. With both flags, aftercare can additionally write one private, personalized `MY-LLM-GUIDE.md` for the owner:

```sh
python3 -B -m lab.aftercare --facts ~/my-facts.json --write-guide ~/private-guide
```

Save a private file outside Git, for example `~/my-facts.json`. Replace the sample values with your choices.

```json
{"engine":"llama.cpp","model":"example-7b","os":"linux","service_manager":"manual","ui":"web","declined":["remote-access"]}
```

Choose a new folder or an existing private one. The command leaves existing permissions unchanged. On Windows the tool neither checks nor sets owner ACLs and a new folder inherits its parent's permissions, so make the folder private to your account before the first write. Never include secrets. Pattern checks cannot recognize every credential.

The two flags work together; either alone is a usage error. The facts file is private structured JSON with a strict allowlist. The parser rejects unknown and duplicate fields, common credential patterns and unsafe identifier characters, and no rejection message echoes a submitted value. The guide is written only outside a Git checkout, into a 0700 folder, as an exclusive 0600 file. Symlinked and junction locations are refused and an existing guide is never overwritten. The command prints no paths, raw facts or secrets. The location rules mirror the [workflow checkpoints](workflow.md).

| Field | Kind | Notes |
|---|---|---|
| `engine` | identifier, required | Safe engine name such as `ollama`, `llama.cpp` or `vllm` |
| `os` | enum, required | `linux`, `macos`, `windows` |
| `service_manager` | enum, required | `systemd`, `launchd`, `windows-service`, `docker`, `manual`, `unknown` |
| `model` | identifier | Safe model id such as `qwen3:8b` |
| `ui` | enum | `web`, `cli`, `desktop`, `api`, `unknown` |
| `remote` | enum | `none`, `tailscale`, `wireguard`, `vpn`, `reverse-proxy`, `unknown` |
| `devices` | enum list | `computer`, `phone` |
| `tools` | enum list | `terminal`, `code-editor`, `notes`, `automation`, `voice`, `remote-desktop` |
| `declined` | enum list | `interface`, `remote-access`, `phone`, `tools`, `updates`, `service-management` |

Identifiers accept letters, digits, `.`, `_` and `-`; model ids also accept `:` and one internal `/`. Everything else is rejected. Declines are independent: the guide honors each one, never claims a live success and never invents verification evidence.

The guide personalizes computer and phone use, start, stop and restart directions for the recorded service manager, model changes for the recorded engine, tools, updates, symptom recovery, rollback and re-verification. To regenerate after a setup change, move or remove the old file first; the tool never overwrites it. On Windows, POSIX modes 0700 and 0600 are not enforced. Protect the folder with NTFS permissions or encryption instead.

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

- Read-only by design: the report cannot restart services, restore backups or install anything. The personalized guide is the only write, only with both guide flags, only outside a Git checkout and never over an existing file.
- On Windows the guide folder and file cannot be forced to 0700 and 0600; NTFS permissions or encryption must protect them.
- Completion counts are attestations recorded in the store, not new evidence.
- The client section needs `--check-client`; without it the report never reads client records.
- Nothing here replaces [recovery after an interruption](recovery.md) or the [agent guide](../AGENTS.md).
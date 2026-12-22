# Retiring a legacy server workspace

Adoption preserves runtime paths. Replacing a service link alone never makes the original directory disposable. Keep the current deployment running while gathering evidence.

## Inspect on the server

After [adoption](deployments.md#adopt-a-linked-basalt-service), substitute the actual workspace path. Use an absolute directory without symlinks.

```sh
python3 -B -m lab.server status
python3 -B -m lab.dependencies "$HOME/ai-server"
```

The second command is read-only. It reports dependency categories and counts of visible user processes, including unreadable entries. It looks for literal paths and common home substitutions in the managed unit, production configuration, profile, original unit location, recovery journal and user container definitions. It checks the key location without opening the key for content. Process arguments and mappings are inspected in memory and never printed.

A negative result cannot authorize deletion. Check relative paths, links, mounted filesystems, environment substitutions, working directories, open descriptors, user timers, other profiles, independent containers and remote clients separately. Dormant services may not appear in a process scan. Keep audit results private.

## Stage the runtime

The Linux adapter supports one adopted Basalt user service with a direct executable under `engines/`, absolute model paths under `models/` and private settings under `configs/` in one legacy workspace beneath your home directory. The existing deployment must pass the [adoption checks](deployments.md#adopt-a-linked-basalt-service). Use the same checkout version for staging, activation and recovery. No fresh installation, package downloads or tuning are involved.

Inspect both asset trees privately first. They are cloned in full. Keep unrelated files, nested mounts and credentials out of those trees. Check disk capacity and confirm the configuration, model files and runtime are stable. Do not run installers, upgrades or benchmarks during staging.

```sh
legacy="$HOME/ai-server"
python3 -B -m lab.runtime preview "$legacy"
python3 -B -m lab.runtime stage "$legacy"
python3 -B -m lab.runtime status "$legacy"
```

Preview checks the current adoption, service health and input paths. Stage requires GNU cp with copy-on-write support, plus systemd-analyze and the systemd user session. It creates independent files that can share physical blocks. If cloning is unsupported it fails. Only after checking capacity and getting permission to duplicate the assets, use `stage "$legacy" --copy` instead. Copy-on-write clones cannot replace an independent backup.

| Private location | Contents |
|---|---|
| `~/.local/share/local-llm-lab/runtime/` | Engine trees, libraries and model files |
| `~/.config/local-llm-lab/runtime/` | Rebased service source, production settings and owner-only key copy |
| `~/.local/state/local-llm-lab/server/migration/` | Private plan, checksums, phase marker and recovery snapshots |
| `~/.config/local-llm-lab/server.json` | Existing service and key profile, updated only at activation |

Stage compares hashes, preserves library links and patches absolute legacy paths in copied Python launcher scripts. It checks the rendered unit with systemd-analyze. Repeating stage verifies the existing plan. Use `status "$legacy" --deep` to rehash staged assets. Reading large weights can cause significant disk traffic. Keep private settings, the entire journal and any logs outside Git.

## Activate during approved downtime

Staging leaves the original service running. Ask the owner for a maintenance window before proceeding. Drain requests, close active clients and check other pending user-unit changes. Confirm access to a second terminal on the server. Only the primary unit is stopped, but the user manager reloads all unit definitions. A live generation test can load the model.

```sh
python3 -B -m lab.runtime activate "$legacy" --maintenance
python3 -B -m lab.runtime status "$legacy"
python3 -B -m lab.dependencies "$legacy"
```

Activation verifies the staged hashes and original recovery inputs, stops the primary service, replaces the managed unit contents, profile and adoption record, reloads the user manager and starts the service. Existing unit and boot links remain in place. The manager checks configured services, authenticated model discovery, chat, streaming and tool calls. A failed cutover attempts restoration and repeats health checks. The operation uses a lock and individual atomic replacements. Multiple files do not change atomically as a group.

Check the effective temperature, model, context, device use and enablement against the prior deployment. Test the WebUI frontend, local OpenCode and ACP separately. The manager does not change network settings, WebUI configuration or other client profiles. Do not consider the migration complete until the new server has also passed a cold start with the old directory inaccessible in a controlled recovery exercise.

## Recovery

Run `status` first. An interrupted activation or restoration reports its phase. For a known partial transaction, restore from the original checkout version during approved downtime.

```sh
python3 -B -m lab.runtime rollback "$legacy" --maintenance
python3 -B -m lab.runtime status "$legacy"
```

Rollback restores the prior managed deployment, including the original service contents, profile and adoption record. The original engine, key, settings and weights must still exist. Staged assets remain available. While the migration journal exists, use the runtime manager for changes instead of running adoption or its separate rollback. Never use an older manager that ignores the journal.

On drift or a failed recovery, preserve both sets of files, inspect differences locally and reconcile before retrying. If a hard interruption during staging left directories without a plan, inspect and set them aside before retrying. Do not force replacement or delete the legacy directory. Archiving, credential rotation, permanent retirement of the old deployment and cleanup of recovery snapshots require separate decisions.

## Scope and verification

Run `python3 -B -m unittest discover -s tests -p test_runtime.py` for disposable filesystem tests with simulated service control. These cover link safety, staging, rollback, missing recovery assets, drift, interrupted writes, startup failure and status with the legacy tree hidden. The adapter does not migrate arbitrary engines, other operating systems, unrelated automation or historical benchmark workspaces.

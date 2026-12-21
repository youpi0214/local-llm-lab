# Agent guide

Use the owner's goal to choose the path below. The benchmark prompt is a historical work order. Only run a campaign when requested. The [reference hardware](README.md#reference-hardware) describes the original test system.

## First steps on every return

1. Read the [README](README.md) and [recovery guide](docs/recovery.md). Inspect `~/.local/state/ai-campaign/` for a saved plan, state, report and job database. If the campaign exists, run `python3 orchestrator/campaign.py status` from the matching checkout.
2. Check the worker lock, systemd status, active GPU workloads and available resources. Let a healthy worker continue. Check whether a pause or stop was deliberate before resuming. Preserve old attempts and investigate any mismatch between the summary and SQLite.
3. Inspect installation progress, available storage, versions and current services before changing the host. Preserve existing deployments and credentials. Keep local evidence outside the repository.

## Path A · Reproduce the server

Use the pinned assets and deployment instructions in the README. Check compatibility and compare the installed versions with the pins before downloading. Do not replace another server that occupies the configured port. Verify discovery and authentication, then run the chat check when inference is appropriate. Set up only the requested clients and access routes. Report what was tested.

## Path B · Tune for the owner's machine

Read [the original prompt](prompts/long-context-inference-benchmark.md) for scoring, hardware discovery, selection and failure rules. The checked-in queue stores state under `~/.local/state/ai-campaign/`. Use that location for this implementation. Keep the public Git checkout separate from any private workspace described in the prompt.

1. Write the machine-specific plan, fit calculations, time estimates and exclusions. Record verified research and installations as they finish. The built-in snapshot captures a subset of the inventory. Supplement it for the full study without collecting host identifiers.
2. Run the offline tests. For a Basalt-only study use the default plan. For the full study, inspect the [version pins](benchmarks/versions.json) and implement local engine adapters for SmallTide and Strata. Use the [job contract](docs/recovery.md#job-contract). Include separate screening and selection groups for each engine. Record an explicit blocker for unavailable engines.
3. Lock exact weights, engine binaries, runtime settings and fixture inputs. Add any needed compatibility, execution and stability checks as separate jobs. Keep runtime fallbacks on the same weights. Avoid simultaneous GPU jobs, unrelated process termination and changes to a working production service.
4. Start the durable worker. Preserve verified results when taking over another session. Use bounded retries for infrastructure failures. Keep failed quality checks as evidence. Never substitute historical results for new measurements.
5. Report every tested configuration, missing case and uncertainty. Distinguish cold model loading from uncached input and cached follow-ups. Return the deployment decision to the owner.

## Code and privacy

Keep functions focused on one operation. Use names that describe the data, blank lines between steps, and comments for invariants or recovery decisions. Run `python3 -m unittest discover -s tests -v` after changes. Never commit keys, private addresses, raw model responses, service logs, host inventories or campaign state.

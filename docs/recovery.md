# Recovery and handoff

## Recover an existing campaign

Run these commands from the same checkout used to initialize the campaign.

```bash
python3 orchestrator/campaign.py status
systemctl --user status ai-campaign.service --no-pager
journalctl --user -u ai-campaign.service -n 30 --no-pager
```

| Observation | Next step |
|---|---|
| Worker lock held | A worker or its cleanup process is active. Leave it running. |
| Idle lock, stale running attempt | Use `resume`. The worker reconciles the last receipt before scheduling. |
| Paused | Use `resume` when ready. A pause takes effect after the current attempt. |
| Blocked | Check the reason, restore pinned inputs or free resources, then resume. |
| Failed | Review the attempt log. After correcting the cause, run `retry-failed` with the displayed ID prefix, then resume. |
| Failed checks | Keep this measurement. Test a changed configuration as a new job. |
| Complete | View `report`. A resume revalidates and regenerates summaries. |

Wait for the worker to exit after requesting a pause or stop before issuing a resume. With no systemd service, use `python3 orchestrator/campaign.py resume --foreground`. Exit codes are 0 for complete or paused, 2 for unresolved work and 9 when a second worker attempts to run.

## Before the first job

Run `python3 orchestrator/campaign.py prepare` to create private Markdown forms before selecting engines. The agent or operator fills them in. Repeating the command creates only missing notes. A workspace with notes alone is still in planning.

Run `init` once the plan is ready. It preserves the five notes, creates a separate generated job index and assigns a new campaign ID. The worker never copies archived measurements into active state. If an older campaign already has an editable or generated PLAN.md, keep that file. The job database and verified receipts remain authoritative.

## What survives

Each job gets its own private directory. The job record commits before launch. A successful adapter writes one JSON result. The worker verifies it and commits a receipt before marking the attempt complete in SQLite. If power fails between those writes, the next worker can finish the commit from the receipt. A failure before the receipt can cause the **current job** to run again. Make custom job side effects safe to repeat.

| File under `~/.local/state/ai-campaign/` | Purpose |
|---|---|
| `HARDWARE.md`, `RESEARCH.md`, `SELECTIONS.md` | Local observations, evidence and engine choices |
| `PLAN.md` and `DECISIONS.md` | Editable study plan and decisions |
| `plan.json` and `JOBS.md` | Machine-readable job definitions, campaign ID and generated order |
| `jobs.db` | SQLite queue, attempt times, exit codes, reasons and result hashes |
| `STATE.json` and `report.md` | Human-readable progress, metrics and evidence paths |
| `inventory-*.json` | Local hardware and environment snapshots per worker start |
| `attempts/<job-id>/<attempt>/` | Manifest, stderr log, result, validated receipt and declared artifacts |

The scheduler hashes the job definition, script, declared inputs, locked assets, selected dependencies, interpreter and relevant hardware and environment fields. Model hashing can take time at startup. Free memory changes affect admission only. Missing GPU evidence blocks GPU jobs. Changes to inputs or environment produce new identities. An invalid receipt or missing declared artifact invalidates that result. Keep the entire state directory, including SQLite side files, when backing up an idle campaign.

A failed quality check is a valid measurement. The selector advances the fastest passing screen by measured decode rate. Each of the two target cases depends on its winner. Independent jobs continue after a failure. The default plan uses the pinned Basalt model, vision off and one server at a time. It leaves deployment settings untouched.

## Running unattended

The [user unit](../services/ai-campaign.service) starts independently of the terminal. It retries an unexpected worker failure after 12 seconds with a systemd start limit. The worker lock also covers job cleanup. A separate guard watches a pipe from the worker and terminates the owned job process group if that pipe closes.

For boot startup, install the service using the [reference guide](reference-deployment.md#checkpointed-campaign), then optionally enable it and user lingering.

```bash
systemctl --user enable ai-campaign.service
sudo loginctl enable-linger "$USER"
loginctl show-user "$USER" -p Linger
systemctl --user is-enabled ai-campaign.service
```

Lingering affects other user services too. Disk unlock may still be needed. Keep the host awake while benchmarking. Boot and logout were not tested on the reference machine. A temporary user service was tested with a forced worker kill and automatic restart. No agent session is restarted by this service.

Before starting a different campaign, stop the worker, confirm the lock is idle, disable its boot activation if enabled, and archive the entire state directory under a unique name. Run the new-campaign steps again. Do not delete the lock or database to resolve contention.

## Job contract

Inspect `python3 orchestrator/make_plan.py` for the default plan or [the offline plan](../configs/recovery-demo.json) for a smaller example. Use `python3 orchestrator/campaign.py init /path/to/reviewed-plan.json` for a custom plan. Plans run Python scripts with your user privileges. Review them before use.

- Define a JSON object with a `jobs` list. Each entry has a unique `name`, a Python `script`, and optional string lists `args` and `runtime`. Paths are relative to the checkout or use absolute paths or a leading tilde.
- List additional hashed inputs in `files` and pinned files in `weights` as a path-to-SHA-256 map. Declare every relevant dependency, including versions, local runtime libraries and template files. Set `hardware: false` only for host-independent jobs.
- Place prerequisites before dependents and list their names in `needs`. With `select: true`, only the fastest passing parent advances. Its runtime arguments replace the target runtime arguments. Keep each selection group on a single engine and weight pack.
- Use `ram_mib` and `vram_mib` for admission, and `timeout` and `stall` for second limits. The default plan checks GPU 0. Target timeout uses the pilot duration with a safety margin and a configured cap.
- Store files in the directory given by `JOB_DIR`. Put required relative filenames in `artifacts`. Touch `progress` on actual progress during quiet work. Keep subprocesses in the job process group. Write diagnostics to stderr.
- Print one JSON object to stdout. For example, `{"passed":true,"checks":{"context":true},"decode_tps":150,"elapsed_s":20}`. The pass flag must agree with every boolean check. Exit 0 for a measured result, including quality failures.
- Exit 75 for a transient error. Timeouts, stalls and interruptions also qualify for a second attempt. Two automatic attempts are allowed per identity. Manual retry authorizes another attempt without deleting earlier records.
- Exit 42 for out-of-memory. After cleanup the worker checks RAM and VRAM against the pre-job readings. If memory recovers, an optional `fallback` list replaces only runtime arguments under a fresh ID. The supplied Basalt plan already screens its runtime alternatives separately. Undeclared or unrecovered fallbacks remain visible as failures.

## Offline verification

```bash
python3 -m unittest discover -s tests -v
```

Tests use temporary homes, synthetic data and a loopback mock. They cover forced interruption, duplicate refusal, missing or damaged evidence, changed inputs, invalid output, stalls, pause, stop, bounded retries, simulated memory exhaustion, selection and report regeneration. No model download, GPU generation or live server credentials are involved.

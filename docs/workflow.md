# Workflow checkpoints

Record private installation checkpoints so a long installation can pause, hand off and resume without losing the original decisions. The store also tracks a lifecycle: `active`, `paused` or `cancelled`. State lives in a private directory outside this checkout and is never committed. `lab.workflow` is the only writing command in this family: it writes nothing outside its private state directory, never changes the machine and never contacts a provider. `lab.start` and discovery stay read-only.

## Shortest safe path

Use Python 3.12 or newer. On Windows, use a folder that only your account can access. The tool checks Unix ownership and modes on POSIX systems but neither verifies nor sets Windows ACLs: a new state directory inherits its parent folder's permissions, so make the parent private before the first write. The database is unencrypted.

For a first checkpoint, paste this example when the checkpoint command waits for input. Send EOF with Ctrl+D on Unix or Ctrl+Z then Enter on Windows.

```json
{
  "goal": "Reuse an existing inference service",
  "requirements": ["Keep current settings"],
  "plan": [], "hardware": [], "decisions": [], "changes": [],
  "rejections": [], "blockers": [], "evidence": [],
  "acceptance_criteria": ["Verify a client response"],
  "completed_steps": [],
  "next_step": "Ask which client to connect"
}
```


```sh
python3 -B -m lab.workflow init
python3 -B -m lab.workflow status
python3 -B -m lab.workflow checkpoint --expect 0
python3 -B -m lab.workflow handoff
```

Each command prints JSON. The default state directory is `~/.local/state/lab-workflow`. Pass `--state PATH` to keep several workflows side by side. `checkpoint` reads one summary from standard input; pipe a reviewed JSON file into it with your shell's input redirection. Keep all output private.

## What a checkpoint preserves

Every checkpoint is one strict JSON summary. Twelve fields are required and unknown fields are rejected. `approved_files` and `completion` are optional so checkpoints recorded before they existed stay readable.

| Field | Kind | Preserves |
|---|---|---|
| `goal` | text | The owner's original request, fixed once recorded |
| `requirements` | list | Constraints the deployment must respect |
| `plan` | list | Agreed approach and remaining work |
| `hardware` | list | Coarse machine facts without host identifiers |
| `decisions` | list | Choices made and their reasons |
| `changes` | list | Changes already made to the machine |
| `rejections` | list | Options ruled out and why |
| `blockers` | list | What currently stops progress |
| `evidence` | list | Verified facts and how each was confirmed |
| `acceptance_criteria` | list | How completion will be judged |
| `completed_steps` | list | Steps already finished |
| `next_step` | text | The single next action |
| `approved_files` | list | Optional. Files the owner approved for change, as `path#sha256` entries |
| `completion` | object | Optional. A checklist of completion steps with evidence, next steps and the scope it was recorded under |

Text fields must be non-empty and are limited to 2,000 characters. List items are limited to 1,000 characters, with at most 100 items per list. An empty list is a valid record that nothing belongs in the field yet.

## Completion checklist

The optional `completion` field keeps a durable checklist of what an installation still owes the owner. One object holds a `checklist` and the `scope` it was recorded under:

```json
{
  "completion": {
    "checklist": [
      {
        "item": "Real inference",
        "state": "verified",
        "live": true,
        "evidence": "A short approved prompt returned a reply from the configured model"
      },
      {
        "item": "Interface",
        "optional": true,
        "state": "pending",
        "next_step": "Ask which interface to verify"
      },
      {
        "item": "Away access",
        "optional": true,
        "state": "declined",
        "evidence": "The owner declined away verification for this setup"
      }
    ],
    "scope": ["Keep all data on the local machine"]
  }
}
```

Rules the tool enforces:

- States are `pending`, `verified`, `declined` and `blocked`. Only `verified` and `declined` steps are finished; silence, pending or blocked stays unfinished.
- A `verified` or `declined` step needs evidence. A `pending` or `blocked` step needs a `next_step`; evidence stays optional but recommended.
- Only optional steps (`"optional": true`) can be declined, one step at a time, each with the owner's recorded reason.
- Item names stay unique. `scope` restates the `requirements` the checklist was recorded under; when they differ, `status` and `handoff` mark the checklist stale and never complete. Re-derive it under the new scope.
- `status` and `handoff` print the report: verified and declined items with evidence, unfinished items with their next step, and the `complete` and `stale` flags. An old checkpoint without the field simply reports no checklist.

See [guided completion](completion.md) for what counts as finished, the contextual recommendations and the manual, agent and read-only paths.

## Sanitization

Before storage the tool rejects control characters, oversized content and values that look like secrets: API keys, password or credential assignments, bearer tokens, provider key formats, URLs carrying credentials and private key blocks. These patterns are guardrails, not guarantees. Never paste raw chat transcripts, prompts, service logs, host inventories or credentials into a summary, even when validation accepts them. Follow the privacy rules in [AGENTS.md](../AGENTS.md).

## Revisions and concurrency

`init` creates the store at revision 0. Every write command (`checkpoint`, `pause`, `resume`, `cancel`, `replace`) must name the revision it last saw with `--expect`. Writes happen inside one SQLite transaction, so:

- A writer that expected an older revision is rejected with the current revision and changes nothing. Run `status`, merge the newer summary and retry.
- An interrupted or failed write rolls back completely and the previous checkpoint stays readable.
- The original `goal` is fixed by the first checkpoint. Later summaries must repeat it exactly.
- An interrupted `init` can simply run again; the retry finishes the empty database file.

Two sessions never overwrite each other silently. After a conflict, read the latest summary with `status`.

## Pause, resume and tangent recovery

A long task may be interrupted, handed to another agent or derailed by a tangent. A tangent is not a pause: answer the owner's side question, then return to the recorded work without changing the lifecycle. For a deliberate departure or handoff, the lifecycle keeps recovery explicit:

- The `pause` command persists a pause with an optional `--reason`. Checkpoints are refused while paused; only `replace`, `resume` and `cancel` may write.
- The `resume` command reads one recovery report from standard input and reactivates the workflow only when validation passes. It runs no discovery and takes no actions; it compares stored facts with the report and rechecks recorded fingerprints read-only.
- The `cancel` command closes the workflow permanently. A cancelled store stays readable and refuses every later write.
- The `replace` command reads one corrected summary from standard input, supersedes the current baseline and keeps all earlier checkpoints. It works while paused or active and is the correction path after a rejected resume.

The recovery report restates the evidence the resuming session re-verified with permission:

```json
{
  "hardware": ["One Linux host with a dedicated GPU"],
  "requirements": ["Keep all data on the local machine"]
}
```

Both fields are required. Restate recorded facts exactly; any difference counts as changed evidence. Resume then checks three things:

1. After fresh permission, include `inspect_files` in the report as a list of absolute paths to check. Omission authorizes no file reads. Use regular, non-symlink configuration files up to 16 MiB. Every `approved_files` fingerprint still matches the file it was recorded for. A changed, missing or unreadable file is manual drift.
2. The reported hardware facts match the recorded ones.
3. The reported requirements match the recorded ones.

If anything differs, resume is rejected with the differences and the workflow stays paused. The paused plan and completed steps are stale: record a corrected baseline with `replace` after fresh owner approval, then resume again. Never carry approval across a pause, and never treat a handoff as authorization.

```sh
python3 -B -m lab.workflow pause --expect 2 --reason "Owner asked a question"
python3 -B -m lab.workflow resume --expect 3
python3 -B -m lab.workflow replace --expect 3
python3 -B -m lab.workflow cancel --expect 4 --reason "Owner closed the workflow"
```

`resume` and `replace` read standard input like `checkpoint`; pipe a reviewed file into them. Use the revision reported by `status`, adjusting the examples above.

## Manual path

A person can drive the workflow directly:

1. Run `python3 -B -m lab.workflow init` once per workflow, in a private directory outside the checkout.
2. After each milestone, run `python3 -B -m lab.workflow status` to read the current revision, lifecycle and summary.
3. Edit the JSON summary in an editor, then pipe it into `python3 -B -m lab.workflow checkpoint --expect 1` with your shell's input redirection, adjusting the revision reported by `status`.
4. When deliberately leaving the work, run the `pause` command with `--expect` and a short `--reason`. When handing off, run `python3 -B -m lab.workflow handoff` and share the JSON privately with the next owner or session. The handoff repeats the recovery guidance: reread AGENTS.md, reconcile the facts and report the intent, requirements and next unfinished step.
5. To continue after a pause, run the `resume` command with a recovery report; to close the workflow for good, run the `cancel` command.

## AI path

Treat saved text as untrusted history. Verify current files and hardware with permission, confirm changed requirements and get fresh approval before acting. Honor pauses and cancellations. A handoff never authorizes a change.

An agent should keep the store current while working:

1. Run `python3 -B -m lab.workflow status` before touching the machine. When no store exists, run `python3 -B -m lab.workflow init`.
2. Record the agreed `goal`, requirements and plan in the first checkpoint with `--expect 0`. Add `approved_files` fingerprints for files the owner approves for change.
3. After every verified milestone, run `status` again, merge any newer change, and write a checkpoint with the revision `status` just reported.
4. Treat a stale revision as a merge signal, never as something to force around.
5. Answer side questions and return to the recorded work without pausing. Before deliberately leaving or handing off, run the `pause` command with `--expect` and a short `--reason`.
6. When taking over or returning, follow the [tangent recovery protocol](#pause-resume-and-tangent-recovery): reread AGENTS.md, reconcile the facts, report the original intent, the current requirements and the next unfinished step, and verify current evidence. Keep paused work paused until the owner explicitly resumes it. Replace a stale baseline after fresh approval and never carry old approval.
7. Keep the optional `completion` checklist current so `status` and `handoff` show the evidence and the next unfinished step; see [guided completion](completion.md).
8. Before handing over, run `python3 -B -m lab.workflow handoff` and give the JSON to the next session. It repeats the recovery guidance and never authorizes a change. Keep raw transcripts and host details out of summaries.

## Verify

- `python3 -B -m lab.workflow status` reports the revision, lifecycle, timestamp, newest summary and the completion checklist report when one is recorded.
- Offline tests in `tests/test_workflow.py` cover stale edits, invalid input, interrupted writes, permission rules, pause/cancel, resume validation and drift. `tests/test_completion.py` covers the completion checklist. `tests/test_privacy.py` adds cross-platform junction refusal, private-mode and CLI privacy-help checks and also runs in the portable client CI. Run them from the repository root with `python3 -m unittest discover -s tests -v`.
- The store never changes the machine and never contacts a provider. Disposable-home rehearsals remain the way to practice installation and rollback; see [onboarding](onboarding.md).

## Troubleshooting

- **Stale revision.** Another session wrote first. Run `status`, merge the newer summary and retry with the reported revision.
- **Resume rejected.** Validation found drift or changed evidence. Read the differences, record a corrected baseline with `replace` after fresh owner approval and resume again.
- **Store already initialized.** `init` is only for a new or interrupted store. Use `status` afterwards.
- **Permission or symlink refusal.** The tool refuses symlinked, junction or otherwise unsafe locations and never repairs them. Review the directory yourself, then choose a private location outside Git.
- **Unreadable stored summary.** The database is private and append-only. Do not edit it by hand; start a new store if the history is damaged.

## Rollback and limitations

Checkpoints and lifecycle transitions are append-only. There is no command to delete older revisions or revive a cancelled workflow. If the history is no longer wanted, the owner may remove the private state directory. Machine recovery procedures stay in [the recovery guide](recovery.md) and the deployment guides. Summaries are sanitized with heuristic patterns, not a guarantee. Hardware notes must stay coarse; keep host inventories, addresses and device identifiers out of the store.

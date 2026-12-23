# Update an existing installation

For a major transition, follow the [0.x to 1.x migration](stable.md#move-from-0x-to-1x). A release changes the toolkit in
Git. Your deployed OpenCode files, models and services stay where they are
until you choose a change. Subscribe to **Watch → Custom → Releases** on
[GitHub](https://github.com/youpi0214/local-llm-lab) for notifications.

Run from a trusted checkout with Python 3.12+ and Git. On Windows substitute
`py -3` for `python3`. Close active clients and installers before changes.
The first upgrade from v0.9.0 requires a new checkout. Use the
[release page](https://github.com/youpi0214/local-llm-lab/releases) to
choose a published tag, then run the following from a parent directory.
Replace TAG with the exact tag including v.

```sh
git clone --branch TAG --depth 1 https://github.com/youpi0214/local-llm-lab.git local-llm-lab-next
cd local-llm-lab-next
git describe --tags --exact-match
git status --short
```

Confirm a clean checkout and the expected tag. Follow
[apply from the current checkout](#apply-from-the-current-checkout) for an
existing managed OpenCode installation. Otherwise use the new toolkit from
its own directory and preserve the old one.

## Update modes

The default is `notify`. The first command displays your current mode.
Choose only one of the remaining commands to change it.

```sh
python3 -B -m lab.update mode
python3 -B -m lab.update mode off
python3 -B -m lab.update mode notify
python3 -B -m lab.update mode automatic
```

- `off` never polls.
- `notify` reports a newer tag and suggests a review.
- `automatic` may apply a release as well, but only when it qualifies as an
  automatic patch. Every other update waits for your approval.

Mode changes are stored privately under `~/.local/state/local-llm-lab/` and
reset the check timer. If updates.json is unreadable, preserve it privately,
move it aside and choose a mode again.

## On-use cadence

Run `python3 -B -m lab.update sync` at the start of an authorized maintenance
session. The shorter `python3 -B -m lab.update` does the same thing. It runs at
most one check per day, and only when you run it. There is no background
service or hook. A failed poll still consumes the day, so a broken network
cannot cause a retry loop. For a one-off comparison, run
`python3 -B -m lab.update check`.

## Startup notices

Run `python3 -B -m lab.maintenance opencode` from the toolkit to start
OpenCode and check for updates in a separate short-lived process. The client
starts without waiting for the network. To opt out, start OpenCode normally.
Other clients can run `python3 -B -m lab.maintenance launch` manually for a
single foreground check. No background service or plugin hook is installed.

The check stays silent when
the update mode is `off`, when `LAB_OFFLINE=1` is set, when the daily check is
not due, or when another startup already holds the private lock under
`~/.local/state/local-llm-lab/`. A failed check consumes the day like a
successful one, so a broken network cannot cause a retry loop. A notice only
points at `python3 -B -m lab.update review`; it never installs, stages or
runs release code.

`python3 -B -m lab.maintenance inventory` reviews this checkout, the managed
OpenCode client and any recorded services without network access. It reports
each version, the release-notes links, whether compatibility is verified or
still unknown, drift, unfinished transactions and the safe next step. Service
versions stay unknown until you verify them with
`python3 -B -m lab.deploy server`; the inventory never queries, starts or
executes services.

## Agent or manual maintenance

Both paths reach the same verified outcome. In the agent path the toolkit may
run the commands and show the evidence, but you approve every change. The
manual path runs the same commands yourself. Read the full release notes
before approving anything.

| Step | Agent path | Manual path |
|---|---|---|
| Approval | The agent runs review and preview, shows the summary, changelog, drift and eligibility, then waits for your exact version and commit. | You run `python3 -B -m lab.update review VERSION` and `python3 -B -m lab.update preview`, then read the notes yourself. |
| Backup | The agent keeps the private transaction backups and the previous checkout and never deletes them to pass a check. | You keep `~/.local/state/local-llm-lab/` private and preserve the old checkout folder. |
| Installation | The agent confirms download and restart uncertainty, then applies only the approved version and commit. | Run `python3 -B -m lab.update upgrade VERSION --commit SHA` for the approved client. |
| Verification | The agent reports `python3 -B -m lab.deploy status`, reload guidance, failures and unknowns. | You run `python3 -B -m lab.deploy status` and `opencode reload` when idle. |
| Rollback | The agent proposes `python3 -B -m lab.update rollback` with evidence and waits for approval. | You run `python3 -B -m lab.update rollback` from the previous checkout. |
| Unsupported components | The agent reports the blocker and stops; it never substitutes another engine, service or client. | You follow the release notes or a manual migration and keep the old setup. |

The [limits](#limits), [Recover](#recover) and
[Approve an upgrade](#approve-an-upgrade) sections apply to both paths.

## Privacy and offline use

The explicit `check` command lists Git tags even in off mode. Online sync,
review, stage and upgrade also verify publication through the GitHub API.
They send no hardware inventory. GitHub receives network metadata and the
requested tag. Git uses HTTPS without user Git configuration or prompts.
A network failure, API rate limit or inaccessible tag stops the operation.
A verified Git object and matching release metadata establish consistency
with the official repository. There is no independent signature check.
Only enable automatic mode if you trust the publisher and repository.

Setting `LAB_OFFLINE=1` blocks every network action. `check`, `sync`,
`review`, `upgrade` and `stage` then fail with a clear message. `preview`,
`apply`, `rollback`, `recover` and `mode` stay local.

## Review before approving

Replace VERSION with the exact tag, without the leading v. Review leaves managed
files untouched. Omit VERSION to select the latest stable tag.

```sh
python3 -B -m lab.update review VERSION
```

For a newer client, review temporarily fetches the selected tag and summarizes
intervening changelog entries when history is complete. It shows the release
link and eligibility. Read the full notes before approval. Detection of
breaking changes uses changelog conventions and can miss unmarked changes.

- `manual migration` — automated migration is unsupported. Follow the
  release notes and keep the old checkout. `upgrade` refuses this case.
- `automatic patch` — a pure patch release that automatic mode may apply.
- `approval required` — run the explicit upgrade below after you approve.

Automatic application requires the immediate next patch, explicit publisher
opt-in in `configs/client-release.json`, a supported OpenCode version, complete
history, at least one fix, no other change categories and no breaking warning.
Minor releases require approval. Missing metadata, unversioned installations,
major transitions or incompatible clients require manual migration.

## Approve an upgrade

`upgrade` requires the version and the exact 40-character commit that review
printed. It re-fetches that commit and fails if the tag moved. It uses the
installer from this checkout and only the selected release's payload.

```sh
python3 -B -m lab.update upgrade VERSION --commit SHA
```

Keep the supported OpenCode CLI and Node 24+ on PATH for managed upgrades.
The updater verifies metadata, client payload sizes and plugin syntax before
deployment. It never runs setup commands from the release. Check
`python3 -B -m lab.deploy status` and run `opencode reload` when idle.

To stage a verified toolkit without touching the current client, use `stage`
with a new destination folder. Keep the old folder for recovery.

```sh
python3 -B -m lab.update stage VERSION --commit SHA --destination ../local-llm-lab-next
```

The destination must be new and its parent must exist. Staging creates a detached Git checkout. Run planning commands from the staged folder.

## Apply from the current checkout

For changes already present in this directory, preview offline first. The
preview checks ownership and file hashes and lists changed files. Stop on
drift, review [policy edits](deployments.md#updates-and-rollback) in the
**old checkout** first, and never discard an edit to pass a check. Keep
private backups outside Git. An unmanaged installation requires [initial
setup or adoption](deployments.md).

```sh
python3 -B -m lab.update preview
python3 -B -m lab.update apply
opencode reload
python3 -B -m lab.deploy status
```

Confirm the original provider, permissions and routing mode privately, then
reopen the client.

## Limits

- These commands never replace inference engines, weights, systemd units,
  OpenCode itself or Zed. Check [server adoption](deployments.md) and
  [runtime recovery](runtime-separation.md) before a maintenance window.
- A recorded newer version blocks a downgrade.
- An unfinished transaction blocks deployment and sync. Close other
  installers and run `python3 -B -m lab.update recover` first.
- An active consultation blocks apply, rollback and recovery.

## Recover

If an update changed the installation and verification fails, close the
client and restore the latest update from the new checkout.

```sh
python3 -B -m lab.update rollback
opencode reload
```

Check `python3 -B -m lab.deploy status` from the previous checkout. Rollback
restores one update including its prior receipt and switches automatic mode
to notify before restoring. It refuses unrelated install transactions and
subsequent edits. On failure keep both checkouts and the
[private transaction directory](platforms.md#installed-paths) for inspection.

### Interrupted installation or update

The installer journals changes before replacing managed files and attempts to
restore the previous transaction when validation fails. These checks do not
establish live inference.

If a process stopped, close other installers and consultations first.

```sh
python3 -B -m lab.update recover
```

Recovery restores previous files only when each file still matches its
before or after hash. It refuses unknown edits. Preserve the private
transaction directory for manual review if the journal or backup is damaged.

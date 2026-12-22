# Update an existing installation

A release changes the toolkit in Git. Your deployed OpenCode files, models and
services stay where they are until you choose a change. Subscribe to **Watch →
Custom → Releases** on [GitHub](https://github.com/youpi0214/local-llm-lab)
for notifications. No polling service is required.

Give your agent this request.

> Check the latest stable tag against my checkout and managed client. Read the
> release notes for each intervening version. Keep my old checkout and settings.
> Show me the proposed changes and recovery plan. Wait for approval before
> applying them. Verify the result without starting inference unless requested.

## Choose a release

From v0.9.0 onward run the following with Python 3.12+ and Git. Use `py -3`
on Windows. Only **check** contacts the official GitHub repository. It lists
public version tags with Git using your configured network and credential
settings. It sends no inventory. A tag does not authenticate its publisher.

```sh
python3 -B -m lab.update check
```

For older versions or a failed check, consult the
[release notes](https://github.com/youpi0214/local-llm-lab/releases).
Choose a published stable tag and review migration instructions before
running code. Clone it alongside the existing repository into a new folder.
Replace TAG with the exact tag including its leading v.

```sh
git clone --branch TAG --depth 1 https://github.com/youpi0214/local-llm-lab.git local-llm-lab-next
cd local-llm-lab-next
git describe --tags --exact-match
git status --short
```

Confirm the expected tag and an empty status. Keep private catalogs and local
edits separate. Check them with the new planner first. Archive users can
extract the selected release into a fresh folder and check version.txt.
The local commands trust the files in this directory, including any edits.

If you only use discovery, planning or reports, run those commands from the
new checkout. Switch back to the previous folder to recover. Preserve old
reports and do not resume an active experiment with different code.

## Update a managed OpenCode client

Run on the client under the same account. Close active sessions and stop
other installers. The following preview is offline and writes no settings.

```sh
python3 -B -m lab.update preview
```

An unversioned receipt is normal for installations managed before v0.9.0.
The preview checks ownership and file hashes. It lists changed files or a
version-only transaction when client files already match. An unmanaged
installation requires [initial setup or adoption](deployments.md).
A recorded newer version blocks a downgrade.

If files drifted, stop. Review [policy edits and other changes](deployments.md#updates-and-rollback)
in the **old checkout** first. A mode change can cause policy drift. Never
discard an edit to pass the check. Keep private backups outside Git.

After approving the preview, apply from the same trusted folder.

```sh
python3 -B -m lab.update apply
opencode reload
python3 -B -m lab.deploy status
opencode plugin list
```

Expect matching files and no pending changes. Confirm the original provider,
permissions and routing mode privately. Reopen Zed. Run a small approved
local task to verify inference if desired. Repeating apply on matching files
and version creates no additional backup.

## Recover

If an update changed the installation and verification fails, close the
client and restore the latest update from the new checkout.

```sh
python3 -B -m lab.update rollback
opencode reload
```

Check `python3 -B -m lab.deploy status` from the previous checkout. Rollback
restores one update including its prior receipt. It refuses unrelated
install transactions and subsequent edits. A no-op creates no transaction,
so do not roll back after a no-op. On failure keep both checkouts and the
[private transaction directory](platforms.md#installed-paths) for inspection.

## Server and third-party software

These commands never replace inference engines, weights, systemd units,
OpenCode itself or Zed. Check [server adoption](deployments.md) and
[runtime recovery](runtime-separation.md) separately before planning a
maintenance window. Keep the running deployment intact unless the release
documents a compatible migration and you have authorized it.

### Interrupted installation or update

The installer journals changes before replacing managed files. It verifies
the file hashes, receipt, primary registration, policy binding and Python CLI
syntax before clearing the journal. A failed validation attempts to restore
the previous transaction. These checks do not establish live inference.

If the process stopped, first close other installers and consultations.
Run `python3 -B -m lab.update recover` from this toolkit. Recovery restores
the previous files only when each file still matches its before or after
hash. It refuses unknown edits. Preserve the private transaction directory
for manual review if the journal or backup is damaged.

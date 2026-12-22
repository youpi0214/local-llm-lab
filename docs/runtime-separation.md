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

## Plan a reversible cutover

The current manager deliberately refuses changes to either unit or the configuration. Running its rollback would restore the legacy links. A future migration needs a separate transaction that can restore the entire previous baseline.

1. Record the active process identity, unit and boot targets, binaries, library search paths, production settings, key location and all referenced model parts. Verify free space, access permissions, checksums and mount boundaries. Keep private evidence outside Git.
2. Choose stable user data locations. Keep immutable runtime assets and weights outside the checkout, private settings under the user configuration directory and the migration journal under private state. Carry forward the exact engine, dependencies, model and inference options. Never substitute the example profile.
3. Stage a new unit, profile, configuration and journal together. Check for remaining references in the staged files and their resolved targets. For large immutable weights on one filesystem, evaluate a reflink or a verified same-filesystem move during downtime. A hard link shares writes and cannot serve as an independent backup. Keep private keys out of archives and Git.
4. Obtain approval for a maintenance window. Drain requests and stop the one server before changing live paths. Never start a second GPU instance. Switch the verified files as one recoverable operation, refresh the user manager and start the same service. Roll back all links, settings and the journal if any check fails.
5. Verify authenticated discovery, effective sampling, chat, streaming, tools, UI, client routing, service enablement and a cold start. Retest with the old workspace unavailable during an approved recovery drill. Retain historical evidence separately. Obtain explicit approval before deleting anything.

No move, restart or deletion is performed by the inventory command.

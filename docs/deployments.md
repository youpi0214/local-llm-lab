# Manage an existing deployment

Run from the project root on the machine you want to manage. The Python commands need no new dependencies. The [portable client](platforms.md) targets OpenCode 2.6.6 JSON configuration. Basalt health checks require Linux. It does not change network routes, download models, edit Zed, install a provider or restart services.

## Client

1. Use [guided discovery](onboarding.md) and [client setup](clients.md) to establish a working endpoint. Verify the default OpenCode model and primary agent resolve to the intended **local** provider. Confirm title, summary and compaction models and check existing agent delegation rules separately. The module does not remove other routes to the cloud.
2. Read the [policy and privacy boundaries](../modules/opencode/README.md). Preview from the client checkout.

```sh
python3 -m lab plan --profile client
python3 -m lab.deploy preview
```

The manager expects an existing `~/.config/opencode/opencode.json` with an explicit default_agent, primary agent model and matching top-level model defined in providers. For JSONC or a different layout use the manual module instructions. Resolve outstanding consultations first. Existing unmanaged files at the module destinations stop installation.

3. After reviewing the changes and obtaining approval, run the following in an idle client.

```sh
python3 -m lab.deploy install
opencode reload
opencode plugin list
python3 -m lab.deploy status
oc-hybrid status
```

The manager binds the selected primary to the policy, appends the module instructions, registers the plugin directory and installs the CLI under `~/.local/bin`. It preserves existing permissions, providers, MCP servers and unrelated agent settings. A new installation starts locally. Confirm a small local task before opting into external processing. Check actual available models and OAuth in OpenCode before selecting automatic mode.

**Migrating the earlier Framework installer.** Add `--adopt` to both preview and install only for a verified legacy deployment. This requires the earlier private installed.json to match all managed files. Adoption preserves the existing mode, including automatic routing if already enabled. Use the repository's manager going forward. Keep the old deployment and backups for recovery.

## Updates and rollback

For a new toolkit release, follow the [managed update guide](updates.md) before changing a checkout. The commands below also cover initial installation recovery.

Run status after changing the checkout. The first comparison checks the installed files against the last recorded deployment. The preview then shows changes a new install would make. A policy edit, including a CLI mode change, is reported as drift. Review it and run preview and install to keep it as the new baseline. Other file changes require manual reconciliation. The manager refuses to roll back over modified files. Reapplying unchanged content produces no new backup.

```sh
python3 -m lab.deploy rollback
opencode reload
```

Rollback restores one transaction, including the previous private settings. If the CLI was newly installed it is removed. Each backup under `~/.local/state/local-llm-lab/opencode/` includes a transaction record and the previous files. Keep this directory private, as the OpenCode settings can contain credentials. If interrupted by a power loss, inspect the latest transaction and compare its before and after hashes with current files before manually restoring affected files. Files are replaced atomically one at a time. The manager does not coordinate concurrent installs. Do not use two installers simultaneously.

## Server

For a working Basalt installation, record only the existing systemd **user** unit names and the path to its private key. Create `~/.config/local-llm-lab/server.json` outside the repository using [the example](../configs/server.example.json). Keep this file and the key accessible only to the owner. Do not copy the key into the profile. Include WebUI and search units if deployed. Use the exact names from the local service manager.

```sh
python3 -B -m lab plan --profile server
python3 -B -m lab.deploy server
```

Alternatively supply `--profile PATH`. The check verifies the specified services and calls the existing loopback Basalt check on port 18730. This covers the pinned model alias, context, authentication, discovery and effective temperature. A different engine needs its own health adapter. This check does not load a model, invoke web search, tune inference or prove successful chat generation. A positive service state by itself does not verify the WebUI frontend. Follow the selected integration's own checks.

### Adopt a linked Basalt service

Use this path on a Linux server that already serves the reference Qwen4 profile. The manager transfers ownership of the systemd links to a private copy of your existing unit. Keep the original service file, engine, libraries, model files, key and production configuration in place. The original directory remains a runtime dependency until a separate [runtime migration](runtime-separation.md) has been verified. Do not delete or rename it.

The first entry in the private profile must identify a linked service under `~/.config/systemd/user/`. Its single direct `basalt serve` command must supply `--config` and `--api-key-file` with absolute or `%h/` paths. The key must match the profile. The optional boot link is under `default.target.wants/`. Review any other enablement links manually. Additional listed services receive health checks only. Regular unit files, wrappers, drop-ins and other engines can continue using their existing management tools.

#### Preview

Run from a trusted checkout on the server. Review the original service privately, including its executable, environment and dependencies. Check for unrelated pending user-unit changes before reloading systemd. Do not paste unit contents into a chat or commit them.

```sh
python3 -B -m lab.deploy server
python3 -B -m lab.server preview
```

Preview checks the active unit, profile, production inputs and authenticated endpoint. It reports the number of links that would change. Resolve unexpected paths, pending reloads and health failures before proceeding.

#### Adopt and verify

After approval, record the existing process ID and enablement state. Substitute the first service name from your private profile.

```sh
unit=basalt.service
systemctl --user show "$unit" -p MainPID -p UnitFileState
python3 -B -m lab.server adopt
systemctl --user daemon-reload
python3 -B -m lab.server status
systemctl --user show "$unit" -p MainPID -p UnitFileState -p NeedDaemonReload
```

The process ID and enablement should be unchanged and `NeedDaemonReload` should be `no`. Reloading refreshes the user manager's unit definitions. It does not restart inference. Repeat adoption checks the same baseline. Use `scripts/check.py --key-file PATH --chat` for an optional real chat, streaming and tool-call test. This can load the model.

#### Recovery

The private directory `~/.local/state/local-llm-lab/server/` holds one managed service, a lock and the journal `current.json`. Keep it private and persistent. The journal records the original link targets and hashes of the unit, profile and production configuration. The manager never copies the key file. It does not fingerprint model weights or engine binaries.

Each link replacement is atomic. A failed adoption attempts to put the changed links back. After an interruption, run `status` and use `adopt` to finish or `rollback` to restore the recorded links. When a file or link has drifted, inspect and reconcile the differences privately. Do not overwrite a user's edits to make a check pass.

```sh
python3 -B -m lab.server rollback
systemctl --user daemon-reload
python3 -B -m lab.deploy server
```

Rollback archives the journal as `restored.json` and retains the private unit copy. If the endpoint is unavailable, rollback reports the health failure after restoring the links. Check the original links and refresh systemd before diagnosing the outage. Use the read-only server check after rollback.

#### Verification coverage

Run `python3 -m unittest discover -s tests -p test_server.py` for disposable filesystem tests with simulated systemd and health checks. These exercise adoption, repeated runs, configuration drift, failed link replacement, interruptions and rollback. The reference tower also passed live adoption, unit validation, user manager reload, unchanged process and enablement checks, authenticated discovery, chat, streaming and tool calls. Live rollback and reboot were not exercised.

## Support matrix

| Capability | Evidence |
|---|---|
| Linux x86-64 discovery on client and server | Real Intel integrated client and NVIDIA server |
| NVIDIA CSV, Intel and AMD fallback, missing utilities | Offline fixtures plus live Linux NVIDIA and Intel checks |
| macOS and Windows clients | Native CI discovery, install, CLI, ACP and rollback with synthetic replies. GPU variants use fixtures. |
| Basalt and Qwen4 | Reference deployment with an existing authenticated endpoint |
| OpenCode local routing | Linux deployment, CLI and ACP protocol smoke tests |
| Specialist routing | Offline SDK tests in this repository. The predecessor used real OAuth calls. No automatic frontier tests in CI. |
| Other inference engines, coding agents and cloud providers | No production adapters in this release |

The discovery catalog, client model selection and engine binaries are separate. Adding a model to the catalog enables planning only. Do not infer hardware or agent support from a configuration file.

See [retiring a legacy workspace](runtime-separation.md) for the read-only dependency audit and cutover prerequisites.

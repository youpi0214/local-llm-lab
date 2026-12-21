# Manage an existing deployment

Run from the project root on the machine you want to manage. The Python commands need no new dependencies. The manager targets Linux, OpenCode 2.6.6 JSON configuration and the bundled Basalt health check. It does not change network routes, download models, edit Zed, install a provider or restart services.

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

## Support matrix

| Capability | Evidence |
|---|---|
| Linux x86-64 discovery on client and server | Real Intel integrated client and NVIDIA server |
| NVIDIA CSV, Intel and AMD fallback, missing utilities | Offline fixtures plus live Linux NVIDIA and Intel checks |
| macOS and Windows discovery | Mocked platform tests only |
| Basalt and Qwen4 | Reference deployment with an existing authenticated endpoint |
| OpenCode local routing | Linux deployment, CLI and ACP protocol smoke tests |
| Specialist routing | Offline SDK tests in this repository. The predecessor used real OAuth calls. No automatic frontier tests in CI. |
| Other inference engines, coding agents and cloud providers | No production adapters in this release |

The discovery catalog, client model selection and engine binaries are separate. Adding a model to the catalog enables planning only. Do not infer hardware or agent support from a configuration file.

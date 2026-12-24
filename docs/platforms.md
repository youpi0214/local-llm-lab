# Platforms: the portable OpenCode client

Install and verify the local-first OpenCode hybrid module on Linux, macOS
and Windows ([module guide](../modules/opencode/README.md)). The manager
edits an existing client in place, keeps verified backups and rolls back cleanly.

## Prerequisites

- Native Python 3.12+, no extra packages. Run commands from the checkout
  root; on Windows use `py -3` or `python` for `python3`.
- A working OpenCode client (reference: 2.6.6, JSON config) with a trusted
  provider configured via [clients](clients.md#opencode). A provider name
  never proves where inference runs.
- The manager expects `~/.config/opencode/opencode.json` with an explicit
  `default_agent`, a primary model and a matching top-level model in
  `providers`. JSONC or other layouts need the manual module steps.
- The OpenCode CLI on PATH (or `--binary PATH`) for the smoke test.

## Install

```sh
git clone https://github.com/youpi0214/local-llm-lab.git
cd local-llm-lab
python3 -m lab plan --profile client
python3 -m lab.deploy preview    # review, then install when idle
python3 -m lab.deploy install
opencode reload
opencode plugin list
python3 -m lab.deploy status
oc-hybrid status
```

On Windows the CLI has no executable extension; check it with
`py -3 "$HOME/.local/bin/oc-hybrid" status`. New installs start in local mode.

## Installed paths

| Path | Content |
|---|---|
| `~/.config/opencode/opencode.json` | Your config, edited in place: plugin entry and appended instructions |
| `~/.config/opencode/plugins/hybrid/` | index.ts, provider.mjs, router.mjs |
| `~/.config/opencode/hybrid.json` | Private routing policy |
| `~/.local/bin/oc-hybrid` | Status and mode CLI |
| `~/.local/state/local-llm-lab/opencode/` | Manifest, backups, transaction records |
| `~/.local/state/oc-hybrid/events.jsonl` | Local routing metadata |

## Backups and rollback

Each install saves the previous files and a `transaction.json` record under
`~/.local/state/local-llm-lab/opencode/`. Rollback re-checks hashes,
restores one transaction and refuses over edited files. Keep this directory
private: OpenCode settings can contain credentials.

**Windows ACL caution.** Private modes (0600/0700) apply on Unix only; on
Windows files inherit the parent directory's ACL. Keep `~/.config/opencode`
and the state directories private.

## Verification levels

| Check | Covers | Does not cover |
|---|---|---|
| Native CI matrix: `portable` job on ubuntu, windows and macos runners | `scripts/test_portable.py`: native discovery, `doctor --export`, client plan, adapters, rollback, aftercare, guide and private-path suites; policy tests on non-Linux; the client smoke below with pinned CLI 2.6.6 | Real hardware inference, a real server or a model |
| `python3 -B scripts/client_smoke.py` | Loopback fixture in a disposable home: install, rollback, CLI reply, ACP v1 `initialize`, `session/new` and `session/prompt` round trips | Real inference, the Zed GUI |
| A full Zed GUI session | Manual observation only | Anything automated |

Native discovery reads the runner hardware. Client checks use fixtures
without contacting an inference provider. The smoke run answers from fixed
synthetic data on 127.0.0.1. No production adapters exist for other inference
engines or cloud providers ([support matrix](deployments.md#support-matrix)).

## Doctor report and export

`python3 -m lab doctor` prints a read-only report to stdout: local discovery utilities run, without
service queries or network calls. Tool states mean PATH visibility, not
working applications; unknown stays unknown. `python3 -m lab doctor
--export` prints a sanitized summary to stdout too; nothing reaches disk.
The export keeps coarse memory bands, validated labels and doctor-authored
sentences, dropping exact capacities, GPU names and host strings. Review before sharing. Unusual hardware combinations can still identify a machine.

For a reproducible example with no hardware discovery, run
`python3 -m lab doctor --simulate examples/hardware/apple-silicon.json --export`.
The report marks the result as simulated.

## Opt-in manual validation

Run these only on a machine approved for changes; they touch real settings and can load models.

1. `preview` and confirm the listed changes match your intent.
2. `install`, then `opencode reload`, `opencode plugin list`, `status`.
3. Start a small local task; `oc-hybrid stats` should show local-only turns.
4. Rehearse recovery: `python3 -m lab.deploy rollback`, then `status`.
5. With Zed configured: open a new thread and confirm the selected model.

## Zed agent server (optional)

Merge into Zed's `settings.json`, keeping your existing entries and other
agent servers; the agent uses the same OpenCode executable as the terminal:

```json
{ "agent_servers": { "opencode": { "type": "custom", "command": "opencode", "args": ["acp"] } } }
```

Use a command that resolves to your installed OpenCode executable. The
repository's checks exercise the ACP protocol headlessly, not the Zed GUI.

## Limitations

- Basalt server verification and adoption need Linux with systemd. Run
  `python3 -m lab.deploy server` on the inference host only.
- Campaign workers, the systemd service model and the Bubblewrap sandbox
  used by `lab/evaluate.py` scoring are Linux-only. Doctor does not probe
  them. On other platforms service and sandbox state stays unknown.
- CI uses hosted machines. Real GPU inference and everyday desktop use on
  macOS and Windows still require independent verification.

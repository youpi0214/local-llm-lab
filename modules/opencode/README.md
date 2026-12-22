# Local-first OpenCode module

This optional module uses OpenCode v2's plugin SDK. It is independent of the benchmark queue in `orchestrator/`. The reference client runs OpenCode 2.6.6 on Linux. Existing project rules and tool permissions still apply.

```mermaid
flowchart TD
  Terminal --> Main[OpenCode local primary]
  ACP[Zed ACP] --> Main
  Main --> Work[Inspect, edit and test locally]
  Work --> Main
  Main --> Gate{consult policy and OAuth checks}
  Gate -->|blocked or offline| Main
  Gate -->|implementation| Sol[Sol specialist]
  Gate -->|design or unresolved Sol| Astra[Astra specialist]
  Sol --> Main
  Astra --> Main
```

For [Linux, macOS and Windows clients](../../docs/platforms.md) use the [deployment manager](../../docs/deployments.md) for preview, backups and rollback. The manual instructions below describe the same file layout.

## Before enabling

1. Configure and verify a trusted local model with tool calling using [the client guide](../../docs/clients.md). Check the actual endpoint behind the selected provider. A provider name cannot prove where inference runs.
2. Verify the default agent, model and auxiliary agents. Audit other plugins, provider overrides and agent permissions. Disable independent cloud routes for confidential work. Confirm the project permits sending selected evidence to external processors before opting in.
3. Back up the settings. Install the contents of `plugin/` together as `~/.config/opencode/plugins/hybrid/`. Merge the directory URI into the OpenCode plugins list and append [the instructions](instructions.md) to the existing primary system prompt. Avoid duplicate registration. Copy [the policy](policy.json) to `~/.config/opencode/hybrid.json` with private permissions. Match primary agent, providerID and id exactly. Install `oc-hybrid` as an executable on your PATH. Never overwrite a different plugin or existing policy blindly.
4. Run `opencode reload` and `opencode plugin list`. Start a fresh local task in a disposable repository. Verify the intended model and the absence of consultations with `oc-hybrid stats`. Only then consider external advice. For manual removal restore the saved settings and move the added plugin directory outside OpenCode's scan path.

## Controls

New installations default to local. Use `oc-hybrid status` to inspect the effective file and `oc-hybrid local`, `oc-hybrid manual` or `oc-hybrid auto` to switch global mode. Changes apply to subsequent prompts. Manual mode permits explicit consultations only. The provider adapter requires one healthy OpenAI OAuth connection and a matching discovered model and effort. It rejects API key and endpoint environment overrides. Use `opencode auth list` and `opencode models` to verify availability before configuring specialist IDs. There is no bundled account or API key.

| Prompt prefix | Purpose |
|---|---|
| [local] | Disable consultations in this session |
| [auto] | Clear session privacy override subject to global settings |
| [manual] | Suppress automatic consultation for this turn |
| [sol] | Ask for implementation advice |
| [astra] | Ask for architectural advice |
| [review] | Ask for critical review of current changes |
| [resume] | Rebuild a pending request with fresh evidence |

The model assesses complexity. The plugin also identifies high-risk design requests, changes across directories and repeated failures of the same validation command. Two distinct edits followed by matching failures or three matching failures request Sol. Failed Sol advice can trigger Astra. These patterns approximate risk and progress. The primary still has to prepare a safe, useful handoff and validate any recommendations.

Each user turn allows three consultation attempts across two tiers. One lock serializes requests. The default router retries zero times. Native transport may have separate retries. On provider failure the router saves a pending marker and waits 30 minutes. Resume in the affected session after recovery. Use `oc-hybrid retry` only to clear cooldown early. Change thresholds, model IDs and effort in the private policy. The adapter accepts low, medium or high if listed by OpenCode. Role names remain stable across ID changes.

## Data boundaries

The tool accepts objective, criteria, constraints, evidence, attempts and question plus a routing reason. It sends only the six evidence fields in a bounded prompt to stateless generation. The default limit is 6500 UTF-8 bytes. Responses are checked for JSON status and advice and limited to 6000 bytes after receipt. Specialists have no tools or session history. No automatic patch application occurs.

Use a repository-root `.opencode-local-only` marker to block this tool for a project. Long paths may trigger the credential filter. Prefer short, relevant relative paths. Text filters cannot identify every secret or restriction. Keep private data out of the handoff. Local mode governs this plugin only. Other agents, MCP servers, shell commands, web tools and manual model changes have separate boundaries. Normal OpenCode session storage includes tool data.

The local event file at `~/.local/state/oc-hybrid/events.jsonl` records routing metadata and measured primary token counts when available. Statistics count finished turns, attempted consultations, returned advice and later observed passing checks. Tests outside the agent can be invisible. Stateless generation returns no exact frontier usage or served-model echo. Cached Omarchy account meters, if present, include other applications. No telemetry is uploaded.

Run `node test.mjs` from this folder for offline SDK doubles and routing tests. Test a real account only with explicit permission and synthetic content. Verify the experimental generation and idle hook interfaces on OpenCode upgrades.

## Optional subscription reserve

Set `reservePercent` in the private hybrid policy to an integer from 1 to 100 to defer consultations when any measured usage window reaches the requested reserve. For example, 10 defers at 90% used. Omitting the field or using zero disables the check. This is a personal budget preference and does not change the provider allowance.

The guard supports the Omarchy shared Codex meter under `~/.cache/omarchy/agent-usage/`. Enable it only when the single cached account matches OpenCode. The meter includes other applications. An absent, ambiguous, invalid or older-than-five-minute reading defers the call when enabled. No credentials are read from the meter. The check runs before each request, including manual consultations and retries. Run `oc-hybrid stats` to see deferrals and observed validation results, then use `[resume]` with fresh evidence when the allowance is available.

Events include a truncated session hash for matching the [coding evaluations](../../docs/evaluations.md). A finished turn with advice counts once even after several replies. Unknown validation means the plugin did not observe a conclusive check. Independent evaluation results are separate.

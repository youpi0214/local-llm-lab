# Choose tools for your agent

Start with one task your current setup struggles with. The planner is optional,
uses Python 3.12+ and makes no changes. Ask your agent to walk you through it.

> Find out what already works in my editor, terminal and other machines.
> Ask what can leave my machine and how much I can spend. Show me the
> smallest useful change, how to test it and how to undo it. Stop before
> installing anything or contacting an external service.

## Start offline

```sh
python3 -B -m lab.tooling
python3 -B -m lab.tooling --simulate examples/hardware/cpu-only.json --workload coding
```

The fixture has Git. Its developer plan asks you to verify Git, check
existing diagnostics, hold GitHub access and discuss whether containers
solve a real dependency problem. None of this needs a GPU or an account.

After permission, inspect the machine where the agent runs. Use `--have`
for capabilities provided by an editor, remote host or custom integration.
Repeat it as needed.

```sh
python3 -B -m lab.tooling --inspect --agent other --workload frontend --have language-server
python3 -B -m lab.tooling --inspect --agent opencode --opencode-dir OPENCODE_DIR --profile advanced-agent
```

Replace OPENCODE_DIR with a trusted directory the owner selected. Without
that option the planner only uses [host discovery](platforms.md) and PATH
checks. With it, the planner parses up to 1 MiB of strict UTF-8
`opencode.json` in memory, checks known MCP names under `mcp` or
`mcp.servers`, and looks for known plugin entry files. It never runs the
plugins. Paths, environment values and raw configuration stay out of the
report. Treat the capability list and machine details as private.

A configured entry or executable may be disabled elsewhere, unauthenticated
or unavailable. Unknown names, JSONC, editor internals and services on other
hosts can escape detection. If parsing fails, omit the directory and use
owner-confirmed capabilities. Keep the original configuration intact.

## Pick a starting point

| Workload | Default profile | First question |
|---|---|---|
| editing | minimal | Can local diffs and checkpoints handle the task? |
| coding | developer | Which diagnostics and dependency tools already work? |
| frontend | web | Do you need a browser interaction test? |
| research | research | Can approved local sources answer the question? |
| automation | advanced-agent | Which repeated manual steps warrant an integration? |
| Any, explicit override | privacy-first | Which tools can operate entirely on local data? |

Use `--profile` to override the workload. Select `--agent opencode` only
for a compatible host. Other agents can reuse the decision process and
standalone examples. The planner does not infer an active agent from PATH.

- **verify-existing** means check the detected capability before adding a duplicate.
- **discuss** means ask about undetected equivalents and the expected benefit.
- **hold** means resolve every listed concern before trying the capability.
  No state grants permission, disables existing tools or changes their behavior.

Offline and free are the defaults. `--privacy external-review` permits
discussion of online options. `--budget existing-plan` indicates that an
existing allowance may be available for hybrid advice. Neither flag sends
data, activates billing or verifies a subscription. Require explicit approval
for each external integration, including free services. Check usage limits
before the first real request. The privacy-first list intentionally excludes
browser, search, hosted documentation, GitHub and hybrid advice. Use only
local notes and diagnostics with network features disabled in that profile.

For browsers, containers and search, unknown RAM or less than 8 GiB total
triggers a manual resource check. This is a planning heuristic. Review free
memory, disk and competing inference load on the actual host. For non-Linux
systems verify isolation and platform support first. Never copy Linux service
instructions blindly to macOS or Windows.

## Evaluate one change at a time

Record the current settings privately before any approved change. Prefer
one access route per capability. Compare the same small task before and
after, then keep the integration only if it earns its cost.

| Capability | Access, data and resources | First check and rollback |
|---|---|---|
| Git | Local diffs need no account and use little memory. Remote actions require separate credentials and can publish history. | Review a disposable diff. Keep existing repositories and remove only the new agent permission. |
| GitHub CLI or MCP | Reuse existing sign-in or a repository-scoped read grant. Requests reveal repository identifiers. Hosted connectors may see private content. Avoid duplicate servers. | Read one approved PR with the example below. Disable the added connector or revoke only its new grant. Local Git is the offline option. |
| [SearXNG](search.md) | A self-hosted service needs memory and CPU. Respect instance access controls. Queries can reach upstream providers. | Try a public query after consent. Restore the old search setting and stop only a newly provisioned service. Prefer local references for private terms. |
| Context7 | Check the chosen connector's authentication and quota. Keep keys in its private credential store. Library names and queries can leave the host. | Ask about a public library with an explicit version. Compare with installed docs. Remove the new server entry and revoke a dedicated key if created. |
| Browser automation | Reuse Playwright if available. Browser processes consume RAM and can expose cookies, pages and screenshots. Use a disposable profile without personal logins. | Exercise a local static fixture with network restricted. Close the browser and discard only the test profile. Manual checks remain useful. |
| Language servers | Match the project language and version. Local indexing consumes RAM and reads source. Check telemetry and remote extensions. | Confirm one diagnostic on a scratch file. Disable the added integration if the editor already provides equivalent feedback. |
| Project memory | Prefer short owner-reviewed notes in a private directory. Check storage, retention, sync and access before enabling a memory service. | Recover one synthetic decision in a fresh session, then remove the test entry. Keep reusable project instructions separate from personal notes. |
| Containers | Prefer an existing rootless environment. Images cost disk and may require registry credentials. Avoid privileged sockets and unrelated host mounts. | Check an existing local image in isolation. Remove only disposable resources. A project virtual environment may suffice. |
| [Hybrid orchestration](../modules/opencode/README.md) | Keep local execution as the baseline. Specialist calls consume an allowance and share selected context. Confirm authentication and repository rules first. | Start with [offline checks](evaluations.md). Restore the previous policy or turn consultations off. |
| Progress guard | In-process and account-free. Retains a bounded history of content digests. A repeated read can be intentional. | Run the tests below. Disconnect the hook and restart the agent to discard state. |

## Reuse the examples

Run the offline tests with Node.js 24 from the repository root. No package
installation is required.

```sh
node --test examples/agent-tools/github-reader.test.mjs examples/agent-tools/progress-guard.test.mjs
```

### GitHub reader

The [reader](../examples/agent-tools/github-reader.mjs) requires a trusted
GitHub CLI on PATH and existing GitHub.com authentication. After the owner
approves a read, substitute the repository and PR number.

```sh
node examples/agent-tools/github-reader.mjs --allow-read OWNER/REPO release
node examples/agent-tools/github-reader.mjs --allow-read OWNER/REPO pr 123
node examples/agent-tools/github-reader.mjs --allow-read OWNER/REPO ci 123
```

To integrate with another agent, bind `createReader(ownerApprovedRepository)`
outside model input. Expose only the returned function's action and number.
Do not grant arbitrary shell access for this purpose. The standalone switch
is an explicit invocation, not an access-control boundary. Use trusted CLI
configuration and the least privilege available.

Only fixed GET routes are used. Output omits bodies, titles and logs. Stable
release tags must have three numeric components with optional leading v.
CI inspects up to five matching runs from the first 30 and 20 jobs per run.
It checks the PR head again. A repository, branch and SHA match is weaker
than a PR association. Missing, changing, skipped or truncated results need
review. Never use this snapshot as a merge gate. On errors check access,
rate limits and connectivity privately. Remove the tool binding to roll back.

### Progress guard

The [guard](../examples/agent-tools/progress-guard.mjs) is a function, with
no automatic registration. In a compatible OpenCode plugin's setup function,
import `createProgressGuard` from a trusted adjacent copy and register once.

```js
const guard = createProgressGuard()
await ctx.tool.hook("execute.after", async event => guard(event))
```

For other clients map completed main-agent read and edit events to the
tested shape. Verify that the host supports result replacement first.
The third identical text read within ten minutes receives a reminder.
A fourth read is available for recovery. Writes clear session history.
It tracks up to 40 reads per session and 64 sessions in memory. This does
not limit requests, billing or other types of loops.

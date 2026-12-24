# Guided completion

An installation is finished when the owner can use it, not when the last command ran. Keep guiding the owner until real inference works, the interface is verified with a real reply and secure away access is verified from an authorized device off the home network — unless the owner explicitly declines an optional step. Silence, a pending step or a blocked step always stays unfinished.

When a symptom appears after setup — an unreachable endpoint, a failed login, a wrong model, OOM, slow replies, lost remote access, rollback doubt or an interrupted setup — the read-only [aftercare](aftercare.md) report turns it into safe recovery and re-verification steps.

Start the conversation with `python3 -B -m lab.start` and ask one question at a time. Skip questions the owner already answered. The planning commands stay read-only and advice-only; nothing here forces an action on the machine.

## What counts as finished

| Step | Verified when | Can it be declined? |
|---|---|---|
| Real inference works | A real request to the configured model returns a real reply | No |
| Interface verified | The chosen interface answers a real prompt | Yes, per step, only from the owner |
| Away access verified | An authenticated request returns a model reply on an authorized device off the home network | Yes, per step, only from the owner |

Record the evidence for every finished step: how it was confirmed, not that it feels done. A simulation, rehearsal or fixture never counts as live verification; keep those results labeled as simulated. An explicit decline is allowed only for an optional step, one step at a time, and the record keeps the owner's reason. A blocked or silent step is unfinished work, not finished work.

## Reuse what already works

Ask what interfaces and networks already work. Get permission before inspecting them. Reuse a running service, an existing endpoint, an editor, a browser route or a private network already in place. Never expose the network automatically and never change permissions to make a check pass. Verify a private authenticated route only with the owner's consent, and prefer the [private networking](networking.md) and [client](clients.md) guides over new tunnels or open ports.

## Contextual recommendations

Start with “Where would you like to use your model first?” Then ask about
access away from home separately, even if the owner declines a new interface.

- For browser chat, reuse a working web client. Consider Open WebUI for a
  shared browser interface if the host can support the extra service.
- For coding, try the existing editor or terminal agent first. OpenCode can
  connect to an existing endpoint. Test a harmless question before enabling tools.
- For a phone, try an authenticated browser session before adding another app.
  For an existing app, check the API format, model ID and authentication.
- For access away from home, reuse an approved private route or discuss a
  private network such as Tailscale. Explain which devices gain access and
  how to revoke it. Keep the endpoint private. Never open a public port by default.

For an away test, use an authorized phone on cellular with home Wi-Fi off,
or another device on a separate network. Connect through the approved private
route, sign in and send a harmless prompt. Verify the intended model replies.
If the owner performs the test, record their confirmation without collecting
keys, addresses or chat logs. If no off-site device is available, keep the
step blocked and record exactly how to finish it later.

| Need | Guide |
|---|---|
| Browser chat interface | [Clients](clients.md) |
| Editor and terminal agents | [Platforms](platforms.md) · [Clients](clients.md) |
| Mobile and desktop apps | [Clients](clients.md) |
| Private access away from home | [Private networking](networking.md) · [Clients](clients.md) |
| Optional tools for the agent | [Agent tools](agent-tools.md) |
| Maintenance and updates | [Updates](updates.md) · [Operations](operations.md) |
| Testing and evaluation | [Evaluations](evaluations.md) · [Platform checks](platforms.md#verification-levels) |

Ask about optional tools before adding them and verify each tool the owner accepts. Record a declined tool with its reason instead of retrying it.

## Durable checklist

For a longer installation, record progress with the optional `completion` checklist in [workflow checkpoints](workflow.md). Add it when the work needs durable evidence and keep it current after every verified milestone.

Use the exact checklist names `Real inference`, `Interface` and `Away access`.
Missing items remain pending. Only set `live` to true for a verified real check.
Verified away access also requires `off_network` set to true. These are
attestations by the person or agent who checked the result. The workflow
does not contact the service. Record a separate explicit decline for each
optional item the owner does not want.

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
      },
      {
        "item": "Editor integration",
        "optional": true,
        "state": "blocked",
        "evidence": "The editor extension waits on a compatible runtime",
        "next_step": "Ask the owner whether to retry after the update"
      }
    ],
    "scope": ["Keep all data on the local machine"]
  }
}
```

The states are `pending`, `verified`, `declined` and `blocked`. A `verified` or `declined` step needs evidence; a `pending` or `blocked` step needs a next step. Only optional steps can be declined. The `scope` field restates the requirements the checklist was recorded under: when the requirements change, recorded verification is stale and the checklist must be re-derived under the new scope. `python3 -B -m lab.workflow status` and `python3 -B -m lab.workflow handoff` print the checklist with the evidence and next step of every unfinished item, so a takeover sees what remains.

### Manual path

1. Run `python3 -B -m lab.workflow status` and read the current summary.
2. After each verified milestone, edit the private JSON summary and pipe it into `python3 -B -m lab.workflow checkpoint --expect 1`, adjusting the revision `status` reports.
3. Keep one `completion` object current: fresh evidence for finished steps, a next step for each unfinished one.
4. Before deliberately leaving the work, run the `pause` command with a short reason. A tangent is not a pause: answer it, then return.
5. On takeover, run `python3 -B -m lab.workflow handoff`, reread AGENTS.md and reconcile the facts before acting.

### Agent path

1. Run `python3 -B -m lab.workflow status` before touching the machine. After any compaction, interruption or agent change, follow [recovery after an interruption](../AGENTS.md#recover-after-an-interruption).
2. Record the agreed checklist in the first checkpoint with realistic `pending` states and a next step for each.
3. After every verified milestone, merge the newest revision and record fresh evidence. Never mark a step verified from a simulation, rehearsal or fixture.
4. When the scope changes, re-derive the checklist under the new requirements; do not carry old verification into them.
5. Before handing over, run `python3 -B -m lab.workflow handoff` and share the JSON privately with the next session.

### Read-only fallback

An owner who prefers advice without a store can keep the same evidence in a private note outside Git. The rules still apply: report what is verified, what is declined, what is blocked and what the next step is. Never present an unverified step as finished.
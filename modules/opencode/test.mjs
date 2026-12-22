import test from "node:test"
import assert from "node:assert/strict"
import {
  mkdtempSync,
  readFileSync,
  writeFileSync,
  mkdirSync,
  copyFileSync,
  existsSync,
} from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { pathToFileURL } from "node:url"
import { start, observe, route, unsafe, restricted, reserveReason } from "./plugin/router.mjs"
import { consult } from "./plugin/provider.mjs"

// Keep test credentials and the mock provider independent of shell settings.
delete process.env.OPENAI_API_KEY
delete process.env.OPENAI_BASE_URL
const defaults = JSON.parse(readFileSync("policy.json"))
const p = { ...defaults, mode: "auto" }
const x = {
  objective: "atomic counter",
  criteria: "consistent",
  constraints: "no new libraries",
  attempts: "CAS",
  evidence: "counter.ts read then write",
  question: "minimal fix?",
  reason: "complex",
}
const edit = (t, n) => observe(t, p, "edit", { filePath: "src/counter.ts", newString: n }, "ok")
const run = (t, out) => observe(t, p, "shell", { command: "npm test" }, out)

test("routine and refactor remain local", () => {
  for (const s of ["add two numbers", "refactor button", "document authentication design"]) {
    const t = start(s, p)
    edit(t, 1)
    run(t, "5 passed, 0 failed")

    assert.equal(t.need, null)
    assert.equal(t.validation, "pass")
  }
})

test("complex, architecture, risky schema and depth", () => {
  assert.equal(route(start("bug", p), p, x).level, "sol")

  const t = start("Design a zero-downtime migration", p)

  assert.equal(route(t, p, x).level, "astra")
  assert.equal(route(t, { ...p, depth: 1 }, x).stop, "task limit")

  const u = start("fix db", p)
  observe(u, p, "edit", { filePath: "migration.sql", newString: "DROP TABLE sales" }, "ok")

  assert.equal(u.need, "astra")
})

test("separate edits, repeated failure and post-Sol routing", () => {
  const t = start("test", p)
  edit(t, 1)
  run(t, "AssertionError")
  edit(t, 1)
  run(t, "AssertionError")

  assert.equal(t.need, null)

  edit(t, 2)
  run(t, "AssertionError")

  assert.equal(t.need, "sol")

  const u = start("test", p)

  for (let i = 0; i < 2; i++) {
    edit(u, i)
    run(u, "AssertionError")
  }

  assert.equal(u.need, "sol")

  u.sol = true
  u.need = null
  edit(u, 3)
  run(u, "AssertionError")

  assert.equal(u.need, "astra")
})

test("environment is not substantive failure", () => {
  const t = start("fix", p)

  for (const err of [
    "command not found",
    "FAIL ECONNRESET",
    "No module named example",
    "permission denied",
  ]) {
    edit(t, err)
    run(t, err)
  }

  assert.equal(t.need, null)
  assert.match(route(t, p, x).stop, /environment/)
})

test("size, private material and repo restrictions", () => {
  const t = start("fix", p)

  assert.match(route(t, { ...p, bytes: 22 }, x).stop, /oversize/)

  for (const value of [
    "password=hidden",
    "Bearer abcdefghi",
    "-----BEGIN PRIVATE KEY-----",
    "token: value",
    ".env.local",
    "sk-synthetic123",
    "postgres://host/db",
    "foo@example.org",
  ]) {
    assert(unsafe(value))
    assert(route(t, p, { ...x, evidence: value }).stop)
  }

  for (const r of [
    "No external processing",
    "Never send source to cloud",
    "local only",
    "External AI requires approval",
  ])
    assert(restricted(r))

  assert(!route(t, p, { ...x, history: "excluded" }).prompt.includes("excluded"))
})

test("manual override, duplicate, call cap, local-only", () => {
  const t = start("[review] changes", p),
    r = route(t, p, x)

  assert.equal(r.level, "astra")

  t.seen.push(r.key)

  assert.equal(route(t, p, x).stop, "duplicate")
  assert(route(start("[local] design authentication", p), p, x).stop)
  assert(route(start("fix", p), { ...p, mode: "manual" }, x).stop)
  assert(route(t, { ...p, calls: 0 }, { ...x, question: "new?" }).stop)
  assert(route(t, { ...p, available: false }, x).stop)
})
let sent = [],
  status = "ok",
  method = "oauth"
const ctx = {
  integration: {
    list: async () => ({ data: [{ id: "openai", connections: [{ type: "credential", method }] }] }),
  },
  model: {
    list: async () => ({
      data: [p.sol, p.astra].map(({ id, variant }) => ({
        id,
        modelID: id,
        providerID: "openai",
        variants: [{ id: variant }],
      })),
    }),
  },
  experimental: {
    generate: {
      text: async (q) => {
        sent.push(q)

        if (status === "offline") throw Error("429")

        return { text: JSON.stringify({ status, advice: "check counter" }) }
      },
    },
  },
}
const d = mkdtempSync(join(tmpdir(), "router-test-"))
process.env.HOME = d
process.env.USERPROFILE = d
ctx.location = { directory: d, project: { directory: d } }
mkdirSync(join(d, ".config/opencode"), { recursive: true })
const policy = join(d, ".config/opencode/hybrid.json")
writeFileSync(policy, JSON.stringify(p))

test("fail closed on key auth and invalid model", async () => {
  method = "key"
  await assert.rejects(consult(ctx, p, "sol", "fixture"), /oauth/)
  method = "oauth"
  await assert.rejects(
    consult(ctx, { ...p, sol: { ...p.sol, id: "unlisted" } }, "sol", "fixture"),
    /model/,
  )

  assert.equal(sent.length, 0)
})

// Run the installed hook logic against an isolated SDK double. Only the plugin factory is substituted.
for (const f of ["router.mjs", "provider.mjs"]) copyFileSync("plugin/" + f, join(d, f))
writeFileSync(
  join(d, "index.mjs"),
  readFileSync("plugin/index.ts", "utf8").replace(
    'import { Plugin } from "@opencode/plugin"',
    "const Plugin={define:p=>p}",
  ),
)

const plugin = (await import(pathToFileURL(join(d, "index.mjs")).href)).default
let tool,
  h = {},
  nudges = 0

ctx.session = {
  hook: (k, v) => (h[k] = v),
  synthetic: async () => nudges++,
  context: async () => [],
}
ctx.tool = { hook: ctx.session.hook, transform: (f) => f({ add: (t) => (tool = t) }) }
await plugin.setup(ctx)

const caller = {
  agent: "main",
  sessionID: "s",
  signal: new AbortController().signal,
  progress: async () => {},
}

async function begin(text, id = "s") {
  const e = {
    ...caller,
    sessionID: id,
    messageID: id + text,
    prompt: { text },
    tools: { consult: {}, edit: {} },
    model: { providerID: "basalt", id: "qwen4" },
    system: [],
  }

  await h.prompt(e)
  await h.context(e)

  return e
}

test("no recursion; unresolved Sol goes to Astra; local validation after advice", async () => {
  const e = await begin("complex")
  await tool.execute(x, { ...caller, agent: "explore" })

  assert.equal(sent.length, 0)

  status = "unresolved"
  await tool.execute(x, caller)
  status = "ok"
  await tool.execute({ ...x, question: "check design" }, caller)

  assert.deepEqual(
    sent.map((s) => s.model.id),
    [p.sol.id, p.astra.id],
  )
  assert.deepEqual(Object.keys(sent[0]).sort(), ["model", "prompt"])

  await h["execute.after"]({
    ...e,
    input: { command: "npm test" },
    tool: "shell",
    status: "completed",
    result: { content: "12 passed" },
  })
  await h["experimental.idle"](e)
  const log = readFileSync(join(d, ".local/state/oc-hybrid/events.jsonl"), "utf8")

  assert(!log.includes(x.evidence))
  assert.equal(JSON.parse(log.trim().split("\n").at(-1)).resolved, true)
})

test("local-only stickiness, repository marker and AGENTS.md", async () => {
  const count = sent.length

  for (const text of ["[local] do this", "[sol] do more"]) {
    const e = await begin(text)

    assert(!e.tools.consult)
    await tool.execute(x, e)
  }

  writeFileSync(join(d, "AGENTS.md"), "No external processing")
  await tool.execute(x, await begin("[auto] task"))
  writeFileSync(join(d, "AGENTS.md"), "use tests")
  writeFileSync(join(d, ".opencode-local-only"), "")
  await tool.execute(x, await begin("other"))

  assert.equal(sent.length, count)
})

test("tower failure stops retry; no paid fallback", async () => {
  const e = await begin("hello")
  e.attempt = 1
  const n = sent.length
  h.retry(e)

  assert.equal(e.decision.retry, false)
  assert.equal(sent.length, n)
})

test("bounded reminder, outage, cooldown and fresh resumed context", async () => {
  const clean = join(d, "clean")
  mkdirSync(clean)
  ctx.location = { directory: clean, project: { directory: clean } }

  // New independent plugin instance needs an unrestricted project root.
  const { unlinkSync } = await import("node:fs")
  unlinkSync(join(d, ".opencode-local-only"))
  await plugin.setup(ctx)

  const e = await begin("[sol] hard")
  await h["experimental.idle"](e)
  await h["experimental.idle"](e)

  assert.equal(nudges, 1)

  status = "offline"
  const n = sent.length
  await tool.execute(x, await begin("[sol] issue"))
  await tool.execute(x, caller)
  await tool.execute(x, await begin("[sol] issue again"))

  assert.equal(sent.length, n + 1)

  const path = join(d, ".local/state/oc-hybrid/cooldown")

  assert(existsSync(path))

  unlinkSync(path)
  status = "ok"
  await tool.execute({ ...x, evidence: "new evidence" }, await begin("[resume]"))

  assert.equal(sent.length, n + 2)
  assert(sent.at(-1).prompt.includes("new evidence"))
})

test("single-flight and context follow-up use the remaining budget", async () => {
  const e = await begin("[sol] isolate")
  const count = sent.length
  status = "context"
  await Promise.all([tool.execute(x, e), tool.execute(x, e)])

  assert.equal(sent.length, count + 1)

  status = "ok"
  await tool.execute({ ...x, reason: "context", evidence: "specific new detail" }, e)

  assert.equal(sent.length, count + 2)

  await tool.execute({ ...x, reason: "context", evidence: "unrequested" }, e)

  assert.equal(sent.length, count + 2)
})

test("malformed responses cannot become reviews", async () => {
  status = "not-a-status"
  await assert.rejects(consult(ctx, p, "astra", "fixture"), /response/)
})

test("distribution starts private and checks the configured local model", async () => {
  assert.equal(defaults.mode, "local")

  const before = sent.length
  writeFileSync(
    policy,
    JSON.stringify({ ...p, primary: { agent: "main", providerID: "demo", id: "small" } }),
  )
  const wrong = await begin("[sol] compare")

  assert(!wrong.tools.consult)

  await tool.execute(x, wrong)

  assert.equal(sent.length, before)

  const right = { ...wrong, tools: { consult: {} }, model: { providerID: "demo", id: "small" } }
  await h.context(right)

  assert(right.tools.consult)

  status = "ok"
  await tool.execute(x, right)

  assert.equal(sent.length, before + 1)

  writeFileSync(policy, JSON.stringify(p))
})

test("aborting an in-flight consultation releases the lock without global outage", async () => {
  const e = await begin("[sol] test cancel")
  const controller = new AbortController()
  e.signal = controller.signal
  e.progress = async () => controller.abort()
  const state = join(d, ".local/state/oc-hybrid")
  const { utimesSync } = await import("node:fs")
  writeFileSync(join(state, "running"), "")
  utimesSync(join(state, "running"), 1, 1)
  const response = await tool.execute(x, e)

  assert.match(response.content, /cancelled/)
  assert(!existsSync(join(state, "running")))
  assert(!existsSync(join(state, "cooldown")))
})

test("timeouts and memory exhaustion stay local", () => {
  const t = start("Fix build", p)

  for (const output of ["FAIL out of memory", "FAIL timed out", "FAIL timeout"]) {
    edit(t, output)
    run(t, output)

    assert.equal(t.validation, "environment")
    assert.equal(t.need, null)
  }
})

test("optional reserve checks every fresh usage window", () => {
  const now = Date.now()
  const settings = { ...p, reservePercent: 10 }
  const meter = {
    fetchedAtMs: now,
    limits: [{ percent: 0.15, resetsAt: new Date(now + 600000).toISOString() }],
  }

  assert.equal(reserveReason(p, null, now), null)
  assert.equal(reserveReason(settings, meter, now), null)
  assert.equal(reserveReason(settings, meter, now + 301000), "usage-unknown")
  assert.equal(reserveReason(settings, null, now), "usage-unknown")

  meter.limits.push({ ...meter.limits[0], percent: 0.9 })
  assert.equal(reserveReason(settings, meter, now), "usage-reserve")
})

test("missing meter defers before an OAuth request and releases the lock", async () => {
  const before = sent.length
  writeFileSync(policy, JSON.stringify({ ...p, reservePercent: 10 }))
  try {
    const result = await tool.execute(x, await begin("[sol] bounded", "reserve"))

    assert.match(result.content, /usage-unknown/)
    assert.equal(sent.length, before)
    assert(!existsSync(join(d, ".local/state/oc-hybrid/running")))
  } finally {
    writeFileSync(policy, JSON.stringify(p))
  }
})

test("two failed fixes trigger Sol, unresolved advice escalates, and the primary validates", async () => {
  const e = await begin("fix a broken pagination function", "pagination")
  const before = sent.length

  async function attempt(code, output) {
    await h["execute.after"]({
      ...e,
      tool: "edit",
      input: { filePath: "src/pages.ts", newString: code },
      status: "completed",
      result: { content: "ok" },
    })
    await h["execute.after"]({
      ...e,
      tool: "shell",
      input: { command: "npm test" },
      status: "completed",
      result: { content: output },
    })
  }

  await attempt("floor", "AssertionError: expected 2 got 1")
  await attempt("round", "AssertionError: expected 2 got 1")
  status = "unresolved"
  await tool.execute({ ...x, reason: "blocked" }, e)
  status = "ok"
  await tool.execute({ ...x, reason: "unresolved", question: "Handle partial pages?" }, e)
  await attempt("ceil", "3 passed")
  await h["experimental.idle"](e)

  const rows = readFileSync(join(d, ".local/state/oc-hybrid/events.jsonl"), "utf8")
    .trim()
    .split("\n")
    .map((line) => JSON.parse(line))
  assert.deepEqual(
    sent.slice(before).map((q) => q.model.id),
    [p.sol.id, p.astra.id],
  )
  assert.equal(rows.at(-1).resolved, true)
  assert.equal(rows.at(-1).session.length, 16)
  assert.equal(
    rows.filter((row) => row.session === rows.at(-1).session && row.event === "attempt")[0].reason,
    "failures",
  )
})

test("Windows paths preserve module boundaries and ignore private notes", () => {
  const task = start("implement a change", p)
  for (const filePath of ["src\\one\\a.ts", "src/two/b.ts", "src\\two\\c.ts", ".ai\\plan.txt"])
    observe(task, p, "edit", { filePath }, "ok")

  assert.equal(task.modules.length, 2)
  assert.equal(task.edits.length, 3)
})

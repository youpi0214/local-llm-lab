import { Plugin } from "@opencode/plugin"
import {
  readFileSync,
  readdirSync,
  writeFileSync,
  appendFileSync,
  existsSync,
  mkdirSync,
  renameSync,
  unlinkSync,
  statSync,
} from "node:fs"
import { dirname, join } from "node:path"
import { homedir } from "node:os"
import { execFileSync } from "node:child_process"
import { hash, restricted, start, observe, schema, route, size, reserveReason } from "./router.mjs"
import { consult } from "./provider.mjs"

const base = join(homedir(), ".local/state/oc-hybrid")
function policy() {
  try {
    const p = JSON.parse(readFileSync(join(homedir(), ".config/opencode/hybrid.json"), "utf8"))

    if (
      [
        "calls",
        "depth",
        "bytes",
        "replyBytes",
        "retries",
        "cooldownMinutes",
        "failures",
        "modules",
      ].every((k) => Number.isInteger(p[k]) && p[k] >= 0) &&
      ["agent", "providerID", "id"].every(
        (k) => typeof p.primary?.[k] === "string" && p.primary[k].length > 0,
      ) &&
      p.sol?.id &&
      p.astra?.id &&
      ["local", "manual", "auto"].includes(p.mode) &&
      typeof p.available === "boolean"
    )
      return p
  } catch {}

  return { mode: "local", available: false, calls: 0 }
}
const read = (f, d = null) => (existsSync(f) ? JSON.parse(readFileSync(f, "utf8")) : d)
const save = (f, v) => {
  const tmp = f + "." + process.pid + ".tmp"
  writeFileSync(tmp, JSON.stringify(v), { mode: 0o600 })
  renameSync(tmp, f)
}
const record = (t, event, info = {}) =>
  appendFileSync(
    join(base, "events.jsonl"),
    JSON.stringify({
      time: Date.now(),
      task: t.id,
      session: t.session,
      event,
      agent: t.primary.agent,
      model: t.primary.providerID + "/" + t.primary.id,
      validation: t.validation,
      ...info,
    }) + "\n",
    { mode: 0o600 },
  )
const lock = join(base, "running"),
  outage = join(base, "cooldown")
// A consultation times out after 150 seconds per attempt. Recover an orphaned
// reservation after a generous grace period even if its PID has been reused.
function release(owner) {
  try {
    if (readFileSync(lock, "utf8") === owner) unlinkSync(lock)
  } catch (err) {
    if (err.code !== "ENOENT") throw err
  }
}

function reserve(owner) {
  if (existsSync(lock)) {
    try {
      const current = readFileSync(lock, "utf8")
      const pid = Number(current.split(":")[0])
      const age = Date.now() - statSync(lock).mtimeMs
      let stale = age > 15 * 60_000

      if (Number.isSafeInteger(pid) && pid > 0) {
        try {
          process.kill(pid, 0)
        } catch (err) {
          stale ||= err.code === "ESRCH"
        }
      } else if (age > 10_000) stale = true

      if (stale) release(current)
    } catch (err) {
      if (err.code !== "ENOENT") return false
    }
  }

  try {
    writeFileSync(lock, owner, { flag: "wx", mode: 0o600 })

    return true
  } catch {
    return false
  }
}

function checkReserve(policy) {
  if (policy.reservePercent === undefined || policy.reservePercent === 0) return null

  const dir = join(homedir(), ".cache/omarchy/agent-usage")

  try {
    const files = readdirSync(dir).filter((name) => /^codex-limits-.*\.json$/.test(name))

    if (files.length !== 1) return "usage-unknown"

    return reserveReason(policy, read(join(dir, files[0])), Date.now())
  } catch {
    return "usage-unknown"
  }
}

function denied(dir, root) {
  const paths = new Set([join(homedir(), ".config/opencode/AGENTS.md")])

  for (let d = dir; ; d = dirname(d)) {
    paths.add(join(d, "AGENTS.md"))

    for (const file of [
      "opencode.json",
      "opencode.jsonc",
      ".opencode/opencode.json",
      ".opencode/opencode.jsonc",
    ])
      paths.add(join(d, file))

    if (existsSync(join(d, ".opencode-local-only"))) return true
    if (d === dirname(d)) break
  }

  if (existsSync(join(root, ".git"))) {
    const files = execFileSync(
      "git",
      [
        "ls-files",
        "-co",
        "--exclude-standard",
        "-z",
        "--",
        "AGENTS.md",
        "*/AGENTS.md",
        "*/.opencode-local-only",
        "opencode.json*",
        ".opencode/opencode.json*",
      ],
      { cwd: root, timeout: 3000, encoding: "utf8" },
    )

    for (const f of files.split("\0").filter(Boolean)) paths.add(join(root, f))
  }

  for (const f of paths) {
    if (!existsSync(f)) continue
    if (f.endsWith(".opencode-local-only") || !statSync(f).isFile() || statSync(f).size > 120000)
      return true

    const text = readFileSync(f, "utf8")

    if (
      f.endsWith("AGENTS.md") ? restricted(text) : /"(?:providers|plugins|openai)"\s*:/.test(text)
    )
      return true
  }

  return false
}
export default Plugin.define({
  id: "hybrid",
  async setup(ctx) {
    mkdirSync(base, { recursive: true, mode: 0o700 })
    const tasks = new Map(),
      dir = ctx.location.directory,
      root = ctx.location.project.directory || dir
    const pending = (id) => join(base, "pending-" + hash(dir + id).slice(0, 20))
    await ctx.session.hook("prompt", (e) => {
      const p = policy(),
        text = e.prompt.text,
        t = start(text, p)

      t.session = hash(e.sessionID).slice(0, 16)
      t.id = hash(e.sessionID + e.messageID).slice(0, 16)
      t.primary = p.primary
      t.message = e.messageID

      if (restricted(text) || t.command === "local") save(pending(e.sessionID) + ".private", true)

      if (t.command === "auto" && t.mode !== "local") save(pending(e.sessionID) + ".private", false)

      if (read(pending(e.sessionID) + ".private")) {
        t.mode = "local"
        t.need = null
        t.manual = null
      }

      const q = read(pending(e.sessionID))

      if (
        q &&
        !t.manual &&
        t.mode === "auto" &&
        (t.command === "resume" || Date.now() > read(outage, 0))
      ) {
        t.need = q.level
        t.reason = "resume"
        t.command = "resume"
      }

      tasks.set(e.sessionID, t)

      if (tasks.size > 200) {
        for (const [id, old] of tasks) {
          if (old.active || old.running || id === e.sessionID) continue

          tasks.delete(id)
          break
        }
      }
    })
    await ctx.session.hook("context", (e) => {
      const t = tasks.get(e.sessionID)

      if (
        !t?.primary ||
        e.agent !== t.primary.agent ||
        e.model.providerID !== t.primary.providerID ||
        e.model.id !== t.primary.id
      ) {
        if (t) t.active = false

        delete e.tools.consult

        return
      }

      if (!t.active) {
        t.active = true
        record(t, "start", { mode: t.mode })
      }

      const p = policy()

      if (
        e.system.some((s) =>
          s.metadata?.experimental?.instructions?.some((i) => restricted(i.text)),
        )
      )
        t.mode = "local"

      if (
        t.mode === "local" ||
        p.mode === "local" ||
        !p.available ||
        ((t.mode === "manual" || p.mode === "manual") && !t.manual)
      ) {
        t.need = null
        t.manual = null
      }

      if (
        t.mode === "auto" &&
        t.need &&
        !t.deferred &&
        t.calls < p.calls &&
        p.available &&
        p.mode === "auto"
      ) {
        // Keep discovery and validation available while routing. Do not race an outstanding design decision.
        for (const name of ["edit", "write", "apply_patch", "patch", "subagent"])
          delete e.tools[name]
      }

      const blocked =
        t.mode === "local" ||
        p.mode === "local" ||
        !p.available ||
        ((t.mode === "manual" || p.mode === "manual") && !t.manual)

      if (blocked || t.deferred || t.calls >= p.calls) delete e.tools.consult

      let note = blocked
        ? "Stay local. No external consultation."
        : t.deferred
          ? "Report deferred review. Continue safe independent local work."
          : t.need
            ? "Routing requires consult now for " +
              t.need +
              " (" +
              t.reason +
              "). Gather missing evidence locally first. Respect processing restrictions. Do not claim review without a returned result."
            : "Use consult only for justified complex or risky work. Default to local execution."

      if (t.command === "review") note += " Review current changes. Inspect the diff locally first."
      if (t.command === "resume" && t.need)
        note +=
          " Recheck the original scope and current files. Rebuild the handoff from fresh evidence."

      e.system.push({ type: "text", text: "Hybrid policy. " + note })
    })
    await ctx.session.hook("retry", (e) => {
      const primary = tasks.get(e.sessionID)?.primary

      if (
        primary &&
        e.model.providerID === primary.providerID &&
        e.model.id === primary.id &&
        e.attempt >= 1
      ) {
        e.decision = { retry: false }
        const t = tasks.get(e.sessionID)

        if (t) record(t, "tower-error")
      }
    })
    await ctx.tool.hook("execute.after", (e) => {
      const t = tasks.get(e.sessionID)

      if (!t?.active || e.agent !== t.primary.agent || e.tool === "consult") return

      const last = t.validation,
        need = t.need
      const content = e.result?.content
      const out = Array.isArray(content)
        ? content.map((x) => x.text || "").join("\n")
        : String(content || e.error?.message || "")
      observe(t, policy(), e.tool, e.input, out, e.status === "error")

      if (t.validation !== last || t.need !== need) record(t, "observe", { need: t.need })
    })
    await ctx.session.hook("experimental.idle", async (e) => {
      const t = tasks.get(e.sessionID)

      if (!t?.active || e.background?.length) return

      if (
        t.need &&
        !t.reminded &&
        !t.deferred &&
        t.mode !== "local" &&
        (t.mode === "auto" || t.manual) &&
        policy().available &&
        t.calls < policy().calls
      ) {
        t.reminded = true
        await ctx.session.synthetic({
          sessionID: e.sessionID,
          text:
            "Pending " +
            t.need +
            " consultation. Use consult with safe evidence now if permitted, otherwise explain why deferred. Verify before finalizing.",
          resume: true,
        })

        return
      }

      let tokens

      try {
        const messages = await ctx.session.context({ sessionID: e.sessionID })
        const index = messages.findIndex((m) => m.id === t.message)

        if (index >= 0) {
          const steps = messages
            .slice(index + 1)
            .filter(
              (m) =>
                m.type === "assistant" &&
                m.model?.providerID === t.primary.providerID &&
                m.model.id === t.primary.id &&
                m.tokens,
            )

          if (steps.length)
            tokens = steps.reduce(
              (a, { tokens: v }) => ({
                input: a.input + v.input,
                output: a.output + v.output,
                reasoning: a.reasoning + v.reasoning,
                cacheRead: a.cacheRead + v.cache.read,
              }),
              { input: 0, output: 0, reasoning: 0, cacheRead: 0 },
            )
        }
      } catch {}

      record(t, "finish", {
        tokens,
        ms: Date.now() - t.started,
        calls: t.calls,
        pending: !!(t.need || t.deferred),
        resolved: t.calls && t.validation === "pass" && !t.need && !t.deferred ? true : null,
      })
      t.active = false
    })
    await ctx.tool.transform((editor) =>
      editor.add({
        name: "consult",
        description:
          "Request a focused read-only specialist opinion. Only for complex implementation/blocked (Sol), architecture/security/migration/integrity/review (Astra), unresolved Sol, or requested context. Summarize requirements, repo rules, paths, dependencies, minimal excerpts/diff and checks. No private data. Use 'none' where inapplicable.",
        input: schema,
        options: { codemode: false },
        async execute(x, c) {
          const t = tasks.get(c.sessionID),
            p = policy()

          if (
            !t?.active ||
            c.agent !== t.primary.agent ||
            JSON.stringify(t.primary) !== JSON.stringify(p.primary) ||
            c.automation ||
            t.deferred ||
            t.running
          )
            return { content: "Consultation unavailable to this caller. Stay local." }

          const r = route(t, p, x)
          let deny = true

          try {
            deny = denied(dir, root)
          } catch {}

          if (r.stop || deny) {
            if (deny || r.stop?.includes("sensitive") || r.stop === "task limit") t.deferred = true

            record(t, "blocked", { reason: r.stop || "repository" })

            return {
              content:
                "No review. " +
                (r.stop || "Repository policy prevents external processing. Stay local."),
            }
          }

          const { level, key, prompt, reason } = r
          const meta = {
            agent: level,
            model: p[level].id,
            effort: p[level].variant,
            level: level === "sol" ? 1 : 2,
            reason,
            bytes: size(prompt),
          }

          const defer = (why) => {
            t.deferred = true
            save(pending(c.sessionID), { level, reason, task: t.id })
            record(t, "deferred", { ...meta, why })

            return {
              content:
                "[DEFERRED] " +
                level +
                " " +
                why +
                ". No verified advice. Tell user. Continue independent work. Use [resume] in this session later.",
            }
          }

          if (read(outage, 0) > Date.now()) return defer("cooldown")

          const owner = process.pid + ":" + t.id + ":" + Date.now()

          if (!reserve(owner)) return defer("busy")

          const begin = Date.now(),
            beforeEdit = t.edits.at(-1)

          try {
            t.running = true
            t.seen.push(key)
            await c.progress({ title: "[DELEGATION] " + level + " · " + reason })
            let result

            for (let retry = 0; ; retry++) {
              const limit = checkReserve(p)

              if (limit) return defer(limit)

              t.calls++
              record(t, "attempt", { ...meta, retry })

              try {
                result = await consult(ctx, p, level, prompt, c.signal)
                break
              } catch (err) {
                if (c.signal.aborted) {
                  record(t, "cancelled", { ...meta, ms: Date.now() - begin })

                  return { content: "Consultation cancelled. No advice received." }
                }

                const why = ["oauth", "model", "response"].includes(err.message)
                  ? err.message
                  : "provider"
                record(t, "error", { ...meta, why, ms: Date.now() - begin })

                if (
                  why === "provider" &&
                  /ECONNRESET|EAI_AGAIN/.test(String(err)) &&
                  retry < Math.min(2, p.retries) &&
                  t.calls < p.calls
                )
                  continue

                if (why === "provider") save(outage, Date.now() + p.cooldownMinutes * 60000)

                return defer(why)
              }
            }

            if (tasks.get(c.sessionID) !== t || c.signal.aborted || t.edits.at(-1) !== beforeEdit) {
              record(t, "discarded", { ...meta, ms: Date.now() - begin })

              return { content: "Stale result discarded. Recheck the current task and files." }
            }

            t[level] = true
            t.solEdit = t.edits.at(-1)
            t.solIssues = Object.keys(t.failed)
            t.validation = "unknown"
            t.manual = null
            t.need = null

            if (read(pending(c.sessionID))?.level === level) unlinkSync(pending(c.sessionID))

            if (result.status === "unresolved" && level === "sol" && t.mode === "auto") {
              t.need = "astra"
              t.reason = "unresolved"
              t.reminded = false
            }

            if (result.status === "unresolved" && !t.need) t.deferred = true

            if (result.status === "context") {
              t.need = level
              t.reason = "context"
              t.reminded = false
            }

            record(t, "returned", { ...meta, ms: Date.now() - begin, status: result.status })

            return {
              content:
                "[" +
                level.toUpperCase() +
                "] Advisory only. Recheck current files, integrate critically and run independent checks. " +
                result.text,
            }
          } finally {
            t.running = false
            release(owner)
          }
        },
      }),
    )
  },
})

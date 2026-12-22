import { createHash } from "node:crypto"

// A read is only flagged when the same input and content repeat a third time
// inside the window; writing tools clear the session's history instead.
const READ_WINDOW_MS = 600_000
const MAX_SESSIONS = 64
const RETAINED_HISTORY = 39 // older reads are dropped; the newest read is appended (<= 40 per session)
const WRITE_TOOLS = new Set(["write", "edit", "patch", "apply_patch"])
const GUARD_TEXT =
  "Progress guard: third identical read within ten minutes. Use earlier evidence, narrow the range, checkpoint if allowed or report a blocker. If context was lost you can read again."

/**
 * Creates a progress guard for tool-execution events.
 *
 * The returned function accepts events shaped like OpenCode tool hooks
 * ({ agent, status, sessionID, tool, input, result }) and replaces
 * event.result.content with a guard message only on the third identical
 * read within ten minutes for one session.
 *
 * Memory stays bounded: at most 40 reads per session and 64 sessions,
 * with the oldest session evicted first.
 *
 * @param {{ now?: () => number }} [options] injectable clock for tests
 * @returns {(event: object) => void}
 */
export function createProgressGuard({ now = Date.now } = {}) {
  const sessions = new Map()

  return function progressGuard(event) {
    if (!event?.sessionID || event.agent !== "main" || event.status !== "completed") return

    const sessionID = event.sessionID
    if (WRITE_TOOLS.has(event.tool)) {
      sessions.delete(sessionID)
      return
    }

    if (event.tool !== "read" || !Array.isArray(event.result?.content)) return

    const parts = event.result.content
    if (parts.length === 0 || !parts.every((part) => part?.type === "text")) return

    const key = createHash("sha256")
      .update(JSON.stringify([event.input, parts]))
      .digest("hex")
    const time = now()

    const history = (sessions.get(sessionID) ?? [])
      .filter((read) => time - read.time < READ_WINDOW_MS)
      .slice(-RETAINED_HISTORY)
    history.push({ key, time })
    sessions.set(sessionID, history)

    // Map iteration order is insertion order, so this evicts the oldest session.
    if (sessions.size > MAX_SESSIONS) {
      sessions.delete(sessions.keys().next().value)
    }

    if (history.filter((read) => read.key === key).length === 3) {
      event.result = { ...event.result, content: [{ type: "text", text: GUARD_TEXT }] }
    }
  }
}

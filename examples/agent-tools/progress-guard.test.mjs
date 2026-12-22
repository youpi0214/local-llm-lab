import test from "node:test"
import assert from "node:assert/strict"

import { createProgressGuard } from "./progress-guard.mjs"

const GUARD_TEXT =
  "Progress guard: third identical read within ten minutes. Use earlier evidence, narrow the range, checkpoint if allowed or report a blocker. If context was lost you can read again."

function createFakeClock(startTime = 1_000) {
  let time = startTime

  return {
    now: () => time,
    advance: (ms) => {
      time += ms
    },
  }
}

function textPart(text) {
  return { type: "text", text }
}

function readEvent(overrides = {}) {
  return {
    agent: "main",
    status: "completed",
    sessionID: "session-a",
    tool: "read",
    input: { filePath: "src/app.ts" },
    result: { content: [textPart("file body")] },
    ...overrides,
  }
}

function readMany(guard, count, overrides = {}) {
  const events = []

  for (let index = 0; index < count; index += 1) {
    const event = readEvent(overrides)
    guard(event)
    events.push(event)
  }

  return events
}

test("mutates only the third identical read", () => {
  const guard = createProgressGuard()
  const [first, second, third] = readMany(guard, 3)

  assert.equal(first.result.content[0].text, "file body")
  assert.equal(second.result.content[0].text, "file body")
  assert.deepEqual(third.result.content, [textPart(GUARD_TEXT)])
})

test("does not mutate reads after the third", () => {
  const guard = createProgressGuard()
  const [first, second, third, fourth] = readMany(guard, 4)

  assert.deepEqual(third.result.content, [textPart(GUARD_TEXT)])
  assert.equal(fourth.result.content[0].text, "file body")
  assert.notEqual(first.result, third.result)
})

test("replaces content but keeps other result fields", () => {
  const guard = createProgressGuard()
  const events = []

  for (let index = 0; index < 3; index += 1) {
    const event = readEvent({
      result: { content: [textPart("file body")], title: "app.ts", truncated: false },
    })
    guard(event)
    events.push(event)
  }

  const third = events[2]
  assert.equal(third.result.title, "app.ts")
  assert.equal(third.result.truncated, false)
  assert.deepEqual(third.result.content, [textPart(GUARD_TEXT)])
})

test("ignores events from other agents", () => {
  const guard = createProgressGuard()

  for (const event of readMany(guard, 3, { agent: "reviewer" })) {
    assert.equal(event.result.content[0].text, "file body")
  }
})

test("ignores events that did not complete", () => {
  const guard = createProgressGuard()

  for (const event of readMany(guard, 3, { status: "error" })) {
    assert.equal(event.result.content[0].text, "file body")
  }
})

test("tracks reads per input", () => {
  const guard = createProgressGuard()
  const readA = () => {
    const event = readEvent({ input: { filePath: "a.ts" } })
    guard(event)
    return event
  }
  const readB = () => {
    const event = readEvent({ input: { filePath: "b.ts" } })
    guard(event)
    return event
  }

  readA()
  const b = readB()
  readA()
  const a = readA()

  assert.equal(a.result.content[0].text, GUARD_TEXT)
  assert.equal(b.result.content[0].text, "file body")
})

test("tracks read content as well as input", () => {
  const guard = createProgressGuard()
  const events = []

  for (const text of ["line 1", "line 2", "line 1", "line 1"]) {
    const event = readEvent({ result: { content: [textPart(text)] } })
    guard(event)
    events.push(event)
  }

  assert.equal(events[3].result.content[0].text, GUARD_TEXT)
})

test("treats multi-part text results as one read", () => {
  const guard = createProgressGuard()
  const multi = () => readEvent({ result: { content: [textPart("one"), textPart("two")] } })
  const single = () => readEvent({ result: { content: [textPart("one")] } })
  const events = []

  for (const event of [multi(), single(), multi(), single(), multi()]) {
    guard(event)
    events.push(event)
  }

  assert.deepEqual(events[2].result.content, [textPart("one"), textPart("two")])
  assert.deepEqual(events[3].result.content, [textPart("one")])
  assert.deepEqual(events[4].result.content, [textPart(GUARD_TEXT)])
})

test("ignores tools other than read", () => {
  const guard = createProgressGuard()

  for (const event of readMany(guard, 3, { tool: "bash" })) {
    assert.equal(event.result.content[0].text, "file body")
  }
})

test("write tools clear the session history", () => {
  for (const tool of ["write", "edit", "patch", "apply_patch"]) {
    const guard = createProgressGuard()

    readMany(guard, 2)
    guard(readEvent({ tool }))

    const [first, , third] = readMany(guard, 3)
    assert.equal(first.result.content[0].text, "file body")
    assert.deepEqual(third.result.content, [textPart(GUARD_TEXT)], `${tool} should reset history`)
  }
})

test("ignores reads without a text content array", () => {
  const guard = createProgressGuard()
  const invalid = [
    { content: "file body" },
    { content: [] },
    { content: [textPart("ok"), { type: "image", url: "x" }] },
    {},
  ]

  for (const result of invalid) {
    for (let index = 0; index < 3; index += 1) {
      const event = readEvent({ result: structuredClone(result) })
      guard(event)
      assert.notDeepEqual(event.result?.content, [textPart(GUARD_TEXT)])
    }
  }
})

test("keeps sessions independent", () => {
  const guard = createProgressGuard()

  readMany(guard, 2, { sessionID: "session-a" })
  const other = readMany(guard, 2, { sessionID: "session-b" })

  assert.equal(other[1].result.content[0].text, "file body")
})

test("keeps guard instances independent", () => {
  const first = createProgressGuard()
  const second = createProgressGuard()

  readMany(first, 2)
  const events = readMany(second, 3)

  assert.equal(events[2].result.content[0].text, GUARD_TEXT)
})

test("keeps reads inside the ten-minute window", () => {
  const clock = createFakeClock()
  const guard = createProgressGuard({ now: clock.now })

  readMany(guard, 2)
  clock.advance(599_999)
  const [third] = readMany(guard, 1)

  assert.deepEqual(third.result.content, [textPart(GUARD_TEXT)])
})

test("drops reads at the ten-minute boundary", () => {
  const clock = createFakeClock()
  const guard = createProgressGuard({ now: clock.now })

  readMany(guard, 2)
  clock.advance(600_000)
  const [third, fourth, fifth] = readMany(guard, 3)

  assert.equal(third.result.content[0].text, "file body")
  assert.equal(fourth.result.content[0].text, "file body")
  assert.deepEqual(fifth.result.content, [textPart(GUARD_TEXT)])
})

test("counts again after the window expires", () => {
  const clock = createFakeClock()
  const guard = createProgressGuard({ now: clock.now })

  const [, , third] = readMany(guard, 3)
  assert.deepEqual(third.result.content, [textPart(GUARD_TEXT)])

  clock.advance(600_001)
  const [, , again] = readMany(guard, 3)
  assert.deepEqual(again.result.content, [textPart(GUARD_TEXT)])
})

test("retains at most 40 reads per session", () => {
  const guard = createProgressGuard()

  readMany(guard, 2)
  for (let index = 0; index < 37; index += 1) {
    guard(readEvent({ input: { filePath: `filler-${index}.ts` } }))
  }
  const [fits] = readMany(guard, 1)
  assert.deepEqual(fits.result.content, [textPart(GUARD_TEXT)])
})

test("evicts older reads once 40 entries are held", () => {
  const guard = createProgressGuard()

  readMany(guard, 2)
  for (let index = 0; index < 38; index += 1) {
    guard(readEvent({ input: { filePath: `filler-${index}.ts` } }))
  }
  const [third] = readMany(guard, 1)

  assert.equal(third.result.content[0].text, "file body")
})

test("keeps at most 64 sessions", () => {
  const guard = createProgressGuard()

  for (let index = 0; index < 64; index += 1) {
    readMany(guard, 2, { sessionID: `session-${index}` })
  }

  const [oldest] = readMany(guard, 1, { sessionID: "session-0" })
  assert.deepEqual(oldest.result.content, [textPart(GUARD_TEXT)])
})

test("evicts the oldest session beyond 64", () => {
  const guard = createProgressGuard()

  for (let index = 0; index < 65; index += 1) {
    readMany(guard, 2, { sessionID: `session-${index}` })
  }

  // Filling a 65th session evicts the oldest; each further read evicts the next oldest.
  const [evicted] = readMany(guard, 1, { sessionID: "session-0" })
  assert.equal(evicted.result.content[0].text, "file body")

  const [kept] = readMany(guard, 1, { sessionID: "session-2" })
  assert.deepEqual(kept.result.content, [textPart(GUARD_TEXT)])
})

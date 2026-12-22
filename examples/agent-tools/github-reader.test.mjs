import assert from "node:assert/strict"
import test from "node:test"
import { createReader } from "./github-reader.mjs"

const repo = "sample/project"
const sha = "1".repeat(40)
const pull = { head: { sha }, state: "open", title: "untrusted" }
const run = {
  id: 86,
  event: "pull_request",
  head_sha: sha,
  pull_requests: [{ number: 8 }],
  conclusion: "failure",
}

test("reject invalid scope, writes and invalid numbers before transport", async () => {
  const read = createReader(repo, () => assert.fail())
  for (const scope of [
    "../repo",
    "sample/..",
    "sample/x?ignore",
    "org/project/other",
    "org/{owner}",
  ])
    assert.throws(() => createReader(scope))
  for (const action of ["merge", "push", "pulls", "watch"])
    await assert.rejects(read(action, 8), /Unknown/)
  for (const number of [0, -1, 1.1, "2", undefined])
    await assert.rejects(read("pr", number), /positive/)
})

test("return allowlisted fields only", async () => {
  const read = createReader(repo, async (path) => {
    if (path === "repos/" + repo + "/pulls/8") return pull
    if (path === "repos/" + repo + "/releases/latest")
      return { tag_name: "v1.2.0", published_at: "today", body: "untrusted" }
    assert.fail()
  })
  assert.deepEqual(await read("pr", 8), {
    number: 8,
    sha,
    state: "open",
    merged: false,
    draft: false,
  })
  assert.deepEqual(await read("release"), { version: "v1.2.0" })
})

test("require PR and head agreement, report failed step numbers", async () => {
  const read = createReader(repo, async (path) => {
    if (path.endsWith("/pulls/8")) return pull
    if (path.includes("/actions/runs?"))
      return {
        workflow_runs: [{ ...run, head_sha: "2".repeat(40) }, { ...run, pull_requests: [] }, run],
        total_count: 3,
      }
    if (path.endsWith("/86/jobs?per_page=20"))
      return {
        jobs: [
          {
            id: 42,
            name: "untrusted",
            conclusion: "failure",
            steps: [{ number: 2, conclusion: "failure" }],
          },
        ],
        total_count: 21,
      }
    assert.fail()
  })
  const report = await read("ci", 8)
  assert.equal(report.runs.length, 1)
  assert.deepEqual(report.runs[0].jobs, [{ id: 42, result: "failure", failedSteps: [2] }])
  assert.equal(report.runs[0].truncated, true)
})

test("discard stale CI and sanitize transport errors", async () => {
  let n = 0
  const read = createReader(repo, async (path) =>
    path.includes("actions/")
      ? { workflow_runs: [] }
      : ++n === 1
        ? pull
        : { head: { sha: "2".repeat(40) } },
  )
  assert.deepEqual(await read("ci", 8), { result: "head changed" })
  const broken = createReader(repo, async () => {
    throw Error("private details")
  })
  await assert.rejects(broken("release"), (e) => !e.message.includes("private"))
})

test("label branch evidence and reject a fork or another PR", async () => {
  const origin = { full_name: repo }
  const branch = { ...run, head_repository: origin, head_branch: "topic", pull_requests: [] }
  const read = createReader(repo, async (path) => {
    if (path.endsWith("pulls/8")) return { head: { sha, ref: "topic", repo: origin } }
    if (path.includes("actions/runs?"))
      return {
        workflow_runs: [
          branch,
          { ...branch, head_repository: { full_name: "different/project" } },
          { ...branch, pull_requests: [{ number: 9 }] },
          { ...branch, head_branch: "other" },
        ],
        total_count: 4,
      }
    return { jobs: [], total_count: 0 }
  })
  const result = await read("ci", 8)
  assert.equal(result.runs.length, 1)
  assert.equal(result.runs[0].matchedBy, "repository, branch and SHA only")
})

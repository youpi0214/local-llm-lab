import { execFile } from "node:child_process"
import { promisify } from "node:util"
import { pathToFileURL } from "node:url"

const execute = promisify(execFile)
const states = new Set([
  "open",
  "closed",
  "queued",
  "requested",
  "waiting",
  "pending",
  "in_progress",
  "action_required",
  "cancelled",
  "failure",
  "neutral",
  "skipped",
  "stale",
  "success",
  "timed_out",
])
const state = (value) => (states.has(value) ? value : "unknown")
const positive = (n) => Number.isSafeInteger(n) && n > 0

async function github(path) {
  const { stdout } = await execute(
    "gh",
    ["api", "--hostname", "github.com", "--method", "GET", path],
    {
      timeout: 12000,
      maxBuffer: 2097152,
      windowsHide: true,
      env: { ...process.env, GH_PROMPT_DISABLED: "1", GH_NO_UPDATE_NOTIFIER: "1", GH_PAGER: "cat" },
    },
  )
  return JSON.parse(stdout)
}

function pullNumber(value) {
  if (!positive(value)) throw Error("Expected a positive pull request number")
  return value
}

function jobSummary(job) {
  return {
    id: positive(job.id) ? job.id : null,
    result: state(job.conclusion ?? job.status),
    failedSteps: (job.steps ?? [])
      .filter((step) => step.conclusion === "failure")
      .map((step) => step.number)
      .filter(positive),
  }
}

async function checks(read, number, head, repository) {
  const { sha } = head
  const sameBranch = (run) =>
    run.pull_requests?.length === 0 &&
    head.repo?.full_name === repository &&
    run.head_repository?.full_name === repository &&
    typeof head.ref === "string" &&
    head.ref.length > 0 &&
    head.ref === run.head_branch
  const list = await read("actions/runs?event=pull_request&head_sha=" + sha + "&per_page=30")
  const runs = list.workflow_runs.filter(
    (run) =>
      run.event === "pull_request" &&
      run.head_sha === sha &&
      positive(run.id) &&
      (run.pull_requests?.some((pr) => pr.number === number) || sameBranch(run)),
  )
  const summaries = []
  for (const run of runs.slice(0, 5)) {
    const jobs = await read("actions/runs/" + run.id + "/jobs?per_page=20")
    summaries.push({
      id: run.id,
      matchedBy: sameBranch(run) ? "repository, branch and SHA only" : "PR and SHA",
      result: state(run.conclusion ?? run.status),
      jobs: jobs.jobs.slice(0, 20).map(jobSummary),
      truncated: jobs.total_count > 20,
    })
  }

  if ((await read("pulls/" + number)).head.sha !== sha) return { result: "head changed" }
  return {
    sha,
    runs: summaries,
    truncated: runs.length > 5 || list.total_count > 30,
    result: summaries.length ? "observed" : "no matching run",
  }
}

/** Bind repository once from trusted owner settings, outside the agent's input. */
export function createReader(repository, get = github) {
  if (
    typeof repository !== "string" ||
    !/^[a-zA-Z0-9][a-zA-Z0-9-]{0,38}\/[a-zA-Z0-9_.-]{1,100}$/.test(repository) ||
    [".", ".."].includes(repository.split("/")[1])
  )
    throw Error("Invalid repository")

  const read = async (path) => {
    try {
      return await get("repos/" + repository + "/" + path)
    } catch {
      throw Error("GitHub read failed. Check access, connectivity and limits.")
    }
  }

  return async function inspect(action, number) {
    if (action === "release" && number === undefined) {
      const release = await read("releases/latest")
      if (
        release.draft ||
        release.prerelease ||
        !release.published_at ||
        typeof release.tag_name !== "string" ||
        !/^v?\d+\.\d+\.\d+$/.test(release.tag_name)
      ) {
        throw Error("Expected a published stable version")
      }
      return { version: release.tag_name }
    }

    if (!["pr", "ci"].includes(action)) throw Error("Unknown read action")
    const pull = await read("pulls/" + pullNumber(number))
    const sha = pull.head.sha
    if (typeof sha !== "string" || !/^[a-f0-9]{40}$/.test(sha)) throw Error("Invalid revision")
    if (action === "ci") return checks(read, number, pull.head, repository)

    return {
      number,
      sha,
      state: state(pull.state),
      draft: pull.draft === true,
      merged: pull.merged === true,
    }
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const [flag, repo, action, number, ...extra] = process.argv.slice(2)
    if (
      flag !== "--allow-read" ||
      extra.length ||
      (number !== undefined && !/^[1-9]\d*$/.test(number))
    )
      throw Error()
    const inspect = createReader(repo)
    console.log(
      JSON.stringify(await inspect(action, number === undefined ? undefined : Number(number))),
    )
  } catch {
    console.error(
      "Read unavailable. Check --allow-read OWNER/REPO release, pr NUMBER or ci NUMBER and gh access.",
    )
    process.exitCode = 1
  }
}

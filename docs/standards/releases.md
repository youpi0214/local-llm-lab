# Releasing Local LLM Lab

The whole toolkit has one version. The release job in [Offline checks](../../.github/workflows/tests.yml) runs only on pushes to main after tests and quality checks pass. Ordinary pull requests have read-only permissions. Only the release job gets write permissions for contents, issues and pull requests.

## One-time setup

1. In GitHub, verify that repository and organization policy allow the workflow token to create pull requests under **Settings → Actions → General → Workflow permissions**. Keep the overall default read-only. The release job asks for its own permissions.
2. Merge the automation branch **preserving its commits**. The release setup commit includes three feature summaries for the earlier nonconventional commits. If squashing, retain its complete subject and body. The configured bootstrap SHA excludes the earlier history without rewriting it.
3. Expect a release PR for `0.1.0`. The `0.0.0` values in the manifest and version file are bootstrap placeholders. The first release PR creates CHANGELOG.md and updates both files. Never tag the placeholder.

## Routine workflow

Use [Conventional Commits](git.md). Release Please updates a single release PR as eligible changes land. Review its version, notes, compatibility and test results. Merge that PR when ready to publish. Preserve its generated title and labels. Approval alone does not merge it unless GitHub auto-merge has separately been enabled for that PR and its requirements pass.

A successful main workflow after the merge creates the tag and GitHub release. No packages, model files or deployments are published by this workflow. Leave the PR open to defer the release. Routine contributors do not hand-edit versions or the generated changelog. Keep unrelated code out of the release PR.

While the major version is zero, features and breaking changes bump the minor version. Fixes and performance improvements bump the patch version. Documentation-only and refactoring-only changes do not normally open release PRs. Moving to 1.0 requires a deliberate release decision and a reviewed `Release-As: 1.0.0` commit footer.

## Stable releases

Follow the [1.x compatibility policy](../stable.md#release-policy). Preserve
the one-time `Release-As: 1.0.0` footer in the transition commit on main.
Do not repeat that override on later releases. A regular feature increments
the minor version, fixes increment the patch and breaking changes increment
the major version. Verify the generated candidate from a clean checkout
before approval, including previous-version rollback.

## Troubleshooting

- If tests fail, correct the failure and check the next run on main. A push to a branch cannot publish a release.
- If a release PR is missing, inspect the release job, eligible commit messages, pending release labels and workflow token permissions. Keep existing tags and history intact.
- GitHub can suppress downstream workflow events from the default workflow token. If required checks on bot PRs do not run, configure a narrowly scoped GitHub App token for the release action before requiring those checks. Never bypass required reviews or put credentials in Git.
- If publication fails, inspect the tag and GitHub release before retrying the failed job. Do not force-update published tags.

See [Release Please Action](https://github.com/googleapis/release-please-action) for its workflow and permission model.

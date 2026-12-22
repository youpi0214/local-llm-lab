# Commits and review

Use a short-lived branch from the current main branch. Keep each commit independently understandable and testable. Group a behavior change with its tests and documentation. Separate unrelated cleanup. Review the staged diff, including new files, before committing. Push, merge or publish only with authorization.

Use `type(optional-scope): imperative summary` with a lowercase type, a meaningful subject and a header no longer than 100 characters. Explain the reason and verification in the body where useful. Never include private identifiers in commit messages.

| Example | Release effect |
|---|---|
| `feat(discovery): detect a second accelerator` | Minor |
| `fix(router): release the lock after cancellation` | Patch |
| `perf: reduce cold startup time` | Patch |
| `feat(config)!: replace legacy profile keys` | Minor before 1.0, major afterward |
| `docs:`, `test:`, `refactor:`, `build:`, `ci:`, `style:`, `chore:` | No release by themselves |

Explain a breaking change and migration in a `BREAKING CHANGE:` footer. Use `revert:` for an actual reversal. Reviews should check user impact, permission changes, compatibility and recovery. Apply the convention to each non-merge commit and to squash titles. Do not rewrite published history to make old commits conform.

Run the [contribution checks](../../CONTRIBUTING.md) before handoff. CI checks incoming commit ranges, new files and the PR title. Use a title such as `style: separate logical steps in functions`. Editing the PR title reruns checks. When squashing, keep the validated title in the final commit message. For local reproduction with the same pinned development tools, run the following in a trusted checkout with Node 24+, npm and uv available.

```sh
base=$(git merge-base main HEAD)
tools=$(mktemp -d)
npm install --prefix "$tools" --no-audit --no-fund --ignore-scripts \
  @commitlint/cli@19.8.1 @commitlint/config-conventional@19.8.1 prettier@3.6.2
NODE_PATH="$tools/node_modules" "$tools/node_modules/.bin/commitlint" --from "$base" --to HEAD
PATH="$tools/node_modules/.bin:$PATH" uv run --no-project --with ruff==0.14.10 \
  python scripts/check_quality.py "$base" HEAD
```

The tools may download dependencies. The quality script checks committed files in the current checkout, so check out the specified head first.

See [the release guide](releases.md) for the automated version policy and the maintainer's merge step.

# Contributing a deployment or adapter

Read the [engineering standards](docs/standards/engineering.md) and [Git conventions](docs/standards/git.md) before editing.

See the [adapter API and runnable example](docs/adapters.md) for extending Quick and the coding evaluator.

Start with the smallest useful change. A discovery parser can be tested without implementing an installer. A new engine needs separate discovery, installation, health, rollback and failure tests before we recommend it.

1. Read [the onboarding guide](docs/onboarding.md). Document the operating system family, accelerator class, memory tier, runtime and model revisions needed to interpret results. Label simulated checks and physical runs separately.
2. Add a reviewed model profile when appropriate. Explain capacity assumptions, context size, quantization, supported roles and upstream licensing. Include an unsupported case and an unknown case. Do not bundle weights.
3. Use synthetic input for regression tests. Keep process calls bounded, avoid automatic installs and preserve existing services. A CLI or agent should be able to preview the procedure before modifying a machine.
4. Run the checks below from the repository root. They do not need a GPU or a subscription.

```sh
python3 -B scripts/check_docs.py
python3 -m unittest discover -s tests -v
python3 benchmarks/replay.py 0 --dry-run
(cd modules/opencode && node test.mjs)
git diff --check
```

The offline documentation check reads tracked Markdown in a Git checkout.
Use relative inline links, ATX headings and single-line lab invocations in
inline code or fenced examples. It checks parser syntax without executing
examples. External URLs, shell behavior, runtime prerequisites and the
meaning of each example still need review. Give images useful alt text and
describe visual results in prose or a table.

## Optional benchmark evidence

Share only a manually reviewed summary if you choose to contribute. A useful report gives model and engine versions, accelerator class and memory tier, workload and sample count, prompt and output sizes, cache state, cold versus warm start, timing method, peak memory, correctness checks and failures. State which steps were actually measured and any reproduction limits. Never attach raw hardware inventories, addresses, device IDs, keys, private prompts, generated source, agent transcripts or service logs. Nothing is submitted automatically.

Keep the original reference archive intact. Describe each independent change in a focused commit with its verification results. Ask before publishing or pushing.

## Releases

The [release workflow](docs/standards/releases.md) calculates the version from commits and prepares the changelog. Maintainers choose when to merge the release PR.

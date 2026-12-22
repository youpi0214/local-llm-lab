# Engineering standards

Write code a newcomer can trace, a contributor can review and an agent can safely change. Use English in code, documentation and Git history. Follow the same rules whether a human or an agent writes the patch.

## Before coding

- Read the nearest instructions, inspect the working tree and follow one similar code path from entry point to test.
- State the expected outcome, how to verify it and which files or services could change. Preserve unrelated edits.
- Keep discovery read-only. Separate planning, validation, installation and recovery. Explain downloads, external processing and destructive actions before requesting authorization.
- Extend existing modules first. Introduce an abstraction when it removes real duplication or isolates a platform boundary. Prefer composition and the standard library. Justify new runtime dependencies.

## Write for the next reader

Use descriptive names. Start operations with verbs and name predicates like questions. Include units in names such as `free_disk_mib` and `timeout_seconds`. Keep unknown values distinct from zero and false. Use named constants for policy thresholds.

Prefer early returns, small functions and a clear sequence of steps. Aim for at most 30–50 lines per function, 200–400 lines per file, three nesting levels and four parameters. Treat these as review prompts. Do not split a cohesive operation just to hit a number.

Document the public contract of each module, class and function. Explain invariants, side effects and recovery decisions where they matter. Errors should identify the failed operation and a useful next step. Preserve the underlying exception when safe. Keep credentials, prompts and host details out of diagnostics.

### Make the steps visible

Use one blank line after a function docstring and between logical steps. Separate preparation, independent guards, loops, side effects and the final return. Keep a guard with its exit and a sequence of closely related checks together. In tests, separate setup, action and verification.

Keep docstrings concise. Simplify confusing logic before explaining it. Reserve comments for non-obvious decisions, constraints or trade-offs that remain. Skip section banners and comments that repeat the code.

### Python

Use the standard library on Python 3.12+ when feasible. Annotate new function signatures, including return types. Prefer pathlib, explicit subprocess arguments, timeouts and narrow exception handling. Keep network, disk and process operations separate from pure decisions. Use Ruff formatting and linting with a 100-column target.

```python
def has_enough_memory(available_mib: int | None, required_mib: int) -> bool | None:
    """Return None when the probe could not establish available memory."""

    if available_mib is None:
        return None

    return available_mib >= required_mib
```

### TypeScript and JavaScript

Type new TypeScript parameters and return values. Validate external data at runtime. Use named functions for routing decisions and avoid nested ternaries. Keep provider calls behind adapters, propagate cancellation and release resources in finally blocks. Use JSDoc for public JavaScript contracts and Prettier for layout.

### Shell and configuration

Use shell for thin wrappers. Quote expansions, avoid eval and never print credentials. Check failures and use temporary paths for tests. Run ShellCheck and shfmt where available. Keep reusable examples free of private values. Use a parser when changing structured settings.

## Verify and document

- Cover the happy path, missing inputs, failure and recovery. For installers also test repeated execution, preservation of user changes and rollback. Use disposable homes and synthetic data.
- Keep tests offline by default. Distinguish hardware tests, mocked platform tests and untested claims. Record commands and limitations in the review.
- Start module guides with purpose and the shortest safe path. Cover prerequisites, support, changes, configuration, verification, troubleshooting, rollback and limitations. Link existing procedures instead of duplicating them.
- For a significant decision record context, options, choice, trade-offs and a way to validate or reverse it in `docs/decisions/`. Keep private deployment observations outside Git.

## Gradual adoption

New code should follow this guide. CI checks formatting and selected lint rules for newly added Python and JS/TS files. Review modified lines in existing files against the same standard. Keep broad cleanup in separate commits with behavior-preserving tests. Type checking, shell and documentation review remain manual until their gates are introduced.

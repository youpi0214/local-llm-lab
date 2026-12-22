# Adapter API v1

Use the [adapter registry](../lab/adapters.py) to connect a catalog model
to a reviewed engine. The same registry lists coding clients independently.
Run the examples from the repository root with Python 3.12 or newer.

## Contracts

- `ModelAdapter` — `id`, `engine`, `alias` plus `prepare(request)` and
  `validate(response)`.
- `EngineAdapter` — `id` plus `complete(payload)`.
- `ClientAdapter` — `id` plus `run(prompt, folder)` returning a JSON-lines
  transcript.
- Every adapter declares `api_version = 1` (the module's `API_VERSION`).
- `register_model`, `register_engine` and `register_client` check the version, identity fields
  and required methods, and reject duplicate IDs within each category.
- `Registry.complete(profile, request)` resolves a catalog profile to a
  registered model and engine pair, requires the model to select its
  registered alias, then validates the response.
- Binding fails closed: an unregistered id, a status other than
  `reference`/`experimental`, an engine mismatch or a wrong alias raises
  `ValueError` before or after transport.

## Offline inventory (no provider contact)

```sh
python3 -m lab adapters     # api_version, client ids, per-profile capability metadata
python3 -m lab catalog      # catalog profiles
```

Try `python3 -B -m lab adapters --catalog path/to/catalog.json` with a custom catalog.
The `executable` flag means the profile has an eligible code binding. Check
hardware fit with [recommendations](recommendations.md) and service health
separately. The inventory lists no credentials or provider endpoints. Keep
private metadata out of catalog IDs and roles.

## Copyable demo

[The example](../examples/adapter_demo.py) registers an in-memory DemoModel/DemoEngine pair
and runs one synthetic request:

```sh
python3 examples/adapter_demo.py
```

It prints `{"simulated": true, ...}`. Copy it as the starting point for a new
adapter pair. No network or service is required.

## Live opt-in checks

Only run these after checking your local setup and approving the request.
Quick runs on the inference host. OpenCode runs on the workstation.

- `python3 benchmarks/quick.py` — one synthetic patch-selection tool call
  against the running local Basalt service (default `--model basalt/qwen4`;
  `--catalog` can be overridden). It sends one request to `127.0.0.1:18730`
  with the managed key and prints tool checks, elapsed time and input tokens
  only. Read `passed` to judge quality. A valid failing report still exits zero
  so the worker can keep it as evidence.
- `python3 -B -m lab.evaluate` — synthetic coding exercises scored by
  `lab/evaluate.py` through the registered OpenCode client. Default
  `--mode offline` runs controls only; `--mode local` and `--mode hybrid`
  contact the configured client. See [evaluations](evaluations.md).

## Scope

Quick and evaluation are the only adapter-driven live checks. The cold
campaign modes (standard/comprehensive) and the reference installation remain
Basalt-specific: they use the pinned Basalt runtime assets, not the adapter
registry. Adding adapters does not generalize them.

## Adding a model, engine or client

The [registration decision](decisions/adapter-registration.md) explains why catalog files cannot load Python code.

1. Implement the protocol class with `api_version = 1`, a unique `id` and the
   required methods (`Qwen4`, `Basalt` and `OpenCode` are the reference
   shapes).
2. Keep transport local and bounded: loopback only, timeouts, no automatic
   installs.
3. Test a local `Registry()` first. For inclusion in the CLI, register your
   classes in `builtin_registry()` after review. Clients use
   `registry.register_client(MyClient())`. To launch one in your own script,
   call `registry.client("my-client").run(prompt, folder)`. The existing
   evaluator selects OpenCode and requires its event and session format.
4. For a model, add a [catalog profile](recommendations.md#extending-the-catalog)
   whose ID and engine match the registration. Use planned or simulated
   status for unverified designs. Only reference and experimental profiles
   can execute. Check that a missing engine, malformed reply and mismatched
   alias are rejected. Use synthetic tests and verify no real provider is called.
5. A new engine needs separate discovery, installation, health, rollback and
   failure tests before it can be recommended
   ([CONTRIBUTING](../CONTRIBUTING.md)).

## Version rules

- `API_VERSION` is 1. Registration accepts only the exact current integer
  version; anything else is rejected.
- The v1 contracts (method names, arguments, return shapes) are stable.
  Changing them is a breaking change: raise the API version and update
  registration together.
- Ids are never reused silently: duplicates are rejected at registration.

## Validation and privacy

- `prepare` must select the registered alias; the registry re-checks
  `payload["model"]` before transport.
- `validate` must check response identity and structure before the output is
  exposed. The Qwen4 adapter checks a returned model field when present.
  A missing field cannot independently confirm the engine's model identity.
- Engine errors report the HTTP status only; a response body may echo request
  details.
- The managed service key must be owner-private; the engine refuses
  group/world-readable or empty keys.
- `describe()` and CLI reports exclude secrets, endpoints and transcripts.
  Evaluation prints metadata and scores. OpenCode can retain its own archived session.

## Updating declared Quick hashes

The `quick` campaign job declares hashed inputs in `orchestrator/make_plan.py`:
`lab/adapters.py`, `lab/planner.py` and `configs/catalog.json` (plus
`orchestrator/sampling.py`). If a new adapter module is imported by
`benchmarks/quick.py`, add it to that job's `files` list so the scheduler
hash covers it. The files list is captured at initialization. Archive an idle older study
and initialize a fresh one to include new dependencies
([job contract](recovery.md#job-contract)).

## Failure and rollback

- Quick reports a generic error on a failed binding or unavailable service.
  Check the ID, engine, key permissions and service before retrying.
- Adapters are in-process: removing a registration restores the previous
  behavior. No installer, service or settings change is involved.
- To roll back a new adapter, revert the code and the catalog entry, then run
  the offline tests. Keep existing campaign evidence private.

## See also

- Tests: `tests/test_adapters.py`, `tests/test_evaluation.py`; run
  `python3 -m unittest discover -s tests -v`.
- [CONTRIBUTING](../CONTRIBUTING.md) and
  [engineering standards](standards/engineering.md).
- [Benchmark modes](benchmark-modes.md), [evaluations](evaluations.md),
  [recovery](recovery.md).

# Register adapters explicitly

The planner accepts catalog data from other people. Loading Python modules
named by that data would let a catalog run code during a read-only operation.
Adapter API v1 instead uses a registry created by trusted Python code. A
catalog can select an existing binding but cannot add one.

The trade-off is a reviewed code change for every new built-in integration.
Contributors can use a separate registry in a local script to test a new
pair before submitting it. Each registry starts independent of the others.

The model translates the request and checks the reply. The engine owns
transport and authentication. OpenCode is a separate client with its own
routing policy. Its adapter returns session events so the evaluator can
verify routing independently of answer quality.

Verify the separation with the [adapter tests](../../tests/test_adapter_paths.py).
Revert a registration and its catalog entry together. No provider configuration
or service migration is required.

# Benchmark presets share the existing campaign worker

The worker already locks the GPU workload, validates input hashes and verifies
completed receipts. A second runner would split that recovery history. Presets
therefore produce regular jobs with a mode recorded in the private plan.
Quick uses the existing loopback service. The two cold modes use temporary
servers so the worker never rewrites the production configuration.

This keeps one campaign per user. Changing modes requires archiving an idle
study. Resume checks the stored job inputs and hardware. It cannot detect a
change behind a running API, so a new Quick check needs a fresh study.

The sampler stores system-wide peaks in the signed-off job result. Presentation
changes can regenerate comparisons without repeating a valid job. Try the
[mode tests](../../tests/test_modes.py) in a disposable home to verify recovery.
Existing plans keep their original job definitions. Before reverting the code,
stop the worker and archive any new campaign using the [recovery guide](../recovery.md).

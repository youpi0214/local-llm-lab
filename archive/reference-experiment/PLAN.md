# Historical reference · Experiment plan

The original study targeted 170 or more generated tokens per second at 232,000 populated input tokens while preserving reasoning, tool use and task correctness. It kept the desktop running during testing and deferred deployment until the owner reviewed the results.

1. Audit the host and test worker recovery, isolation and fixture scoring.
2. Check maintenance, model provenance, backend support and fit. Pin one pack per admitted engine.
3. Screen each variant with one cold 128,000-token coding task. Require adequate output reserve and check reasoning, exact ingestion, tool use and execution.
4. Run two independent 232,000-token tasks per viable engine. Require both to pass for joint success. Serialize GPU work and allow one transient retry per case.
5. Validate stability with mixed workloads. Compare measured performance, quality and blockers before choosing a deployment.

## Fixture design

Seed 232012 generated deterministic decoys and linked records. The screen covered SQL migrations and billing rules. Target cases covered Java and TypeScript interval handling, followed by container and CI release constraints. Each required three receipts, the final revision and two selected edits.

The output budget was 4,096 tokens. Speed claims required at least 128 generated tokens. Stream measurements included local buffering. The original pre-pilot estimate of 12–36 hours was a planning range, not a measured duration.

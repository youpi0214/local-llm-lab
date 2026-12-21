# Reference experiment · historical only

This folder preserves the original single-GPU comparison as sanitized notes and measurements. The notes omit private identifiers, timestamps tied to individual attempts, local paths and raw logs. They describe decisions made during that study.

| Record | Contents |
|---|---|
| [Hardware](HARDWARE.md) | Test machine, available capacity and inventory correction |
| [Research](RESEARCH.md) | Compatibility and maintenance findings |
| [Selections](SELECTIONS.md) | Chosen model packs and quantization trade-offs |
| [Plan](PLAN.md) | Original design, seeded tasks and scoring |
| [Decisions](DECISIONS.md) | Corrections, recovery events and deployment outcome |
| [Version pins](versions.json) | Engine builds and model revisions |
| [Measurements](benchmark-results.json) | 17 anonymized trials, including failures |

Read the [benchmark analysis](../../benchmarks/README.md) for methodology. Start new work with the [experiment templates](../../templates/) and the [recovery guide](../../docs/recovery.md). Never import this archive as a job plan, active checkpoint, current hardware inventory or evidence of a new measurement.

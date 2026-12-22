# SIMULATED comparison report (standard mode)

Private static report rendered from scheduler progress.

Scope: checks, decode throughput, first-token latency, elapsed time, input tokens, attempts, sampled peak memory and configuration.

## Summary

- Jobs reported: 4
- Passed: 3
- Failed: 1
- Blocked: 0
- Out of memory: 0
- Pending or running: 0
- Run complete: yes

## Results

| Job | Outcome | Case | KV cache | Drafter | Attempts | Checks passed | Decode (tok/s) | First token (s) | Elapsed (s) | Input (tokens) | Peak RAM (MiB) | Peak VRAM (MiB) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| basalt-128k-int8-dflash2 | completed and verified | 0 | int8 | dflash2 | 1 | 7/7 | 100.00 | unknown | unknown | 128000 | 24000 | 15000 |
| basalt-128k-int8-mtp | completed and verified | 0 | int8 | mtp | 1 | 7/7 | 120.00 | unknown | unknown | 128000 | 23000 | 14800 |
| basalt-128k-nvfp4-dflash2 | completed; quality checks failed | 0 | nvfp4 | dflash2 | 1 | 6/7 | 160.00 | unknown | unknown | 128000 | 22000 | 13600 |
| basalt-128k-nvfp4-mtp | completed and verified | 0 | nvfp4 | mtp | 1 | 7/7 | 140.00 | unknown | unknown | 128000 | 21000 | 13200 |

## Check detail

- basalt-128k-int8-dflash2: complete pass, reasoning pass, tool pass, answer pass, cold pass, context pass, measured pass
- basalt-128k-int8-mtp: complete pass, reasoning pass, tool pass, answer pass, cold pass, context pass, measured pass
- basalt-128k-nvfp4-dflash2: complete pass, reasoning pass, tool pass, answer fail, cold pass, context pass, measured pass
- basalt-128k-nvfp4-mtp: complete pass, reasoning pass, tool pass, answer pass, cold pass, context pass, measured pass

## Failures and blockers

- basalt-128k-nvfp4-dflash2: completed; quality checks failed; failed checks: answer; measured passing alternatives (same workload): basalt-128k-int8-dflash2, basalt-128k-int8-mtp, basalt-128k-nvfp4-mtp

## Stability

- basalt-128k-int8-dflash2: first attempt; checks passed 7/7.
- basalt-128k-int8-mtp: first attempt; checks passed 7/7.
- basalt-128k-nvfp4-dflash2: first attempt; checks passed 6/7.
- basalt-128k-nvfp4-mtp: first attempt; checks passed 7/7.

## Passing alternatives

- 128K (case-0): winner basalt-128k-nvfp4-mtp at 140.00 tok/s decode.

## Measured values, estimates and unknowns

- Job counts reflect scheduler status. Memory peaks are sampled system-wide and can miss short spikes.
- No planner estimates are included.
- unknown marks a metric that was not measured, absent or invalid; it is never zero.
- Stability uses attempt counts and pass counts only; no success rate is computed.

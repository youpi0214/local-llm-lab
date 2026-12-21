# Historical reference · Decisions and recovery

| Stage | Observation and action |
|---|---|
| Engine preparation | Basalt used a self-contained pack. SmallTide was built locally for sm_120. Strata used separate control and engine components. |
| Strata compatibility | The generic 0.1.84 executable rejected the expert layout. The Qwen4-specific build from the same feed loaded the pinned Balanced v2 pack. The weights and sidecar stayed fixed. |
| Pilot recovery | A report parser treated a RAM measurement as a string. The first trial had already emitted complete records. The summary was rebuilt from that evidence and token counters were checked before reuse. |
| Port contention | Temporary bind failures happened before inference. The launcher bounded retries for ports still in use and left unrelated processes alone. |
| Final choice | Basalt kv4 passed both long cases and exceeded the throughput target. The owner selected it for deployment after reviewing the comparison. |
| Deployment | The server used authenticated loopback access, on-demand loading and a ten-minute idle unload. Unselected engines and weights were retired. Post-cleanup checks passed. |

The historical study used additional execution and stability checks. See the [replay scope](../../benchmarks/README.md#replaying-basalt) for what is automated in this repository.

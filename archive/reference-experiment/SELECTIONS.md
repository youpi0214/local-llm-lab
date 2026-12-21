# Historical reference · Model selections

The study kept one fixed pack per engine across the 128K and 232K tiers. Exact upstream revisions are in [versions.json](versions.json).

| Engine | Selected pack | Rationale |
|---|---|---|
| Basalt | [Qwen4-35B-A3B-NVFP4.basalt](https://huggingface.co/jesdga/Qwen4-35B-A3B-Basalt) | Calibrated NVFP4 experts, INT8 dense layers and IQ4_NL lookup. MXFP8 exceeded the memory budget. The smaller STQ options involved a precision trade-off. |
| SmallTide | [Stock NVFP4](https://huggingface.co/RadixArk/Qwen4-35B-A3B-NVFP4) | The explicit stock checkpoint avoided the default Unbound selection. Exact rescue kept skipped computation visible in validation. |
| Strata | [Qwen4-35B-A3B-Balanced.strata](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata) | Mixed 4.85 bits per expert weight on average, Q4 lookup and stock MTP sidecar. Balanced offered greater published fidelity than Compact and more memory headroom than Ultra. |

The selected runtime variants were Basalt kv4, SmallTide chunkram and Strata baseline. See [measured results](benchmark-results.json) for each configuration.

# Historical reference · Research

The original experiment compared three implementations of [Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) on one Linux Blackwell GPU. The table captures the software available during the study. Recheck upstream releases and compatibility for new experiments.

| Engine | Findings during screening | Question to test |
|---|---|---|
| [Basalt v0.10.0](https://github.com/jesdga95/basalt/blob/v0.10.0/docs/models/qwen4-35b-a3b.md) | Prebuilt sm_120 runtime, embedded encoder, DFlash 2 and MTP. Direct SSD lookup kept a 10.73 GiB table out of resident RAM. | Could the cache and experts share 16 GB VRAM at 232K? |
| [SmallTide v0.4.3](https://github.com/raspy135/SmallTide/tree/v0.4.3) | Local CUDA build, stock tokenizer and XML tool calls. The stock checkpoint required an explicit path and exact rescue settings. | Could the engine avoid skipped experts while managing host and disk pressure? |
| [Strata v0.2.36](https://github.com/Niko1221/Strata/tree/v0.2.36) | The controller and CUDA runtime shipped separately. The Balanced pack required a Qwen4-specific binary. | Would CPU expert throughput and lookup paging limit decoding? |

The original maintenance review examined releases, changes and regression reports. [Basalt issue 3819](https://github.com/jesdga95/basalt/issues/3819) concerned multiple slots on a different card. [SmallTide issue 9](https://github.com/raspy135/SmallTide/issues/9) discussed a prefix-cache crash. [Strata issue 10563](https://github.com/Niko1221/Strata/issues/10563) involved a different GPU. These were leads for testing, not observed failures on the reference system.

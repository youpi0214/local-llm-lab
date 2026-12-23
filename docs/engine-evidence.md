# Evaluate a specialized engine

Start with your [host inventory](selection.md) and a working baseline. Ask an agent to
explain the matches and gaps, or inspect the compatibility report yourself.
Screen one device at a time with `--device-index`; see the
[screening rules](selection.md#screening-rules) for device selection and
unified memory.
Treat the following as research leads. No result here establishes a winner.
Keep inventories private and get permission before looking up new evidence.

## Evidence reviewed on 2026-12-23

The entries below were reviewed from public descriptions. Unless a revision is
listed, the source is moving and its current maintenance status and exact build
remain unverified. Pin a revision and check releases, open issues and reproduction
reports before testing. Never derive a score from stars, installation or availability.

| Candidate | What to investigate | Reason to hold back |
|---|---|---|
| [Basalt](https://github.com/jesdga95/basalt/tree/v0.10.0) | Blackwell sm_120 Linux reference profile. | Check the specific CUDA runtime and peak footprint before transferring results. |
| [Basalt-Ada](https://github.com/KurrynDev13/Basalt-Ada) v0.10.0-ada.2 | Ada sm_89 kernels and CPU offload. Check the driver, CUDA 13 and cuBLAS. | A [4090 report](https://www.reddit.com/r/LocalLLaMA/comments/1yetb3n/) discusses Qwen4-35B-A3B UD-IQ4_XS and 128K context. Verify actual prompt occupancy, accepted speculative tokens and correctness before extrapolating. |
| [Basalt-Ampere](https://github.com/dunkman/Basalt-Ampere) `eb183e8` | Ampere sm_86 (RTX 30 class) CUDA builds for Linux and Windows at the pinned revision. | [Issue 62](https://github.com/dunkman/Basalt-Ampere/issues/62) reports MTP exiting under concurrent use and [issue 34](https://github.com/dunkman/Basalt-Ampere/issues/34) tracks long decode. Upstream claims only; neither path is verified here. |
| [Caldera](https://github.com/yassinsolim/caldera) `52bef0b` | AMD HIP/ROCm fork now pinned to RDNA2 (RX 6000), RDNA3 (RX 7000), RDNA3.5 (Ryzen AI Max 395 8060S, gfx1151), RDNA4 (RX 9000) and the Radeon 780M iGPU. The maintainer reports 15.54 GiB peak VRAM on a 16 GB RX 9070 XT for Qwen4-35B-A3B STQ 3-bit. | [Issue 10](https://github.com/yassinsolim/caldera/issues/10) tracks gfx1150, so unlisted variants stay unconfirmed. APU targets share unified memory with system RAM. Speculative decode and a different quant cannot establish parity with the Ada report. |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) Turing CUDA fallback | sm_75 (RTX 20 class) CUDA fallback at `962e7fd`. | [Issue 28144](https://github.com/ggml-org/llama.cpp/issues/28144) tracks a Turing CUDA problem. A fallback is not a specialized build; pin a revision before testing. |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) `962e7fd` | SYCL backend for Intel Arc and Vulkan backend for AMD GPUs at the pinned revision. | [Issue 35688](https://github.com/ggml-org/llama.cpp/issues/35688) tracks RDNA2 graph replay problems. Backend availability does not establish quality or speed. |
| [MLX LM](https://github.com/ml-explore/mlx-lm) `bd0c171` | Apple Silicon builds for unified memory on Darwin arm64. | [Issue 854](https://github.com/ml-explore/mlx-lm/issues/854) reports an out-of-memory failure. The unified pool is shared with system RAM and is never extra VRAM. |
| [ik_llama.cpp](https://github.com/ikawrakow/ik_llama.cpp) `a65eac8` | x86-64 CPU inference with AVX2 at the pinned revision; no GPU evidence is claimed. | [Issue 3284](https://github.com/ikawrakow/ik_llama.cpp/issues/3284) (prompt log) and [issue 3283](https://github.com/ikawrakow/ik_llama.cpp/issues/3283) (parallel requests produce wrong logits) are open. |
| [llm-bench](https://github.com/mikkezavala/llm-bench) | Community Ryzen AI MAX+395 comparison across KV pairs and context depths. | A community comparison on another machine. Conditions differ from yours; recheck output lengths, offload and correctness before extrapolating. |
| [ro99/strata](https://github.com/ro99/strata) | CUDA, host RAM and read-only NVMe tiers. Record expert cache hit rate and cold reads. | Other projects named Strata need separate profiles. Hot storage cache can hide a bottleneck. |
| [BigMoeOnEdge](https://github.com/masterofrisk/bigmoeonedge) | Expert streaming for memory-constrained MoE workloads. A [community comparison](https://www.reddit.com/r/LocalLLaMA/comments/1yczo7i/) reports a small Strata advantage on the same GGUF with two prompts. | Two prompts do not establish quality or generalize to other machines. Recheck output lengths, offload and CPU limits. |
| [NInfer](https://github.com/Neroued/ninfer) | Selected RTX 5090 and DGX Spark checkpoints, speculation and shared prefixes. | Its published CUDA targets do not establish an Ada or Radeon path. |
| [Magnitude](https://github.com/magnitudedev/magnitude/blob/main/inference/docs/compatibility.md) | Check the backend and model support matrix. | [Issue 194](https://github.com/magnitudedev/magnitude/issues/194) discusses discrete GPU expert placement. Verify the released implementation before counting host RAM toward fit. |

## Reproduce or reject a claim

1. In a private note record the source URL, access date, exact build, workload,
   model checksum, context actually populated, concurrency and quality rubric.
   Label the source as a maintainer claim, independent reproduction, estimate
   or local measurement. Keep conflicting results and failed fits.
2. Use the [comparison specification](comparisons.md#configuration-records-and-baseline)
   to record each configuration. Keep model, precision, workload and hardware
   fixed for an engine comparison. Change one setting per trial. Compare cold
   and warm prefix caches separately. Track prompt latency, output rate, peak
   RAM and VRAM, memory bandwidth, storage reads and failures.
3. Try expert placement, cache size and offload before lowering precision.
   For speculative decoding or multi-token prediction (MTP), check accepted
   tokens and output quality. For different kernels or KV cache precision,
   repeat long-context recall and coding checks. A faster incorrect answer
   fails the baseline. Report ties when the evidence cannot separate options.
4. Preview the bounded sequential run. Get explicit approval for exact endpoints,
   cases and budget. The built-in runner uses concurrency one and exact-answer
   checks. Other load levels, task rubrics and hardware counters require
   separate measurements. Keep external claims out of local measurement files.
   Engine installation, tuning, deployment and public sharing each need consent.

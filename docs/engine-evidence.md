# Evaluate a specialized engine

Start with your [host inventory](selection.md) and a working baseline. Ask an agent to
explain the matches and gaps, or inspect the compatibility report yourself.
Treat the following as research leads. No result here establishes a winner.
Keep inventories private and get permission before looking up new evidence.

## Evidence reviewed on 2026-12-23

The entries below were reviewed from public descriptions. Unless a revision is
listed, the source is moving and its current maintenance status and exact build
remain unverified. Pin a revision and check releases, open issues and reproduction
reports before testing. Never derive a score from stars, installation or availability.

| Candidate | What to investigate | Reason to hold back |
|---|---|---|
| [Basalt-Ada](https://github.com/KurrynDev13/Basalt-Ada) v0.10.0-ada.2 | Ada sm_89 kernels and CPU offload. Check the driver, CUDA 13 and cuBLAS. | A [4090 report](https://www.reddit.com/r/LocalLLaMA/comments/1yetb3n/) discusses Qwen4-35B-A3B UD-IQ4_XS and 128K context. Verify actual prompt occupancy, accepted speculative tokens and correctness before extrapolating. |
| [Caldera](https://github.com/yassinsolim/caldera) | Radeon HIP fork. The maintainer reports 15.54 GiB peak VRAM on a 16 GB RX 9070 XT for Qwen4-35B-A3B STQ 3-bit. | Little headroom for a desktop. Speculative decode and a different quant cannot establish parity with the Ada report. |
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

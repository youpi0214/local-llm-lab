# Omarchy tower • Long-context inference campaign

Give this file to to agent on you pc (Codex, Claude, Muse , etc...) with the instruction “Execute this specification end to end. Resume any existing campaign from verified checkpoints.” This is a work order. Build, test and run the automation locally. Keep going after planning. The owner chooses the production configuration after the final report.

### Completion and recovery

There is no campaign deadline. Update the estimated remaining time after the first 128K and 232K runs and as jobs finish. Estimates are informational only. Never skip tuning, drop a candidate or end the campaign to meet a time estimate. Retain per-job stall detection and bounded retries. Keep the tower awake during the campaign using a temporary sleep inhibitor where available. Release it on exit.

Before research or installation, check ~/ai-server/ for existing progress. On a fresh run, create the workspace, save this specification there and initialize STATE.json and PLAN.md. Write the intended action before each significant step and atomically record its outcome afterward. Include campaign ID, phase, last verified step, work in progress, evidence paths, service identity, blockers and next action. Save research and build milestones incrementally. Assume interruption without warning.

On every return, read the saved plan and state. Refresh the section 2 inventory before deciding what to reuse. Check actual files, installed versions, live service, worker lock and queue before acting. The live queue and verified artifacts take precedence over a stale summary. Leave a healthy worker running. Never start a duplicate. Inspect partial installations and reconcile side effects before retrying. Resume stopped work at the first incomplete step. Restart only interrupted jobs that cannot resume internally. Preserve verified matching results. If the queue has finished, verify or regenerate missing reports from saved results without rerunning valid tests. Test recovery from a stale setup checkpoint as well as a stopped worker.

The first milestone is a working, restartable local queue. Before relying on unattended operation, verify that a real job runs outside the Codex session and that a simulated interruption resumes without duplicate results. Persist the exact local status and recovery commands in README.md. If Codex stops before handoff, the next session must finish building the queue.

## 1. Success criteria

Preserve coding quality, reasoning with thinking enabled, and reliable long-context use. Require stability and reproducibility. Within those constraints pursue 170+ generated tokens/s for one interactive stream at 232K populated input. Then optimize resource use. Report each goal separately and whether one configuration met them together. Never trade quality for speed silently. An honest finding that no configuration qualifies is useful.

## 2. Discover the tower and verify prior results

Run on the intended Omarchy tower. All inference, fixtures and benchmarks stay there. The owner's initial estimates are an i5-12600KF, RTX 5070 Ti with 16 GB VRAM, 32 GB DDR4-3600, NVMe storage, NH-D15 cooler and 850 W supply. Verified observations override these estimates. A mismatch alone never requires approval. If the environment appears to be a laptop, container without host visibility or unrelated computer, resolve host identity before modifying it.

### Inventory

Before configuring engines or calculating fit, implement a repeatable read-only audit. Run it on first launch and every resumption, including automatic worker restarts. Use available local tools and record each field's source, units and detection status. Mark unavailable or conflicting information unknown. Never infer cooler or PSU models from temperatures or software power readings. Avoid collecting serial numbers, machine IDs, credentials or full process arguments.

| Area | What to record |
|---|---|
| GPU | Model, architecture, compute capability where applicable, total and available VRAM, configured power limits, driver, supported API versions and separately installed toolkits. Use nvidia-smi where applicable and verify device visibility in each backend. |
| CPU and RAM | Model, physical cores, threads, P/E topology where exposed, instruction sets, governor, RAM capacity, configured memory transfer rate and channel mode where verifiable. Use lscpu, sysfs and available firmware data. |
| PCIe and storage | Maximum and negotiated generation and link width at idle and during the first real workload, NVMe models, filesystem and free space on the actual workspace and model volumes. Use lspci, lsblk and df where available. |
| System | Omarchy release, kernel, relevant packages and runtime versions, Wayland overhead, existing models, services, occupied ports, GPU consumers, available RAM, swap, ZRAM and active power profile. |
| Operating conditions | Record temperature, clocks, power, GPU performance state, memory pressure and throttling indicators at idle and under sustained load during existing trials. Respect desktop activity and preserve unrelated processes. |

Write timestamped snapshots under inventory/ and compare expected and observed values in HARDWARE.md. Record discrepancies, unknowns, consequences and changes to the plan. Recompute safe VRAM, RAM and storage budgets using current headroom. Adapt backend selection, offload, CPU thread settings, cache allocation and feasibility screening before dispatching jobs. Reconsider previously excluded configurations if more memory or new capabilities become available. If a critical field is missing, use a conservative measured probe or block only the affected path.

### Fingerprints and recovery

Save a versioned hardware fingerprint using a SHA-256 digest of normalized, sorted JSON for stable device models, topology, memory configuration and bus capabilities. Track driver, kernel, runtime and configured power settings in a separate environment fingerprint. Keep timestamps, free memory, utilization, live PCIe negotiation and temperatures outside both digests. Record both fingerprints and the snapshot path with every campaign and attempt. Preserve prior snapshots.

Compare fields on resume. For each job include relevant hardware and environment dependencies in its identity alongside inputs, model revision, engine build, parameters and fixture versions. Keep verified unaffected results and document why. After a GPU or driver change recheck backend compatibility, output correctness and affected speed, stability and memory measurements. After a RAM or CPU change recalculate fit and retest affected offload and performance cases. If dependency evidence is missing, flag uncertain results for revalidation. Preserve old measurements as historical and never pool incompatible trials. Recheck transient headroom before each run without invalidating past results solely due to ordinary fluctuations.

Test the comparison logic with simulated snapshots covering an unchanged restart, changing free VRAM, a RAM upgrade and a GPU replacement. Verify that transient changes trigger resource checks and meaningful changes trigger selective revalidation. Include the comparison and reuse decisions in the final reports.

## 3. Serve any client

Implement a headless service with a stable model alias and documented OpenAI-compatible interface. Test model discovery, streaming and ordinary chat, cancellation, tool calls, reasoning settings, context limits, errors, readiness and restart using generic HTTP requests. Document backend-specific differences and any adapter overhead. Test authentication and rejected requests. Keep benchmark listeners on loopback. Stage authenticated remote access through a private encrypted connection. Document endpoint, credentials provisioning, health checks and service controls without exposing secrets. Do not open public ports. Distinguish local validation from any untested remote path. No laptop, IDE or particular agent may be required. Do not configure clients.

## 4. Benchmark exactly three engines on the tower

Use [Basalt](https://github.com/jesdga95/basalt), [SmallTide](https://github.com/raspy135/SmallTide) and [Strata](https://github.com/Niko1221/Strata). Give all three equal opportunity to demonstrate their best supported configuration. No substitutions, additional engines or predetermined winner. On resumption from older plans, reconcile the job list with this scope. Retain comparable verified results and schedule missing tests.

Target Qwen4-35B-A3B with thinking enabled on the single detected desktop RTX 5070 Ti, 16 GB VRAM, i5-12600KF and 32 GB DDR4-3600, subject to section 2 verification. Give zero weight to support for other hardware, multi-GPU throughput or popularity. Use actual Linux performance, quality, context reliability, stability and maintenance on this machine. Tune for single-stream interactive coding. Continue beyond 170 t/s when justified.

Check each official project's current support and release notes. Verify the exact GPU kernels, model pack and cache formats. Investigate Basalt's NVFP4 and DFlash options, SmallTide's expert residency, cache growth and skipped expert diagnostics, and Strata's pack sizing, expert placement and MTP settings. These are leads to verify. Allow equivalent optimizations on every engine. Avoid lossy expert skipping and silent reductions in precision or reasoning. External speed claims cannot populate result tables.

### Maintenance requirements

Check official documentation, release history over the past year, recent substantive fixes from multiple contributors, maintainer responses to relevant regressions and support for the actual inference path. Check for deprecation, unresolved critical defects, licensing restrictions and documented support windows. Record dated sources, version, commit and evidence in RESEARCH.md. Do not infer guaranteed long-term support from popularity or release volume. Exclude archived, abandoned or unverifiable paths. Distinguish lack of evidence from confirmed incompatibility.

Use published non-prerelease upstream versions. Pin the tested release, dependencies and artifact hashes or image digests. A reproducible build from an official release tag is acceptable. Exclude unofficial forks, nightly-only paths, private patches, experimental-only features and unmaintained dependencies. Avoid automatic upgrades. Document a repeatable upgrade test and rollback to the known-good version. Recheck maintenance before future upgrades.

### Admission and decision

Record a three-engine compatibility matrix in RESEARCH.md. Maintenance uncertainty must be visible in the recommendation. A lack of guaranteed future support alone does not prevent testing a maintained release.

For each candidate verify the exact model revision, native context, available output reserve, thinking mode, template, streaming and tool handling. Calculate fit at both tiers using detected resources before installing. Skip infeasible tiers with evidence. If only one qualifies, compare its viable configurations. If none qualify, complete the report with the blockers and leave production unchanged. Keep the model fixed and show which paths failed each requirement.

Use the same original Qwen4-35B-A3B lineage across all three engines. Choose the best supported weight format independently for each. If formats or precision differ, identify the comparison as a whole configuration comparison and test quality separately. Never credit a speed difference solely to the engine in that case. Include maintenance risk, upgrade effort and rollback instructions in the final comparison. Prefer the easier maintained path when measured results are otherwise equivalent.

## 5. Select one variant per engine and announce it immediately

### Selection before benchmarking

Research the relevant supported packs using documentation, metadata and published evidence. For Basalt, SmallTide and Strata independently, choose exactly one target model variant per engine before the first benchmark. Select three engine–variant pairs in total, with no trial runs of competing weights. Use the original post-trained Qwen4-35B-A3B lineage. Exclude modified fine-tunes, including Unbound. Check actual engine defaults. Prefer the strongest evidence for preserved coding accuracy, thinking, tool use and reliable populated 232K context within the detected memory budget, then optimize speed. Document why each choice best uses that engine on this tower.

### Live progress updates without an approval pause

As soon as each selection is made, persist it in ~/ai-server/SELECTIONS.md and STATE.json and immediately issue a user-visible progress message in the active Codex conversation. Send one per engine before downloading or benchmarking its chosen weights. Do not wait to collect all three. Use this format with actual values.

> **[Engine] selected [exact pack name and quantization]** for both 128K and 232K. [One sentence explaining the choice for the detected GPU and RAM, including any important uncertainty.] Continuing automatically.

This is an informational update. Never request confirmation, wait for input, end the turn or pause the queue for it. Do not include preliminary rankings. If no eligible pack exists, announce the blocker instead and proceed with the other engines. If live chat is unavailable, immediately print the update to local status and save it for the next active Codex session. Track pending and delivered updates per engine to avoid duplicates on resume. Never call a cloud service solely to send an update.

### Lock the selection

Save the upstream model ID, revision, pack, weight precision, tokenizer, template and artifact hashes once available. Key each job to that selection. Refuse mismatched weights on resume, retries, automatic fallback and out-of-memory recovery. Keep the same selected weights across both tiers. If a choice fails, try only supported runtime changes. Document unresolved failures and continue with the other engines. Never silently swap packs, requantize weights or benchmark a second variant for any engine.

### Memory and runtime tuning

Estimate GPU and host budgets independently for resident weights, experts, KV cache by actual architecture and precision, runtime workspaces, graphs, desktop and safety margin. Verify with measured peaks. Active parameter count alone cannot establish fit. Distinguish native context from scaling extensions.

Treat the following as a menu. Start with one baseline per engine and up to two targeted changes per engine based on measured bottlenecks, then continue while a credible gain remains. Keep the selected weights, tokenizer and template fixed. Evaluate supported KV cache precision, expert placement, CPU offload, attention kernels, speculative decoding or MTP, cache reuse, batch and microbatch sizes, CUDA graphs and allocation settings. Change one factor at a time first, then test promising interactions. Revalidate correctness after changes.

## 6. Plan and estimate

Write PLAN.md before changing the environment. Include dependencies, test counts, cutoffs, reference configuration, scoring rules, recovery, available disk, time ranges and elimination criteria. Count the first valid 128K screening run as the pilot. Track cold and cached requests separately. For each job estimate load time + measured prompt time + generated tokens / measured decode rate + cleanup. Sum repeats, builds, downloads, retries and stability runs. Show remaining time and uncertainty in local status. Never extrapolate short-context speed as a measured 232K result.

## 7. Conserve Codex allowance

Build the independent runner early. Use local scripts for downloads, installations, scheduling, evaluation and reports. No recurring Codex calls, paid APIs, cloud judges, transcript uploads or polling by an AI agent. Store compact summaries and inspect targeted log excerpts. A later Codex session should read STATE.json, PLAN.md and unresolved decisions first. Do not promise automatic Codex resumption. Make completion independent of it once the runner is validated and launched.

## 8. Orchestrate and recover

Implement a Python queue backed by durable transactional state, a single-worker lock and a systemd service independent of SSH. Verify logout persistence and boot activation prerequisites. Use least privilege. Provide start, status, pause, resume, stop and retry-failed commands. Hash inputs and versions for job identity. Save each attempt atomically, including timestamps, exit status, artifacts and reason. On restart reconcile stale jobs and reuse only validated matching results.

Use readiness checks, timeouts derived from the pilot, a watchdog and bounded retries for transient faults. On OOM release only owned processes, verify memory recovery, mark that exact configuration and queue runtime-only changes under fresh IDs with the same locked weights. Continue independent work. Test forced worker interruption, simulated OOM, invalid output, duplicate prevention and report generation with fixtures before the full run. Do not reboot the host just to test recovery. Record whether reboot recovery was actually demonstrated.

## 9. Screen progressively

Use a minimal unscored health check to verify loading and API operation. Never use short prompts for ranking, quality evaluation or tuning. Establish the reference at 128K, test all three there and validate each viable engine at 232K. Record evidence for every exclusion. Avoid a full Cartesian product. Do not prune solely because a speed goal was missed. Schedule one GPU benchmark at a time.

| Populated input | Who advances | Work per configuration |
|---|---|---|
| 128K | Each locked pack with baseline and justified runtime settings | One cold coding task combining ingestion checks, multi-file reasoning and tool use |
| 232K | Best viable runtime settings for each locked pack | Two independent cold inputs each, scoring quality and speed together |

Use the same seeded tasks, reasoning settings and output budgets across engines. Select the best quality-preserving configuration within each engine. Do not eliminate an engine because another was faster at 128K. Run both 232K cases per viable engine, up to six planned trials in total. If a tier is blocked, document the specific failure, evidence and attempted remedies. Never count a smaller input as a pass. Preserve a row for every engine at each tier.

## 10. Prove context use

Use decimal K for the primary target of 232,000 input tokens after rendering the template, including tool definitions. Record exact counts and reserve at least 4,096 additional output tokens for target trials, increasing this for reasoning tasks as needed. Label smaller usable windows separately. Use only the two tiers in section 9. Apply the same count and output reserve rules to 128,000 input tokens. A large configured window alone does not qualify.

Check tokenizer counts against server ingestion and truncation settings. Use unique randomized facts near the beginning, middle and end, multi-hop dependencies, conflicting revisions, retained instructions and tool state across turns. Require evidence against silent truncation or eviction. Flag unverifiable lengths. Generate all large prompts locally. At 232K use one synthetic repository requiring a cross-file fix and one independent case requiring revision-aware reasoning and a correct tool call. Embed unique checks at all three positions in each case. Score against hidden expected answers and executable tests. Use cold caches for both. Do not add separate full-length speed tests. Allow one retry per case for infrastructure failure only. Retain failed results. Require both cases to pass all critical checks for a limited 232K pass. Report the sample size and avoid claiming general reliability. Distinguish allocated, accepted and reliably used context.

## 11. Measure performance fairly

Use fixed fixtures and output budgets, record actual output counts and separate warmups. Use the counts in section 9. Measure warm prefix reuse during the 128K stability run if supported. Report single observations as such, otherwise show individual values, median and range. Measure single-stream decode as accepted output tokens after the first divided by time from first to last token. Separate visible output from reasoning when available. Exclude rejected drafts. Report prompt throughput, time to first token, total latency, cold and warm cache results, failures, RAM, VRAM, utilization, thermals, throttling, power and energy per token with sensor scope. Mark missing metrics unavailable. Show the 170 t/s comparison at each length. For a provisional joint pass require both valid 232K cases to reach 170 t/s with thinking enabled and all quality checks passed. Flag responses too short to measure sustained speed. Do not count them as proof.

## 12. Validate quality and stability

Use a compact suite of 3–5 representative tasks. Combine technologies within fixtures and reserve at least one unseen case for all three engines. Use isolated synthetic repositories with executable tests for Java 21/Spring Boot, TypeScript/Vue/React, Python, SQL migrations, Docker and CI. Include cross-file fixes, refactoring, architecture constraints, debugging, multi-turn tool calls and long reasoning. Sandbox generated code without secrets, network or privileged host access.

Freeze reference answers, paired seeds, scoring and critical tests before tuning. Compare against the strongest feasible validated reference on matched tasks. Require passing critical tests and investigate any paired regression. Report pass counts by category, uncertainty and failures. If evidence is insufficient, mark quality parity unproven. Never infer preserved thinking from speed. Check thinking settings and task outcomes. For each viable engine run a 30-minute mixed-load soak each at 128K, extending to 60 minutes per engine for intermittent issues, with repeated 128K requests, cancellations and restarts. Reuse the populated prefix where supported and document cache hits. Do not add extra 232K runs. Record leaks, hangs and recovery.

## 13. Preserve the host

Use isolated pinned dependencies, trusted downloads and hashes. Back up changed files and document rollback. Set disk and memory reserves after inventory. Respect hardware thermal protections. Avoid unrelated OS changes, driver replacement, firmware, clock or voltage changes, destructive cleanup and unrestricted network exposure. For genuinely blocked privileged actions record the exact dependency and continue all safe independent work.

## 14. Keep a reproducible workspace

Use ~/ai-server/ with AGENTS.md, README.md, PLAN.md, STATE.json, DECISIONS.md and RESEARCH.md. Maintain configs/, engines/, models/, benchmarks/, orchestrator/, fixtures/, monitoring/, services/, results/, reports/, logs/, scripts/ and backups/. Reuse verified weights where possible. Document commands to inspect progress, resume, reproduce a configuration and roll back.

## 15. Publish only at the end

During execution, send the section 5 selection notices and make local progress and raw results available. Reserve comparative conclusions for the final report. After every planned job has a documented terminal outcome, reconcile the queue against artifacts. Generate an offline interactive HTML report and matching Markdown with machine-readable results. Lead with a side-by-side decision table showing exact parameters, measured speed at each tier, critical passes out of attempts, peak memory, stability and confidence limits. Distinguish untested from failed. Include a plain-English summary, exact tested settings, hardware and software versions, quality and context evidence, two-point performance comparisons, memory, power, stability, failures, exclusions, unknowns, API contract, launch commands and rollback. Verify reports against raw records. Clearly label incomplete coverage.

### Present the results to the owner

Once the campaign is terminal, Codex must read the verified reports and present a concise comparison directly in chat. If Codex is unavailable, generate the same summary locally and mark presentation pending for the next session. Do not restart completed benchmarks. Include all six engine and tier combinations, even failures. Show actual input counts, decode t/s, first-token latency, prefill t/s, peak VRAM and RAM, quality checks passed, thinking and tool results, and stability. Identify the fastest qualifying configuration at each tier and whether any achieved 170+ t/s at 232K with every required check passed. Explain trade-offs, unsupported claims, maintenance risks and uncertainty. Link both reports. Give a recommendation only where the evidence supports it, then await the owner's choice.

## 16. Leave the decision to the owner

Compare the strongest quality, longest verified context, fastest qualifying, balanced and most efficient options. Identify each locked pack and explain the selection. Show the exact gains and losses for each. If none meet all requirements, say so and present partial results separately. Stage reproducible profiles. Do not activate a permanent production winner.

## 17. Completion contract

Proceed through all phases without routine approval pauses. Continue after recoverable failures. A pending retry, missing report or idle worker is unfinished work. Preserve checkpoints whenever external intervention is unavoidable. Distinguish completed, failed after bounded recovery, excluded with evidence and externally blocked jobs. Never count blocked tests as passes. Verify the final artifacts, stop temporary listeners and leave the tower ready for the owner's selection.

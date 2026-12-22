# Start with your own machine

Open this checkout in a coding agent. You can also run every discovery step yourself with Python 3.12 or newer, using only the standard library.

> Read AGENTS.md. Help me set up local AI for my work. Ask what I need, inspect this machine, explain my options and show me a reversible plan before changing anything.

## Decide where inference belongs

Ask what the person wants to run, how much context they need, what already works and whether any data can leave their machines. Record a preference for local processing unless they opt in to external services. Explain trade-offs one decision at a time for beginners. Experienced users can specify the target profile and skip unrelated modules.

| Command from the repository root | Use |
|---|---|
| `python3 -B -m lab discover` | Inspect the **current** machine. Keep this output private. |
| `python3 -B -m lab plan --profile single` | Editor and inference on the same machine |
| `python3 -B -m lab plan --profile server` | Dedicated inference host |
| `python3 -B -m lab plan --profile client` | Use an existing inference endpoint without downloading weights |
| `python3 -B -m lab recommend --profile server --role agent --context 32000` | Rank eligible profiles for a coding agent and show memory margins |
| `python3 -B -m lab catalog` | Inspect known model profiles without probing hardware |

On Windows use `py -3` in place of `python3`. For two machines run server discovery on the server and client discovery on the workstation. Nothing here starts a service, contacts a provider, sends telemetry or writes an inventory. The commands use local system utilities on the current PATH. Hardware and software details may still identify a system.

## Turn goals into a shortlist

Ask how much input the user needs, including tool results, and whether memory or a longer context matters more. Use the [recommendation guide](recommendations.md) to compare models. Discuss what the host can support, where a smaller input could help and which checks remain. An empty shortlist means the catalog lacks a confirmed match for this request. Preserve existing services while investigating alternatives.

## Read the result

- **candidate** means the declared checks matched. Confirm available memory, GPU selection, drivers, runtime libraries, model license, free ports and required tools manually. The planner compares total device memory, while the reference service waits for enough free memory.
- **inspect** means evidence is missing. An empty GPU list can mean missing utilities. Check the driver before drawing conclusions.
- **incompatible** lists failed rules. A different GPU or OS may be a good fit for another engine. Skip the pinned installer and discuss an existing endpoint, another reviewed profile, or a separate experiment.
- **research** means a simulated or planned profile has no established deployment path. A catalog entry alone never installs an engine.

The current installer targets the [reference Linux server](reference-deployment.md#quick-start). Use the [portable client guide](platforms.md) for native Windows, macOS and Linux checks. Run `python3 -m lab doctor` for local diagnostics. Review `python3 -m lab doctor --export` privately before sharing. Linux falls back to DRM vendor detection if NVIDIA discovery fails. Shared memory is never counted as dedicated VRAM. Mixed GPU systems need manual review.

## Agree on the smallest deployment

1. Describe the selected machine roles, modules, downloads, disk requirements, network exposure and costs. For existing installations, check the live service names, key **locations**, endpoint and model list. Avoid reinstalling working components.
2. Get approval for the proposed changes. Save private backups and a rollback procedure. Follow only the selected [server](reference-deployment.md#quick-start), [client](clients.md), [network](networking.md) or [experiment](recovery.md) path. Never automatically download the reference weights after discovery.
3. Verify authenticated discovery, then a small inference request when allowed. Test chat, coding tools and each chosen integration separately. Document actual results, unknowns, recovery and next steps outside the checkout. [Operations](operations.md) covers removal.

## Add a model

Copy [the catalog](../configs/catalog.json) to a private file. Add a unique provider/model ID, engine, roles, context, review checklist, evidence status and explicit requirements. Use `experimental` for a candidate awaiting hardware validation. Use `reference` only with a documented test record. Specify OS, architecture and compute capability as lists, memory and disk thresholds as positive MiB integers, vendor as text and AVX2 as true when required. Omit unnecessary rules. Include a CPU or RAM requirement for a CPU-only candidate.

Run `python3 -B -m lab catalog --catalog PATH`, then `python3 -B -m lab plan --catalog PATH --role coding`. Verify upstream requirements independently. Pin the candidate in a separate adapter and test it before proposing any switch. The original Basalt asset lock and benchmark queue remain independent.

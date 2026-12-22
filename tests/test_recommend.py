"""Recommendation ranking, simulated discovery fixtures and the read-only CLI."""

import unittest
from pathlib import Path

from lab.recommend import OUTPUT_RESERVE_TOKENS, load_simulated_host, recommend

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = REPO_ROOT / "examples" / "hardware"

# A discovery-shaped host that satisfies the synthetic GPU requirements below.
BASE_HOST = {
    "os": "Linux",
    "arch": "x86_64",
    "ram_mib": 65536,
    "free_disk_mib": 200000,
    "cpu_threads": 16,
    "avx2": True,
    "gpus": [
        {
            "vendor": "NVIDIA",
            "name": "Synthetic GPU",
            "vram_mib": 24000,
            "compute_cap": "12.0",
        }
    ],
    "tools": [],
}


def host(**overrides: object) -> dict:
    """Return a fresh copy of the base host with the given keys replaced."""

    snapshot = dict(BASE_HOST)
    snapshot.update(overrides)

    return snapshot


def model(
    model_id: str,
    context: int,
    requirements: dict,
    roles: tuple[str, ...] = ("coding",),
    status: str = "reference",
    samples: list[dict] | None = None,
) -> dict:
    """Return one synthetic catalog entry with the fields screening reads."""

    entry: dict = {
        "id": model_id,
        "engine": "synthetic",
        "status": status,
        "roles": list(roles),
        "context": context,
        "requirements": requirements,
        "review": ["Review prerequisites before installation"],
    }

    if samples is not None:
        entry["samples"] = samples

    return entry


def gpu_model(model_id: str, context: int) -> dict:
    """Return a coding model that requires an NVIDIA GPU, as the reference does."""

    return model(
        model_id,
        context,
        {"gpu_vendor": "nvidia", "compute_cap": ["12.0"], "vram_mib": 12000},
    )


def sample_set() -> list[dict]:
    """Historical peaks at the corrected catalog sample sizes."""

    return [
        {
            "tokens": 128000,
            "ram_mib": 16000,
            "vram_mib": 9000,
            "source": "synthetic 128K working-set peak",
        },
        {
            "tokens": 232000,
            "ram_mib": 27000,
            "vram_mib": 15000,
            "source": "synthetic 232K working-set peak",
        },
    ]


def recommended_ids(result: dict) -> list[str]:
    """Return the ids of every entry the report recommends."""

    return [item["id"] for item in result["recommendations"]]


class RoleTests(unittest.TestCase):
    def test_role_selects_only_models_that_declare_it(self) -> None:
        coder = model("synthetic/coder", 32768, {"ram_mib": 16384})
        chatter = model("synthetic/chat", 65536, {"ram_mib": 16384}, roles=("chat",))
        both = model("synthetic/both", 65536, {"ram_mib": 16384}, roles=("coding", "chat"))

        chat = recommend(host(), [coder, chatter, both], "single", role="chat")
        coding = recommend(host(), [coder, chatter, both], "single", role="coding")

        self.assertEqual(recommended_ids(chat), ["synthetic/both", "synthetic/chat"])
        self.assertEqual(recommended_ids(coding), ["synthetic/both", "synthetic/coder"])

    def test_invalid_role_is_rejected(self) -> None:
        models = [model("synthetic/a", 32768, {"ram_mib": 16384})]

        with self.assertRaises(ValueError):
            recommend(host(), models, "single", role="summarize")


class RankingTests(unittest.TestCase):
    def test_memory_priority_prefers_larger_memory_headroom(self) -> None:
        lean = model("synthetic/lean", 32768, {"ram_mib": 16384})
        greedy = model("synthetic/greedy", 32768, {"ram_mib": 49152})

        result = recommend(host(), [greedy, lean], "single", priority="memory")

        self.assertEqual(recommended_ids(result), ["synthetic/lean", "synthetic/greedy"])
        self.assertEqual(result["recommendations"][0]["headroom_mib"]["ram"], 49152)
        self.assertEqual(result["recommendations"][1]["headroom_mib"]["ram"], 16384)

    def test_context_priority_prefers_larger_context_headroom(self) -> None:
        small = model("synthetic/small", 32768, {"ram_mib": 16384})
        large = model("synthetic/large", 131072, {"ram_mib": 16384})

        result = recommend(host(), [small, large], "single", priority="context")

        self.assertEqual(recommended_ids(result), ["synthetic/large", "synthetic/small"])

    def test_balanced_priority_trades_context_against_memory(self) -> None:
        # Balanced ranks documented reference evidence first, then sample
        # coverage, then memory headroom, then context headroom. Context mode
        # ignores evidence and ranks by window alone.
        documented = model("synthetic/documented", 32768, {"ram_mib": 49152})
        experimental = model(
            "synthetic/experimental", 262144, {"ram_mib": 8192}, status="experimental"
        )
        models = [experimental, documented]

        balanced = recommend(host(), models, "single")
        context = recommend(host(), models, "single", priority="context")
        memory = recommend(host(), models, "single", priority="memory")

        # The reference model has the weaker numbers: 16384 vs 57344 MiB of
        # memory headroom and 12288 vs 241664 tokens of context headroom.
        # Documented evidence still decides the balanced order; the other
        # goals rank purely by their own measure.
        self.assertEqual(
            recommended_ids(balanced), ["synthetic/documented", "synthetic/experimental"]
        )
        self.assertEqual(
            recommended_ids(context), ["synthetic/experimental", "synthetic/documented"]
        )
        self.assertEqual(
            recommended_ids(memory), ["synthetic/experimental", "synthetic/documented"]
        )

    def test_ties_break_by_model_id_under_every_priority(self) -> None:
        models = [
            model("synthetic/zebra", 65536, {"ram_mib": 16384}),
            model("synthetic/alpha", 65536, {"ram_mib": 16384}),
        ]

        for priority in ("balanced", "context", "memory"):
            result = recommend(host(), models, "single", priority=priority)

            self.assertEqual(recommended_ids(result), ["synthetic/alpha", "synthetic/zebra"])
            self.assertTrue(any("Break ties by model ID" in note for note in result["notes"]))


class HeadroomTests(unittest.TestCase):
    def test_signed_headroom_reports_exact_deficits(self) -> None:
        entry_model = model("synthetic/thirsty", 65536, {"ram_mib": 32768, "vram_mib": 12000})
        short_gpu = {
            "vendor": "NVIDIA",
            "name": "Synthetic GPU",
            "vram_mib": 8000,
            "compute_cap": "12.0",
        }
        snapshot = host(ram_mib=16384, gpus=[short_gpu])

        result = recommend(snapshot, [entry_model], "single")
        entry = result["not_recommended"][0]

        self.assertEqual(result["recommendations"], [])
        self.assertEqual(entry["headroom_mib"]["ram"], -16384)
        self.assertEqual(entry["headroom_mib"]["vram"], -4000)
        self.assertIn("ram_mib", entry["conflicts"])
        self.assertIn("vram_mib", entry["conflicts"])

        notes = "\n".join(entry["tradeoffs"])

        self.assertIn("short of the declared minimum by 16384 MiB", notes)
        self.assertIn("short of the declared minimum by 4000 MiB", notes)

    def test_exact_minimum_is_inclusive_and_reports_zero_surplus(self) -> None:
        entry_model = model("synthetic/exact", 65536, {"ram_mib": 65536})

        result = recommend(host(ram_mib=65536), [entry_model], "single")
        entry = result["recommendations"][0]

        self.assertEqual(entry["headroom_mib"]["ram"], 0)
        self.assertIn("exactly meets the declared minimum", "\n".join(entry["tradeoffs"]))

    def test_context_headroom_includes_the_output_reserve(self) -> None:
        wide = model("synthetic/wide", 32768, {"ram_mib": 16384})

        result = recommend(host(), [wide], "single", context=16384)
        entry = result["recommendations"][0]

        self.assertEqual(result["context_tokens_requested"], 16384)
        self.assertEqual(result["output_reserve_tokens"], OUTPUT_RESERVE_TOKENS)
        self.assertEqual(OUTPUT_RESERVE_TOKENS, 4096)
        self.assertEqual(entry["context_headroom_tokens"], 32768 - 16384 - 4096)
        self.assertEqual(entry["context_headroom_tokens"], 12288)

    def test_negative_context_headroom_excludes_an_otherwise_candidate(self) -> None:
        narrow = model("synthetic/narrow", 16384, {"ram_mib": 16384})
        wide = model("synthetic/wide", 262144, {"ram_mib": 16384})

        result = recommend(host(), [narrow, wide], "single")
        excluded = result["not_recommended"][0]

        # The narrow model passes every screening rule, but its window cannot
        # hold the request plus the output reserve, so it must not be ranked.
        self.assertEqual(recommended_ids(result), ["synthetic/wide"])
        self.assertEqual(excluded["context_headroom_tokens"], -4096)
        self.assertEqual(excluded["conflicts"], [])
        self.assertTrue(
            any("does not fit the model window" in goal for goal in excluded["unmet_goals"])
        )

    def test_request_beyond_every_window_is_reported(self) -> None:
        narrow = model("synthetic/narrow", 16384, {"ram_mib": 16384})

        result = recommend(host(), [narrow], "single", context=16384)
        joined = "\n".join(result["unmet_goals"])

        self.assertEqual(result["recommendations"], [])
        self.assertIn("No confirmed match", joined)
        self.assertIn("output reserve exceeds every coding window", joined)

    def test_nonpositive_and_bool_context_is_rejected(self) -> None:
        models = [model("synthetic/a", 32768, {"ram_mib": 16384})]

        for bad in (0, -16384, True, False, 1.5, "16384"):
            with self.subTest(context=bad), self.assertRaises(ValueError):
                recommend(host(), models, "single", context=bad)


class ClientProfileTests(unittest.TestCase):
    def test_client_recommends_no_local_model(self) -> None:
        models = [gpu_model("synthetic/local", 131072)]

        result = recommend(host(), models, "client")

        self.assertEqual(result["recommendations"], [])
        self.assertEqual(result["not_recommended"], [])
        self.assertTrue(result["steps"])
        self.assertTrue(any("inference on the server" in goal for goal in result["unmet_goals"]))

    def test_client_does_not_require_a_local_gpu(self) -> None:
        models = [gpu_model("synthetic/local", 131072)]

        result = recommend({}, models, "client", simulated=True)

        self.assertIs(result["simulated"], True)
        self.assertEqual(result["recommendations"], [])
        self.assertTrue(result["steps"])


class EvidenceTests(unittest.TestCase):
    def test_missing_probe_results_stay_unknown(self) -> None:
        entry_model = model(
            "synthetic/picky",
            65536,
            {"ram_mib": 16384, "avx2": True, "gpu_vendor": "nvidia", "vram_mib": 12000},
        )
        snapshot = host(avx2=None, gpus=[])

        result = recommend(snapshot, [entry_model], "single")
        entry = result["not_recommended"][0]

        self.assertEqual(result["recommendations"], [])
        self.assertEqual(entry["conflicts"], [])
        self.assertEqual(entry["unknown"], ["avx2", "gpu_vendor", "vram_mib"])
        self.assertIn("Missing evidence", entry["reason"])

    def test_cpu_only_reports_unknown_gpu_never_a_conflict(self) -> None:
        fixture = load_simulated_host(FIXTURES / "cpu-only.json")
        entry_model = gpu_model("synthetic/reference-like", 262144)

        result = recommend(fixture, [entry_model], "single")
        entry = result["not_recommended"][0]

        # An empty GPU list means "not detected", never proven absence, so the
        # report must not turn a CPU-only snapshot into a hardware conflict.
        self.assertEqual(result["recommendations"], [])
        self.assertEqual(entry["conflicts"], [])
        self.assertEqual(entry["unknown"], ["gpu_vendor", "compute_cap", "vram_mib"])
        self.assertIn("Missing evidence", entry["reason"])


class SimulatedFlagTests(unittest.TestCase):
    def test_every_entry_marks_the_simulated_run(self) -> None:
        models = [
            model("synthetic/ok", 65536, {"ram_mib": 16384}),
            model("synthetic/tiny", 16384, {"ram_mib": 16384}),
        ]

        simulated = recommend(host(), models, "single", simulated=True)
        live = recommend(host(), models, "single")

        self.assertIs(simulated["simulated"], True)
        self.assertIs(live["simulated"], False)

        for result in (simulated, live):
            entries = result["recommendations"] + result["not_recommended"]

            self.assertTrue(all(item["simulated"] is result["simulated"] for item in entries))

        self.assertTrue(any("simulation fixture" in note for note in simulated["notes"]))

    def test_simulated_catalog_entry_on_a_live_host(self) -> None:
        hypothetical = model(
            "synthetic/hypothetical", 65536, {"ram_mib": 16384}, status="simulated"
        )

        result = recommend(host(), [hypothetical], "single")

        # The run itself is live; the catalog entry stays flagged as hypothetical.
        self.assertIs(result["simulated"], False)
        self.assertIs(result["contains_simulated_results"], True)
        self.assertTrue(any("hypothetical models" in note for note in result["notes"]))

        entry = result["not_recommended"][0]

        self.assertIs(entry["simulated"], True)
        self.assertEqual(entry["status"], "research")
        self.assertIn("Simulated or planned", entry["reason"])


class SampleTests(unittest.TestCase):
    def test_estimate_stops_at_the_largest_fitting_sample(self) -> None:
        entry_model = model("synthetic/sampled", 262144, {"ram_mib": 16384}, samples=sample_set())
        modest_gpu = {
            "vendor": "NVIDIA",
            "name": "Synthetic GPU",
            "vram_mib": 12000,
            "compute_cap": "12.0",
        }
        snapshot = host(ram_mib=20000, gpus=[modest_gpu])

        result = recommend(snapshot, [entry_model], "single")
        entry = result["recommendations"][0]

        # The 232K sample exceeds host RAM, so it must never be extrapolated.
        self.assertEqual(entry["largest_supported_sampled_context_tokens"], 128000)
        self.assertEqual([item["verdict"] for item in entry["samples"]], ["fits", "exceeds"])
        self.assertIn("Historical peaks reached", "\n".join(entry["tradeoffs"]))
        self.assertTrue(any("capacity promises" in note for note in result["notes"]))

    def test_unknown_host_totals_make_every_sample_unknown(self) -> None:
        entry_model = model(
            "synthetic/sampled",
            262144,
            {"gpu_vendor": "nvidia", "compute_cap": ["12.0"], "vram_mib": 12000},
            samples=sample_set(),
        )
        snapshot = host(ram_mib=None)

        result = recommend(snapshot, [entry_model], "single")

        # Screening passes, but an unknown RAM total proves nothing about the
        # historical peaks, so inspection replaces the recommendation.
        self.assertEqual(result["recommendations"], [])

        entry = result["not_recommended"][0]

        self.assertEqual(entry["status"], "inspect")
        self.assertIsNone(entry["largest_supported_sampled_context_tokens"])
        self.assertFalse(entry["sample_covers_request"])
        self.assertEqual([item["verdict"] for item in entry["samples"]], ["unknown", "unknown"])
        self.assertIn("Check memory", entry["reason"])

    def test_model_without_samples_reports_no_estimate(self) -> None:
        entry_model = model("synthetic/plain", 65536, {"ram_mib": 16384})

        result = recommend(host(), [entry_model], "single")
        entry = result["recommendations"][0]

        self.assertEqual(entry["samples"], [])
        self.assertIsNone(entry["largest_supported_sampled_context_tokens"])

    def test_smallest_covering_sample_sets_the_estimate(self) -> None:
        profile = model("synthetic/sampled", 262144, {"ram_mib": 16384}, samples=sample_set())

        for tokens, size, ram, vram in [
            (128000, 128000, 16000, 9000),
            (128001, 232000, 27000, 15000),
        ]:
            with self.subTest(tokens=tokens):
                report = recommend(host(), [profile], "single", context=tokens)
                entry = report["recommendations"][0]

                self.assertEqual(entry["comparison_input_tokens"], size)
                self.assertEqual(entry["estimated_system_peak_mib"], {"ram": ram, "vram": vram})

    def test_request_beyond_the_largest_sample_is_not_extrapolated(self) -> None:
        entry_model = model("synthetic/sampled", 262144, {"ram_mib": 16384}, samples=sample_set())

        # The 262144-token window holds the request, but the largest
        # historical peak covers 232000 input tokens. Coverage stops there.
        result = recommend(host(), [entry_model], "single", context=240000)
        entry = result["not_recommended"][0]

        self.assertEqual(entry["context_headroom_tokens"], 18048)
        self.assertEqual([item["verdict"] for item in entry["samples"]], ["fits", "fits"])
        self.assertEqual(entry["status"], "inspect")
        self.assertEqual(entry["largest_supported_sampled_context_tokens"], 232000)
        self.assertIsNone(entry["estimated_system_peak_mib"])
        self.assertIn("Try 232000", entry["reason"])

    def test_ram_and_vram_estimates_stay_separate(self) -> None:
        entry_model = model("synthetic/sampled", 262144, {"ram_mib": 16384}, samples=sample_set())
        thin_gpu = {
            "vendor": "NVIDIA",
            "name": "Synthetic GPU",
            "vram_mib": 10000,
            "compute_cap": "12.0",
        }

        result = recommend(host(gpus=[thin_gpu]), [entry_model], "single")
        entry = result["recommendations"][0]

        # Host RAM covers both peaks, but GPU 0 VRAM cannot hold the 232K one.
        self.assertEqual([item["verdict"] for item in entry["samples"]], ["fits", "exceeds"])
        self.assertEqual(entry["samples"][1]["headroom_mib"], {"ram": 38536, "vram": -5000})
        self.assertEqual(entry["largest_supported_sampled_context_tokens"], 128000)

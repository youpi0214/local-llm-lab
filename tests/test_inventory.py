"""Unit tests for lab.inventory.

Every case runs against disposable directories created by the test. The
module under test performs no PATH probing, subprocess calls or file
reads; the offline test pins that contract explicitly.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab.inventory import MAX_ARTIFACTS, inventory


class EngineTests(unittest.TestCase):
    def test_known_tools_map_to_engines(self) -> None:
        host = {
            "tools": [
                "ollama",
                "llama-server",
                "llama-cli",
                "basalt",
                "vllm",
                "sglang",
                "mlx_lm.generate",
            ]
        }

        result = inventory(host, [], [])

        self.assertEqual(
            result["engines"],
            ["basalt", "llama.cpp", "mlx-lm", "ollama", "sglang", "vllm"],
        )

    def test_unknown_tools_are_ignored(self) -> None:
        host = {"tools": ["python3", "git", "nvidia-smi"]}

        result = inventory(host, [], [])

        self.assertEqual(result["engines"], [])

    def test_missing_tools_key_yields_no_engines(self) -> None:
        result = inventory({}, [], [])

        self.assertEqual(result["engines"], [])

    def test_commands_add_custom_engines_without_duplicates(self) -> None:
        host = {"tools": ["ollama", "my-runner"]}

        result = inventory(host, [], ["my-runner", "ollama", "absent"])

        self.assertEqual(result["engines"], ["my-runner", "ollama"])


class ArtifactTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.models = self.root / "models"
        self.models.mkdir()

    def test_only_matching_suffixes_are_reported(self) -> None:
        for name in ("a.gguf", "b.safetensors", "c.basalt", "notes.txt", "run.sh"):
            (self.models / name).write_text("x")

        result = inventory({"tools": []}, [self.models], [])

        self.assertEqual(result["artifacts"], ["a.gguf", "b.safetensors", "c.basalt"])

    def test_no_recursion_and_no_symlinks(self) -> None:
        (self.models / "nested").mkdir()
        (self.models / "nested" / "deep.gguf").write_text("x")
        (self.models / "a.gguf").write_text("x")
        try:
            (self.models / "link.gguf").symlink_to(self.models / "a.gguf")
        except OSError:
            self.skipTest("Symlinks unavailable")
        (self.models / "dir.gguf").mkdir()

        result = inventory({"tools": []}, [self.models], [])

        self.assertEqual(result["artifacts"], ["a.gguf"])

    def test_directories_merge_without_duplicate_basenames(self) -> None:
        other = self.root / "extra"
        other.mkdir()
        (self.models / "same.gguf").write_text("x")
        (other / "same.gguf").write_text("x")
        (other / "only.basalt").write_text("x")

        result = inventory({"tools": []}, [self.models, other], [])

        self.assertEqual(result["artifacts"], ["only.basalt", "same.gguf"])

    def test_output_is_bounded_and_sorted(self) -> None:
        for index in range(MAX_ARTIFACTS + 20):
            (self.models / f"m{index:04d}.gguf").write_text("x")

        result = inventory({"tools": []}, [self.models], [])
        artifacts = result["artifacts"]

        self.assertEqual(len(artifacts), MAX_ARTIFACTS)
        self.assertEqual(artifacts, sorted(artifacts))
        self.assertEqual(artifacts[0], "m0000.gguf")


class RejectionTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.real = self.root / "real"
        self.real.mkdir()

    def test_symlink_directory_is_rejected(self) -> None:
        link = self.root / "alias"
        try:
            link.symlink_to(self.real, target_is_directory=True)
        except OSError:
            self.skipTest("Symlinks unavailable")

        with self.assertRaises(ValueError):
            inventory({"tools": []}, [link], [])

    def test_missing_path_and_plain_file_are_rejected(self) -> None:
        plain = self.root / "plain.txt"
        plain.write_text("x")

        for folder in (self.root / "absent", plain):
            with self.subTest(folder=folder.name), self.assertRaises(ValueError):
                inventory({"tools": []}, [folder], [])


class OfflineTests(unittest.TestCase):
    def test_no_probing_or_file_reads(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        (root / "model.gguf").write_text("x")

        with (
            patch("shutil.which", side_effect=AssertionError("PATH probed")),
            patch("subprocess.run", side_effect=AssertionError("subprocess invoked")),
            patch("pathlib.Path.open", side_effect=AssertionError("file read")),
        ):
            result = inventory({"tools": ["ollama"]}, [root], [])

        self.assertEqual(result, {"engines": ["ollama"], "artifacts": ["model.gguf"]})


if __name__ == "__main__":
    unittest.main()

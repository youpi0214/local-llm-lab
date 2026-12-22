import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.check_docs import Audit, command_error


class DocumentationChecks(unittest.TestCase):
    def test_links_and_fenced_examples(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            guide = root / "guide.md"
            guide.write_text(
                "# First run\n# First run\n"
                "[second](#first-run-1) [bad](#old-name) [missing](lost.md)\n"
                "[outside](https://example.invalid) [escape](../outside.md)\n"
                "`[code](skip.md)`\n~~~sh\n[ignore](also-skip.md)\n"
                "python3 -B -m lab.update apply\n~~~\n"
                "`python3 -m lab.start --profile nowhere`\n",
                encoding="utf-8",
            )

            audit = Audit(root)
            with patch("lab.update.run", side_effect=AssertionError):
                audit.check(guide)

            self.assertEqual(audit.commands, 2)
            self.assertEqual(audit.links, 4)
            self.assertEqual(len(audit.errors), 4)
            self.assertIn("old-name", audit.errors[0])
            self.assertIn("lost.md", audit.errors[1])
            self.assertIn("outside.md", audit.errors[2])
            self.assertIn("nowhere", audit.errors[3])

    def test_reject_unknown_commands_flags_and_bad_quotes(self) -> None:
        for invalid in ("lab.missing", "lab.update upgrade", "lab doctor --expo", 'lab "'):
            self.assertTrue(command_error("python3 -m " + invalid))

        self.assertIsNone(command_error("py -3 -B -m lab.start --profile client"))
        self.assertIsNone(command_error("python -m lab doctor --export # review"))

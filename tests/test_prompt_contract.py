"""Keep the public onboarding prompt and agent obligations in sync."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/youpi0214/local-llm-lab"
PROMPT = re.compile(r"^```text\n(?P<body>.*?)^```", re.M | re.S)


def fenced_text(path: Path) -> list[str]:
    """Return the bodies of every ```text fence in a Markdown file."""

    return [match["body"] for match in PROMPT.finditer(path.read_text(encoding="utf-8"))]


class ReadmePrompt(unittest.TestCase):
    def setUp(self) -> None:
        self.readme = (ROOT / "README.md").read_text(encoding="utf-8")

    def test_getting_started_stays_short(self) -> None:
        self.assertLess(len(self.readme.split("### Try installation")[0].splitlines()), 60)

    def test_readme_names_capable_terminal_agents(self) -> None:
        for agent in ("Codex CLI", "Claude Code", "OpenCode"):
            self.assertIn(agent, self.readme)

    def test_readme_drops_clone_main_instructions(self) -> None:
        self.assertNotIn("git clone", self.readme)

    def test_readme_has_one_short_prompt(self) -> None:
        prompts = fenced_text(ROOT / "README.md")
        self.assertEqual(len(prompts), 1)

        prompt = prompts[0]
        self.assertLess(len(prompt.split()), 120)
        self.assertIn(REPOSITORY, prompt)
        self.assertIn("latest published stable release", prompt)
        self.assertIn("exact tag", prompt)
        self.assertIn("never main", prompt)
        self.assertIn("AGENTS.md", prompt)
        self.assertIn("compaction", prompt)
        self.assertIn("Ask before inspecting my hardware", prompt)
        self.assertIn("blocked, stop", prompt)


class AgentObligations(unittest.TestCase):
    def test_agents_guide_owns_the_long_contract(self) -> None:
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        contract = agents.split("## Recover after an interruption")[0]

        for obligation in (
            "latest published stable release",
            "never clone or follow",
            "Reject drafts, prereleases and malformed tags",
            "one question at a time",
            "Preserve existing",
            "approval before downloads",
            "lab.workflow",
            "compaction",
            "Never assume past",
        ):
            self.assertIn(obligation, " ".join(contract.split()))

    def test_onboarding_guide_documents_the_bootstrap_verification(self) -> None:
        onboarding = (ROOT / "docs/onboarding.md").read_text(encoding="utf-8")

        for obligation in (
            "latest-release endpoint, not the newest tag",
            "drafts, prereleases and malformed version tags",
            "`refs/tags/`",
            "peeled remote SHA",
            "manifest and",
            "version files",
            "Keep every existing",
            "Never fall back to",
            "lab.bootstrap",
        ):
            self.assertIn(obligation, " ".join(onboarding.split()))


if __name__ == "__main__":
    unittest.main()

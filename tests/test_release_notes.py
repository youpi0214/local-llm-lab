import unittest

from lab.release_notes import summarize

CHANGELOG = """# Changelog

## [0.9.0](https://example.test/compare/v0.8.0...v0.9.0) (2026-12-22)


### Features

* **toolkit:** guide first runs ([#20](https://example.test/pr/20)) ([d5c0ea8](https://example.test/c/d5c0ea8))

## [0.8.0](https://example.test/compare/v0.7.0...v0.8.0) (2026-12-22)


### Features

* **client:** support portable diagnostics ([#18](https://example.test/pr/18))

### Bug Fixes

* **router:** keep the update lock bounded ([#17](https://example.test/pr/17))

### Documentation

* clarify recovery notes ([#16](https://example.test/pr/16))

## 0.7.0 (2026-12-21)


### Features

* **deploy:** manage reversible client updates ([#15](https://example.test/pr/15))

### Chores

* pin development tools ([#14](https://example.test/pr/14))
"""

BANG_CHANGELOG = """# Changelog

## [1.1.0](https://example.test/compare/v1.0.0...v1.1.0) (2026-12-22)


### Features

* **sdk:** feat(sdk)!: drop the legacy profile keys ([#30](https://example.test/pr/30))

## 1.0.0 (2026-12-01)


### Features

* **sdk:** initial portable diagnostics ([#29](https://example.test/pr/29))
"""

SECTION_CHANGELOG = """# Changelog

## [2.0.0](https://example.test/compare/v1.9.0...v2.0.0) (2026-12-22)


### Features

* **api:** return structured errors ([#40](https://example.test/pr/40))

#### ⚠ BREAKING CHANGES

* **api:** the legacy error mapping is gone

### Bug Fixes

* **api:** guard empty payloads ([#41](https://example.test/pr/41))

## 1.9.0 (2026-12-01)


### Features

* **api:** initial structured logging ([#39](https://example.test/pr/39))
"""

FOOTER_CHANGELOG = """# Changelog

## [1.1.0](https://example.test/compare/v1.0.0...v1.1.0) (2026-12-22)


### Features

* **config:** rename profile keys ([#50](https://example.test/pr/50))

BREAKING CHANGE: the old profile keys are rejected since 1.1.0

## 1.0.0 (2026-12-01)


### Features

* **config:** initial profile support ([#49](https://example.test/pr/49))
"""

MIGRATION_CHANGELOG = """# Changelog

## [1.2.0](https://example.test/compare/v1.1.0...v1.2.0) (2026-12-22)


### Features

* **router:** migration helper coverage ([#60](https://example.test/pr/60))
* **router:** switch providers with a warning ([#61](https://example.test/pr/61))

## 1.1.0 (2026-12-01)


### Features

* **router:** initial provider support ([#59](https://example.test/pr/59))
"""

MIGRATION_WARNING_CHANGELOG = """# Changelog

## [1.2.0](https://example.test/compare/v1.1.0...v1.2.0) (2026-12-22)


### Features

* **router:** migration required before switching providers ([#60](https://example.test/pr/60))

## 1.1.0 (2026-12-01)


### Features

* **router:** initial provider support ([#59](https://example.test/pr/59))
"""


class SummarizeRange(unittest.TestCase):
    def test_counts_features_fixes_and_other_between_versions(self) -> None:
        summary = summarize(CHANGELOG, "0.7.0", "0.9.0")

        self.assertEqual(summary["features"], 2)
        self.assertEqual(summary["fixes"], 1)
        self.assertEqual(summary["other"], 1)
        self.assertFalse(summary["breaking"])
        self.assertTrue(summary["complete"])

    def test_returns_only_the_summary_keys(self) -> None:
        summary = summarize(CHANGELOG, "0.7.0", "0.9.0")

        self.assertEqual(set(summary), {"features", "fixes", "other", "breaking", "complete"})

    def test_installed_release_is_excluded_and_target_included(self) -> None:
        summary = summarize(CHANGELOG, "0.8.0", "0.9.0")

        self.assertEqual(summary["features"], 1)
        self.assertEqual(summary["fixes"], 0)
        self.assertEqual(summary["other"], 0)
        self.assertTrue(summary["complete"])

    def test_releases_newer_than_target_are_ignored(self) -> None:
        summary = summarize(CHANGELOG, "0.7.0", "0.8.0")

        self.assertEqual(summary["features"], 1)
        self.assertEqual(summary["fixes"], 1)
        self.assertEqual(summary["other"], 1)
        self.assertTrue(summary["complete"])

    def test_same_version_range_is_complete_and_empty(self) -> None:
        summary = summarize(CHANGELOG, "0.9.0", "0.9.0")

        self.assertEqual(summary["features"], 0)
        self.assertEqual(summary["fixes"], 0)
        self.assertEqual(summary["other"], 0)
        self.assertTrue(summary["complete"])

    def test_text_outside_release_headings_is_ignored(self) -> None:
        text = "* stray bullet before any release\n" + CHANGELOG

        summary = summarize(text, "0.7.0", "0.9.0")

        self.assertEqual(summary["features"], 2)
        self.assertTrue(summary["complete"])

    def test_unreleased_section_is_not_counted(self) -> None:
        text = CHANGELOG + "\n## Unreleased\n\n\n### Features\n\n* **toolkit:** pending work\n"

        summary = summarize(text, "0.7.0", "0.9.0")

        self.assertEqual(summary["features"], 2)
        self.assertTrue(summary["complete"])


class ManualReview(unittest.TestCase):
    def test_unknown_installed_version_requires_manual_review(self) -> None:
        summary = summarize(CHANGELOG, None, "0.9.0")

        self.assertEqual(summary["features"], 0)
        self.assertEqual(summary["fixes"], 0)
        self.assertEqual(summary["other"], 0)
        self.assertFalse(summary["breaking"])
        self.assertFalse(summary["complete"])

    def test_installed_version_missing_from_history_requires_manual_review(self) -> None:
        summary = summarize(CHANGELOG, "0.6.0", "0.9.0")

        # Partial counts stay useful, but the range is not established.
        self.assertEqual(summary["features"], 3)
        self.assertEqual(summary["fixes"], 1)
        self.assertEqual(summary["other"], 2)
        self.assertFalse(summary["complete"])

    def test_missing_target_release_requires_manual_review(self) -> None:
        summary = summarize(CHANGELOG, "0.7.0", "0.10.0")

        # Found releases stay counted, but the range is not established.
        self.assertEqual(summary["features"], 2)
        self.assertEqual(summary["fixes"], 1)
        self.assertFalse(summary["complete"])

    def test_empty_changelog_requires_manual_review(self) -> None:
        summary = summarize("", "0.7.0", "0.9.0")

        self.assertEqual(summary["features"], 0)
        self.assertFalse(summary["complete"])


class BreakingChanges(unittest.TestCase):
    def test_conventional_bang_is_breaking(self) -> None:
        summary = summarize(BANG_CHANGELOG, "1.0.0", "1.1.0")

        self.assertTrue(summary["breaking"])
        self.assertEqual(summary["features"], 1)
        self.assertTrue(summary["complete"])

    def test_breaking_changes_section_is_flagged_not_counted(self) -> None:
        summary = summarize(SECTION_CHANGELOG, "1.9.0", "2.0.0")

        self.assertTrue(summary["breaking"])
        self.assertEqual(summary["features"], 1)
        self.assertEqual(summary["fixes"], 1)
        self.assertEqual(summary["other"], 0)

    def test_breaking_change_footer_is_breaking(self) -> None:
        summary = summarize(FOOTER_CHANGELOG, "1.0.0", "1.1.0")

        self.assertTrue(summary["breaking"])
        self.assertEqual(summary["features"], 1)

    def test_migration_note_without_warning_is_not_breaking(self) -> None:
        summary = summarize(MIGRATION_CHANGELOG, "1.1.0", "1.2.0")

        self.assertFalse(summary["breaking"])

    def test_migration_warning_is_breaking(self) -> None:
        summary = summarize(MIGRATION_WARNING_CHANGELOG, "1.1.0", "1.2.0")

        self.assertTrue(summary["breaking"])

    def test_breaking_change_outside_the_range_is_ignored(self) -> None:
        summary = summarize(SECTION_CHANGELOG, "2.0.0", "2.0.0")

        self.assertFalse(summary["breaking"])


class Validation(unittest.TestCase):
    def test_missing_or_invalid_target_raises(self) -> None:
        for target in ("", "1.2", "v1.2.0", "01.2.3", None):
            with self.subTest(target=target):
                with self.assertRaises(ValueError):
                    summarize(CHANGELOG, "0.7.0", target)

    def test_invalid_installed_version_raises(self) -> None:
        for installed in ("v0.9.0", "0.9", "9.9.9.9"):
            with self.subTest(installed=installed):
                with self.assertRaises(ValueError):
                    summarize(CHANGELOG, installed, "0.9.0")


if __name__ == "__main__":
    unittest.main()

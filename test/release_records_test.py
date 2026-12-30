#!/usr/bin/env python3
"""test/release_records.py's own cases: the version a push proposes, and the files with no license."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_records
import release_rights


class Records(unittest.TestCase):
    def test_the_top_heading_is_the_candidate(self):
        for top, tags, ref, want in (("v0.250", ["v0.249"], "refs/heads/release-v0.250", "v0.250"),
                                     ("v0.249.1", ["v0.249"], "refs/heads/fix", "v0.249.1"),
                                     ("v0.249", ["v0.249"], "refs/heads/main", None),
                                     ("Unreleased", ["v0.249"], "refs/heads/fix", None)):
            with self.subTest(top):
                self.assertEqual(release_records.candidate("# Changelog\n\n## " + top + "\n", tags, ref), want)

    def test_a_late_or_wrong_number_stops_the_push(self):
        for top, ref in (("Unreleased", "refs/heads/release-v0.250"), ("v0.249", "refs/heads/release-v0.250"),
                         ("v0.249.0", "refs/heads/fix"), ("v0.249.01", "refs/heads/fix"), ("next", "refs/heads/fix")):
            with self.subTest(top), self.assertRaises(ValueError):
                release_records.candidate("## " + top + "\n", ["v0.248"], ref)

    def test_a_release_takes_a_patch_number(self):
        names = ["v0.244", "v0.249"]
        complete = "9c19b7151a69e2e5ccf6384aca3761fbabc861f750bef561c6281fea81f9c1d3"

        def history(version, tagged=""):
            log = "".join("## " + name + "\n" for name in [version, "v0.249", "v0.244"])
            with (patch.object(release_rights, "release_rows", return_value=[n + " " + "0" * 40 for n in names]),
                  patch.object(release_rights, "sha", return_value=complete),
                  patch.object(release_rights, "run", side_effect=["false", tagged]),
                  patch.object(release_rights.Path, "read_text", return_value=log)):
                return release_rights.release_history(version)

        for version in ("v0.249.1", "v0.250"):
            self.assertEqual(history(version), names)
        for version, tagged in (("v0.249.0", ""), ("v0.249.01", ""), ("v0.249", ""), ("v0.249.1", "v0.249.1")):
            with self.subTest(version), self.assertRaisesRegex(ValueError, "expected one untagged release heading"):
                history(version, tagged)

    def test_a_file_with_no_license_is_named(self):
        files = {"a": dict(license="NOASSERTION", kind="development"), "b": dict(license="MIT", kind="source"),
                 "c": dict(license="NOASSERTION", kind="notice")}
        self.assertEqual(release_records.unresolved(files), ["a"])


if __name__ == "__main__":
    unittest.main()

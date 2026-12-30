"""The version and license records a release asks for, on the first push and not at the tag.

Run in a clean full checkout, after `test/release_legacy.py --archive`. It reads the commit and builds nothing.
"""
import os
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_legacy as legacy
from release_rights import UNKNOWN, release_history, require, run, source_inventory, terms


def candidate(log, tags, ref):
    """The version CHANGELOG.md's top heading proposes, or None when it proposes none yet."""
    top = re.search(r"^## (.+)$", log, re.M)[1]
    asked = re.fullmatch(r"refs/heads/release-(v.+)", ref)
    require(not asked or asked[1] == top, "CHANGELOG.md starts at " + top + ", and the branch says " + ref)
    if not re.fullmatch(legacy.TAG, top):
        require(top == "Unreleased", "CHANGELOG.md's top heading is no version: " + top)
        return None
    return None if top in tags else top


def unresolved(files):
    return sorted(path for path, row in files.items() if row["license"] == UNKNOWN and row["kind"] != "notice")


if __name__ == "__main__":
    version = candidate(Path("CHANGELOG.md").read_text(), run("git", "tag", "-l").splitlines(),
                        os.environ.get("GITHUB_REF", ""))
    release_history(version)
    terms()
    with tempfile.TemporaryDirectory() as folder:
        archive = Path(folder) / "source.tar"
        run("git", "archive", "--format=tar", "--output=" + str(archive), "HEAD")
        files, _ = source_inventory(archive, version)
    missing = unresolved(files)
    require(not missing, "no license record for " + ", ".join(missing))
    print("records:", version or "no new version", "with", len(files), "files, each with its license")

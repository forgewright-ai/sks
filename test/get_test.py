#!/usr/bin/env python3
"""The one command, get, in an isolated HOME against a local signed repository."""
import os
from pathlib import Path
import pty
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
URL = "https://github.com/forgewright-ai/sks"
REVIEW = "Release-Review: " + "a" * 64 + " YQ=="
STUB = """#!/bin/sh
if [ -t 0 ]; then in=terminal; else in=none; fi
echo "ran $* | $in | $(git -C "$(dirname "$0")" describe --tags)"
"""


class Get(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home, self.bins, self.source = (self.root / n for n in ("home", "bin", "source"))
        for folder in (self.home, self.bins, self.source):
            folder.mkdir()
        for name in ("sh", "git", "ssh-keygen", "curl", "sed", "grep", "cat", "ls", "rm", "rmdir", "mv", "mktemp", "dirname"):
            (self.bins / name).symlink_to(shutil.which(name))
        self.stub("uname", "echo Linux")
        self.env = {"HOME": str(self.home), "PATH": str(self.bins), "LC_ALL": "C", "SKS_GET_FROM": str(self.root),
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
        for key in ("key", "other"):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", key, "-f", str(self.root / key)], check=True)
        public = " ".join((self.root / "key.pub").read_text().split()[:2])
        text, n = re.subn(r"(?m)^SIGNER='.*'$", "SIGNER='spark-shell-release namespaces=\"git\" %s'" % public, (REPO / "get").read_text())
        self.assertEqual(n, 1)
        self.get = self.root / "get"
        self.get.write_text(text)
        self.git("init", "-q", "-b", "main")
        (self.source / "spark-shell").write_text(STUB)
        (self.source / "spark-shell").chmod(0o755)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "one")

    def stub(self, name, body):
        path = self.bins / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.source), "-c", "user.name=t", "-c", "user.email=t", "-c", "gpg.format=ssh",
                        *args], check=True, capture_output=True, env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"})

    def release(self, tag="v0.300", key="key", review=REVIEW, published=None):
        self.git("-c", "user.signingkey=" + str(self.root / key), "tag", "-s", "-m", tag + "\n\n" + review, tag)
        shutil.rmtree(self.root / "sks.git", ignore_errors=True)
        subprocess.run(["git", "clone", "-q", "--bare", str(self.source), str(self.root / "sks.git")], check=True)
        (self.root / "published").write_text(URL + "/releases/tag/" + (published or tag))

    def run_get(self, *args):
        """As curl | sh runs it: the script on the input, no terminal."""
        with self.get.open() as script:
            return subprocess.run(["sh", "-s", "--", *args], stdin=script, env=self.env, text=True, capture_output=True,
                                  timeout=60, start_new_session=True)

    def refused(self, words, *args):
        result = self.run_get(*args)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(words, result.stderr)
        self.assertNotIn("ran ", result.stdout)
        self.assertEqual([p.name for p in self.home.iterdir() if p.name.startswith(".sks-get")], [])

    def test_the_key_and_the_address_are_the_trees_own(self):
        text = (REPO / "get").read_text()
        rows = [r for r in (REPO / "allowed-signers").read_text().splitlines() if r.startswith("spark-shell-release ")]
        self.assertEqual(re.findall(r"(?m)^SIGNER='(.*)'$", text), rows)
        self.assertIn("\nURL=%s\n" % URL, text)
        self.assertTrue(text.endswith('\n}\n\n{ main "$@"; }\n'), "a download cut short must run nothing")

    def test_the_readme_gives_the_commands_the_script_names(self):
        named = re.findall(r"(?m)^#   (curl .*)$", (REPO / "get").read_text())
        self.assertEqual(len(named), 2)
        lines = (REPO / "README.md").read_text().splitlines()
        self.assertEqual([row for row in lines if row.startswith("curl ") and "| sh" in row], named)

    def test_a_signed_published_release_is_installed_and_the_words_go_on(self):
        self.release()
        result = self.run_get("--yes", "--with", "desktop,firefox")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "ran on --yes --with desktop,firefox | none | v0.300\n")
        again = self.run_get()
        self.assertEqual(again.stdout, "ran update | none | v0.300\nran on | none | v0.300\n", again.stderr)

    def test_the_keys_come_from_the_terminal(self):
        self.release()
        pid, fd = pty.fork()
        if pid == 0:
            os.dup2(os.open(self.get, os.O_RDONLY), 0)
            os.execve(str(self.bins / "sh"), ["sh"], self.env)
        said = b""
        while True:
            try:
                part = os.read(fd, 4096)
            except OSError:
                break
            if not part:
                break
            said += part
        os.close(fd)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 0, said)
        self.assertIn(b"ran on | terminal | v0.300", said)

    def test_what_is_not_the_published_release_is_refused(self):
        for words, release in (("not signed by the release key", dict(key="other")), ("no signed review", dict(review="none")),
                               ("not published yet", dict(published="v0.299"))):
            with self.subTest(words):
                self.release(**release)
                self.refused(words)
                self.assertFalse((self.home / ".spark-shell").exists())
                self.git("tag", "-d", "v0.300")
        self.git("tag", "-a", "-m", "unsigned", "v0.300")
        subprocess.run(["rm", "-rf", str(self.root / "sks.git")], check=True)
        subprocess.run(["git", "clone", "-q", "--bare", str(self.source), str(self.root / "sks.git")], check=True)
        self.refused("not signed by the release key")

    def test_another_folder_or_another_copy_is_left_alone(self):
        self.release()
        place = self.home / ".spark-shell"
        place.mkdir()
        (place / "mine").write_text("kept")
        self.refused("is not sks")
        self.assertEqual((place / "mine").read_text(), "kept")
        shutil.rmtree(place)
        subprocess.run(["git", "clone", "-q", str(self.source), str(place)], check=True)
        self.refused("cannot move to this release")

    def test_a_missing_tool_is_named_with_the_line_that_installs_it(self):
        (self.bins / "git").unlink()
        self.stub("apt-get", "exit 1")
        self.refused("missing: git. Run this, then this command again: sudo apt-get install -y git openssh-client curl")


if __name__ == "__main__":
    unittest.main()

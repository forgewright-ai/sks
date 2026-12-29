"""Only the original Nord license can carry its published contact in the tree."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys


def verify(staged=False):
    for name, expected in (
        ("nord", "25ac8188d670bd2ad2ce2f4f55ab88573010ee9f7a4502543cb1eea1e2274f8a"),
        ("solarized", "494aefdabf86acce06bd63001ad8aedad4ee38da23509d3f917d95aa3368b9a6"),
    ):
        path = Path("LICENSES/palettes") / (name + ".txt")
        if staged:
            entry = subprocess.check_output(["git", "ls-files", "--stage", "--", path])
            if not entry.startswith(b"100644 ") or entry.count(b"\n") != 1:
                sys.exit("missing or invalid staged palette notice")
            data = subprocess.check_output(["git", "show", ":" + str(path)])
        else:
            if path.resolve() != path.absolute() or not path.is_file() or path.stat().st_mode & 0o111:
                sys.exit("missing or invalid palette notice")
            data = path.read_bytes()
        if sha256(data).hexdigest() != expected:
            sys.exit("review changed palette notice")


if __name__ == "__main__":
    verify(staged=sys.argv[1:] == ["--staged"])

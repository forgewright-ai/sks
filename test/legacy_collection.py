"""Offline test fixtures only. Use current code and the exact signed v0.246 gallery data."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


# Linux and savers CI already hold earlier signed objects. All three gallery trees are identical.
TAGS = {
    "v0.246": ("84693f0eb6fb9148c9277aa0a4f69fe648ce5c7a", "037e8f104a908aad7cf63986c79e39dcf91a17a6"),
    "v0.236.1": ("a5633e7b1eadf573c500d8e4df481c419ae41fd0", "1ed8cd0ce4235f2943186fe55b133bd9bf7dc185"),
    "v0.235.2": ("7267736f99c3e754593a44d3a1cba343dedcffda", "848a6051647e6205aaf700fe077be36380556b6e"),
}
TREE = "f25f6c9e9fcf8d36efeb552c374b88e1c31b31eb"
CONTENT = "88cd116ec059c890647e9c6f5d241f603df0ef8e52d11d94e22bce2f0c6954f6"
SIGNER = "22be2ad226feff8cc783091920142d1bd83e8859b3c2d3370ed4d0d093d17a3c"
REELS = {"open": "58a561bbaadd29a3135d40234d286ee863a78db82644794949a2942ffa7b6768",
         "close": "5d1463f3b8da7c4fd58573493d8a531fa059cd98633e9e5757ed3e745a85d998"}


def need(value, message):
    if not value:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(repo, *args):
    # Even a partial clone with a promisor remote cannot download a missing object.
    env = dict(PATH=os.environ["PATH"], GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    return subprocess.check_output(["git", "--no-replace-objects", "-c", "safe.directory=" + str(repo),
                                    "-c", "protocol.allow=never", "-C", str(repo), *args], env=env)


def signed_tree(repo):
    refs = git(repo, "tag", "--list", *TAGS).decode().splitlines()
    tag = next((t for t in TAGS if t in refs), None)
    need(tag, "missing signed v0.246 gallery test data (same tree in v0.236.1 and v0.235.2)")
    obj, commit = TAGS[tag]
    ref = "refs/tags/" + tag
    need(git(repo, "rev-parse", "--verify", ref + "^{tag}").strip().decode() == obj, "wrong release object")
    need(git(repo, "cat-file", "tag", obj).startswith(f"object {commit}\ntype commit\ntag {tag}\ntagger ".encode()),
         "wrong tag identity")
    need(git(repo, "rev-parse", commit + ":gallery/core").strip().decode() == TREE, "wrong gallery tree")
    with tempfile.TemporaryDirectory() as directory:
        keys = Path(directory) / "allowed"
        lines = [s for s in (repo / "allowed-signers").read_bytes().splitlines(True) if s.startswith(b"spark-shell-release ")]
        need(len(lines) == 1 and sha(lines[0]) == SIGNER, "original release signer required")
        keys.write_bytes(lines[0])
        git(repo, "-c", "gpg.format=ssh", "-c", "gpg.ssh.allowedSignersFile=" + str(keys),
            "-c", "gpg.ssh.program=ssh-keygen", "-c", "gpg.openpgp.program=false",
            "-c", "gpg.x509.program=false", "verify-tag", obj)
    rows = git(repo, "ls-tree", "-rz", TREE).rstrip(b"\0").split(b"\0")
    need(len(rows) == 96, "wrong historical file count")
    files = {}
    for line in rows:
        mode, name = line.split(b"\t", 1)
        bits = mode.split()
        path = Path(name.decode())
        need(bits[:2] == [b"100644", b"blob"] and not path.is_absolute() and ".." not in path.parts, "not ordinary data")
        files[str(path)] = bits[2].decode()
    return files


def reel(repo, name):
    path = "atlas-awakening/atlas-awakening-dialog-" + name + ".webp"
    data = git(repo, "cat-file", "blob", signed_tree(repo)[path])
    need(sha(data) == REELS[name], "changed reel")
    return data


def fresh(repo):
    core = repo / "gallery/core"
    current = json.loads((core / "curation.json").read_bytes())
    need([s["id"] for s in current["sections"]] == ["chromatic-nocturnes", "light-color-studies"] and
         [len(s["works"]) for s in current["sections"]] == [8, 8] and not current["exhibitions"], "fresh collection")
    need({str(p.relative_to(core)) for p in core.rglob("*") if p.is_file()} ==
         {"curation.json", "themes.tsv", "ours.tsv", "core-everforest-dark/look.env", "core-dracula/look.env",
          "core-tokyonight-day/look.env"}, "unexpected shipped work")
    return current


def make(repo, target):
    repo = Path(repo).resolve()
    target = Path(target).absolute()
    parent = target.parent.resolve(strict=True)
    need(not target.exists() and not target.is_symlink() and not parent.is_relative_to(repo),
         "use a new fixture outside the checkout")
    need(parent.stat().st_uid == os.geteuid() and parent.stat().st_mode & 0o077 == 0, "private parent required")
    current = fresh(repo)
    files = signed_tree(repo)
    target.mkdir(mode=0o700)
    # Only files of the working tree, never .git, caches, historical programs or untracked material.
    for raw in git(repo, "ls-files", "-z").rstrip(b"\0").split(b"\0"):
        path = Path(raw.decode())
        if path.parts[:2] == ("gallery", "core"):
            continue
        src = repo / path
        need(src.is_file() and src.resolve(strict=True) == src and src.is_relative_to(repo), "unexpected source type")
        dest = target / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        shutil.copymode(src, dest)
    hashes = {}
    for name, blob in files.items():
        data = git(repo, "cat-file", "blob", blob)
        out = target / "gallery/core" / name
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("xb") as f:
            f.write(data)
        hashes[name] = sha(data)
    need(sha(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()) == CONTENT, "wrong gallery content")
    old = json.loads((target / "gallery/core/curation.json").read_bytes())
    need(old["sections"][:2] == current["sections"], "different permanent sections")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--tree", type=Path)
    group.add_argument("--reel", choices=REELS)
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[1]
    if args.reel:
        sys.stdout.buffer.write(reel(source, args.reel))
    else:
        make(source, args.tree)

"""Stage frozen test data or verify the independent release record. Never change a client origin."""
import argparse
from functools import lru_cache
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import NamedTuple

URL = "https://github.com/forgewright-ai/spark-shell"
LAST = "v0.246"
HISTORY = "2dd168c2c969d7489931c8ab8165433e415abc2447c81da10509f55f75aede55"
# Sorted type and id of every frozen commit, tree, annotated tag and exactly eleven text blobs.
OBJECTS = "be8a0f404d942d777dc6c4bcf761fced57993baf672e718785901218c3f37e6d"
SIGNER = "22be2ad226feff8cc783091920142d1bd83e8859b3c2d3370ed4d0d093d17a3c"
SIGNERS = "aaef5593cc02ea2ccc821e819d31ba679e0519a4abb3e6a846c656af05913704"
TAG = r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)(?:\.[1-9][0-9]*)?"
ARCHIVE = Path("../spark-shell-legacy.git")
# Annotated object, commit and root tree. Only these names may enter disposable test checkouts.
FIXTURES = {
    "v0.179": ("b79aa981f42cbfffb463e2a1bd90e4438553d97e",
                "9855b2d85bab966badae3e0b79c474ad80eccd66", "009cbb9db5d0ff94808a31587d78cbc27abf9be4"),
    "v0.219.1": ("6e184fe3b962762f6b0d8bd0e8140b9c626fac32",
                  "8ffd0c9348a9c966282905bee257e47093736ef3", "446e53f8ff5a96d69b44d1da1b3fc3f08fa28168"),
    "v0.235": ("429549e1171d63e0ce013c120a197afc4a44d99d",
                "be491cb8d60a31f43069977f91f2c83cf0bad8cf", "0b5d1320fa11b410fceb26685700a0ea9e4270f0"),
    "v0.235.1": ("04f6046c5bc45c4bdebee56de8a8a934087ac8e1",
                  "5254b898357b4704bbfbeea37a00320fc1be353b", "a88311ec305d0d735f60241886cdd3f1e68baf42"),
    "v0.235.2": ("7267736f99c3e754593a44d3a1cba343dedcffda",
                  "848a6051647e6205aaf700fe077be36380556b6e", "0e462e2f849ce34a514d6fda450b8506ddf5c8ef"),
    "v0.236.1": ("a5633e7b1eadf573c500d8e4df481c419ae41fd0",
                  "1ed8cd0ce4235f2943186fe55b133bd9bf7dc185", "4371a5c1c12b980f346c4feb4e06c95205f05ea1"),
    "v0.246": ("84693f0eb6fb9148c9277aa0a4f69fe648ce5c7a",
                "037e8f104a908aad7cf63986c79e39dcf91a17a6", "91402ea94138d36cedd99c8704b8ea28f57c11f4"),
}


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def raw(repo, *args, online=False):
    repo = Path(repo).resolve(strict=True)
    env = dict(PATH=os.environ["PATH"], LC_ALL="C", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
               GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="https" if online else "")
    return subprocess.check_output(["git", "--no-replace-objects", "-c", "safe.directory=" + str(repo),
                                    "-c", "http.followRedirects=false", "-c", "http." + URL + ".followRedirects=false",
                                    "-c", "protocol.allow=never", "-C", str(repo), *args], env=env)


def git(*args, repo=None):
    return raw(ARCHIVE if repo is None else repo, *args).decode().strip()


def offered():
    # No checkout config, credential helper, URL rewrite, redirected destination or lazy fetch.
    with tempfile.TemporaryDirectory() as here:
        refs = raw(here, "ls-remote", "--tags", URL, online=True).decode().splitlines()
    tags = {}
    for line in refs:
        oid, ref = line.split("\t")
        need(ref.startswith("refs/tags/") and ref not in tags and re.fullmatch("[0-9a-f]{40}", oid), "bad legacy ref")
        tags[ref] = oid
    names = [ref[10:] for ref in tags if not ref.endswith("^{}")]
    need(len(names) == 290 and len(tags) == 580 and all(re.fullmatch(TAG, v) for v in names),
         "legacy ceiling or tag set changed")
    rows = [(name, tags["refs/tags/" + name], tags["refs/tags/" + name + "^{}"])
            for name in sorted(names, key=number)]
    validate(rows)
    return rows


def number(tag):
    need(re.fullmatch(TAG, tag), "invalid release name")
    return tuple(map(int, tag[1:].split(".")))


def validate(rows):
    body = "".join(" ".join(r) + "\n" for r in rows).encode()
    need(sha(body) == HISTORY, "changed frozen release history")


def authority(lines, version):
    need(sha(lines) in (SIGNER, SIGNERS), "unknown historical keys")
    release = b"".join(x for x in lines.splitlines(True) if x.startswith(b"spark-shell-release "))
    need(sha(release) == SIGNER, "expected original release key")
    return lines if version.count(".") == 2 else release


def verify(repo, version, obj, commit, keys):
    need(re.fullmatch(TAG, version) and raw(repo, "cat-file", "tag", obj).startswith(
        f"object {commit}\ntype commit\ntag {version}\ntagger ".encode()), "wrong signed tag identity")
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "signers"
        path.write_bytes(keys)
        raw(repo, "-c", "gpg.format=ssh", "-c", "gpg.ssh.allowedSignersFile=" + str(path),
            "-c", "gpg.ssh.program=ssh-keygen", "-c", "gpg.openpgp.program=false",
            "-c", "gpg.x509.program=false", "verify-tag", obj)


def fetch(repo, urls, *flags):
    need(git("ls-remote", "--get-url", URL, repo=repo) == URL and
         git("config", "--type=bool", "--get-urlmatch", "http.followRedirects", URL, repo=repo) == "false",
         "unexpected legacy source")
    raw(repo, "fetch", "--quiet", "--atomic", "--no-tags", "--no-write-fetch-head",
        "--no-recurse-submodules", "--refmap=", *flags, URL, *urls, online=True)


def fixtures(names):
    need(names and len(set(names)) == len(names) and set(names) <= FIXTURES.keys(), "unexpected test fixture")
    offered()
    repo = Path.cwd()
    refs = ["refs/tags/" + name for name in names]
    # Fetch to private temporary storage first. A failed check never installs an unverified tag.
    with tempfile.TemporaryDirectory() as temp:
        raw(temp, "init", "--bare", "--quiet", "--template=")
        fetch(temp, [ref + ":" + ref for ref in refs], "--depth=1")
        verify_fixtures(temp, names, authority((repo / "allowed-signers").read_bytes(), LAST))
        # Import in the disposable test checkout only. No new remote or publishing refspec.
        plain = dict(PATH=os.environ["PATH"], GIT_ALLOW_PROTOCOL="file", GIT_CONFIG_GLOBAL="/dev/null",
                     GIT_CONFIG_NOSYSTEM="1", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
        subprocess.run(["git", "--no-replace-objects", "-c", "safe.directory=" + str(repo), "fetch", "--quiet",
                        "--no-tags", "--atomic", "--no-write-fetch-head", "--no-recurse-submodules",
                        "--update-shallow", "--refmap=", temp, *[ref + ":" + ref for ref in refs]], check=True, env=plain)
        for name, ref in zip(names, refs):
            need(git("rev-parse", ref, repo=repo) == FIXTURES[name][0], "test fixture import changed")


def check_push(fixture):
    source = Path.cwd()
    need(fixture.is_absolute(), "absolute fixture path required")
    fixture = fixture.resolve(strict=True)
    need(source != fixture and source not in fixture.parents and fixture not in source.parents,
         "use an independent fixture checkout")
    head, tree = git("rev-parse", "HEAD", "HEAD^{tree}", repo=source).splitlines()
    need(not git("tag", "--list", *FIXTURES, repo=source), "historical fixtures in publication checkout")
    updates = list(sys.stdin)
    need(updates, "missing proposed objects")
    for line in updates:
        _, obj, _, _ = line.split()
        need(re.fullmatch("[0-9a-f]{40}", obj) and
             git("rev-parse", "--verify", obj + "^{commit}", repo=source) == head,
             "push must match checked out commit")
    db = fixture / ".git"
    need(db.is_dir() and not db.is_symlink() and not (db / "objects/info/alternates").exists(),
         "use a standalone checkout")
    options = git("config", "--local", "--name-only", "--list", repo=fixture).splitlines()
    need(set(options) <= {"core.repositoryformatversion", "core.filemode", "core.bare", "core.logallrefupdates",
                          "core.ignorecase", "core.precomposeunicode"}, "use a clean checkout without remotes")
    need(git("rev-parse", "HEAD", "HEAD^{tree}", repo=fixture).splitlines() == [head, tree] and
         not git("diff-index", "--cached", "--name-only", head, repo=fixture) and
         not git("status", "--porcelain", "--ignored", "--untracked-files=all", repo=fixture),
         "fixture checkout must exactly match publication")
    need(set(git("for-each-ref", "--format=%(refname)", repo=fixture).splitlines()) ==
         {"refs/tags/" + name for name in FIXTURES}, "unexpected fixture refs")
    # Status alone trusts stat caches, assume-unchanged and skip-worktree.
    for row in raw(source, "ls-tree", "-rz", tree).rstrip(b"\0").split(b"\0"):
        info, name = row.split(b"\t", 1)
        mode, kind, blob = info.split()
        path = fixture / os.fsdecode(name)
        need(path.is_file() and path.resolve() == path and kind == b"blob" and
             mode == (b"100755" if path.stat().st_mode & 0o100 else b"100644"),
             "unexpected test file or mode")
        data = path.read_bytes()
        need(hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest().encode() == blob,
             "test file differs from proposed tree")
    verify_fixtures(fixture, FIXTURES, authority((source / "allowed-signers").read_bytes(), LAST))


def verify_fixtures(fixture, names, keys):
    for name in names:
        obj, commit, expected = FIXTURES[name]
        ref = "refs/tags/" + name
        need(git("rev-parse", ref + "^{tag}", ref + "^{commit}", ref + "^{tree}", repo=fixture).splitlines()
             == [obj, commit, expected], "unexpected fixture identity")
        verify(fixture, name, obj, commit, keys)


def prepare():
    need(not ARCHIVE.exists() and not ARCHIVE.is_symlink(), "use a new legacy archive directory")
    rows = offered()
    ARCHIVE.mkdir(mode=0o700)
    raw(ARCHIVE, "init", "--bare", "--quiet", "--template=")
    fetch(ARCHIVE, ["refs/tags/*:refs/tags/*"], "--filter=blob:none")
    # The verifier reads only signer history and the explicitly compared text, never retired media.
    refs = [oid + ":allowed-signers" for _, _, oid in rows]
    refs += [LAST + ":" + p for p in ["CREDITS.md", "test/lang_leaks.known", ".github/workflows/ci.yml",
             *["component/" + c + "/deny.toml" for c in ("bar", "dialog", "ear", "guard", "wallpaper", "winpad")]]]
    inputs = set(git("rev-parse", *refs).splitlines())
    need(all(re.fullmatch("[0-9a-f]{40}", blob) for blob in inputs), "invalid historical text")
    fetch(ARCHIVE, sorted(inputs), "--filter=blob:none")
    raw(ARCHIVE, "config", "--remove-section", "remote." + URL)
    need(not git("remote"), "unexpected archive remote")
    need(verified() == rows, "different archive after fetch")


def tag_rows(repo):
    rows = git("for-each-ref", "--sort=version:refname",
               "--format=%(refname:strip=2) %(objectname) %(*objectname)", "refs/tags", repo=repo)
    return [tuple(row.split()) for row in rows.splitlines()]


def verified():
    need(ARCHIVE.is_dir() and not ARCHIVE.is_symlink() and git("rev-parse", "--is-bare-repository") == "true" and
         git("rev-parse", "--is-shallow-repository") == "false" and not git("remote"), "isolated archive required")
    for path in ("info/grafts", "objects/info/alternates"):
        need(not (ARCHIVE / path).exists(), "external history")
    rows = tag_rows(ARCHIVE)
    validate(rows)
    need(len(git("for-each-ref", "--format=%(refname)").splitlines()) == len(rows), "extra legacy refs")
    objects = raw(ARCHIVE, "cat-file", "--batch-all-objects", "--batch-check=%(objecttype) %(objectname)")
    need(sha(b"".join(sorted(objects.splitlines(True)))) == OBJECTS, "unexpected archive objects")
    verify_chain(tuple(rows))
    return rows


@lru_cache(maxsize=1)
def verify_chain(rows):
    seen = set()
    for name, obj, commit in rows:
        previous = name if name == "v0.135" else git("describe", "--abbrev=0", "--match", "v[0-9]*", commit + "^")
        need(previous in seen or name == previous == "v0.135", "legacy chain broken")
        keys = authority(raw(ARCHIVE, "show", "refs/tags/" + previous + ":allowed-signers"), name)
        verify(ARCHIVE, name, obj, commit, keys)
        seen.add(name)


def anchor():
    obj, commit, _ = FIXTURES[LAST]
    return dict(url=URL, history=HISTORY, tag=LAST, object=obj, commit=commit, releaseKey=SIGNER)


class Publication(NamedTuple):
    root: str
    archived: list[tuple[str, str, str]]
    releases: list[tuple[str, str, str]]


def publication():
    """No old refs in this checkout. The first independent release needs the original authority."""
    repo = Path.cwd()
    archived = verified()
    need(git("rev-parse", "--is-shallow-repository", repo=repo) == "false", "shallow publication")
    for item in ("info/grafts", "objects/info/alternates"):
        need(not Path(git("rev-parse", "--git-path", item, repo=repo)).exists(), "external publication history")
    roots = git("rev-list", "--max-parents=0", "HEAD", repo=repo).splitlines()
    need(len(roots) == 1 and roots[0] != git("rev-list", "--max-parents=0", LAST),
         "expected one independent root")
    rows = tag_rows(repo)
    previous = LAST
    for row in rows:
        need(len(row) == 3, "expected annotated release")
        name, obj, target = row
        git("merge-base", "--is-ancestor", target, "HEAD", repo=repo)
        keys = previous_keys(previous, name)
        if previous != LAST:
            need(git("describe", "--abbrev=0", "--match", "v[0-9]*", target + "^", repo=repo) == previous,
                 "disconnected release")
        verify(repo, name, obj, target, keys)
        previous = name
    return Publication(roots[0], archived, rows)


def previous_keys(previous, version):
    need(number(version) > number(previous), "earlier release required")
    if previous == LAST:
        need(version.count(".") == 1, "first release needs the release authority")
        return authority(raw(ARCHIVE, "show", "refs/tags/" + LAST + ":allowed-signers"), LAST)
    keys = raw(Path.cwd(), "show", "refs/tags/" + previous + ":allowed-signers")
    return keys if version.count(".") == 2 else b"".join(
        line for line in keys.splitlines(True) if line.startswith(b"spark-shell-release "))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--fixtures", nargs="+", choices=FIXTURES)
    action.add_argument("--archive", action="store_true")
    action.add_argument("--check-push", type=Path)
    args = parser.parse_args()
    if args.archive:
        prepare()
    elif args.check_push:
        check_push(args.check_push)
    else:
        fixtures(args.fixtures)

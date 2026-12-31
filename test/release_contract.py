"""Check the complete shell publication against the verified build and local tag."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_legacy as legacy

BINARIES = ("bar", "dialog", "ear", "guard", "wallpaper", "winpad")
INPUTS = {"get", "spark-dialog.cdx.json", "spark-dialog-x86_64-linux-musl"} | {
    f"spark-{part}-x86_64-linux-gnu{suffix}" for part in BINARIES for suffix in ("", ".sha256")}
PRODUCTS = {"spark-shell-source.tar", "spark-shell-notices-and-crates.tar", "spark-shell-rights.json"} | {
    f"spark-shell-{part}.cdx.json" for part in (*BINARIES, "installer", "release")}
MANIFEST = "spark-shell-manifest.json"
TAG = legacy.TAG


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], text=True).strip()


def signed_source(tag):
    """The release workflow also validates the chain and main before building."""
    require(re.fullmatch(TAG, tag), "release name")
    ref = "refs/tags/" + tag
    oid = git("rev-parse", "--verify", ref + "^{tag}")
    raw = git("cat-file", "tag", oid)
    commit = git("rev-parse", "HEAD")
    require(raw.startswith(f"object {commit}\ntype commit\ntag {tag}\ntagger ") and
            "\n-----BEGIN SSH SIGNATURE-----\n" in raw, "tag name, type or target")
    rows = legacy.publication().releases
    require(rows and rows[-1] == (tag, oid, commit), "expected newest signed release")
    return {"tag": tag, "tag_object": oid, "commit": commit}


def digest(path):
    with path.open("rb") as stream:
        return {"size": path.stat().st_size, "sha256": hashlib.file_digest(stream, "sha256").hexdigest()}


def entries(folder, names, notes=False):
    children = list(folder.iterdir())
    require(all(p.is_file() and not p.is_symlink() for p in children), "unexpected file type")
    files = {p.name for p in children}
    if notes:
        files.discard("notes.md")
    require(files == names, "asset set differs: " + repr(sorted(files ^ names)))
    return {name: digest(folder / name) for name in sorted(files)}


def verify(out, evidence, source, published=None):
    inputs = entries(out, INPUTS, notes=published is None)
    products = entries(evidence, PRODUCTS | {MANIFEST})
    manifest = json.loads((evidence / MANIFEST).read_bytes())
    digest_manifest = products.pop(MANIFEST)
    require(manifest == dict(commit=source["commit"], source=source, inputs=inputs, products=products),
            "manifest, signed source or product digests differ")
    rights = json.loads((evidence / "spark-shell-rights.json").read_bytes())
    require(rights["commit"] == source["commit"] and rights["project"] == "AGPL-3.0-only"
            and rights["pending"] == [], "release rights are incomplete")
    if published is not None:
        require(published["tag_name"] == source["tag"] and published["draft"] is False
                and published["prerelease"] is False and published.get("published_at"), "not a stable release")
        expected = {**inputs, **products, MANIFEST: digest_manifest}
        assets = published["assets"]
        require(len(assets) == len(expected) and {a["name"] for a in assets} == set(expected),
                "published asset set differs")
        for item in assets:
            record = expected[item["name"]]
            require(item["state"] == "uploaded" and item["size"] == record["size"] and
                    item["digest"] == "sha256:" + record["sha256"], "published bytes: " + item["name"])


def verify_release(tag, out, evidence, published=None):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import release_review
    source = signed_source(tag)
    source["guard_object"] = release_review.receipt(source)[0]
    verify(out, evidence, source, published)
    release_review.check(out, evidence, tag, source, final=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("out", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--published", type=Path, help="fresh JSON from the repository's releases/latest endpoint")
    args = parser.parse_args()
    verify_release(args.tag, args.out, args.evidence,
                   json.loads(args.published.read_bytes()) if args.published else None)
    print("verified the signed source, 15 original assets and 12 evidence products")

"""Check only publisher-delivered inputs. Never stage downloads as release products."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from release_rights import MIT, ORT, SHERPA, downloads, require, run, sha

DIRECT = ("NEON", "VOICE_PUNCT", "VOICE_RUNTIME")
GALLERY = "https://github.com/forgewright-ai/spark-shell-gallery.git"
TAG = "gallery-v3"
TAG_OBJECT = "848256071ae8a4ce52c2ab5ed2bff45298b074ee"
INDEX = "b48acd745d3cd29fb75710456f0ac686541daf3302320422a49ef03187d7d14c"


def archive_path(folder, key, row):
    require(key in DIRECT, "refusing local-only model or unknown publisher input")
    record, = row["files"]
    publisher = "githubnext/monaspace" if key == "NEON" else "k2-fsa/sherpa-onnx"
    require(record["url"].startswith("https://github.com/" + publisher + "/releases/download/"),
            "changed archive publisher")
    return folder / Path(record["url"]).name


def archive(folder, key, row):
    path = archive_path(folder, key, row)
    with path.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    require(digest == row["files"][0]["sha256"], "publisher archive digest: " + key)
    found = {}
    if key == "NEON":
        with zipfile.ZipFile(path) as bundle:
            for member in bundle.infolist():
                if member.filename in row["installed"]:
                    require(member.filename not in found, "duplicate font")
                    found[member.filename] = sha(bundle.read(member))
    else:
        reference = None
        with tarfile.open(path, "r|bz2") as bundle:
            for member in bundle:
                name = Path(member.name).name
                if name in row["installed"]:
                    require(member.isfile() and name not in found, "invalid archive member: " + name)
                    data = bundle.extractfile(member).read()
                    if key == "VOICE_RUNTIME" and name == "libsherpa-onnx-c-api.so":
                        require(b"\0" + row["release"][1:].encode() + b"\0" + SHERPA_REV[:8].encode() + b"\0" in data,
                                "Sherpa C API release or revision differs")
                    found[name] = sha(data)
                if key == "VOICE_PUNCT" and name == "README.md":
                    require(reference is None and member.isfile(), "invalid punctuation source reference")
                    reference = sha(bundle.extractfile(member).read())
        if key == "VOICE_PUNCT":
            require(reference == row["archiveReadmeSha256"], "missing or changed punctuation source reference")
    require(found == row["installed"], "publisher file hashes differ: " + key)
    return dict(archiveSha256=digest, installed=found, distribution="publisher-direct")


def check_refs(refs):
    current = [line.split() for line in refs.splitlines()]
    require(all(len(r) == 2 and r[1] in {"refs/tags/gallery-v1", "refs/tags/gallery-v2",
                                       "refs/tags/gallery-v3"} for r in current)
            and [oid for oid, ref in current if ref == "refs/tags/" + TAG] == [TAG_OBJECT],
            "review new gallery or exhibition release before distributing")


def punctuation_sources(row):
    card = row["card"]
    return {"punctuation-card.md": (card, row["cardSha256"]),
            row["upstreamArchive"]: (card.rsplit("/", 1)[0] + "/" + row["upstreamArchive"], row["upstreamSha256"])}


def punctuation_evidence(folder, row):
    for name, (_, expected) in punctuation_sources(row).items():
        require(sha((folder / name).read_bytes()) == expected, "punctuation source differs")
    require("license: apache-2.0" in (folder / "punctuation-card.md").read_text().splitlines(),
            "check the upstream model declaration")
    path = folder / row["upstreamArchive"]
    for member, digest in row["installed"].items():
        data = subprocess.check_output([shutil.which("bsdtar") or "tar", "-xOf", path,
                                        "sherpa-onnx-cnn-bilstm-unigram-bpe/" + member])
        require(sha(data) == digest, "punctuation upstream bytes differ: " + member)
    return dict(declaration=row["cardDeclaration"], card=row["cardSha256"], archive=row["upstreamSha256"])


SHERPA_REV = "af2d8d81dbfa61c4cea4c568da78f3982edca005"
ORT_REV = "33ca9628233dc8f002435e868d4c2e9f82766ca1"
ORT_NAME = "onnxruntime-linux-x64-glibc2_17-Release-1.28.2"
SHERPA_SOURCE = "https://raw.githubusercontent.com/k2-fsa/sherpa-onnx/" + SHERPA_REV + "/"
RUNTIME_SOURCES = {
    "sherpa-license.txt": (SHERPA_SOURCE + "LICENSE", SHERPA),
    "sherpa-ort.cmake": (SHERPA_SOURCE + "cmake/onnxruntime-linux-x86_64.cmake",
                         "7c5c1eae26c3ebd12dc0b993dfae6708b309dbdd0f9da20bade239109df632f9"),
    ORT_NAME + ".zip": ("https://github.com/csukuangfj/onnxruntime-libs/releases/download/v1.28.2/"
                        + ORT_NAME + ".zip", "c4f8994d56191d9d2c92a961b39fe790459f2c5d155f912b239506ea31359534"),
}


def runtime_evidence(folder, row):
    """Compare the two selected files without inferring a license for the combined archive."""
    for name, (_, expected) in RUNTIME_SOURCES.items():
        require(sha((folder / name).read_bytes()) == expected, "runtime reference differs: " + name)
    url, digest = RUNTIME_SOURCES[ORT_NAME + ".zip"]
    recipe = (folder / "sherpa-ort.cmake").read_text()
    require('set(onnxruntime_URL  "' + url + '")' in recipe and
            'set(onnxruntime_HASH "SHA256=' + digest + '")' in recipe, "wrong Linux build reference")
    require(sha(Path("LICENSES/sherpa-onnx.txt").read_bytes()) == SHERPA == row["noticeSha256"] and
            sha(Path("LICENSES/onnxruntime.txt").read_bytes()) == ORT == row["onnxRuntime"]["noticeSha256"],
            "wrong voice notices")
    require(set(row["installed"]) == {"libonnxruntime.so", "libsherpa-onnx-c-api.so"},
            "review selected runtime files")
    with zipfile.ZipFile(folder / (ORT_NAME + ".zip")) as bundle:
        def read(*parts):
            name = "/".join(parts)
            path = ORT_NAME + "/" + name
            require(bundle.namelist().count(path) == 1, "missing or duplicate runtime input: " + name)
            return bundle.read(path)
        require(read("GIT_COMMIT_ID").decode().strip() == ORT_REV and sha(read("LICENSE")) == ORT and
                sha(read("ThirdPartyNotices.txt")) == row["onnxRuntime"]["additionalSha256"] and
                sha(read("lib", "libonnxruntime.so")) == row["installed"]["libonnxruntime.so"],
                "runtime library, revision or notices differ")
    return dict(sherpaRevision=SHERPA_REV, sherpaLicenseSha256=SHERPA, sherpaAsset=678793418,
                recipe=RUNTIME_SOURCES["sherpa-ort.cmake"][0],
                recipeSha256=RUNTIME_SOURCES["sherpa-ort.cmake"][1], onnxRevision=ORT_REV,
                onnxArchive=url, onnxArchiveSha256=digest, onnxLicenseSha256=ORT,
                onnxAdditionalSha256=row["onnxRuntime"]["additionalSha256"])


def prepare(folder):
    records = downloads()
    folder.mkdir(exist_ok=True)
    refs = run("git", "ls-remote", "--tags", "--refs", GALLERY, "refs/tags/gallery-v*", "refs/tags/exhibition-v*")
    check_refs(refs)
    repo = folder / "gallery.git"
    run("git", "init", "-q", "--bare", repo)
    run("git", "-C", repo, "fetch", "-q", "--depth=1", "--no-tags", GALLERY,
        "refs/tags/" + TAG + ":refs/tags/" + TAG)
    (folder / "refs.txt").write_text(refs + "\n")
    inputs = punctuation_sources(records["VOICE_PUNCT"])
    inputs.update(RUNTIME_SOURCES)
    for key in DIRECT:
        row = records[key]
        inputs[archive_path(folder, key, row).name] = (row["files"][0]["url"], row["files"][0]["sha256"])
    for name, (url, expected) in inputs.items():
        path = folder / name
        if not path.exists():
            partial = path.with_suffix(path.suffix + ".part")
            urllib.request.urlretrieve(url, partial)
            with partial.open("rb") as src:
                require(hashlib.file_digest(src, "sha256").hexdigest() == expected,
                        "changed publisher archive: " + name)
            partial.replace(path)


def verify(folder, records):
    check_refs((folder / "refs.txt").read_text())
    require(records["GALLERY"]["source"] == records["EXHIBITION"]["source"] == GALLERY,
            "gallery origin differs")
    repo = folder / "gallery.git"
    tag = "refs/tags/" + TAG
    commit = json.loads(Path("test/release_origins.json").read_bytes())["gallery"]["revision"]
    require(run("git", "-C", repo, "rev-parse", tag) == TAG_OBJECT and
            run("git", "-C", repo, "rev-parse", tag + "^{commit}") == commit, "wrong gallery release")
    with tempfile.TemporaryDirectory() as tmp:
        keys = Path(tmp) / "keys"
        keys.write_text("".join(k for k in Path("allowed-signers").read_text().splitlines(keepends=True)
                                if k.startswith("spark-shell-release ")))
        run("git", "-C", repo, "-c", "gpg.format=ssh", "-c", "gpg.ssh.allowedSignersFile=" + str(keys),
            "-c", "gpg.openpgp.program=false", "-c", "gpg.x509.program=false", "verify-tag", TAG_OBJECT)
    def blob(name):
        return subprocess.check_output(["git", "-C", repo, "show", commit + ":" + name])
    index = blob("index.tsv")
    require(sha(blob("LICENSE")) == MIT and sha(index) == INDEX, "gallery terms or index changed")
    for line in index.decode().splitlines()[1:]:
        _, _, name, size, digest = line.split("\t")
        data = blob(name)
        require(len(data) == int(size) and sha(data) == digest, "gallery content differs: " + name)
    checks = {key: archive(folder, key, records[key]) for key in DIRECT}
    checks["VOICE_PUNCT"]["installedSource"] = punctuation_evidence(folder, records["VOICE_PUNCT"])
    checks["VOICE_RUNTIME"]["references"] = runtime_evidence(folder, records["VOICE_RUNTIME"])
    require(records["VOICE_RUNTIME"].get("acquisition") == "local-only", "review runtime delivery")
    checks["VOICE_RUNTIME"]["distribution"] = "reference only"
    checks["GALLERY"] = dict(tag=TAG, tagObject=TAG_OBJECT, commit=commit, indexSha256=INDEX,
                             noticeSha256=MIT, declaration="MIT", distribution="publisher-direct")
    checks["EXHIBITION"] = dict(availableTags=[], distribution="no published input")
    return checks


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    prepare(args.folder)

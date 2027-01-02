"""Release inputs outside Cargo. Read source and archives without executing them."""
import hashlib
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_assets
import release_legacy as legacy

UNKNOWN = "NOASSERTION"
BASE = "a4052fc52eaa2dea29c34538f3b7fe5d8ac617c4"
# Verified MIT releases before the separate voice notice and local package identities.
INHERITED = {"v0.245": "d7b10945c8cda7f55bd620abb5f439183a8a0188",
             "v0.246": "037e8f104a908aad7cf63986c79e39dcf91a17a6"}
HISTORICAL = {BASE, *INHERITED.values()}
MIT = "e6b7a3679efbc0203c6797f50a39a1f4e2d52fbeb5a68e7b2961c4a66aed987d"
AGPL = "0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0"
BY_SA = "23ee78c8bae49cf08ea2f0c84945c66b987ebe4520881fb51b3dad4fb43d07c2"
NOTICE = "39eadfc7803c465d04fbe647923c94f8f3039b586811345363d8432d39910f64"
FONT = "0e84e5f7dd6f05e74a00f2fb828ca43e489d954f5509ff0fa439ea18c0d35fe9"

# Reviewed project files outside every rule by name: sorted path and digest pairs.
PROJECT_FILES = "7482cb978ba0383448aa3fbdece0bcb6bdc2be2216a6bbdaeac067b489df209d"

SHERPA = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
ORT = "2f07c72751aed99790b8a4869cf2311df85a860b22ded05fa22803587a48922c"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(*args, cwd="."):
    return subprocess.check_output(args, cwd=cwd, text=True, encoding="utf-8").strip()


# The guides split from README.md after v0.251, on the same terms.
GUIDES = ("docs/INSTALL.md", "docs/REFERENCE.md", "docs/CONTRIBUTING.md", "docs/CHEATSHEET.txt")


def terms():
    if sha(Path("LICENSE").read_bytes()) == MIT:
        require(run("git", "rev-parse", "HEAD") in HISTORICAL, "unexpected MIT declaration")
        return "MIT"
    for path, digest in [("LICENSE", AGPL), ("LICENSES/MIT.txt", MIT), ("LICENSES/Monaspace.txt", FONT),
                         ("LICENSES/CC-BY-SA-4.0.txt", BY_SA), ("NOTICE", NOTICE),
                         ("LICENSES/sherpa-onnx.txt", SHERPA), ("LICENSES/onnxruntime.txt", ORT)]:
        require(sha(Path(path).read_bytes()) == digest, "check the notice in " + path)
    for name in ["README.md", "NOTICE", "CREDITS.md", "src/system.sh", "src/home.sh"]:
        require(re.search(r"(?<![A-Za-z0-9.-])AGPL-3\.0-only(?![\w-]|\.\w)",
                          Path(name).read_text()), "missing project terms in " + name)
    for name in ("README.md", "CHANGELOG.md", "CREDITS.md", "test/release_inventory.md"):
        text = Path(name).read_text()
        if name == "CHANGELOG.md":
            text = text.split("\n## v0.246\n", 1)[0]
        require("CC-BY-SA-4.0" in text or "[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)" in text,
                "missing prose terms in " + name)
    return "AGPL-3.0-only"


def local_git(*args):
    return run("git", *args)


def historical_reader():
    return local_git if local_git("rev-parse", "HEAD") in HISTORICAL else legacy.git


def release_rows():
    if local_git("rev-parse", "HEAD") in HISTORICAL:
        return local_git("tag", "--merged", "HEAD", "-l", "v[0-9]*", "--sort=version:refname",
                         "--format=%(refname:short) %(*objectname)").splitlines()
    publication = legacy.publication()
    return [name + " " + target for name, _, target in [*publication.archived, *publication.releases]]


def tree(ref, read):
    return {line.split("\t")[1]: line.split()[2] for line in read("ls-tree", "-r", ref).splitlines()}


def release_history(candidate=None):
    require(run("git", "rev-parse", "--is-shallow-repository") == "false", "shallow checkout: fetch complete history")
    # All 288 annotated release names and peeled commits through v0.244.
    # A complete clone with just the latest tag is still insufficient.
    tags = release_rows()
    names = [row.split()[0] for row in tags]
    require("v0.244" in names, "missing baseline release")
    end = names.index("v0.244") + 1
    require(sha(("\n".join(tags[:end]) + "\n").encode()) ==
            "9c19b7151a69e2e5ccf6384aca3761fbabc861f750bef561c6281fea81f9c1d3", "incomplete release tags")
    newer = Path("CHANGELOG.md").read_text().split("## v0.244\n", 1)[0]
    headings = re.findall(r"^## (v[0-9.]+)$", newer, re.M)
    if candidate:
        # A rehearsal may precede the tag. No existing release may go missing.
        require(re.fullmatch(legacy.TAG, candidate) and
                headings[:1] == [candidate] and candidate not in names and
                not run("git", "tag", "-l", candidate), "expected one untagged release heading")
        headings = headings[1:]
    require(headings == names[end:][::-1], "check newer release tags")
    for tag, commit in INHERITED.items():
        if tag in names:
            require(tag + " " + commit in tags, "changed inherited release: " + tag)
    return names


def origins(candidate, current):
    # A later branch may merge a release on its second parent. Walk each
    # release's first-parent changes before continuing along the next one.
    versions = release_history(candidate)
    read = legacy.git if current else local_git
    commits, releases = {}, {}
    previous = ""
    for version in [*versions, "HEAD"]:
        changes = read("log", "--first-parent", "--diff-merges=first-parent", "--reverse",
                      "--no-renames", "--raw", "--no-abbrev", "--format=%H", previous + version)
        for line in changes.splitlines():
            if line.startswith(":"):
                commits.setdefault(line.split()[3], commit)
            elif line:
                commit = line
        if version == "HEAD":
            break
        for blob in tree(version, read).values():
            releases.setdefault(blob, version)
        previous = version + ".."
        if current and version == legacy.LAST:
            previous, read = "", local_git
    return commits, releases


def pairs(files):
    return sha(json.dumps(files, separators=(",", ":"), sort_keys=True).encode())


def declared_parts(files):
    """Scope current grants to the exact contributions in NOTICE, keeping earlier permissions."""
    paths = {path for path, row in files.items() if row["kind"] == "documentation"}
    require(paths == {"README.md", "CHANGELOG.md", "CREDITS.md", "test/release_inventory.md", "AGENTS.md", *GUIDES},
            "review documentation scope")
    for path in paths:
        row = files[path]
        parts = []
        if path not in {"AGENTS.md", "test/release_inventory.md"}:
            row.update(inheritedLicense="MIT", inheritedFrom="v0.246", inheritedNoticeSha256=MIT)
            parts.append("MIT")
        if path in {"README.md", "AGENTS.md", "test/release_inventory.md", *GUIDES}:
            row.update(exampleLicense="AGPL-3.0-only", exampleNoticeSha256=AGPL)
            parts.append(row["exampleLicense"])
        parts.append("CC-BY-SA-4.0")
        row.update(license=" AND ".join(parts), proseLicense=parts[-1], noticeSha256=BY_SA,
                   evidence="NOTICE: new original prose and code examples only, external material excluded")

    # Bind the project grants to reviewed path/byte pairs, never to an extension alone.
    media, config, project = {}, {}, {}
    for path, row in files.items():
        if row["license"] != UNKNOWN:
            continue
        if row["kind"] in {"source", "installer", "development"}:
            project[path] = row["sha256"]
        if row["kind"] != "asset":
            continue
        group = row["originGroup"]
        if group in {"transition", "chime"} or (group == "boot" and path.endswith(".png")):
            media[path] = row["sha256"]
        elif group in {"pairing", "local setting", "boot"}:
            config[path] = row["sha256"]
    for group, expected, license, notice in [
            (media, "4d01abbec363eafdedf96554de70bf01503c5d71b487aab3214a9be81c02ecd5", "CC-BY-SA-4.0", BY_SA),
            (config, "5dfab585d38721c91c8e18a109c500be8a94e95dcce6fa4aff2e3121f36d2f3d", "AGPL-3.0-only", AGPL)]:
        require(pairs(group) == expected,
                "review declared files: " + license)
        for path in group:
            files[path].update(license=license, noticeSha256=notice, evidence="project contributions in NOTICE",
                               scopeSha256=expected, inheritedNoticeSha256=MIT)
    # The pins, distro names and test data with no terms yet. Any other set stays unresolved.
    if pairs(project) == PROJECT_FILES:
        for path in project:
            files[path].update(license="AGPL-3.0-only", noticeSha256=AGPL, evidence="project contributions in NOTICE",
                               scopeSha256=PROJECT_FILES, inheritedNoticeSha256=MIT)


# Historical MIT blob and reviewed version of each changed qualification tool.
CI_ADDITIONS = {
    ".github/workflows/ci.yml": (
        "72c34c7a53f94146715cbb833b1316e8d30cf895",
        "5b3e4117cf454fd61930f7b8c52ba37439dc4da5a1c1c7da090835794fb804f5"),
    ".githooks/pre-commit": (
        "2e75b63ce79d0b5251d69f35d3bc2c19038ff323",
        "0ca3c821b6ad147700fbf81a8190a45d3b74754330ad3818ba27a25460fcba57"),
    ".githooks/pre-push": (
        "b9e0991f6e07cb9e76d7ee60537fb2aa0d484245",
        "17561bbf5f287bdfdedb5d9592e02132568ff1fe696130937b8905dd08e2576f"),
    "test/gate.sh": (
        "d5c6d981351e201cef2e54036da75342ce7e21b1",
        "bb85e42b458b21f9a9feff808d8fbf8bbc0797026874388cd56a869a6fa166f7"),
}

# Lines added to and removed from ci.yml since v0.246.
CI_LINES = "121 174"


def ci_lines():
    name = ".github/workflows/ci.yml"
    with tempfile.TemporaryDirectory() as tmp:
        old = Path(tmp) / "ci.yml"
        old.write_bytes(legacy.raw(legacy.ARCHIVE, "show", legacy.LAST + ":" + name))
        diff = subprocess.run(["git", "diff", "--no-index", "--no-ext-diff", "--numstat", "--", str(old), name],
                              stdout=subprocess.PIPE, text=True)
    require(diff.returncode == 1 and len(diff.stdout.splitlines()) == 1, "compare ci.yml with v0.246")
    return " ".join(diff.stdout.split()[:2])


def short_names(line):
    line = re.sub(rb"\bspark-shell\b", b"sks", line)
    line = re.sub(rb"\bspark\b(?!-)", b"sk", line)
    return re.sub(rb"\b([Aa])n sks\b", rb"\1 sks", line)


def ci_prep(row, previous, path=".github/workflows/ci.yml"):
    require((previous, row["sha256"]) == CI_ADDITIONS[path], "review CI fixture preparation or gate changes")
    row.update(license="AGPL-3.0-only", evidence="project CI additions in NOTICE",
               inheritedBlob=previous, inheritedLicense="MIT", noticeSha256=MIT)


def account_seed(row, previous):
    # Only the new offline seed and release source. Preserve the original helper's notice.
    require(previous == "771c79c5d9351d59746cacab4b7745509a6c04ac" and
            row["sha256"] == "4bc20304eb08d364bda902332c977af3dbf706ba5f68268a3039e5f4cfd79413",
            "review account seed")
    row.update(license="AGPL-3.0-only", evidence="project account seed changes in NOTICE",
               inheritedBlob=previous, inheritedLicense="MIT", noticeSha256=MIT)


def source_inventory(archive, candidate=None):
    current = local_git("rev-parse", "HEAD") not in HISTORICAL
    historic_git = legacy.git if current else local_git
    files = tree("HEAD", local_git)
    base = tree(BASE, historic_git)
    commits, releases = origins(candidate, current)
    if current:
        require(historic_git("rev-parse", "--verify", "refs/tags/v0.246^{commit}") == INHERITED["v0.246"],
                "missing inherited release")
    prior = tree(INHERITED["v0.246"], historic_git) if current else {}
    result = {}
    with tarfile.open(archive) as src:
        for item in src:
            if item.isdir():
                continue
            path = item.name
            require(item.isfile() and path in files and path not in result, "unexpected source " + path)
            data = src.extractfile(item).read()
            require(data == Path(path).read_bytes(), "source differs from tree: " + path)
            blob = files[path]
            row = dict(sha256=sha(data), blob=blob, firstCommit=commits[blob],
                       firstRelease=releases.get(blob), license=UNKNOWN, kind="source")
            if path.startswith(("asset/", "gallery/")):
                row["kind"] = "asset"
            elif path.startswith("LICENSE") or path == "NOTICE":
                row["kind"] = "notice"
            elif path.endswith(".md") or path.startswith("docs/"):
                row["kind"] = "documentation"
            elif path.startswith(("test/", ".github/", ".githooks/")) or "/tests/" in path:
                row["kind"] = "development"
            elif path.startswith(("lib/", "src/", "template/", "lang/", "distro/")) or path in {
                    "spark-shell", "allowed-signers"} or re.fullmatch(r"component/([a-z]+)/\1\.env", path):
                row["kind"] = "installer"
            if path == "lib/motion_orbit.py" and b"(MIT," in data[:256]:
                row.update(license="MIT", evidence="file header")
            if base.get(path) == blob:
                row["priorTree"] = "v0.244"
                if row["kind"] in ("installer", "source", "development") and path != "lib/motion_orbit.py":
                    row.update(license="MIT", evidence="v0.244 project declaration")
            if current and row["kind"] in {"source", "installer", "development"}:
                if prior.get(path) == blob and row["license"] == UNKNOWN:
                    row.update(license="MIT", evidence="v0.246 project declaration", priorTree="v0.246")
                elif path == "template/usr/local/lib/spark-shell/accounts":
                    account_seed(row, prior.get(path))
                elif path in CI_ADDITIONS:
                    ci_prep(row, prior.get(path), path)
                elif path == "test/lang_leaks.known":
                    old = iter(legacy.raw(legacy.ARCHIVE, "show", "v0.246:" + path).splitlines(True))
                    old = iter([short_names(line) for line in old])   # the programs are sks and sk since v0.254
                    require(all(short_names(line) in old for line in Path(path).read_bytes().splitlines(True)),
                            "review additions to historical translation fixture")
                    row.update(license="MIT", evidence="v0.246 fixture with removals only", priorTree="v0.246")
                elif path in {"test/release_downloads.json", "test/release_origins.json", "test/release_palettes.json"}:
                    row.update(license="AGPL-3.0-only", evidence="project test fixture in NOTICE, referenced works excluded")
                elif row["license"] == UNKNOWN and (path.endswith((".sh", ".rs", ".py", ".po")) or
                        re.fullmatch(r"component/[^/]+/(Cargo|deny)\.toml", path) or
                        path in {"config.example", ".github/workflows/release.yml"}):
                    row.update(license="AGPL-3.0-only", evidence="project code declaration in NOTICE")
            result[path] = row
    require(files.keys() == result.keys(), "incomplete source archive")
    renders = release_assets.annotate(result, base, MIT, current)
    if current:
        release_assets.identity_evidence(result, prior, NOTICE)
        release_assets.palette_evidence(result)
        release_assets.fallback_evidence(result, MIT)
        # Keep the generator's terms separate from those of its drawings.
        # A historical artwork notice survives even after the work leaves the collection.
        require("Its portrait and\nsecond landscape are drawn here, in its style (MIT)." in
                historic_git("show", "v0.246:CREDITS.md") and
                "Its portrait and second landscape were drawn here, in its style (MIT)." in Path("CREDITS.md").read_text(),
                "review historical nightswim declaration")
        generator = "asset/boot/draw.py"
        require(prior[generator] == files[generator], "review boot generator")
        result[generator].update(license="MIT", noticeSha256=MIT, evidence="v0.246 project code", priorTree="v0.246")
        chime = result["asset/chime.wav"]
        require(chime["sha256"] == "3e5d02a97838446104a2cf7d38a08b24c6972ee4d1e74450d681215256b4f753",
                "review changed reminder sound")
        chime["reproduction"] = dict(path="test/release_chime.py", sha256=result["test/release_chime.py"]["sha256"])
        declared_parts(result)
    return result, renders


def packages():
    profiles = {}
    for f in sorted(Path("distro").glob("*.env")):
        profiles[f.stem] = {k: v.split() for k, v in re.findall(r"^(PKG_\w+)=(.*)$", f.read_text(), re.M)}
    return profiles


def voice_origin(group, files):
    # Bind upstream evidence to the exact publisher URLs and digests. The
    # upstream terms are not a declaration for the converted ONNX files.
    if group == "VOICE_MODEL":
        expected = "44d5702065c48d9ff594bc75e9d7333ef7532c27dbf8b955590e904a5791dd96"
        publisher = "k2-fsa/sherpa-onnx"
        upstream = dict(model="stt_en_fastconformer_hybrid_large_streaming_80ms",
                        evidence="encoder.int8.onnx metadata", catalogVersion="1.20.0",
                        source="https://api.ngc.nvidia.com/v2/models/nvidia/nemo/stt_en_fastconformer_hybrid_large_streaming_80ms",
                        sourceSha256="d6b2db733ed3050aae669cf87f8e0663f111afbe687d228bbc043036b3cb9be8",
                        terms="NGC terms unless another license applies", termsUrl="https://ngc.nvidia.com/legal/terms")
    else:
        require(group == "VOICE_REWRITE", "unrecognized voice export")
        expected = "675b02081f56ff35bec64aea90812063a493878a8c0fa13627459a07cbd4ca8a"
        publisher = "csukuangfj2"
        upstream = dict(model="parakeet-unified-en-0.6b",
                        evidence="matching bias, explainability, privacy and safety documents",
                        source="https://huggingface.co/nvidia/parakeet-unified-en-0.6b/resolve/d4ac9928f3bf238223ff0779c06b8149bf8ac4e1/README.md",
                        sourceSha256="31184e8148cca12699f0c13cac335e89f3c5e0566ce50f27174207ea9c293ed5",
                        terms="NVIDIA Open Model License",
                        termsUrl="https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/")
    require(sha(json.dumps(files, sort_keys=True).encode()) == expected, "review changed voice export: " + group)
    return dict(publisher=publisher, upstream=upstream, redistribution="unresolved", license=UNKNOWN)


def local_conversions(path, text):
    # Bind the exclusion to the reviewed acquisition code. No changed installer
    # inherits a local-only exemption, even when all archive digests are unchanged.
    require(path == Path("src/voice.sh") and sha(text.encode()) ==
            "ca7cc0c9852ea5c5a38e7c02e2ff7fce1b38114c6b83bc4a914e5571d85b5b6e",
            "review speech acquisition before excluding local inputs")


def downloads():
    # Evidence is bound to a particular input. A new pin needs its own review.
    result = {}
    current = run("git", "rev-parse", "HEAD") not in HISTORICAL
    evidence = json.loads(Path(__file__).with_name("release_downloads.json").read_text())
    for path in sorted(Path("src").glob("*.sh")):
        text = path.read_text()
        for key, url in re.findall(r"^(\w+)_URL=\$\{[^}]*:-(https://[^}]+)\}", text, re.M):
            if key == "DIALOG":  # The project's own release binaries.
                continue
            if key == "GALLERY":
                for family in ("gallery", "exhibition"):
                    installer = Path("src", family + ".sh")
                    floor = re.search("^" + family.upper() + r"_FIRST=(\d+)", installer.read_text(), re.M)
                    result[family.upper()] = dict(source=url, revision="selected at install",
                                                  signedTags=family + "-v*", minimum=int(floor[1]),
                                                  signers="allowed-signers", installer=str(installer), license=UNKNOWN)
                continue
            match = re.search(r"^" + key + r"_SHA256=('.*?'|[a-f0-9]{64})", text, re.M)
            require(match, "missing download pin for " + key)
            members = []
            for token in match[1].strip("'").split():
                name, _, digest = token.rpartition(":")
                require(re.fullmatch("[a-f0-9]{64}", digest), key + " pin")
                members.append(dict(url=url + name, sha256=digest))
            row = dict(files=members, installer=str(path), license=UNKNOWN)
            if key == "VOICE_NOTICE":
                row.update(release="v1.28.2", purpose="ONNX Runtime third-party notices")
            elif "/resolve/" in url:
                row["revision"] = url.split("/resolve/")[1].split("/")[0]
            else:
                row["release"] = url.split("/download/")[1].split("/")[0]
            if key == "NEON" and members[0]["sha256"] == "ab66d71be751495f679727332a3345597943bd4d7beebca03f5cde04bf994de7":
                row.update(license="OFL-1.1", notice="https://github.com/githubnext/monaspace/blob/v1.400/LICENSE",
                           noticeSha256=FONT, faces=["Neon", "Argon", "Xenon", "Radon", "Krypton"],
                           styles=re.search(r"^NEON_STYLES='(.*?)'", text, re.M)[1].split())
            if key == "SEMANTIC" and row.get("revision") == "6ea3e3a309d12a4779cfda98b8c19800d2d5da71":
                row.update(cardDeclaration="Apache-2.0",
                           baseCard="https://huggingface.co/google/embeddinggemma-2/resolve/f9972ac22e696a105c482202646979e33e4b5a1e/README.md",
                           baseCardSha256="2c058c304c68221f1de80979594036eff3972b2bce686bb7b0f43621a6b0b011",
                           card=url.rsplit("/", 1)[0] + "/README.md",
                           cardSha256="319bbb434d2abe8f54f8571fa1e90973aa3cde85ab260312b7b7f8e3d9da02f5")
                if current:
                    require(members == [dict(url="https://huggingface.co/ggml-org/embeddinggemma-2-GGUF/resolve/"
                                            + row["revision"] + "/embeddinggemma-2-Q8_0.gguf",
                                            sha256="2188ac1deca4b77dffefd603c2776a9d76d9d74ec01841392982ebb840b09135")],
                            "review the semantic model")
                    row.update(license=row["cardDeclaration"], acquisition="publisher-direct",
                               redistribution="not bundled")
            if current and key == "VOICE_PUNCT":
                require(members == [dict(url="https://github.com/k2-fsa/sherpa-onnx/releases/download/"
                                         "punctuation-models/sherpa-onnx-online-punct-en-2024-08-06.tar.bz2",
                                         sha256="9f5e5a72c7d2829635bd074fce92b6bbd5b78da8a52e7ad8ed1be933f366b99d")],
                        "review punctuation archive")
                row.update(acquisition="publisher-direct", redistribution="not bundled",
                           publisher="k2-fsa/sherpa-onnx", cardDeclaration="Apache-2.0",
                           card="https://huggingface.co/frankyoujian/Edge-Punct-Casing/resolve/"
                                "bde453bde24b544f38ffdd56398bfadcd22ce935/README.md",
                           cardSha256="062dc77981ee98fdf025aee05cb8b4bd17e5b2faf0b370f87b03cf7ca739fd6e",
                           archiveReadmeSha256="9963c9b161b436463e418f1831dd367557f48a0f031e160d34058ec4ba7a469b",
                           upstreamArchive="sherpa-onnx-cnn-bilstm-unigram-bpe-en.7z",
                           upstreamSha256="f21cb639bf3260c07afa5b87b7c986440cfbd1b6c08c4bbeb1fc16f020c8920c",
                           installedDeclaration="Apache-2.0")
            if key in {"VOICE_MODEL", "VOICE_RUNTIME", "VOICE_PUNCT"}:
                row["installed"] = re.search(r'^ +voice_unpack "\$TMP/' + key[6:].lower()
                                             + r'\.tar.bz2" "[^"]+" (.*?) &&', text, re.M)[1].split()
            if key == "VOICE_RUNTIME" and row["release"] == "v2.0.1":
                if current:
                    require(members == [dict(url="https://github.com/k2-fsa/sherpa-onnx/releases/download/"
                                             "v2.0.1/sherpa-onnx-v2.0.1-linux-x64-shared-lib.tar.bz2",
                                             sha256="532c45bbd41036d83cd70606797529aa8086c2053395a58967736c727625b120")],
                            "review runtime publisher and release")
                    local_conversions(path, text)
                    row.update(acquisition="local-only", redistribution="not bundled", installerSha256=sha(text.encode()))
                row.update(projectDeclaration="Apache-2.0",
                           notice="https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.1/LICENSE",
                           noticeSha256=SHERPA,
                           onnxRuntime=dict(versionString="1.28.2", projectDeclaration="MIT",
                                            notice="https://github.com/microsoft/onnxruntime/blob/v1.28.2/LICENSE",
                                            noticeSha256=ORT, additional="ThirdPartyNotices.txt",
                                            additionalSha256="0e07b95f3a8d6230037707c5c4a2b554d12c4cb67369669ac255635528ffcee2"))
            if key in {"VOICE_MODEL", "VOICE_REWRITE"}:
                row.update(voice_origin(key, members))
                if current:
                    local_conversions(path, text)
                    row.update(acquisition="local-only", installerSha256=sha(text.encode()))
            if key in evidence:
                require(evidence[key]["archive"] == members[0]["sha256"], "refresh installed inventory: " + key)
                installed = evidence[key]["installed"]
                names = row.get("installed") or [f"Monaspace{face}-{style}.otf" for face in row["faces"] for style in row["styles"]]
                require(sorted(Path(p).name for p in installed) == sorted(names), "installer selection: " + key)
                row["installed"] = installed
            result[key] = row
    require(set(evidence) == {"NEON", "VOICE_RUNTIME", "VOICE_MODEL", "VOICE_PUNCT"}, "incomplete archive evidence")
    expected = {"GALLERY", "EXHIBITION", "NEON", "VOICE_RUNTIME", "VOICE_MODEL", "VOICE_PUNCT",
                "VOICE_REWRITE", "SEMANTIC"}
    if current:
        expected.add("VOICE_NOTICE")
    require(set(result) == expected, "review the installer downloads")
    return result


def check():
    """The license questions that need no build. The full test asks them, so a release never meets one first."""
    for path, (_, digest) in CI_ADDITIONS.items():
        found = sha(Path(path).read_bytes())
        require(found == digest, f"review {path}, then record it in CI_ADDITIONS: {found}")
    found = ci_lines()
    require(found == CI_LINES, "review ci.yml, then record its lines in CI_LINES: " + found)
    top = re.search(r"^## (v[0-9.]+)$", Path("CHANGELOG.md").read_text(), re.M)[1]
    candidate = None if run("git", "tag", "-l", top) else top
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "source.tar"
        run("git", "-c", "tar.umask=0002", "archive", "--format=tar", "--output=" + str(archive), "HEAD")
        files, _ = source_inventory(archive, candidate)
    terms()
    downloads()
    unresolved = {path: row for path, row in files.items() if row["license"] == UNKNOWN and row["kind"] != "notice"}
    new = [path for path, row in sorted(unresolved.items()) if not row["firstRelease"]]
    require(not unresolved, "review the files changed since the last release (" + (", ".join(new) or "one is gone") +
            "), then record them in PROJECT_FILES: " + pairs({path: row["sha256"] for path, row in unresolved.items()}))
    print(f"ok    a license is recorded for all {len(files)} files")


if __name__ == "__main__":
    require(sys.argv[1:] == ["--check"], "usage: python3 -I -B test/release_rights.py --check")
    check()

"""Bind all six reviews to one candidate without putting its approval in its own source."""
import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

import release_legacy as legacy
from release_contract import BINARIES, INPUTS, MANIFEST, PRODUCTS, TAG, entries, git, require

REPO = "https://github.com/forgewright-ai/sks"
RIGHTS = "spark-shell-rights.json"
REVIEWS = (
    "Project declarations and inherited notices",
    "Artwork, audio, theme sources, documentation and attributions",
    "External model, voice runtime and font terms and notices",
    "Rust standard library, compiler runtimes and native archive inputs",
    "Static glibc in spark-guard, matching source and relinking materials",
    "Corresponding source, distribution channel and installation requirements",
)
FIELDS = set("commit project images nativeInputs materials publisherChecks files transitionRenders "
             "registry resolutionOnly builds downloads distroManaged source pending".split())
NAMESPACE = "spark-shell-release-review"
PRINCIPAL = "spark-shell-release"


def encode(data):
    return (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def read(path):
    require(path.is_file() and not path.is_symlink(), "review file: " + path.name)
    return path.read_bytes()


def record(path):
    data = read(path)
    value = json.loads(data)
    require(data == encode(value), "noncanonical review data: " + path.name)
    return value


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def context(version, head, tagged):
    require(re.fullmatch(TAG, version) and git("rev-parse", "HEAD") == head and
            git("rev-parse", "--is-shallow-repository") == "false" and not git("status", "--porcelain"),
            "use the exact clean release checkout with full history")
    raw = subprocess.check_output(["git", "config", "--null", "--get-all", "remote.origin.url"])
    effective = subprocess.check_output(["git", "remote", "get-url", "--all", "origin"])
    require(git("remote") == "origin" and raw == REPO.encode() + b"\0" and
            effective == REPO.encode() + b"\n", "unapproved release source")
    publication = legacy.publication()
    rows = publication.releases.copy()
    if tagged:
        require(rows and rows.pop() == (version, git("rev-parse", "refs/tags/" + version + "^{tag}"), head),
                "release is not the newest tag of this checkout")
    else:
        require(not git("tag", "-l", version), "candidate already tagged")
    previous = rows[-1][0] if rows else legacy.LAST
    if rows:
        require(git("describe", "--abbrev=0", "--match", "v[0-9]*", head + "^") == previous,
                "previous release differs")
    keys = legacy.previous_keys(previous, version).decode().splitlines()
    keys = [line for line in keys if line.startswith(PRINCIPAL + " ")]
    require(len(keys) == 1 and re.fullmatch(PRINCIPAL + r' namespaces="git" ssh-ed25519 [A-Za-z0-9+/=]+',
                                           keys[0]), "expected the previous release authority")
    return dict(tree=git("rev-parse", head + "^{tree}"), history=checksum(encode(rows)),
                root=publication.root, previous=previous, legacy=legacy.anchor()), keys[0].split()[-1]


def rebuild_records(inputs, products, head, obj):
    require(re.fullmatch("[a-f0-9]{64}", obj), "guard object digest")
    outputs = {"spark-" + part: inputs["spark-" + part + "-x86_64-linux-gnu"]["sha256"] for part in BINARIES}
    archives = {name: item["sha256"] for name, item in products.items() if name.endswith(".tar")}
    return dict(commit=head, archives=archives, binaries=outputs, relink=outputs["spark-guard"], guardObject=obj)


def rebuilt(folder, inputs, products, head):
    require(folder.is_dir() and not folder.is_symlink(), "missing retained rebuild")
    obj = checksum(read(folder / "guard-1.o"))
    expected = rebuild_records(inputs, products, head, obj)
    proof = record(folder / "rebuild.json")
    # The private linker command contains temporary paths. Check its retained bytes here.
    # The signed record binds the relink program, input object and exact resulting executable.
    link = read(folder / "relink.json")
    require(proof == dict(expected, linkCommand=checksum(link)), "stale rebuild, object or link command")
    for name, want in expected["binaries"].items():
        path = folder / "target/x86_64-unknown-linux-gnu/release" / name
        require(checksum(read(path)) == want, "rebuild differs: " + name)
    require(checksum(read(folder / "guard-relinked")) == expected["relink"], "guard relink differs")
    command = json.loads(link)
    require(command[0] == "cc" and "-static-pie" in command and
            any(arg.endswith("/guard-1.o") for arg in command) and
            command[command.index("-o") + 1].endswith("/guard-relinked"), "missing relink instructions")
    return obj


def statement(rights, inputs, products, version, origin, obj, tagged):
    require(set(rights) == FIELDS and rights["pending"] == sorted(REVIEWS), "unexpected or missing review")
    require(set(inputs) == INPUTS and set(products) == PRODUCTS - {RIGHTS}, "review asset set")
    head = rights["commit"]
    require(rights["source"] == REPO + "/tree/" + head and rights["project"] == "AGPL-3.0-only",
            "review source or terms differ")
    require(rights["files"] and rights["transitionRenders"] and rights["downloads"] and
            set(rights["builds"]) == set(BINARIES) and rights["materials"] and rights["registry"]
            and set(rights["nativeInputs"]["localDeclarations"]) == set(BINARIES)
            and set(rights["publisherChecks"]) == {"NEON", "VOICE_PUNCT", "VOICE_NOTICE", "VOICE_RUNTIME",
                                                  "GALLERY", "EXHIBITION"}, "incomplete external or native evidence")
    files = {}
    for path, row in rights["files"].items():
        require(row["kind"] == "notice" or row["license"] != "NOASSERTION", "unresolved file: " + path)
        first = row["firstRelease"]
        if tagged:
            require(first is not None, "missing first release: " + path)
        else:
            require(first != version, "candidate tag already visible")
            if first is None:
                first = version
        require(re.fullmatch(TAG, first), "invalid first release: " + path)
        files[path] = dict(row, firstRelease=first)

    def kinds(*names):
        return {path: row for path, row in files.items() if row["kind"] in names}

    rebuild = rebuild_records(inputs, products, head, obj)
    parts = [
        [rights["project"], kinds("source", "installer", "development", "notice"),
         rights["nativeInputs"]["localDeclarations"]],
        [kinds("asset", "documentation", "notice"), rights["transitionRenders"]],
        [rights["downloads"], rights["publisherChecks"], rights["distroManaged"], kinds("installer")],
        [rights[k] for k in ("images", "nativeInputs", "materials", "builds", "registry", "resolutionOnly")]
        + [rebuild, inputs],
        [rights["nativeInputs"], rights["materials"], rights["builds"]["guard"], rebuild,
         files["test/release_rebuild.py"], files["test/release_inventory.md"]],
        [rights["source"], files, inputs, products, origin],
    ]
    reviews = {name: checksum(encode(part)) for name, part in zip(REVIEWS, parts, strict=True)}
    return encode(dict(purpose=NAMESPACE + "-v1", version=version, commit=head, source=rights["source"],
                       origin=origin, inventory=checksum(encode(dict(rights, files=files))),
                       inputs=inputs, products=products, rebuild=rebuild, reviews=reviews))


def trailer(message):
    rows = [line for line in message.splitlines() if line.strip().lower().startswith("release-review")]
    require(len(rows) == 1, "require exactly one signed Release-Review trailer")
    match = re.fullmatch(r"Release-Review: ([a-f0-9]{64}) ([A-Za-z0-9+/=]{1,4096})", rows[0])
    require(match, "invalid review trailer")
    raw = base64.b64decode(match[2], validate=True)
    require(base64.b64encode(raw).decode() == match[2], "noncanonical signature encoding")
    return match[1], raw


def receipt(identity):
    tag = git("cat-file", "tag", identity["tag_object"])
    return trailer(tag.split("\n\n", 1)[1].split("\n-----BEGIN SSH SIGNATURE-----", 1)[0])


def authenticate(data, public_key, signature):
    require(re.fullmatch(rb"-----BEGIN SSH SIGNATURE-----\n(?:[A-Za-z0-9+/=]+\n)+-----END SSH SIGNATURE-----\n",
                         signature) and len(signature) <= 3072, "invalid detached review signature")
    # Keep tag verification unchanged. Use only the previous release key in a distinct review namespace.
    with tempfile.TemporaryDirectory() as folder:
        keys, sig = Path(folder) / "reviewers", Path(folder) / "review.sig"
        keys.write_text(f'{PRINCIPAL} namespaces="{NAMESPACE}" ssh-ed25519 {public_key}\n')
        sig.write_bytes(signature)
        result = subprocess.run(["ssh-keygen", "-Y", "verify", "-I", PRINCIPAL, "-n", NAMESPACE,
                                 "-f", keys, "-s", sig], input=data, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        require(result.returncode == 0, "review signature or evidence differs")


def check(out, evidence, version, identity=None, rebuild=None, request=None, signature=None, final=False):
    """Recompute every byte. Neither an audit nor an empty pending array authorizes a release."""
    inputs = entries(out, INPUTS, notes=True)
    products = entries(evidence, PRODUCTS | {MANIFEST})
    products.pop(MANIFEST)
    manifest = record(evidence / MANIFEST)
    rights = record(evidence / RIGHTS)
    head = rights["commit"]
    expected = dict(commit=head, inputs=inputs, products=products)
    if identity:
        require(identity["commit"] == head and identity["tag"] == version, "signed release identity")
        expected["source"] = identity
    require(manifest == expected, "reviewed manifest differs from staged bytes")
    products.pop(RIGHTS)
    origin, public_key = context(version, head, bool(identity))
    if identity:
        obj, sig = receipt(identity)
        require(obj == identity["guard_object"], "signed guard object changed")
    else:
        obj = rebuilt(rebuild, inputs, products, head)
    if final:
        require(identity and rights["pending"] == [], "unresolved release")
        rights = dict(rights, pending=sorted(REVIEWS))
    data = statement(rights, inputs, products, version, origin, obj, bool(identity))
    if request:
        require(not identity and not signature and all(not request.resolve().is_relative_to(root.resolve())
                for root in (Path.cwd(), out, evidence, rebuild)), "store the request separately")
        with request.open("xb") as stream:
            stream.write(data)
        return False
    if not identity:
        sig = read(signature)
    authenticate(data, public_key, sig)
    if not identity:
        print("Release-Review:", obj, base64.b64encode(sig).decode())
    return True

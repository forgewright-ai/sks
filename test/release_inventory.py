"""Build an offline release inventory from the checked-out commit and staged assets."""
import argparse
import io
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_materials
import release_publishers
import release_review
from release_review import REVIEWS
from release_contract import digest, signed_source
from release_rights import HISTORICAL, historical_reader, UNKNOWN, downloads, packages, require, run, sha, source_inventory, terms

BINARIES = "bar dialog ear guard wallpaper winpad".split()
TARGET = "x86_64-unknown-linux-gnu"
DIALOG = "spark-dialog.cdx.json"
MUSL = "spark-dialog-x86_64-linux-musl"
MIGRATION = b"spark-dialog for x86_64 Linux is spark-dialog-x86_64-linux-gnu from v0.152 on.\n"
LEGACY = "https://github.com/forgewright-ai/spark-shell"
SOURCE = "spark-shell-source.tar"


def source_url(commit):
    return (LEGACY if commit in HISTORICAL else release_review.REPO) + "/tree/" + commit


def write(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def filename(name):
    return "spark-" + name + "-x86_64-linux-gnu"


def check_inputs(folder, published):
    expected = {MUSL, DIALOG}
    if Path("get").exists():   # the one command, a copy of the tree's own; the releases before it have none
        expected.add("get")
    for name in BINARIES:
        expected.update([filename(name), filename(name) + ".sha256"])
    entries = {p.name for p in folder.iterdir()}
    if not published:
        entries.discard("notes.md")  # staging only, used as release body
    require(entries == expected, "unexpected release inventory: " + str(entries ^ expected))
    inputs = {key: digest(folder / key) for key in sorted(expected)}
    if published:
        release = json.loads(published.read_text())
        tag = release["tag_name"]
        require(re.fullmatch(r"v[0-9.]+", tag) and run("git", "rev-parse", tag + "^{commit}") ==
                run("git", "rev-parse", "HEAD"), "wrong release checkout")
        assets = release["assets"]
        require(len(assets) == len(expected) and {x["name"] for x in assets} == expected, "release manifest")
        for x in assets:
            actual = inputs[x["name"]]
            require(x["size"] == actual["size"] and x["digest"] == "sha256:" + actual["sha256"], x["name"])
    require((folder / MUSL).read_bytes() == MIGRATION, "review the musl asset")
    require("get" not in expected or (folder / "get").read_bytes() == Path("get").read_bytes(), "get is not the tree's")
    for name in BINARIES:
        file = filename(name)
        checksum = inputs[file]["sha256"]
        pin = Path("component", name, name + ".env").read_text().splitlines()
        require(name.upper() + "_SHA256_X86_64_LINUX_GNU=" + checksum in pin, "release pin: " + file)
        require((folder / (file + ".sha256")).read_bytes() == f"{checksum}  {file}\n".encode(), file + ".sha256")
    return inputs


def component(ref, name, kind, version=None, license=UNKNOWN, checksum=None, **props):
    obj = {"bom-ref": ref, "name": name, "type": kind}
    if version:
        obj["version"] = version
    if license == UNKNOWN:
        props["license"] = UNKNOWN
    else:
        obj["licenses"] = [{"expression": license}]
    if checksum:
        obj["hashes"] = [{"alg": "SHA-256", "content": checksum}]
    if props:
        obj["properties"] = [dict(name="spark-shell:" + k, value=str(v)) for k, v in sorted(props.items())]
    return obj


def document(root, nodes, edges):
    refs = {root["bom-ref"], *nodes}
    require(set(edges) == refs and all(children <= refs for children in edges.values()), "unresolved relationship")
    return dict(bomFormat="CycloneDX", specVersion="1.5", version=1, metadata=dict(component=root),
                components=[nodes[k] for k in sorted(nodes)],
                dependencies=[dict(ref=k, dependsOn=sorted(edges[k])) for k in sorted(edges)])


def cargo_graph(directory, app, modes):
    lines = run("cargo", "tree", "--frozen", "--target", TARGET, "--package", app, "--edges", modes,
                "--prefix", "depth", "--format", "|{p}|{f}", cwd=directory)
    stack, deps, features = [], {}, {}
    for line in lines.splitlines():
        depth, package, flags = line.removesuffix(" (*)").split("|")
        depth = int(depth)
        name, version, *_ = package.split()
        key = name + "@" + version.removeprefix("v")
        deps.setdefault(key, set())
        features.setdefault(key, set()).update(filter(bool, flags.split(",")))
        if depth:
            deps[stack[depth - 1]].add(key)
        stack[depth:] = [key]
    require(stack[0].startswith(app + "@"), "wrong root for " + app)
    return deps, features


def add(tar, path, data):
    record = tarfile.TarInfo(path)
    record.size = len(data)
    tar.addfile(record, io.BytesIO(data))


def crate(pkg, checksum, archive, reviews):
    directory = Path(pkg["manifest_path"]).parent
    file = directory.name + ".crate"
    path = directory.parents[2] / "cache" / directory.parent.name / file
    data = path.read_bytes()
    require(sha(data) == checksum, "registry checksum: " + file)
    # A directory source needs no registry index. Exclude the two Windows-only
    # libloading test fixtures. Never present filtered bytes as an original crate.
    notices, files, excluded = {}, {}, {}
    imports = directory.name in ("winapi-i686-pc-windows-gnu-0.4.0", "winapi-x86_64-pc-windows-gnu-0.4.0")
    with tarfile.open(fileobj=io.BytesIO(data)) as src:
        for member in src:
            name = Path(member.name)
            require(member.isfile() and not name.is_absolute() and ".." not in name.parts and
                    name.parts[0] == directory.name, "review crate member: " + member.name)
            relative = str(name.relative_to(directory.name))
            require(relative not in files and relative != ".cargo-checksum.json", member.name)
            if imports and relative.startswith("lib/") and relative.endswith(".a"):
                excluded["lib/*.a"] = dict(reason="Windows import libraries outside the Linux target")
                continue
            body = src.extractfile(member).read()
            if directory.name == "libloading-0.8.9" and relative in ("tests/nagisa32.dll", "tests/nagisa64.dll"):
                excluded[relative] = dict(sha256=sha(body), reason="Windows test fixture", license=UNKNOWN)
                continue
            require(not body.startswith((b"MZ", b"\x7fELF")), "review binary input: " + member.name)
            files[relative] = sha(body)
            add(archive, "vendor/" + member.name, body)
            if (imports and name.parts[1:] == ("src", "lib.rs")) or re.match(r"(?i)(unlicen[cs]e|licen[cs]e|copying|copyright|notice|patents|authors|ofl)", name.name):
                add(archive, "notices/" + member.name, body)
                notices[member.name] = sha(body)
    hashes = json.dumps(dict(package=checksum, files=files), sort_keys=True).encode()
    add(archive, "vendor/" + directory.name + "/.cargo-checksum.json", hashes)
    if not notices:
        reviews.add("Check for inline notices in " + file)
    license = expression(pkg["license"])
    if license == UNKNOWN:
        reviews.add("Missing Cargo declaration for " + file)
    return dict(sha256=checksum, source="https://static.crates.io/crates/" + pkg["name"] + "/" + file,
                notices=notices, license=license, vendorIndex=sha(hashes), excluded=excluded)


def expression(raw):
    return (raw or UNKNOWN).replace("/", " OR ")  # historical Cargo dual-license syntax


def compiler_records(text):
    # GNU and LLVM readelf pad columns differently. Keep every offset and string.
    header, *lines = text.splitlines()
    require(header == "String dump of section '.comment':" and lines, "missing compiler records")
    records = []
    for line in lines:
        match = re.fullmatch(r"[ \t]*\[[ \t]*([0-9a-fA-F]+)\][ \t]+(.+)", line)
        require(match, "unrecognized compiler record")
        records.append(f"[{int(match[1], 16):x}] {match[2]}")
    return records


def native(name, folder, inputs, project, archive, registry, reviews):
    directory = Path("component", name)
    app = "spark-" + name
    script = Path("test", name + "_build.sh").read_text()
    require('target=' + TARGET in script and 'cargo build --release --locked --target "$target" --bin ' + app +
            ' >&2' in script and ("+crt-static" in script) == (name == "guard"), "review build flags: " + app)
    meta = json.loads(run("cargo", "metadata", "--frozen", "--format-version", "1", cwd=directory))
    target = json.loads(run("cargo", "metadata", "--frozen", "--filter-platform", TARGET, "--format-version", "1", cwd=directory))
    linux = {p["name"] + "@" + p["version"] for p in target["packages"]}
    pkgs = {p["name"] + "@" + p["version"]: p for p in meta["packages"]}
    require(len(pkgs) == len(meta["packages"]), "ambiguous cargo identities")
    lock = Path(meta["workspace_root"], "Cargo.lock").relative_to(Path.cwd())
    locked = {p["name"] + "@" + p["version"]: p for p in tomllib.loads(lock.read_text())["package"]}
    # Full metadata also holds packages needed only to resolve
    # a lock offline. Keep them out of the binary dependency graphs.
    resolution = set()
    for key, pkg in sorted(pkgs.items()):
        if pkg["source"] is None:
            continue
        checksum = locked[key]["checksum"]
        require(pkg["source"] == locked[key]["source"] == "registry+https://github.com/rust-lang/crates.io-index",
                "review source: " + key)
        if key not in registry:
            registry[key] = crate(pkg, checksum, archive, reviews)
        require(registry[key]["sha256"] == checksum, "inconsistent locks for " + key)
        resolution.add(key)
    edges, features = cargo_graph(directory, app, "normal,build")
    runtime, _ = cargo_graph(directory, app, "normal,no-proc-macro")
    root = next(iter(edges))
    nodes, selected = {}, {}
    for key in sorted(edges):
        pkg = pkgs[key]
        license = expression(pkg["license"])
        if license == UNKNOWN:
            reviews.add("Missing Cargo declaration for " + key)
        kind = "normal" if key in runtime else "build or proc-macro"
        flags = sorted(features[key])
        checksum = locked[key].get("checksum")
        if pkg["source"] is None:
            require(license == project and checksum is None and Path(pkg["manifest_path"]).is_relative_to(Path.cwd() / "component"),
                    "local package terms or path: " + key)
        selected[key] = dict(role=kind, features=flags, license=license, declared=pkg["license"],
                             distribution="registry" if checksum else "local")
        node = component(key, pkg["name"], "application" if key == root else "library", pkg["version"], license,
                         inputs[filename(name)]["sha256"] if key == root else checksum, role=kind,
                         features=",".join(flags), lock=str(lock), target=TARGET)
        if checksum:
            node.update(purl="pkg:cargo/" + key, externalReferences=[dict(type="distribution", url=registry[key]["source"])])
        nodes[key] = node

    binary = folder / filename(name)
    needed = sorted(re.findall(r"\(NEEDED\).*?\[(.*?)\]", run("readelf", "-d", binary)))
    compiler = run("readelf", "-p", ".comment", binary)
    channel = tomllib.loads((directory / "rust-toolchain.toml").read_text())["toolchain"]["channel"]
    require("rustc version " + channel + " " in compiler and run("rustc", "-V", cwd=directory).split()[1] == channel, "toolchain")
    require(bool(needed) == (name != "guard"), "review native linkage: " + name)
    dynamic = set()
    for key in edges:
        if pkgs[key]["source"] is None:
            for path in Path(pkgs[key]["manifest_path"]).parent.glob("src/**/*.rs"):
                dynamic.update(re.findall(r"\blib[\w.-]+\.so(?:\.\d+)*", path.read_text()))
    for lib in sorted(dynamic | set(needed) | {"rust-std"} | ({"glibc", "libgcc"} if name == "guard" else set())):
        role = "ELF NEEDED" if lib in needed else "runtime reference"
        if lib in {"rust-std", "glibc", "libgcc"}:
            role = "static runtime"
        ref = app + "/" + lib
        version = {"rust-std": channel, "glibc": "2.36-9+deb12u14", "libgcc": "12.2.0-14+deb12u1"}.get(lib)
        nodes[ref] = component(ref, lib, "library", version, role=role)
        edges[root].add(ref)
        edges[ref] = set()
    graph = document(nodes.pop(root), nodes, edges)
    return graph, dict(artifact=filename(name), lock=str(lock), target=TARGET, crates=selected,
                       resolutionOnly=sorted(resolution - edges.keys()), otherTargets=sorted(resolution - linux),
                       needed=needed, runtimeReferences=sorted(dynamic), compiler=compiler_records(compiler))


def local_declarations(builds, project):
    historic_git = historical_reader()
    records = {}
    for part, build in builds.items():
        config = Path("component", part, "deny.toml")
        policy = tomllib.loads(config.read_text())["licenses"]
        expected = sorted(k for k, r in build["crates"].items() if r["distribution"] == "local")
        declared = sorted(policy["exceptions"], key=lambda r: r["name"])
        require(declared == [dict(name=k.split("@")[0], version="=" + k.split("@")[1], allow=[project])
                             for k in expected], "scoped Cargo exceptions: " + part)
        previous = tomllib.loads(historic_git("show", "v0.246:" + str(config)))["licenses"]
        require(policy["allow"] == previous["allow"], "changed dependency terms: " + part)
        records[part] = expected
    return records


def check_dialog(path, graph):
    old = json.loads(path.read_text())
    root = graph["metadata"]["component"]
    require(old["bomFormat"] == "CycloneDX" and old["specVersion"] == "1.5" and
            all(old["metadata"]["component"][k] == root[k] for k in ("name", "version")), "dialog identity")
    if "licenses" in old["metadata"]["component"] or root.get("licenses") != [{"expression": "MIT"}]:
        require(old["metadata"]["component"].get("licenses") == root["licenses"], "dialog project terms")

    historical = run("git", "rev-parse", "HEAD") in HISTORICAL and sha(path.read_bytes()) == (
        "2f928e96ad96950be2dd0710d54d485642c9feeb733af1483bb058872a9de5e5")
    if not historical:
        require("purl" not in old["metadata"]["component"], "local dialog identity")
        expected = {(p["name"], p["version"]): p.get("purl") for p in graph["components"] if "version" in p}
        for item in old["components"]:
            require(item.get("purl") == expected.get((item["name"], item["version"])), "dialog package identity")

    def rows(bom):
        return sorted((p["name"], p["version"], expression(p.get("licenses", [{}])[0].get("expression")))
                      for p in bom["components"] if "version" in p and p["name"] != "rust-std")
    require(rows(old) == rows(graph) and len(old["components"]) == len(rows(graph)), "dialog graph or terms")


def installer(commit, project, files, fetched, profiles, graphs):
    app = component("installer", "spark-shell", "application", commit, project, files["spark-shell"]["sha256"],
                    source=source_url(commit))
    nodes = {}
    for path, row in files.items():
        distributed = row["kind"] in {"asset", "installer", "notice", "documentation"}
        if path != "spark-shell" and (distributed or "scopeSha256" in row):
            ref = "file/" + path
            nodes[ref] = component(ref, path, "file", checksum=row["sha256"], license=row["license"], role=row["kind"],
                                   **{k: row[k] for k in ("originGroup", "notice", "noticeSha256", "inheritedLicense",
                                                          "inheritedNoticeSha256", "proseLicense", "exampleLicense",
                                                          "exampleNoticeSha256", "scopeSha256") if k in row})
            if not distributed:
                nodes[ref]["scope"] = "excluded"
    for name, graph in graphs.items():
        ref = "native/" + name
        native = graph["metadata"]["component"]
        nodes[ref] = {**native, "bom-ref": ref, "scope": "optional"}
    for group, download in fetched.items():
        local = download.get("acquisition") == "local-only"
        for entry in download.get("files", [dict(url=download.get("source"))]):
            ref = "download/" + group + "/" + entry["url"].split("/")[-1]
            nodes[ref] = component(ref, entry["url"].split("/")[-1], "file", license=download["license"],
                                   checksum=entry.get("sha256"), role="local input" if local else "external download", group=group,
                                   **{k: download[k] for k in ("signedTags", "minimum") if k in download})
            nodes[ref]["externalReferences"] = [dict(type="other" if local else "distribution", url=entry["url"])]
            if "upstream" in download:
                nodes[ref]["publisher"] = download["publisher"]
                nodes[ref]["externalReferences"].append(dict(type="documentation", url=download["upstream"]["source"]))
                nodes[ref]["properties"].append(dict(name="spark-shell:redistribution", value=download["redistribution"]))
            if "card" in download:
                nodes[ref]["externalReferences"].append(dict(type="documentation", url=download["card"]))
            nodes[ref]["scope"] = "excluded" if local else "optional"
    for profile, groups in profiles.items():
        for group, names in groups.items():
            for name in names:
                ref = "host/" + profile + "/" + name
                nodes[ref] = component(ref, name, "application", role="distro managed", profile=profile)
                nodes[ref]["scope"] = "optional"
    edges = {"installer": set(nodes), **{ref: set() for ref in nodes}}
    for name in graphs:
        edges["native/" + name] = {"file/allowed-signers", f"file/component/{name}/{name}.env"}
    return document(app, nodes, edges)


def aggregate(commit, project, graphs, inputs, source):
    # A crate version can have different features, role and edges in each build.
    root = component("release", "spark-shell", "application", commit, project)
    nodes = {"migration": component("migration", MUSL, "file", checksum=inputs[MUSL]["sha256"], role="migration text"),
             "source": component("source", SOURCE, "file", checksum=source, role="source archive")}
    if "get" in inputs:
        nodes["get"] = component("get", "get", "file", license=project, checksum=inputs["get"]["sha256"], role="installer script")
    edges = {"release": set(nodes), **{ref: set() for ref in nodes}}
    for name, graph in graphs.items():
        parent = graph["metadata"]["component"]
        prefix = name + "/"
        for item in [parent, *graph["components"]]:
            ref = prefix + item["bom-ref"]
            nodes[ref] = {**item, "bom-ref": ref}
        edges["release"].add(prefix + parent["bom-ref"])
        for row in graph["dependencies"]:
            edges[prefix + row["ref"]] = {prefix + child for child in row["dependsOn"]}
    for name in BINARIES:
        edges["installer/native/" + name].add(name + "/" + graphs[name]["metadata"]["component"]["bom-ref"])
    return document(root, nodes, edges)


def build(folder, output, published=None, materials=None, tag=None, candidate=None, publishers=None,
          rebuild=None, request=None, signature=None):
    require(not run("git", "status", "--porcelain", "--untracked-files=normal"), "use a clean checkout")
    commit = run("git", "rev-parse", "HEAD")
    identity = signed_source(tag) if tag else None
    project = terms()
    inputs = check_inputs(folder, published)
    output.mkdir()
    archive = output / SOURCE
    run("git", "-c", "tar.umask=0002", "archive", "--format=tar", "--output=" + str(archive), commit)
    files, renders = source_inventory(archive, candidate)
    fetched, profiles = downloads(), packages()
    publisher_checks = release_publishers.verify(publishers, fetched) if publishers else {}
    graphs = {}
    local = {tomllib.loads(p.read_text())["package"]["name"] for p in Path("component").glob("*/Cargo.toml")}
    reviews, registry, builds = set(REVIEWS), {}, {}
    extra = {}
    with tarfile.open(output / "spark-shell-notices-and-crates.tar", "w") as bundle:
        if materials:
            for name, data in release_materials.materials(materials, palettes=commit not in HISTORICAL):
                add(bundle, name, data)
                extra[name] = sha(data)
        else:
            reviews.add("Missing external source and notice material. Supply --materials.")
        for name in sorted(files):
            if files[name]["kind"] == "notice" or name == "CREDITS.md":
                add(bundle, name, Path(name).read_bytes())
        for name in BINARIES:
            graphs[name], builds[name] = native(name, folder, inputs, project, bundle, registry, reviews)
    resolution_only = sorted(registry.keys() - {key for b in builds.values() for key in b["crates"]})
    covered = {k.split("@")[0] for b in builds.values() for k, row in b["crates"].items() if row["distribution"] == "local"}
    require(covered == local, "missing local component")
    check_dialog(folder / DIALOG, graphs["dialog"])
    graphs["installer"] = installer(commit, project, files, fetched, profiles, graphs)
    graphs["release"] = aggregate(commit, project, graphs, inputs, digest(archive)["sha256"])
    for name, graph in graphs.items():
        write(output / ("spark-shell-" + name + ".cdx.json"), graph)
    # The gallery snapshot is a verified declaration for this tag alone.
    # Unpublished exhibitions, notice text and user files have no software
    # license to infer. Any new publisher release stops the check above.
    verified_inputs = set()
    if publisher_checks:
        require(commit not in HISTORICAL, "do not attach current evidence to a historical release")
        verified_inputs.update({"GALLERY", "EXHIBITION"})
        if publisher_checks["VOICE_PUNCT"]["installedSource"]["declaration"] == "Apache-2.0":
            verified_inputs.add("VOICE_PUNCT")
        if extra.get("notices/onnxruntime/ThirdPartyNotices.txt") == fetched["VOICE_NOTICE"]["files"][0]["sha256"]:
            publisher_checks["VOICE_NOTICE"] = dict(distribution="notice text",
                                                    sha256=fetched["VOICE_NOTICE"]["files"][0]["sha256"])
            verified_inputs.add("VOICE_NOTICE")
    elif commit not in HISTORICAL:
        reviews.add("Missing publisher evidence. Supply --publishers.")
    for key, download in fetched.items():
        if key in verified_inputs:
            continue
        if download.get("acquisition") == "local-only":
            require(key in {"VOICE_MODEL", "VOICE_REWRITE", "VOICE_RUNTIME"} and
                    download["installerSha256"] == files["src/voice.sh"]["sha256"], "invalid local exclusion")
        elif download["license"] == UNKNOWN or download.get("redistribution") == "unresolved":
            reviews.add("External license: " + key)
    for kind in {v["kind"] for v in files.values() if v["license"] == UNKNOWN and v["kind"] != "notice"}:
        reviews.add("Unresolved file terms: " + kind)
    images = sorted(set(re.findall(r"^ +container: (\S+)", Path(".github/workflows/release.yml").read_text(), re.M)))
    require(images and all("@sha256:" in x for x in images), "review build containers")
    require(len(images) == 1 and images[0].endswith("@sha256:" + release_materials.IMAGE), "review native image")
    if "VOICE_NOTICE" in fetched:
        url, digest_notice = release_materials.INPUTS["ThirdPartyNotices.txt"]
        require(fetched["VOICE_NOTICE"]["files"] == [dict(url=url, sha256=digest_notice)], "notice pin mismatch")
    native_inputs = dict(layers=release_materials.LAYERS, sources=release_materials.INPUTS,
                         glibc=release_materials.GLIBC, gcc=release_materials.COMPILER, rust="1.99.1", lld="23.1.1")
    if materials and commit not in HISTORICAL:
        native_inputs["packages"] = release_materials.PACKAGES
        native_inputs["localDeclarations"] = local_declarations(builds, project)
        required = ["notices/debian/" + n for n in release_materials.COPYRIGHT + release_materials.COMMON]
        required += ["notices/rust/licenses/" + n + ".txt" for n in
                     ("Apache-2.0", "MIT", "Unicode-3.0", "GCC-exception-3.1", "LLVM-exception")]
        require(all(name in extra for name in required), "missing required runtime terms")
        for name, record in builds.items():
            compiler = "\n".join(record["compiler"])
            require("rustc version 1.99.1 " in compiler and "LLD 23.1.1 " in compiler and
                    release_materials.COMPILER in compiler, "review compiler inputs: " + name)
    rights = dict(commit=commit, project=project, images=images, nativeInputs=native_inputs,
                  materials=extra, publisherChecks=publisher_checks, files=files, transitionRenders=renders,
                  registry=registry, resolutionOnly=resolution_only, builds=builds, downloads=fetched,
                  distroManaged=profiles, source=source_url(commit), pending=sorted(reviews))
    write(output / release_review.RIGHTS, rights)
    products = {f.name: digest(f) for f in sorted(output.iterdir())}
    manifest = dict(commit=commit, inputs=inputs, products=products)
    if identity:
        identity["guard_object"] = release_review.receipt(identity)[0]
        manifest["source"] = identity
    write(output / "spark-shell-manifest.json", manifest)
    if tag or request or signature:
        require(reviews == set(REVIEWS) and not published and (tag or candidate), "outstanding review or stale input")
        if release_review.check(folder, output, tag or candidate, identity, rebuild, request, signature):
            # A verified preflight returns the tag trailer but retains the six open entries.
            if identity:
                write(output / release_review.RIGHTS, dict(rights, pending=[]))
                products[release_review.RIGHTS] = digest(output / release_review.RIGHTS)
                write(output / "spark-shell-manifest.json", manifest)
            return set()
    return reviews


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--materials", type=Path, help="verified notices, sources and image layers")
    parser.add_argument("--publishers", type=Path, help="verified direct archives and signed gallery snapshot")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--published", type=Path, help="GitHub release JSON for a historical 14-asset baseline")
    mode.add_argument("--candidate", help="rehearse a numbered release before its tag exists")
    mode.add_argument("--tag", help="build a publication manifest from this checked-out signed tag")
    parser.add_argument("--audit", action="store_true", help="report pending reviews without authorizing publication")
    review = parser.add_mutually_exclusive_group()
    review.add_argument("--review-request", type=Path, help="write the unsigned statement separately, keep all holds")
    review.add_argument("--review-signature", type=Path, help="verify a detached release review before tagging")
    parser.add_argument("--review-rebuild", type=Path, help="retained offline rebuild of this candidate")
    args = parser.parse_args()
    if args.review_request or args.review_signature or args.review_rebuild:
        if not (args.candidate and args.materials and args.publishers and args.review_rebuild and
                (args.review_request or args.review_signature)) or args.audit:
            parser.error("a review needs a numbered candidate, materials, publishers and a retained rebuild")
    os.environ["LC_ALL"] = "C"
    if args.tag and args.audit:
        parser.error("a publication cannot use --audit")
    if args.tag and not (args.publishers and args.materials):
        parser.error("publication requires direct publisher evidence and matching source")
    reviews = build(args.artifacts, args.output, args.published, args.materials, args.tag, args.candidate,
                    args.publishers, args.review_rebuild, args.review_request, args.review_signature)
    for reason in sorted(reviews):
        print("pending:", reason, file=sys.stderr)
    if reviews and not args.audit:
        sys.exit("Release blocked. Review spark-shell-rights.json.")


if __name__ == "__main__":
    main()

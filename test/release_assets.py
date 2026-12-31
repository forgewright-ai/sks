"""Tie asset evidence to the reviewed bytes. Rendering does not establish license terms."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

RECORD = Path(__file__).with_name("release_origins.json")
GALLERY = "https://github.com/forgewright-ai/spark-shell-gallery/blob/"
CINEMATIC = {"atlas-awakening", "mars-conquest", "the-late-edition", "the-pilgrims-vow", "the-sounding-gate"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def group(path):
    if path.startswith("asset/boot/"):
        return "boot"
    if Path(path).parent == Path("asset") and Path(path).name.startswith(("logo", "favicon")):
        return "mark"
    if path == "asset/chime.wav":
        return "chime"
    if path.startswith("gallery/animation/"):
        return "transition"
    if path.startswith("gallery/wallpaper/"):
        return "wallpaper drawing" if path.endswith(".svg") else "wallpaper fallback"
    if path.startswith("gallery/theme/"):
        return "palette"
    if path.startswith("gallery/family/"):
        return "pairing"
    if path.startswith("gallery/core/"):
        work = path.split("/")[2]
        if work in CINEMATIC:
            return "cinematic setting" if path.endswith((".env", ".json")) else "cinematic media"
        if work in {"harbor", "meadowlark", "nightswim"}:
            return "gallery variant"
        return "local setting"
    raise ValueError("review asset: " + path)


def check_render(record, outputs):
    digest = hashlib.sha256(json.dumps(outputs, sort_keys=True).encode()).hexdigest()
    require(digest == record["allSha256"], "review transition renders")


def fallback_evidence(files, notice):
    # rsvg-convert 2.63.5, cairo 1.18.6, width 3840. Each digest pair
    # binds a reviewed MIT drawing to its byte-exact PNG rendition.
    pairs = {}
    for path, row in files.items():
        if row.get("originGroup") != "wallpaper fallback":
            continue
        source = str(Path(path).with_suffix(".svg"))
        require(row["sameNameDrawing"] == source and files[source]["license"] == "MIT"
                and files[source]["evidence"] == "file header", "review drawing terms: " + path)
        pairs[Path(path).stem] = [files[source]["sha256"], row["sha256"]]
    digest = hashlib.sha256(json.dumps(pairs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(len(pairs) == 18 and digest == "18c686b14c61b36307ff6dc3899547056533d275e3e29b3be408e375e17636bc",
            "review wallpaper render pairs")
    for name, (drawing, _) in pairs.items():
        row = files["gallery/wallpaper/" + name + ".png"]
        row.update(license="MIT", noticeSha256=notice, drawingSha256=drawing, evidence="byte-exact MIT drawing render")


def identity_evidence(files, prior, notice):
    # Record the exception without inferring a license or trademark grant.
    marks = {p: r["sha256"] for p, r in files.items() if r.get("originGroup") == "mark"}
    digest = hashlib.sha256(json.dumps(marks, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(len(marks) == 12 and digest == "5c09eaa54295e46c0ab0830ee6aa2e2f2a607e626004331c9db88e620d5eb9e5",
            "review project identity files")
    require(files["NOTICE"]["sha256"] == notice and files["NOTICE"]["kind"] == "notice",
            "review project identity notice")
    for path in marks:
        row = files[path]
        require(prior.get(path) == row["blob"], "review identity history: " + path)
        row.update(license="LicenseRef-Forgewright-Identity", notice="NOTICE", noticeSha256=notice,
                   priorTree="v0.246", scopeSha256=digest, evidence="identity exception, no new grant")


TOKYO_NOTICES = {
    "gallery/theme/tokyonight-day.env":
        b"# Modified by the spark-shell project to map terminal roles and adjust foreground and accent colors.\n",
    "gallery/theme/tokyonight-night.env":
        b"# Modified by the spark-shell project to map colors to terminal roles.\n",
}


def palette_comparison(path, row):
    # Compare the shipped bytes first. Only the exact second line may differ from the reviewed file.
    data = Path(path).read_bytes()
    require(hashlib.sha256(data).hexdigest() == row["sha256"], "review palette values: " + path)
    if path not in TOKYO_NOTICES:
        return data
    line = TOKYO_NOTICES[path]
    header, lf, body = data.partition(b"\n")
    require(lf and body.startswith(line) and data.count(line) == 1, "review palette change notice: " + path)
    return header + lf + body[len(line):]


def palette_evidence(files):
    # Use the file's own declaration. The snapshot corroborates the notice, not the import revision.
    raw = Path("test/release_palettes.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == "afb6eb92233225bbd2d008699be1bb96e781d53e3eccb7a5639194ec417c8436",
            "review palette comparisons")
    evidence = json.loads(raw)
    projects = evidence["projects"]
    require(len(evidence["files"]) == 16 and len(projects) == 10 and
            {r["project"] for r in evidence["files"].values()} == set(projects), "review palette coverage")
    for name, item in projects.items():
        for notice in [item] + ([item["additionalReference"]] if "additionalReference" in item else []):
            source, path, digest = notice["noticeSource"], notice["notice"], notice["noticeSha256"]
            if path.startswith("notices/palettes/"):
                import release_materials
                url, expected = release_materials.PALETTE_NOTICES[Path(path).name]
                require(url == source["url"].replace("github.com/", "raw.githubusercontent.com/").replace("/blob/", "/")
                        and expected == digest, "review external palette notice: " + name)
                path = "LICENSES/palettes/" + Path(path).name
            require(path in files and files[path]["kind"] == "notice" and files[path]["sha256"] == digest,
                    "review palette notice: " + name)
            if notice.get("noticeKind") == "declaration":
                require(name == "gruvbox" and source["lines"] == [115, 119], "review palette declaration")
            else:
                require(source["sha256"] == digest, "review upstream notice: " + name)
    require({p for p, r in files.items() if r.get("originGroup") == "palette"} == set(evidence["files"]),
            "review palette file set")
    for path, record in evidence["files"].items():
        row = files[path]
        digest = hashlib.sha256(palette_comparison(path, row)).hexdigest()
        require(row.get("originGroup") == "palette" and digest == record["sha256"],
                "review palette values: " + path)
        if path in TOKYO_NOTICES:
            row.update(comparisonSha256=digest, changeNotice=TOKYO_NOTICES[path].decode().rstrip("\n"))
        project = projects[record["project"]]
        terms = project["license"]
        require(terms in {"MIT", "Apache-2.0"} and row["upstreamClaim"].endswith(" (" + terms + ")")
                and row["upstreamClaim"] == Path(path).read_text().splitlines()[0],
                "review palette declaration: " + path)
        row.update(license=terms, evidence="file header and upstream declaration",
                   comparisonProject=record["project"], comparisonRevision=project["revision"],
                   upstreamDeclaration=project["license"], notice=project["notice"],
                   noticeSha256=project["noticeSha256"], noticeKind=project["noticeKind"])


CURRENT_INDEX = {
    "gallery/core/curation.json": "6bcef129b334f0fd75ee835db3ef0b64fa88a42153c62ba69b3d8ff4dcd9d693",
    "gallery/core/ours.tsv": "1072074d7918fdd38d5f9f5d1cf4d73cbd7dce37606552821d7149d9da467cf7",
    "gallery/core/themes.tsv": "193dd0ceffecde7a23b7f37886216d7527f65b3133ee5c9d7bdcf88b2921fabf",
}


# Drawings changed since v0.246, by the digest of the reviewed file: one sun or moon, edges that meet.
REDRAWN = {
    "gallery/wallpaper/arches-2.svg": "cf0ac9e4120cbb04424c93703edbd7b30151a069baf3bcae49c3bd46540b918c",
    "gallery/wallpaper/arches-portrait.svg": "f1def5bf8784834516ae031d934cf6810a0bc220149b72bef3b351e68094e12d",
    "gallery/wallpaper/contours-2.svg": "f9e999c8e753ea318eac4087dca89d2119a3473289216bdc0cde08c952794cb7",
    "gallery/wallpaper/dunes-2.svg": "49ef91a90831427456fd32a2c499725c779e36ddc3ea277b1457d2d400416bd9",
    "gallery/wallpaper/dunes-portrait.svg": "aeb0dec1687bfeea1c3fdd84ec4a111e1d3e02bc11f7513de48cf45667a2f2a3",
    "gallery/wallpaper/fields-2.svg": "36f6588efef3901a60d2b7b778933be1774221c75550b8952cc47e83b1a74b67",
    "gallery/wallpaper/fields-portrait.svg": "28ddfd326cb47c7eaa84931564dcdff63405e5aea5ba3724811371a5ddca041a",
    "gallery/wallpaper/fjord-2.svg": "1c209d6ac198ef91b457c40e1ead02e7f90ee4f66e797040d74d1e1aba2f663c",
    "gallery/wallpaper/flight-2.svg": "b04400a06d00e8bb79ca1b3be4f5aa849ea424d7e0c072aa52458195bd7c8b7e",
    "gallery/wallpaper/forest-2.svg": "fb52646dd2a87bb8bbc5b672e29ea442e19113624cab1d106990473690aed55a",
    "gallery/wallpaper/forest-portrait.svg": "51c4fd7c0b38a2ac5c9e0d3f0958ae720418a3becf0408a0cbb4ab9bb2681b1e",
    "gallery/wallpaper/grove-2.svg": "2c8be72980b580c821891cf741a9ae0e5a123d1652b158885c6e742972742a0f",
    "gallery/wallpaper/grove-portrait.svg": "ace20505e76d94422ebdc8e88349b78a3736c5213a49010f1bb89fcc80cc7148",
    "gallery/wallpaper/hills-2.svg": "93f20da460fd5e0be8c711a4ec45e48ec8b8977f23b72f005bb4a3692893ca6c",
    "gallery/wallpaper/hills-portrait.svg": "1857849c93dbc01c3dc285ffb2fd2051d3fe2390ff6cba20fc0c947a9761403d",
    "gallery/wallpaper/kites-2.svg": "6391d7d8de21a22bf9abb62bcfc4c51657c0af8d468660f695fcabafdd6a6b61",
    "gallery/wallpaper/meadow-2.svg": "7b7ea92a56dbbae7843638833750a149408dcff095ad583c06789804c386dc82",
    "gallery/wallpaper/meadow-portrait.svg": "40c928ab4ff32df1c19e3f80e618b580e60e4ac7919db7ab78948bc7951801eb",
    "gallery/wallpaper/morning-2.svg": "e5314f03dbff910880267f4d7c785054ba6a70241f250c6bfcb2eaeb6992f1da",
    "gallery/wallpaper/morning-portrait.svg": "9b37fa7f8a5e9a0348e7626e38e9c721f3ae0320052482aea3a488d724fcea93",
    "gallery/wallpaper/orbit-2.svg": "0ac6d6a6cc646949f4d947cd1b15193f652942288c6d67c9bf61c4a9720ef302",
    "gallery/wallpaper/orbit-portrait.svg": "5586f19b5b0e2e655fcc7040a4b2af16aaf910af16c0a84a20fc6ddd02d2201b",
    "gallery/wallpaper/ripples-2.svg": "47308a2920d92ddb001da12ed4be5849f79d4a5a22e8ad50bd40e921cdae4a4b",
    "gallery/wallpaper/shore-2.svg": "2761c12bce20bba664c17da167c797205eab1eb0d0629d6f958b6e82e27b5c68",
    "gallery/wallpaper/skyline-2.svg": "e081b189a3829f084dde5669483de20ce6549e3ddd69a8d4969e9f5752da9671",
    "gallery/wallpaper/skyline-portrait.svg": "786da12dd622cece28d8b0a80cfd1aad3b07d1655263a29baf78c62f641f32a0",
    "gallery/wallpaper/sunset-2.svg": "9c36f427b8bff96699c56d2ef9a8bc555157a1a9772f410dcf2c752234fbf835",
    "gallery/wallpaper/sunset-portrait.svg": "f2dcaac92049e2247d7b3c2ef0dfd50485c8f483d5ef847eceb6a697cdaf37da",
}


def check_collection(files):
    # The three aliases retain their old pictures. Nothing else ships a work folder.
    expected = set(CURRENT_INDEX) | {f"gallery/core/core-{name}/look.env"
                                     for name in ("dracula", "everforest-dark", "tokyonight-day")}
    require({p for p in files if p.startswith("gallery/core/")} == expected, "review bundled collection")
    for path, digest in CURRENT_INDEX.items():
        require(files[path]["sha256"] == digest, "review collection index: " + path)


def annotate(files, base, notice, current=False):
    evidence = json.loads(RECORD.read_bytes())
    render = evidence["render"]
    gallery, exhibition = evidence["gallery"], evidence["exhibitions"]
    outputs = {}
    differences = render["differentBySourceSha256"]
    used = set()
    redraw = {}
    generator = "lib/animation.py"
    require(files[generator]["blob"] == base[generator], "review the transition generator")
    if current:
        check_collection(files)
    for path, row in files.items():
        if row["kind"] != "asset":
            continue
        blob = row["blob"]
        if current and path in TOKYO_NOTICES:
            original = palette_comparison(path, row)
            require(subprocess.check_output(["git", "hash-object", "--no-filters", path]).decode().strip() == blob,
                    "review shipped palette: " + path)
            blob = subprocess.check_output(["git", "hash-object", "--stdin"], input=original).decode().strip()
        if not current or path not in CURRENT_INDEX:
            require(base.get(path) == blob or (current and REDRAWN.get(path) == row["sha256"]),
                    "review changed asset: " + path)
        kind = row["originGroup"] = group(path)
        if kind == "transition":
            _, _, piece, name, output = path.split("/")
            palette = f"gallery/theme/{name}.env"
            actual = outputs[path] = differences.get(row["sha256"], row["sha256"])
            row["render"] = dict(generator=generator, generatorSha256=files[generator]["sha256"],
                                 palette=palette, paletteSha256=files[palette]["sha256"],
                                 piece=piece, output=output, sha256=actual, matches=actual == row["sha256"])
            if not row["render"]["matches"]:
                used.add(row["sha256"])
                redraw[path] = row["sha256"]
                row["render"].update(redrawCommit=render["redraw"]["commit"], redrawSha256=redraw[path])
        elif kind == "wallpaper drawing":
            header = Path(path).read_text().splitlines()[0]
            require("(MIT, the repository's license)" in header, "check wallpaper header: " + path)
            row.update(license="MIT", declaration=header, noticeSha256=notice, evidence="file header")
        elif kind == "wallpaper fallback":
            row["sameNameDrawing"] = str(Path(path).with_suffix(".svg"))
        elif kind == "palette":
            row["upstreamClaim"] = Path(path).read_text().splitlines()[0]
        elif kind == "gallery variant":
            key = "themes/" + path.removeprefix("gallery/core/")
            url = GALLERY + gallery["revision"] + "/" + key
            if key in gallery["exact"]:
                blob = gallery["exact"][key]
                require(blob == row["blob"], "changed gallery import: " + path)
                row.update(originGroup="gallery import", upstreamPath=key, upstreamBlob=blob,
                           relatedSource=url, license="MIT", noticeSha256=notice, evidence="gallery-v3")
            elif key in gallery["edits"]:
                edit = gallery["edits"][key]
                data = Path(path).read_bytes()
                original = data.replace(edit["after"].encode(), edit["before"].encode())
                blob = subprocess.check_output(["git", "hash-object", "--stdin"], input=original).decode().strip()
                require(original != data and blob == edit["upstreamBlob"], "review gallery edit: " + path)
                row.update(relatedSource=url, edit=edit, noticeSha256=notice)
        elif kind.startswith("cinematic"):
            key = "works/" + path.removeprefix("gallery/core/")
            if key in exhibition["exact"]:
                require(exhibition["exact"][key] == row["blob"], "changed exhibition: " + path)
                row["exhibitionMatch"] = GALLERY + exhibition["revision"] + "/" + key
    require(used == differences.keys(), "unmatched transition evidence")
    check_render(render, outputs)
    check_render(render["redraw"], redraw)
    return {k: v for k, v in render.items() if k != "differentBySourceSha256"}


def measured(root):
    return {"gallery/animation/" + str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*.gif")}


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: release_assets.py REFERENCE_DIRECTORY REDRAW_DIRECTORY")
    record = json.loads(RECORD.read_bytes())["render"]
    primary, alternate = map(measured, map(Path, sys.argv[1:]))
    check_render(record, primary)
    check_render(record["redraw"], alternate)
    shipped = measured(Path("gallery/animation"))
    require(primary | alternate == shipped, "renders differ from the shipped transitions")
    require(set(alternate) == {k for k in primary if primary[k] != shipped[k]}, "unexpected redraw set")
    print("matched", len(primary) - len(alternate), "reference renders and", len(alternate), "flight redraws")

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
            require(base.get(path) == blob, "review changed asset: " + path)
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

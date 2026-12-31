"""Independently check staged release evidence, including the contents of both tar files."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_inventory as release
import release_rights
import release_legacy as legacy

SCHEMAS = {
    "bom-1.5.schema.json": "067f7824b08653839ea050ae9e09ca48375eadc2652b0e2a299476e7db90335b",
    "jsf-0.82.schema.json": "8bae002c25e723db7ee1f26afde680ae1a2b1a8f6b4b4b0fd65dc3becb090aae",
    "spdx.schema.json": "4f6e2b05c05d26a4f2dc5879fbc2fca94b0a28db46289d0c51345621b71cfbfc",
}


def validator(folder):
    from jsonschema import Draft7Validator
    from referencing import Registry, Resource
    schemas = []
    for file, expected in SCHEMAS.items():
        data = (folder / file).read_bytes()
        release.require(release.sha(data) == expected, "schema digest: " + file)
        schemas.append(json.loads(data))
    registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas)
    return Draft7Validator(schemas[0], registry=registry)


def load(name):
    return json.loads((args.evidence / ("spark-shell-" + name + ".json")).read_text())


def contents(file):
    result = {}
    with tarfile.open(args.evidence / file) as archive:
        for item in archive:
            if item.isdir():
                continue
            release.require(item.isfile() and item.name not in result, item.name)
            result[item.name] = hashlib.file_digest(archive.extractfile(item), "sha256").hexdigest()
    return result


class Release(unittest.TestCase):
    def test_six_exact_reviews(self):
        review = release.release_review
        rights, manifest = load("rights"), load("manifest")
        heads = {"tree": release.run("git", "rev-parse", "HEAD^{tree}"), "history": "reference only"}
        inputs, products = manifest["inputs"], dict(manifest["products"])
        products.pop(review.RIGHTS)
        obj = "1" * 64
        if rights["commit"] in release_rights.HISTORICAL or not rights["publisherChecks"] or not rights["materials"]:
            with self.assertRaises(ValueError):
                review.statement(rights, inputs, products, "v9000.1", heads, obj, False)
            return
        if "source" in manifest:
            self.assertEqual(rights["pending"], [])
            review.check(args.artifacts, args.evidence, manifest["source"]["tag"],
                         release.signed_source(manifest["source"]["tag"]) | {
                             "guard_object": manifest["source"]["guard_object"]}, final=True)
        else:
            self.assertEqual(rights["pending"], sorted(review.REVIEWS))
        # Compare the two unsigned projections only. Neither clears a hold.
        version = "v9000.1"
        basis = dict(rights, pending=sorted(review.REVIEWS))
        before = review.statement(basis, inputs, products, version, heads, obj, False)
        records = json.loads(before)["reviews"]
        self.assertEqual(set(records), set(review.REVIEWS))
        self.assertEqual(len(set(records.values())), 6)
        actual = {p: dict(row, firstRelease=row["firstRelease"] or version) for p, row in basis["files"].items()}
        after = dict(basis, files=actual)
        self.assertEqual(review.statement(after, inputs, products, version, heads, obj, True), before)
        incomplete = dict(actual)
        incomplete["NOTICE"] = dict(incomplete["NOTICE"], firstRelease=None)
        with self.assertRaises(ValueError):
            review.statement(dict(after, files=incomplete), inputs, products, version, heads, obj, True)
        for changed in (dict(basis, pending=[]), dict(basis, pending=basis["pending"] + ["hold"]),
                        dict(basis, source=release.LEGACY), dict(basis, publisherChecks={}),
                        dict(basis, materials={}), dict(basis, builds={}), dict(basis, approved=True)):
            with self.assertRaises(ValueError):
                review.statement(changed, inputs, products, version, heads, obj, False)
        for item in review.REVIEWS:
            missing = [label for label in basis["pending"] if label != item]
            with self.assertRaises(ValueError):
                review.statement(dict(basis, pending=missing), inputs, products, version, heads, obj, False)
        for group in (inputs, products):
            for name in list(group):
                original = group.pop(name)
                with self.assertRaises(ValueError):
                    review.statement(basis, inputs, products, version, heads, obj, False)
                group[name] = original
        for key in ("registry", "downloads", "transitionRenders"):
            with self.assertRaises(ValueError):
                review.statement(dict(basis, **{key: {}}), inputs, products, version, heads, obj, False)
        for altered in (("v9000.2", heads, obj), (version, dict(heads, history="other"), obj),
                        (version, heads, "0" * 64)):
            self.assertNotEqual(review.statement(basis, inputs, products, *altered, False), before)

    def test_manifest_and_source_match_checkout(self):
        manifest = load("manifest")
        rights = load("rights")
        head = release.run("git", "rev-parse", "HEAD")
        self.assertEqual(manifest["commit"], head)
        self.assertEqual(rights["commit"], head)
        repo = "spark-shell" if head in release_rights.HISTORICAL else "sks"
        self.assertEqual(rights["source"], "https://github.com/forgewright-ai/" + repo + "/tree/" + head)
        self.assertEqual(manifest["inputs"], release.check_inputs(args.artifacts, args.published))
        self.assertEqual(manifest["products"], {p.name: release.digest(p) for p in args.evidence.iterdir()
                                               if p.name != "spark-shell-manifest.json"})
        source = contents(release.SOURCE)
        self.assertEqual(source, {n: release.sha(Path(n).read_bytes()) for n in release.run("git", "ls-files").splitlines()})
        self.assertEqual(source, {k: v["sha256"] for k, v in rights["files"].items()})
        self.assertEqual(rights["project"], release.terms())
        self.assertEqual(rights["downloads"], release.downloads())
        self.assertEqual(rights["distroManaged"], release.packages())
        self.assertEqual("External license: VOICE_REWRITE" in rights["pending"], rights["commit"] in release_rights.HISTORICAL)
        self.assertEqual(rights["downloads"]["VOICE_REWRITE"]["license"], "NOASSERTION")

    def test_account_seed_terms(self):
        historic_git = release_rights.historical_reader()
        rights = load("rights")
        name = "template/usr/local/lib/spark-shell/accounts"
        row = rights["files"][name]
        if rights["commit"] in release_rights.HISTORICAL:
            self.assertNotIn("inheritedBlob", row)
            return
        self.assertEqual(row["license"], "AGPL-3.0-only")
        self.assertEqual(row["inheritedLicense"], "MIT")
        self.assertEqual(row["noticeSha256"], release.sha(Path("LICENSES/MIT.txt").read_bytes()))
        prior = historic_git("rev-parse", "v0.246:" + name)
        self.assertEqual(row["inheritedBlob"], prior)
        self.assertEqual(row["sha256"], release.sha(Path(name).read_bytes()))
        nodes = {n["bom-ref"]: n for n in load("installer.cdx")["components"]}
        self.assertEqual(nodes["file/" + name]["licenses"], [{"expression": row["license"]}])
        for changed, base in ((dict(row, sha256="0" * 64), prior), (dict(row), "0" * 40)):
            with self.assertRaisesRegex(ValueError, "review account seed"):
                release_rights.account_seed(changed, base)

    def test_ci_fixture_scope(self):
        historic_git = release_rights.historical_reader()
        rights = load("rights")
        name = ".github/workflows/ci.yml"
        row = rights["files"][name]
        if rights["commit"] in release_rights.HISTORICAL:
            self.assertNotIn("inheritedBlob", row)
            return
        prior = historic_git("rev-parse", "v0.246:" + name)
        self.assertEqual(row["inheritedBlob"], prior)
        self.assertEqual(row["inheritedLicense"], "MIT")
        self.assertEqual(row["noticeSha256"], release.sha(Path("LICENSES/MIT.txt").read_bytes()))
        self.assertEqual(row["license"], "AGPL-3.0-only")
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "ci.yml"
            old.write_bytes(legacy.raw(legacy.ARCHIVE, "show", "v0.246:" + name))
            self.assertEqual(release.run("git", "hash-object", str(old)), prior)
            diff = subprocess.run(["git", "diff", "--no-index", "--no-ext-diff", "--numstat", "--",
                                   str(old), name], stdout=subprocess.PIPE, text=True)
            self.assertEqual(diff.returncode, 1)
            self.assertEqual(len(diff.stdout.splitlines()), 1)
            self.assertEqual(diff.stdout.split()[:2], ["112", "174"])
        for changed, base in ((dict(row, sha256="0" * 64), prior), (dict(row), "0" * 40)):
            with self.assertRaisesRegex(ValueError, "review CI fixture preparation"):
                release_rights.ci_prep(changed, base)

        for path in (".githooks/pre-commit", ".githooks/pre-push", "test/gate.sh"):
            item = rights["files"][path]
            base = historic_git("rev-parse", "v0.246:" + path)
            self.assertEqual((item["inheritedBlob"], item["inheritedLicense"]), (base, "MIT"))
            self.assertEqual((item["license"], item["noticeSha256"]), ("AGPL-3.0-only", release_rights.MIT))
            self.assertEqual(item["sha256"], release.sha(Path(path).read_bytes()))
            with self.assertRaisesRegex(ValueError, "gate changes"):
                release_rights.ci_prep(dict(item, sha256="0" * 64), base, path)

    def test_voice_exports(self):
        rights = load("rights")
        nodes = load("installer.cdx")["components"]
        for group, count, publisher, term in (
                ("VOICE_MODEL", 1, "k2-fsa/sherpa-onnx", "NGC"),
                ("VOICE_REWRITE", 4, "csukuangfj2", "NVIDIA Open Model License")):
            voice = rights["downloads"][group]
            self.assertEqual(voice["publisher"], publisher)
            self.assertIn(term, voice["upstream"]["terms"])
            self.assertEqual(voice["license"], "NOASSERTION")
            self.assertEqual(voice["redistribution"], "unresolved")
            historical = rights["commit"] in release_rights.HISTORICAL
            self.assertEqual("External license: " + group in rights["pending"], historical)
            if not historical:
                self.assertEqual(voice["acquisition"], "local-only")
                self.assertEqual(voice["installerSha256"], rights["files"]["src/voice.sh"]["sha256"])
            exports = [n for n in nodes if n["bom-ref"].startswith("download/" + group + "/")]
            self.assertEqual(len(exports), count)
            for n in exports:
                self.assertNotIn("licenses", n)
                self.assertEqual(n["scope"], "optional" if historical else "excluded")
                self.assertEqual("distribution" in {r["type"] for r in n["externalReferences"]}, historical)
                self.assertEqual(n["publisher"], publisher)
                self.assertIn(voice["upstream"]["source"], {r["url"] for r in n["externalReferences"]})
            changed = [dict(row) for row in voice["files"]]
            changed[0]["sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "voice export"):
                release_rights.voice_origin(group, changed)
        historical = rights["commit"] in release_rights.HISTORICAL
        self.assertEqual("VOICE_NOTICE" in rights["downloads"], not historical)
        runtimes = [n for n in nodes if n["bom-ref"].startswith("download/VOICE_RUNTIME/")]
        self.assertEqual(len(runtimes), 1)
        runtime, = runtimes
        self.assertNotIn("licenses", runtime)
        self.assertEqual(runtime["scope"], "optional" if historical else "excluded")
        self.assertEqual("distribution" in {r["type"] for r in runtime["externalReferences"]}, historical)
        if not historical:
            for group in ("SEMANTIC", "VOICE_PUNCT"):
                row = rights["downloads"][group]
                self.assertEqual(row["acquisition"], "publisher-direct")
                self.assertEqual(row["redistribution"], "not bundled")
                self.assertEqual(row["cardDeclaration"], "Apache-2.0")
            credits = Path("CREDITS.md").read_text()
            self.assertNotIn("CC-BY-4.0", credits)
            for voice in ("FastConformer", "Parakeet", "NVIDIA Open Model License", "NGC"):
                self.assertIn(voice, credits)

    def test_asset_origins(self):
        historic_git = release_rights.historical_reader()
        from collections import Counter
        import release_assets
        files = load("rights")["files"]
        assets = {p: r for p, r in files.items() if r["kind"] == "asset"}
        historical = load("rights")["commit"] in release_rights.HISTORICAL
        groups = {"transition": 384, "wallpaper drawing": 54, "wallpaper fallback": 18, "boot": 17,
                  "mark": 12, "chime": 1, "palette": 16, "pairing": 6, "local setting": 6}
        if historical:
            groups.update({"local setting": 36, "cinematic media": 35, "cinematic setting": 15,
                           "gallery import": 5, "gallery variant": 5})
        self.assertEqual(Counter(r["originGroup"] for r in assets.values()), groups)
        inherited = set() if historical else {"asset/boot/draw.py"}
        self.assertEqual(Counter(r["license"] for r in assets.values()),
                         {"MIT": 87, "Apache-2.0": 2, "LicenseRef-Forgewright-Identity": 12,
                          "CC-BY-SA-4.0": 394, "AGPL-3.0-only": 19}
                         if inherited else {"MIT": 59, "NOASSERTION": 545})
        for path in inherited:
            row = assets[path]
            self.assertEqual(row["license"], "MIT")
            self.assertEqual(row["blob"], historic_git("rev-parse", "v0.246:" + path))
            self.assertEqual(row["evidence"], "v0.246 project code" if path.endswith(".py") else "v0.246 CREDITS.md")
        self.assertEqual(sum("exhibitionMatch" in r for r in assets.values()), 42 if historical else 0)
        for p, r in assets.items():
            if r["license"] == "MIT" and r["originGroup"] != "palette":
                self.assertEqual(r["noticeSha256"], release_rights.MIT)
                if p in inherited:
                    self.assertEqual(r["priorTree"], "v0.246")
                elif p.endswith(".svg"):
                    self.assertIn("(MIT,", r["declaration"])
                elif r["originGroup"] == "wallpaper fallback":
                    drawing = files[str(Path(p).with_suffix(".svg"))]
                    self.assertEqual(drawing["license"], "MIT")
                    self.assertEqual(r["drawingSha256"], drawing["sha256"])
                    self.assertEqual(r["evidence"], "byte-exact MIT drawing render")
                else:
                    self.assertEqual(r["blob"], r["upstreamBlob"])
        transitions = {p: r for p, r in assets.items() if r["originGroup"] == "transition"}
        self.assertEqual(len(transitions), 384)
        for name, row in transitions.items():
            render = row["render"]
            self.assertEqual(row["license"], "CC-BY-SA-4.0" if inherited else "NOASSERTION")
            self.assertEqual(render["generatorSha256"], files["lib/animation.py"]["sha256"])
            self.assertEqual(render["paletteSha256"], files[render["palette"]]["sha256"])
            different = "/flight/" in name and name.split("/")[3] in {
                "everforest-light", "tokyonight-day", "solarized-light", "selenized-dark", "selenized-light"}
            self.assertEqual(render["matches"], not different)
            self.assertEqual(render["sha256"] == row["sha256"], not different)
            if different:
                rev = render["redrawCommit"]
                self.assertEqual(historic_git("rev-parse", rev + ":" + name), row["blob"])
        self.assertEqual("Unresolved file terms: asset" in load("rights")["pending"], historical)
        results = {p: r["render"]["sha256"] for p, r in transitions.items()}
        record = load("rights")["transitionRenders"]
        release_assets.check_render(record, results)
        results.popitem()
        with self.assertRaisesRegex(ValueError, "transition renders"):
            release_assets.check_render(record, results)

    def test_declared_parts(self):
        historic_git = release_rights.historical_reader()
        rights = load("rights")
        rows = rights["files"]
        if rights["commit"] in release_rights.HISTORICAL:
            self.assertFalse(any("proseLicense" in row or "scopeSha256" in row for row in rows.values()))
            return
        nodes = {n["bom-ref"]: n for n in load("installer.cdx")["components"]}
        expected = {"README.md": "MIT AND AGPL-3.0-only AND CC-BY-SA-4.0",
                    "test/release_inventory.md": "AGPL-3.0-only AND CC-BY-SA-4.0",
                    "AGENTS.md": "AGPL-3.0-only AND CC-BY-SA-4.0",
                    "CREDITS.md": "MIT AND CC-BY-SA-4.0", "CHANGELOG.md": "MIT AND CC-BY-SA-4.0",
                    **dict.fromkeys(release_rights.GUIDES, "MIT AND AGPL-3.0-only AND CC-BY-SA-4.0")}
        self.assertEqual({p: r["license"] for p, r in rows.items() if r["kind"] == "documentation"}, expected)
        self.assertNotIn("Unresolved file terms: documentation", rights["pending"])
        for p, row in rows.items():
            if p in expected:
                self.assertEqual(row["proseLicense"], "CC-BY-SA-4.0")
                self.assertEqual(row["noticeSha256"], release_rights.BY_SA)
            elif row["kind"] == "asset":
                if row["originGroup"] == "mark":
                    self.assertEqual(row["license"], "LicenseRef-Forgewright-Identity")
                    self.assertEqual(row["noticeSha256"], release_rights.NOTICE)
                    self.assertEqual(row["notice"], "NOTICE")
                    self.assertEqual(row["priorTree"], "v0.246")
                    self.assertEqual(row["blob"], historic_git("rev-parse", "v0.246:" + p))
                if row["originGroup"] == "cinematic media" or "edit" in row:
                    self.assertEqual(row["license"], release.UNKNOWN)
                if row["license"] in ("AGPL-3.0-only", "CC-BY-SA-4.0"):
                    creative = p.endswith((".gif", ".wav", ".png"))
                    self.assertEqual(row["license"], "CC-BY-SA-4.0" if creative else "AGPL-3.0-only")
                    self.assertEqual(row["noticeSha256"], release_rights.BY_SA if creative else release_rights.AGPL)
                    self.assertEqual(row["inheritedNoticeSha256"], release_rights.MIT)
            # the entry is the inventory's subject, no file in it
            if p != "spark-shell" and (p in expected or "scopeSha256" in row):
                self.assertEqual(nodes["file/" + p]["licenses"], [{"expression": row["license"]}])
        import release_assets
        for field in ("png", "svg"):
            path = f"gallery/wallpaper/arches.{field}"
            draft = {**rows, path: {**rows[path], "sha256": "0" * 64}}
            with self.assertRaisesRegex(ValueError, "review wallpaper render pairs"):
                release_assets.fallback_evidence(draft, release_rights.MIT)
        for changed in ("asset/chime.wav", "gallery/family/gruvbox.json"):
            draft = {p: {**r, "license": release.UNKNOWN} if "scopeSha256" in r else r for p, r in rows.items()}
            draft[changed]["sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "review declared files"):
                release_rights.declared_parts(draft)

    def test_flight_redraw(self):
        import release_assets
        rights = load("rights")
        records = rights["transitionRenders"]
        self.assertEqual(records["flags"], "-O2 -mfma -ffp-contract=off")
        self.assertEqual(records["redraw"]["flags"], "-O2 -mfma -ffp-contract=fast")
        primary, alternate = {}, {}
        for path, row in rights["files"].items():
            if row.get("originGroup") != "transition":
                continue
            render = row["render"]
            primary[path] = render["sha256"]
            if not render["matches"]:
                alternate[path] = render["redrawSha256"]
            self.assertEqual(alternate.get(path, primary[path]), row["sha256"])
        self.assertEqual(len(alternate), 20)
        release_assets.check_render(records["redraw"], alternate)
        one = next(iter(alternate))
        alternate[one] = primary[one]
        with self.assertRaisesRegex(ValueError, "transition renders"):
            release_assets.check_render(records["redraw"], alternate)

    def test_origin_history(self):
        historic_git = release_rights.historical_reader()
        with patch.object(release_rights, "run", return_value="true"):
            with self.assertRaisesRegex(ValueError, "shallow"):
                release_rights.release_history()
        with patch.object(release_rights, "release_rows", return_value=["v0.244 " + release_rights.BASE]):
            with self.assertRaisesRegex(ValueError, "incomplete release tags"):
                release_rights.release_history()
        path = str(Path("gallery/core") / "nightswim/nightswim.png")
        rights = load("rights")
        if rights["commit"] not in release_rights.HISTORICAL:
            self.assertNotIn(path, rights["files"])
            self.assertEqual(historic_git("rev-parse", "v0.163:" + path),
                             historic_git("rev-parse", "a4450ead759f6635748f5dfb9f5b75694d4cbf1e:" + path))
            self.assertEqual(historic_git("rev-parse", "v0.246:" + path),
                             historic_git("rev-parse", "v0.163:" + path))
            return
        art = rights["files"][path]
        self.assertEqual(art["firstRelease"], "v0.163")
        self.assertEqual(art["firstCommit"], "a4450ead759f6635748f5dfb9f5b75694d4cbf1e")
        self.assertEqual(art["sha256"], "ecb4a854c70e08cde047f658e7e403fbffffc91204e9cea78582cbea22ff2780")

    def test_distribution_boundary(self):
        import release_assets
        rights = load("rights")
        if rights["commit"] in release_rights.HISTORICAL:
            self.assertEqual(len([p for p in rights["files"] if p.startswith("gallery/core/")]), 96)
            return
        files = rights["files"]
        release_assets.check_collection(files)
        for name in release_assets.CURRENT_INDEX:
            with self.assertRaisesRegex(ValueError, "collection index"):
                release_assets.check_collection({**files, name: {"sha256": "0" * 64}})
        with self.assertRaisesRegex(ValueError, "bundled collection"):
            release_assets.check_collection({**files, str(Path("gallery/core") / "unreviewed/look.env"): {}})
        section = json.loads(Path("gallery/core/curation.json").read_text())
        self.assertEqual([(s["id"], len(s["works"])) for s in section["sections"]],
                         [("chromatic-nocturnes", 8), ("light-color-studies", 8)])
        self.assertEqual(section["exhibitions"], [])
        labels = [line.split("\t")[0] for line in Path("gallery/core/themes.tsv").read_text().splitlines()]
        self.assertEqual(len(set(labels)), 16)
        self.assertEqual(sorted(labels), sorted(w for s in section["sections"] for w in s["works"]))

    def test_released_origins(self):
        files = load("rights")["files"]
        boot = files["asset/boot/draw.py"]
        self.assertEqual(boot["firstRelease"], "v0.240")
        self.assertEqual(boot["firstCommit"], "08f293bd24466a5c35ad8775a6013294cb13cd29")
        # A later branch merge cannot have introduced a file already in a release.
        origins = {}
        for row in files.values():
            if row["firstRelease"]:
                origins.setdefault(row["firstRelease"], set()).add(row["firstCommit"])
        archive = release_rights.historical_reader()
        for tag, commits in origins.items():
            read = archive if legacy.number(tag) <= legacy.number(legacy.LAST) else release_rights.local_git
            history = read("rev-list", tag).splitlines()
            self.assertFalse(commits.difference(history), tag)

    def test_identity_exception(self):
        import release_assets
        rows = load("rights")["files"]
        if load("rights")["commit"] in release_rights.HISTORICAL:
            self.assertFalse(any(r["license"] == "LicenseRef-Forgewright-Identity" for r in rows.values()))
            return
        marks = {p: r["blob"] for p, r in rows.items() if r.get("originGroup") == "mark"}
        self.assertEqual(len(marks), 12)
        self.assertIn("LicenseRef-Forgewright-Identity", Path("NOTICE").read_text())
        for p in marks:
            bad = {**rows, p: {**rows[p], "sha256": "0" * 64}}
            with self.assertRaisesRegex(ValueError, "identity files"):
                release_assets.identity_evidence(bad, marks, release_rights.NOTICE)
        with self.assertRaisesRegex(ValueError, "identity history"):
            release_assets.identity_evidence(rows, {}, release_rights.NOTICE)
        with self.assertRaisesRegex(ValueError, "identity notice"):
            release_assets.identity_evidence(rows, marks, "0" * 64)

    def test_palette_comparisons(self):
        rights = load("rights")
        if rights["commit"] in release_rights.HISTORICAL:
            self.assertFalse(any("comparisonProject" in r for r in rights["files"].values()))
            return
        import release_assets
        files = rights["files"]
        rows = {p: r for p, r in files.items() if "comparisonProject" in r}
        self.assertEqual(len(rows), 16)
        self.assertEqual(len({r["comparisonProject"] for r in rows.values()}), 10)
        nodes = {n["bom-ref"]: n for n in load("installer.cdx")["components"]}
        for path, row in rows.items():
            expected = "Apache-2.0" if path in {"gallery/theme/tokyonight-day.env", "gallery/theme/tokyonight-night.env"} else "MIT"
            self.assertEqual(row["license"], expected)
            self.assertEqual(row["upstreamDeclaration"], expected)
            self.assertTrue(Path(path).read_text().splitlines()[0].endswith(" (" + expected + ")"))
            self.assertEqual(nodes["file/" + path]["licenses"], [{"expression": expected}])
            if expected == "Apache-2.0":
                data = Path(path).read_bytes()
                header, line, body = data.split(b"\n", 2)
                original = header + b"\n" + body
                self.assertEqual(line.decode(), row["changeNotice"])
                self.assertEqual(release.sha(original), row["comparisonSha256"])
                self.assertEqual(release.sha(data), row["sha256"])
                read = Path.read_bytes
                for bad in (original, data.replace(line, line + b"\n" + line), data.replace(line, line + b" "),
                            data.replace(b"THEME_BG=", b"THEME_BX="), data.replace(header, header + b" ")):
                    draft = {**files, path: {**row, "sha256": release.sha(bad)}}
                    with patch.object(Path, "read_bytes", lambda p: bad if str(p) == path else read(p)):
                        with self.assertRaisesRegex(ValueError, "palette (change notice|values)"):
                            release_assets.palette_evidence(draft)
            self.assertEqual(row["noticeKind"] == "declaration", row["comparisonProject"] == "gruvbox")
            if row["notice"] in files:
                self.assertEqual(files[row["notice"]]["sha256"], row["noticeSha256"])
            elif rights["materials"]:
                self.assertEqual(rights["materials"][row["notice"]], row["noticeSha256"])
        for name in ("nord", "solarized"):
            path = "LICENSES/palettes/" + name + ".txt"
            digest = next(row["noticeSha256"] for row in rows.values() if row["comparisonProject"] == name)
            self.assertEqual(files[path]["sha256"], digest)
            self.assertEqual(release.sha(Path(path).read_bytes()), digest)
            with self.assertRaisesRegex(ValueError, "review palette notice"):
                release_assets.palette_evidence({p: r for p, r in files.items() if p != path})
            with self.assertRaisesRegex(ValueError, "review palette notice"):
                release_assets.palette_evidence({**files, path: dict(files[path], sha256="0" * 64)})
        changed = next(iter(rows))
        with self.assertRaisesRegex(ValueError, "palette declaration"):
            release_assets.palette_evidence({**files, changed: {**files[changed], "upstreamClaim": "(MIT)"}})
        with self.assertRaisesRegex(ValueError, "palette file set"):
            release_assets.palette_evidence({p: r for p, r in files.items() if p != changed})
        files[changed]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "palette values"):
            release_assets.palette_evidence(files)

    def test_notices_and_matching_crate_sources(self):
        rights = load("rights")
        expected = {name: row["sha256"] for name, row in rights["files"].items()
                    if row["kind"] == "notice" or name == "CREDITS.md"}
        builds = rights["builds"].values()
        crates = {k for b in builds for k, v in b["crates"].items() if v["distribution"] == "registry"}
        resolution = set(rights["resolutionOnly"])
        self.assertEqual(resolution, {k for b in builds for k in b["resolutionOnly"]} - crates)
        self.assertTrue({"serde@1.0.228", "approx@0.5.1", "windows-link@0.2.1"} <= resolution)
        self.assertEqual(crates | resolution, set(rights["registry"]))
        self.assertFalse(crates & resolution)
        expected.update(rights["materials"])
        if rights["materials"]:
            for name, (_, digest) in release.release_materials.INPUTS.items():
                prefix = "notices/onnxruntime/" if name == "ThirdPartyNotices.txt" else "sources/"
                self.assertEqual(expected[prefix + name], digest)
            self.assertIn("notices/rust/COPYRIGHT-library.html", expected)
            self.assertIn("notices/debian/usr/share/doc/libc6-dev/copyright", expected)
            if rights["commit"] not in release_rights.HISTORICAL:
                root = Path(release.run("rustc", "--print", "sysroot", cwd="component/dialog"))
                docs = root / "share/doc/rust"
                rust = {name: value for name, value in expected.items() if name.startswith("notices/rust/")}
                self.assertEqual(rust, {"notices/rust/" + str(path.relative_to(docs)): release.sha(path.read_bytes())
                                        for path in [docs / "COPYRIGHT-library.html", *(docs / "licenses").glob("*.txt")]})
                self.assertEqual(rights["nativeInputs"]["packages"], release.release_materials.PACKAGES)
                sets = rights["nativeInputs"]["localDeclarations"]
                self.assertEqual((len(sets), sum(map(len, sets.values())), len(set().union(*sets.values()))), (6, 12, 9))
                for name in release.release_materials.COMMON:
                    self.assertIn("notices/debian/" + name, expected)
                for name in ("GCC-exception-3.1", "LLVM-exception", "Unicode-3.0"):
                    self.assertIn("notices/rust/licenses/" + name + ".txt", expected)
        else:
            self.assertTrue(any("--materials" in reason for reason in rights["pending"]))
        archive = "spark-shell-notices-and-crates.tar"
        with tarfile.open(args.evidence / archive) as bundle:
            for k, row in rights["registry"].items():
                self.assertTrue(row["notices"], k)
                prefix = "vendor/" + k.replace("@", "-") + "/"
                index = prefix + ".cargo-checksum.json"
                expected[index] = row["vendorIndex"]
                data = json.load(bundle.extractfile(index))
                self.assertEqual(data["package"], row["sha256"])
                expected.update({prefix + n: h for n, h in data["files"].items()})
                for name, digest in row["notices"].items():
                    expected["notices/" + name] = digest
        self.assertFalse(any(p.endswith((".dll", ".a")) for p in expected))
        self.assertEqual(contents(archive), expected)

    def test_installer_relationships(self):
        installer = load("installer.cdx")
        rows = {n["bom-ref"]: n for n in installer["components"]}
        links = {n["ref"]: n["dependsOn"] for n in installer["dependencies"]}
        aggregate = {n["ref"]: n["dependsOn"] for n in load("release.cdx")["dependencies"]}
        for part in release.BINARIES:
            ref = "native/" + part
            self.assertIn(ref, links["installer"])
            self.assertEqual(set(links[ref]), {"file/allowed-signers", f"file/component/{part}/{part}.env"})
            root = load(part + ".cdx")["metadata"]["component"]
            self.assertEqual(rows[ref]["hashes"], root["hashes"])
            self.assertIn(part + "/" + root["bom-ref"], aggregate["installer/" + ref])
        for group, floor in (("GALLERY", 3), ("EXHIBITION", 1)):
            download = load("rights")["downloads"][group]
            self.assertEqual(download["minimum"], floor)
            self.assertEqual(download["signedTags"], group.lower() + "-v*")
            self.assertTrue(any(k.startswith("download/" + group + "/") for k in rows))

    def test_schema_closure_and_binary_identity(self):
        check = validator(args.schemas)
        aggregate = load("release.cdx")
        refs = {x["bom-ref"]: x for x in aggregate["components"]}
        check.validate(json.loads((args.artifacts / release.DIALOG).read_text()))
        release.check_dialog(args.artifacts / release.DIALOG, load("dialog.cdx"))
        for name in [*release.BINARIES, "installer", "release"]:
            doc = load(name + ".cdx")
            check.validate(doc)
            root = doc["metadata"]["component"]
            self.assertEqual(root["licenses"], [dict(expression=release.terms())])
            nodes = [root, *doc["components"]]
            for node in nodes:
                if node["name"].startswith("spark-"):
                    self.assertNotIn("purl", node)
                if "purl" in node:
                    self.assertEqual(node["purl"], "pkg:cargo/" + node["name"] + "@" + node["version"])
            ids = {x["bom-ref"] for x in nodes}
            self.assertEqual(len(ids), len(nodes))
            links = {x["ref"]: x["dependsOn"] for x in doc["dependencies"]}
            self.assertEqual(set(links), ids)
            reached = set()
            queue = [root["bom-ref"]]
            while queue:
                ref = queue.pop()
                if ref not in reached:
                    reached.add(ref)
                    queue.extend(links[ref])
            self.assertEqual(reached, ids)
            if name != "release":
                for node in nodes:
                    ref = name + "/" + node["bom-ref"]
                    self.assertEqual(refs[ref], {**node, "bom-ref": ref})
            if name in release.BINARIES:
                binary = args.artifacts / release.filename(name)
                self.assertEqual(root["hashes"], [dict(alg="SHA-256", content=release.sha(binary.read_bytes()))])
                manifest = load("rights")["builds"][name]
                self.assertEqual(set(manifest["crates"]), {k for k in ids if "@" in k})
                self.assertEqual(bool(manifest["needed"]), name != "guard")
        self.assertEqual(refs["migration"]["type"], "file")
        self.assertEqual(refs["source"]["hashes"][0]["content"], release.digest(args.evidence / release.SOURCE)["sha256"])

    def test_external_archive_members(self):
        if not args.archives and not args.publishers:
            self.skipTest("supply --publishers for current inputs or --archives for all historical archives")
        rights = load("rights")
        if args.publishers:
            proof = rights["publisherChecks"]
            self.assertEqual(set(proof), {"VOICE_NOTICE", "VOICE_PUNCT", "VOICE_RUNTIME", "GALLERY", "EXHIBITION", "NEON"})
            self.assertEqual(proof["GALLERY"]["noticeSha256"], release_rights.MIT)
            self.assertEqual(proof["EXHIBITION"]["availableTags"], [])
            self.assertEqual(proof["VOICE_PUNCT"]["installedSource"]["declaration"], "Apache-2.0")
            for name in ("GALLERY", "EXHIBITION", "VOICE_PUNCT", "VOICE_NOTICE"):
                self.assertNotIn("External license: " + name, rights["pending"])
            self.assertEqual(rights["downloads"]["VOICE_RUNTIME"]["license"], release.UNKNOWN)
            self.assertEqual(rights["downloads"]["VOICE_RUNTIME"]["installerSha256"], rights["files"]["src/voice.sh"]["sha256"])
            self.assertEqual(proof["VOICE_RUNTIME"]["distribution"], "reference only")
            self.assertNotIn("External license: VOICE_RUNTIME", rights["pending"])
            self.assertEqual(proof["VOICE_NOTICE"]["sha256"], rights["materials"]["notices/onnxruntime/ThirdPartyNotices.txt"])
            runtime = proof["VOICE_RUNTIME"]["references"]
            self.assertEqual(runtime["sherpaRevision"], "af2d8d81dbfa61c4cea4c568da78f3982edca005")
            self.assertEqual(runtime["onnxRevision"], "33ca9628233dc8f002435e868d4c2e9f82766ca1")
            self.assertEqual(runtime["sherpaLicenseSha256"], rights["files"]["LICENSES/sherpa-onnx.txt"]["sha256"])
            self.assertEqual(runtime["onnxLicenseSha256"], rights["files"]["LICENSES/onnxruntime.txt"]["sha256"])
            self.assertEqual(runtime["onnxAdditionalSha256"], proof["VOICE_NOTICE"]["sha256"])
            self.assertEqual(rights["downloads"]["VOICE_RUNTIME"]["acquisition"], "local-only")
            self.assertEqual(rights["downloads"]["VOICE_RUNTIME"]["redistribution"], "not bundled")
        checked = set()
        for group, row in rights["downloads"].items():
            if "installed" not in row:
                continue
            record, = row["files"]
            if args.publishers and group == "VOICE_MODEL" and row.get("acquisition") == "local-only":
                self.assertEqual(group, "VOICE_MODEL")
                self.assertNotIn(group, proof)
                continue
            checked.add(group)
            path = (args.publishers or args.archives) / Path(record["url"]).name
            self.assertEqual(release.sha(path.read_bytes()), record["sha256"])
            if group == "NEON":
                with zipfile.ZipFile(path) as fonts:
                    found = {n: release.sha(fonts.read(n)) for n in fonts.namelist() if n in row["installed"]}
            else:
                found = {}
                with tarfile.open(path, "r|bz2") as bundle:
                    for item in bundle:
                        name = Path(item.name).name
                        if item.isfile() and name in row["installed"]:
                            self.assertNotIn(name, found)
                            found[name] = release.sha(bundle.extractfile(item).read())
            self.assertEqual(row["installed"], found)
            if args.publishers:
                self.assertEqual(proof[group]["installed"], found)
                self.assertEqual(proof[group]["archiveSha256"], record["sha256"])
        self.assertEqual(checked, {"NEON", "VOICE_PUNCT", "VOICE_RUNTIME"} | (set() if args.publishers else {"VOICE_MODEL"}))

    def test_reject_drift(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "inputs"
            shutil.copytree(args.artifacts, path)
            for file in (release.filename("ear"), release.filename("guard") + ".sha256", release.MUSL, "get"):
                (path / file).write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    release.check_inputs(path, None)
                shutil.copyfile(args.artifacts / file, path / file)
            dialog = json.loads((path / release.DIALOG).read_text())
            local = next(p for p in dialog["components"] if p["name"] == "spark-theme")
            local["purl"] = "pkg:cargo/spark-theme@" + local["version"]
            release.write(path / release.DIALOG, dialog)
            with self.assertRaisesRegex(ValueError, "package identity"):
                release.check_dialog(path / release.DIALOG, load("dialog.cdx"))
            dialog = json.loads((args.artifacts / release.DIALOG).read_text())
            dialog["components"].pop()
            release.write(path / release.DIALOG, dialog)
            with self.assertRaises(ValueError):
                release.check_dialog(path / release.DIALOG, load("dialog.cdx"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("artifacts", "evidence", "schemas"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--published", type=Path)
    check = parser.add_mutually_exclusive_group()
    check.add_argument("--archives", type=Path, help="all four archives for historical comparison")
    check.add_argument("--publishers", type=Path, help="current signed snapshot and three publisher archives")
    args = parser.parse_args()
    unittest.main(argv=[sys.argv[0]], verbosity=2)

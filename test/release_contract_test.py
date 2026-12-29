"""Exercise the exact release contract without signing, uploading or running a binary."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_contract as contract
import release_review as review
import release_legacy as legacy
import release_rights as rights
import release_materials as materials
import release_publishers as publishers


class Contract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.out, self.evidence = base / "out", base / "evidence"
        self.out.mkdir()
        self.evidence.mkdir()
        self.source = dict(commit="a" * 40, tag_object="b" * 40, tag="v0.247")
        for name in contract.INPUTS:
            (self.out / name).write_text(name)
        for name in contract.PRODUCTS:
            (self.evidence / name).write_text(name)
        self.record = dict(commit=self.source["commit"], pending=[], project="AGPL-3.0-only")
        self.bundle()

    def bundle(self):
        (self.evidence / "spark-shell-rights.json").write_text(json.dumps(self.record))
        inputs = {name: contract.digest(self.out / name) for name in contract.INPUTS}
        products = {name: contract.digest(self.evidence / name) for name in contract.PRODUCTS}
        self.manifest = self.evidence / contract.MANIFEST
        self.manifest.write_text(json.dumps(dict(commit=self.source["commit"], source=self.source,
                                                 inputs=inputs, products=products)))
        entries = {**inputs, **products, contract.MANIFEST: contract.digest(self.manifest)}
        self.live = dict(tag_name=self.source["tag"], draft=False, prerelease=False,
                         published_at="2026-01-01T00:00:00Z", assets=[
                             dict(name=name, state="uploaded", size=r["size"], digest="sha256:" + r["sha256"])
                             for name, r in sorted(entries.items())])

    def check(self, live=None):
        contract.verify(self.out, self.evidence, self.source, live)

    def test_expected_14_plus_12(self):
        self.assertEqual((len(contract.INPUTS), len(contract.PRODUCTS) + 1), (14, 12))
        self.check(self.live)
        (self.out / "notes.md").write_text("release notes")
        self.check()
        with self.assertRaises(ValueError):
            self.check(self.live)

    def test_reject_nonfinal_or_mismatched_release(self):
        for key, value in (("tag_name", "v0.245"), ("draft", True), ("prerelease", True),
                           ("published_at", None), ("assets", self.live["assets"][1:])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check({**self.live, key: value})
        for key, value in (("size", 1), ("state", "open"), ("digest", "sha256:" + "0" * 64),
                           ("name", self.live["assets"][1]["name"])):
            live = copy.deepcopy(self.live)
            live["assets"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check(live)

    def test_reject_wrong_tag_object_or_commit(self):
        for key in self.source:
            with self.subTest(key=key), self.assertRaises(ValueError):
                contract.verify(self.out, self.evidence, {**self.source, key: "wrong"})

    def test_reject_unresolved_or_wrong_license_even_with_matching_digests(self):
        for key, value in (("pending", ["unresolved"]), ("project", "GPL-3.0-only"),
                           ("commit", "c" * 40)):
            current = self.record[key]
            self.record[key] = value
            self.bundle()
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check()
            self.record[key] = current

    def test_reject_missing_extra_changed_or_linked_files(self):
        for path in (self.out / "spark-dialog.cdx.json", self.evidence / "spark-shell-source.tar"):
            original = path.read_bytes()
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                self.check()
            path.unlink()
            with self.assertRaises(ValueError):
                self.check()
            path.symlink_to(self.manifest)
            with self.assertRaises(ValueError):
                self.check()
            path.unlink()
            path.write_bytes(original)
        (self.evidence / "extra").touch()
        with self.assertRaises(ValueError):
            self.check()

    def test_receipt_cannot_reuse_a_signed_tag_or_a_patch_key(self):
        ref = "refs/tags/v0.246"
        history = legacy.git("cat-file", "tag", ref)
        body, sep, payload = history.partition("-----BEGIN SSH SIGNATURE-----")
        signature = (sep + payload + "\n").encode()
        keys = legacy.git("show", ref + ":allowed-signers").splitlines()
        self.assertTrue(signature.startswith(b"-----BEGIN SSH SIGNATURE-----"))
        self.assertEqual(len(keys), 2)
        for key in keys:
            with self.assertRaisesRegex(ValueError, "signature or evidence"):
                review.authenticate(body.encode(), key.split()[-1], signature)
        with self.assertRaises(ValueError):
            review.authenticate(b"", keys[0].split()[-1], signature + signature)

    def test_receipt_shape(self):
        line = "Release-Review: " + "a" * 64 + " YQ=="
        for invalid in ("", line + "\n" + line, line + "\nrelease-review: extra",
                        line + " ", line.replace("YQ==", "YQ="), line.replace("YQ==", "YR=="),
                        line.replace("a" * 64, "a" * 63), line.replace("a" * 64, "A" * 64)):
            with self.assertRaises(ValueError):
                review.trailer(invalid)
        with patch.object(review, "git", legacy.git), self.assertRaises(ValueError):
            review.receipt(dict(tag_object=legacy.git("rev-parse", "refs/tags/v0.246")))

    def test_publication_cannot_supply_empty_pending_instead_of_a_review(self):
        # The older shape is a valid asset set. It confers no approval.
        self.check(self.live)
        with patch.object(review, "git", legacy.git), self.assertRaisesRegex(ValueError, "Release-Review"):
            with patch.object(contract, "signed_source", return_value={
                    **self.source, "tag_object": legacy.git("rev-parse", "refs/tags/v0.246")}):
                contract.verify_release(self.source["tag"], self.out, self.evidence, self.live)

    def test_exact_records_and_compiler_details(self):
        import release_inventory
        path = self.out / "record"
        for content in (b'{"a":1,"a":1}', b'{"a":1}', b'{"a":NaN}'):
            path.write_bytes(content)
            with self.assertRaises(ValueError):
                review.record(path)
        header = "String dump of section '.comment':\n"
        expected = ["[1] rustc version 1.99.1", "[2d] GCC: exact"]
        for text in ("[     1] rustc version 1.99.1\n[    2d] GCC: exact",
                     "  [     1]  rustc version 1.99.1\n  [    2d]  GCC: exact"):
            self.assertEqual(release_inventory.compiler_records(header + text), expected)
            self.assertNotEqual(release_inventory.compiler_records(header + text.replace("2d", "2f")), expected)
            self.assertNotEqual(release_inventory.compiler_records(header + text.replace("exact", "other")), expected)
            with self.assertRaises(ValueError):
                release_inventory.compiler_records(header + text + "\nunparsed material")

    def test_rebuild_bound_to_archives_binaries_and_relink(self):
        work = self.out.parent / "keep"
        target = work / "target/x86_64-unknown-linux-gnu/release"
        target.mkdir(parents=True)
        inputs = contract.entries(self.out, contract.INPUTS)
        products = json.loads(self.manifest.read_text())["products"]
        for name in contract.BINARIES:
            (target / ("spark-" + name)).write_bytes((self.out / ("spark-" + name + "-x86_64-linux-gnu")).read_bytes())
        (work / "guard-relinked").write_bytes((target / "spark-guard").read_bytes())
        (work / "guard-1.o").write_bytes(b"object bytes")
        link = work / "relink.json"
        link.write_bytes(review.encode(["cc", "-static-pie", "./guard-1.o", "-o", "./guard-relinked"]))
        head = self.source["commit"]
        obj = review.checksum((work / "guard-1.o").read_bytes())
        proof = review.rebuild_records(inputs, products, head, obj)
        (work / "rebuild.json").write_bytes(review.encode(dict(proof, linkCommand=review.checksum(link.read_bytes()))))
        self.assertEqual(review.rebuilt(work, inputs, products, head), obj)
        for path in [*target.iterdir(), link, work / "guard-1.o", work / "guard-relinked", work / "rebuild.json"]:
            saved = path.read_bytes()
            path.write_bytes(saved + b" ")
            with self.assertRaises(ValueError):
                review.rebuilt(work, inputs, products, head)
            path.unlink()
            with self.assertRaises(ValueError):
                review.rebuilt(work, inputs, products, head)
            path.write_bytes(saved)
        with self.assertRaises(ValueError):
            review.rebuilt(work, inputs, products, "f" * 40)
        for name in ("spark-shell-notices-and-crates.tar", "spark-shell-source.tar"):
            altered = {**products, name: dict(sha256="a" * 64)}
            with self.assertRaises(ValueError):
                review.rebuilt(work, inputs, altered, head)

    def test_review_mode_cannot_be_combined_with_audit_or_missing_proof(self):
        path = Path(__file__).with_name("release_inventory.py")
        for flags in (["--review-request", "receipt"], ["--review-signature", "sig"], ["--review-rebuild", "dir"],
                      ["--audit", "--candidate", "v9000.1", "--review-signature", "sig", "--review-rebuild", "dir",
                       "--materials", "materials", "--publishers", "publishers"]):
            result = subprocess.run([sys.executable, "-I", "-B", path, self.out, self.evidence, *flags],
                                    capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn(b"a review needs", result.stderr)

    def test_preflight_does_not_hide_a_missing_historical_tag(self):
        versions = rights.release_history()
        candidate = "v9000.1"
        source = Path("CHANGELOG.md").read_text()
        text = "## " + candidate + "\n" + source
        with patch.object(Path, "read_text", return_value=text):
            self.assertEqual(rights.release_history(candidate), versions)
            with self.assertRaises(ValueError):
                rights.release_history()
            with self.assertRaises(ValueError):
                rights.release_history("v9000.2")
        with patch.object(Path, "read_text", return_value=text.replace("## v0.245\n", "")):
            with self.assertRaises(ValueError):
                rights.release_history(candidate)

    def test_inherited_release_identity(self):
        changed = [r.replace(rights.INHERITED["v0.246"], "0" * 40) for r in rights.release_rows()]
        with patch.object(rights, "release_rows", return_value=changed):
            with self.assertRaisesRegex(ValueError, "changed inherited release"):
                rights.release_history()

    def test_frozen_authority_and_ceiling(self):
        rows = legacy.verified()
        self.assertEqual(len(rows), 290)
        self.assertEqual(rows[-1], (legacy.LAST, *legacy.FIXTURES[legacy.LAST][:2]))
        for altered in (rows[:-1], rows + [rows[-1]], rows[::-1],
                        [*rows[:-1], (legacy.LAST, "0" * 40, rows[-1][2])]):
            with self.assertRaises(ValueError):
                legacy.validate(altered)
        line = legacy.previous_keys(legacy.LAST, "v0.247")
        self.assertEqual(legacy.sha(line), legacy.SIGNER)
        self.assertNotIn(b"spark-shell-patch", line)
        with self.assertRaises(ValueError):
            legacy.authority(line + line, "v0.247")
        for version in ("v0.246", "v0.245", "v0.247.1", "v0.0247", "v0.247.0"):
            with self.assertRaises(ValueError):
                legacy.previous_keys(legacy.LAST, version)

    def test_no_legacy_history_import(self):
        publication = legacy.publication()
        root, tags = publication.root, publication.releases
        self.assertEqual(publication.archived[-1], (legacy.LAST, *legacy.FIXTURES[legacy.LAST][:2]))
        self.assertNotEqual(root, legacy.git("rev-list", "--max-parents=0", legacy.LAST))
        self.assertTrue(all(legacy.number(tag) > legacy.number(legacy.LAST) for tag, _, _ in tags))
        with patch.object(legacy, "ARCHIVE", Path.cwd()):
            with self.assertRaisesRegex(ValueError, "isolated archive required"):
                legacy.verified()

    def test_cargo_exceptions_cover_only_declared_local_packages(self):
        import release_inventory
        builds = {"guard": {"crates": {"extra@1.0.0": {"distribution": "local"}}}}
        with self.assertRaisesRegex(ValueError, "scoped Cargo exceptions"):
            release_inventory.local_declarations(builds, "AGPL-3.0-only")

    def test_no_unverified_publisher_inputs(self):
        tag = publishers.TAG_OBJECT + "\trefs/tags/gallery-v3"
        publishers.check_refs(tag)
        for text in ("", tag + "\n" + tag, tag.replace("v3", "v4"),
                     tag + "\n" + tag.replace("gallery", "exhibition"),
                     tag.replace(publishers.TAG_OBJECT, "0" * 40)):
            with self.assertRaisesRegex(ValueError, "gallery or exhibition"):
                publishers.check_refs(text)
        for name in ("VOICE_MODEL", "VOICE_REWRITE", "SEMANTIC"):
            with self.assertRaisesRegex(ValueError, "refusing"):
                publishers.archive_path(self.out, name, {})

    def test_exact_punctuation_reference(self):
        import io
        import tarfile
        name = "punct.tar.bz2"
        url = "https://github.com/k2-fsa/sherpa-onnx/releases/download/test/" + name
        path = self.out / name
        for references in ([], [b"wrong"], [b"source", b"source"], [b"source"]):
            with self.subTest(references=references), tarfile.open(path, "w:bz2") as bundle:
                for member, data in [("model", b"one")] + [("README.md", x) for x in references]:
                    info = tarfile.TarInfo("test/" + member)
                    info.size = len(data)
                    bundle.addfile(info, io.BytesIO(data))
            row = dict(files=[dict(url=url, sha256=rights.sha(path.read_bytes()))],
                       installed={"model": rights.sha(b"one")}, archiveReadmeSha256=rights.sha(b"source"))
            if references == [b"source"]:
                self.assertEqual(publishers.archive(self.out, "VOICE_PUNCT", row)["installed"], row["installed"])
            else:
                with self.assertRaisesRegex(ValueError, "punctuation source reference"):
                    publishers.archive(self.out, "VOICE_PUNCT", row)

    def test_reject_changed_native_input(self):
        status = "\n\n".join(f"Package: {k}\nStatus: install ok installed\nVersion: {v}"
                               for k, v in materials.PACKAGES.items())
        with self.assertRaisesRegex(ValueError, "native package versions"):
            materials.check_native_source(self.out, status.replace(materials.GLIBC, "changed"))
        dsc = self.out / ("glibc_" + materials.GLIBC + ".dsc")
        dsc.write_text("Source: glibc\nVersion: different\n")
        with self.assertRaisesRegex(ValueError, "glibc source version"):
            materials.check_native_source(self.out, status)

    def test_local_export_boundary(self):
        voice = Path("src/voice.sh")
        source = voice.read_text()
        rights.local_conversions(voice, source)
        with self.assertRaisesRegex(ValueError, "speech acquisition"):
            rights.local_conversions(voice, source.replace('voice_local_file "$2"', 'true'))
        with self.assertRaisesRegex(ValueError, "speech acquisition"):
            rights.local_conversions(Path("src/desktop.sh"), source)
        with self.assertRaisesRegex(ValueError, "speech acquisition"):
            rights.local_conversions(voice.with_name("other.sh"), source)

    def test_terminal_about_uses_project_terms(self):
        text = subprocess.check_output(["sh", "-ec", """
            . ./src/home.sh
            panel_version() { echo fixture; }
            layout_keys() { :; }
            panel_about 72
        """], text=True)
        self.assertIn(rights.terms() + " ", text.splitlines()[-1])
        self.assertNotIn("MIT", text.splitlines()[-1])


if __name__ == "__main__":
    unittest.main()

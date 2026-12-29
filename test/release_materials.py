"""Verified upstream notices, guard link inputs and runtime sources for release review."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import tarfile
import urllib.request

DEBIAN = "https://deb.debian.org/debian/pool/main/g/glibc/"
LAYERS = ("3c5439d0ae62993af4cc4e21b8c777297e81bc40e200d4633c85a3e0f977a3bc",
          "f0b02f8b5703ae1559ae8f9c0f5d7426035c9deff786791a83b9f4b4354cb089")
IMAGE = "24707e70a4f1e23d9a7b25202ec43126d28a52294b96aad5c670df1fd1f1d400"
INPUTS = {
    "ThirdPartyNotices.txt": ("https://raw.githubusercontent.com/microsoft/onnxruntime/v1.28.2/ThirdPartyNotices.txt",
                              "0e07b95f3a8d6230037707c5c4a2b554d12c4cb67369669ac255635528ffcee2"),
    "rust-src-1.99.1.tar.xz": ("https://static.rust-lang.org/dist/2026-10-15/rust-src-1.99.1.tar.xz",
                               "e485a88c45db546b73571df7bebfcb4454ba4fb552c492e25fc5b00eeb5bf22d"),
    "glibc_2.36-9+deb12u14.dsc": (DEBIAN + "glibc_2.36-9+deb12u14.dsc",
                                "cfe1f0b8dc1fa211ce5a45b3725cc38b29f88667f1140ebdca6de35cf9c6f1fd"),
    "glibc_2.36.orig.tar.xz": (DEBIAN + "glibc_2.36.orig.tar.xz",
                              "a543c02070d46ccaf866957efd13f10c924daa74c86a90a0254db09a92a708ee"),
    "glibc_2.36-9+deb12u14.debian.tar.xz": (DEBIAN + "glibc_2.36-9+deb12u14.debian.tar.xz",
                                           "cf4ac9cd98185452cae3ef34e2e4ee12753e3d93fd0c62c61396d4a47eec902f"),
}
PALETTE_NOTICES = {
    "nord.txt": ("https://raw.githubusercontent.com/nordtheme/nord/1cef71605416a222e57225b544540ce0fcec18d4/license",
                 "25ac8188d670bd2ad2ce2f4f55ab88573010ee9f7a4502543cb1eea1e2274f8a"),
    "solarized.txt": ("https://raw.githubusercontent.com/altercation/solarized/62f656a02f93c5190a8753159e34b385588d5ff3/LICENSE",
                      "494aefdabf86acce06bd63001ad8aedad4ee38da23509d3f917d95aa3368b9a6"),
}
BLOBS = {d + ".tgz": ("https://mirror.gcr.io/v2/library/rust/blobs/sha256:" + d, d) for d in LAYERS}
LIB = "usr/lib/x86_64-linux-gnu/"
GCC = "usr/lib/gcc/x86_64-linux-gnu/12/"
COPYRIGHT = ["usr/share/doc/" + p + "/copyright" for p in ("gcc-12-base", "libc6", "libc6-dev")]
# The package notices point to these files outside /usr/share/doc.
COMMON = ["usr/share/common-licenses/" + n for n in
          ("Artistic", "GFDL-1.2", "GPL-2", "GPL-3", "LGPL-2.1", "LGPL-3")]
GLIBC = "2.36-9+deb12u14"
COMPILER = "12.2.0-14+deb12u1"
PACKAGES = {"gcc-12-base": COMPILER, "libgcc-12-dev": COMPILER, "libgcc-s1": COMPILER,
            "libc6": GLIBC, "libc6-dev": GLIBC}


def check_native_source(folder, status):
    entries = {}
    for paragraph in status.split("\n\n"):
        fields = dict(re.findall(r"^(Package|Version|Status): (.+)$", paragraph, re.M))
        if fields.get("Package") in PACKAGES and fields.get("Status") == "install ok installed":
            entries[fields["Package"]] = fields["Version"]
    if entries != PACKAGES:
        raise ValueError("native package versions differ from the locked image")
    dsc = (folder / ("glibc_" + GLIBC + ".dsc")).read_text()
    source = re.search(r"^Checksums-Sha256:\n((?: .+\n)+)", dsc, re.M)
    if not source or "Source: glibc\n" not in dsc or "Version: " + GLIBC + "\n" not in dsc:
        raise ValueError("glibc source version mismatch")
    wanted = sorted((digest, str((folder / name).stat().st_size), name)
                    for name, (_, digest) in INPUTS.items() if name.startswith("glibc_") and name.endswith(".tar.xz"))
    if len(wanted) != 2 or sorted(tuple(line.split()) for line in source[1].splitlines()) != wanted:
        raise ValueError("glibc source descriptor does not match both archives")


def check(folder, fetch=False, *, palettes=False):
    inputs = {**INPUTS, **BLOBS}
    if palettes:
        inputs.update(PALETTE_NOTICES)
    for name, (url, expected) in inputs.items():
        path = folder / name
        if fetch and not path.exists():
            partial = folder / (name + ".part")
            urllib.request.urlretrieve(url, partial)
            with partial.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                    raise ValueError("wrong download: " + name)
            partial.replace(path)
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                raise ValueError("wrong release material: " + name)


def system_files(folder, sysroot=None):
    # Never run the image. Read regular files for notices and optionally a link-only sysroot.
    check(folder)
    notices, status = {}, ""
    for name in BLOBS:
        with tarfile.open(folder / name, "r|gz") as layer:
            for item in layer:
                if not item.isfile():
                    continue
                if item.name == "var/lib/dpkg/status":
                    status = layer.extractfile(item).read().decode()
                if item.name in COPYRIGHT + COMMON:
                    notices[item.name] = layer.extractfile(item).read()
                elif sysroot and item.name.startswith((LIB, GCC)) and re.search(r"\.(?:a|o|so(?:\.\d+)*)$", item.name):
                    layer.extract(item, sysroot, filter="data")
    check_native_source(folder, status)
    if set(notices) != set(COPYRIGHT + COMMON):
        raise ValueError("incomplete image notices")
    if sysroot:
        (sysroot / "lib").symlink_to("usr/lib")
        (sysroot / "lib64").mkdir()
        (sysroot / "lib64/ld-linux-x86-64.so.2").symlink_to("../" + LIB + "ld-linux-x86-64.so.2")
    return notices


def materials(folder, *, palettes=False):
    if palettes:
        for name, (_, expected) in PALETTE_NOTICES.items():
            data = (folder / name).read_bytes()
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError("wrong palette notice: " + name)
            yield "notices/palettes/" + name, data
    # Current builds take the dialog's toolchain. Preserve the original historical comparison.
    directory = "component/dialog" if palettes else None
    root = subprocess.check_output(["rustc", "--print", "sysroot"], cwd=directory, text=True).strip()
    docs = Path(root) / "share/doc/rust"
    for path in [docs / "COPYRIGHT-library.html", *sorted((docs / "licenses").glob("*.txt"))]:
        yield "notices/rust/" + str(path.relative_to(docs)), path.read_bytes()
    for name, data in sorted(system_files(folder).items()):
        if palettes or name not in COMMON:  # earlier evidence keeps its original contents
            yield "notices/debian/" + name, data
    for name in INPUTS:
        prefix = "notices/onnxruntime/" if name == "ThirdPartyNotices.txt" else "sources/"
        yield prefix + name, (folder / name).read_bytes()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    args.folder.mkdir(exist_ok=True)
    check(args.folder, fetch=True, palettes=True)

# Check a release before publishing it

Run from a clean, full checkout with only its own release tags. Keep the
old source at https://github.com/forgewright-ai/spark-shell. Never copy its
history or tags into the new source. Prepare the frozen record once in
an empty sibling directory with the command below. The verifier refuses
redirects, changes to the 290 signed tag objects through v0.246 and any
unexpected object. It reads the original signing keys and nine other text
files. The new root, both histories, the source URL and the previous
release authority are bound into the review. Only that release authority
can sign the first new release. Later releases follow the new ancestry.

Use disposable test checkouts for the old fixtures. Before running the
local proof, in a separate copy with no publishing credentials, run
`python3 -I -B test/release_legacy.py --fixtures v0.179 v0.219.1 v0.235 v0.235.1 v0.235.2 v0.236.1 v0.246`.
Set `SPARK_SHELL_FIXTURES` to the absolute path of this disposable checkout
before pushing. Use a fresh detached checkout without remotes or shared
objects, at the exact commit being pushed. The hook verifies the tree
and seven signed fixtures before running the offline quick gate there.
Never reuse a fixture checkout for release verification.

Use a separate directory for the staged files and evidence. The checker reads the six
pinned Linux executables with readelf. It never runs them. The file with
the musl name is a migration message. The installer ships as source.
The installed package list from `spark-shell sbom` describes a different
machine each time and has no role in the release inventory.

Use Linux, Git, binutils, bsdtar, a C compiler, Python 3.12 or newer, jsonschema 4.22 or newer
with referencing, and the Rust toolchain pinned by the components. Prepare
the Cargo cache and the official CycloneDX 1.5 schemas once. The checker
verifies the schema digests and works offline.

```sh
set -eu
for part in dialog ear wallpaper
do
    (cd "component/$part" && cargo fetch --locked)
done
mkdir ../schemas
for file in bom-1.5.schema.json spdx.schema.json jsf-0.82.schema.json
do
    curl -fsSL "https://raw.githubusercontent.com/CycloneDX/specification/1.5/schema/$file" -o "../schemas/$file"
done
python3 -I -B test/release_legacy.py --archive
python3 -I test/release_materials.py ../materials
python3 -I test/release_publishers.py ../publishers
python3 -I test/release_inventory.py ../out ../evidence --materials ../materials --publishers ../publishers --audit
python3 -I test/release_inventory_test.py ../out ../evidence ../schemas --publishers ../publishers
```

For a historical comparison, use an independent full historical checkout
with its exact v0.244, v0.245 or v0.246 tag verified against the signed
record above. Run the current scripts by absolute path from a clean
checkout of that exact commit. Skip `release_publishers.py` and omit
`--publishers` from both inventory commands. Put all 14 original assets
in the input directory. Pass `--published FILE` to both commands with
the unmodified JSON response from the GitHub release endpoint for that tag.
This checks asset names, sizes and digests. Only these historical commits
can use the original dialog inventory and the earlier voice installer.

The current proof checks three upstream archives and verifies the
signed gallery, its exact notice and each indexed file. The punctuation
files must also match their original upstream archive byte for byte.
For voice, compare the local ONNX library to the glibc2_17 build
named in the Sherpa Linux recipe. Verify its Microsoft source revision,
license and additional notices. Review Sherpa and its own dependencies
separately. The combined binary archive has no single declared license.
The compiler and C library versions must match the locked image's package
records. The exact Debian license files, both glibc archives and their
matching source descriptor accompany the source. A new gallery
or exhibition release needs review. The publisher directory stays
outside both release archives. The runtime archive is a reference for
review only. Setup accepts local imports. The two speech conversions are
never fetched by setup or by the current release checks.

For a historical four-archive check, give the test `--archives DIR` with
the original ZIP and tar.bz2 files named in the download inventory. The
test reads just the selected members after checking each archive digest.
The other model files have individual pins. Shallow checkouts or missing
historical tags stop the inventory. The baseline covers the 288 release
tags through v0.244. Later release headings must have matching tags.

## Check the origin records

For the two speech recognition downloads, compare each publisher URL and
digest with the corresponding upstream record. The 80 ms encoder names a
specific NGC model. The Parakeet conversion shares four documents with the
upstream model. Neither observation licenses a conversion. Both exports
stay under review for redistribution. Their hashes identify local inputs
only. A change to the speech installer requires a new review before
those inputs can be excluded from the distribution inventory. Section
22b exercises the no-contact and file preservation rules. Old releases
still show these as downloads. The punctuation and semantic model
cards describe the upstream files. Neither model is bundled here.

The gallery records in `test/release_origins.json` use Git blob IDs from
the two named revisions of spark-shell-gallery. Compare the exact paths
and reverse the two recorded accent edits before comparing their blobs.
The five gallery-v3 imports belong to the historical checkout. Verify
that the new source omits all 23 optional works, including their files
and moving-picture entries. The 54 project drawings retain their
explicit MIT headers. The 18 PNG fallbacks reproduce exactly from their
MIT drawings. Use rsvg-convert 2.63.5 with cairo 1.18.6. For each PNG,
run `rsvg-convert -w 3840 "${png%.png}.svg" | cmp - "$png"` and check
the exit status. The rights check binds all 18 input and output hash
pairs. Exhibition matches establish file identity only.

### Reproduce all 384 transitions

The reference environment used Linux x86_64 with FMA support, Python
3.12.14, NumPy 2.3.5 and GCC 14.2.0. Two builds of Pillow 13.0.0 from the
same source archive reproduce the shipped files. Use a scratch environment
with the build dependencies for Pillow and the reviewed source archive.
Set `PILLOW_SOURCE` to the archive path. From the checkout root, check
its digest and build both variants in a temporary directory.

```sh
set -eu
expected=$(jq -er .render.pillowSourceSha256 test/release_origins.json)
printf '%s  %s\n' "$expected" "$PILLOW_SOURCE" | sha256sum --check
out=$(mktemp -d)
export CC=gcc CXX=g++ LDSHARED="gcc -shared" AR=ar RANLIB=ranlib
for mode in off fast
do
    export CFLAGS="-O2 -mfma -ffp-contract=$mode"
    export CXXFLAGS="$CFLAGS"
    python3 -m pip install --no-deps --no-cache-dir --target "$out/pillow-$mode" \
        -C jpeg=disable "$PILLOW_SOURCE"
done
PYTHONPATH="$out/pillow-off" python3 lib/animation.py --out "$out/reference"
PYTHONPATH="$out/pillow-fast" python3 lib/animation.py --out "$out/redraw" \
    --piece flight gallery/theme/everforest-light.env gallery/theme/tokyonight-day.env \
    gallery/theme/solarized-light.env gallery/theme/selenized-dark.env gallery/theme/selenized-light.env
python3 -I test/release_assets.py "$out/reference" "$out/redraw"
```

The reference build matches 364 GIFs. Only the 20 flight GIFs redrawn
at commit 8cff6ab5 need the second build. The checker verifies both
render sets by digest, overlays them in memory and compares every byte
digest with the checkout. The recorded flags reproduce these bytes.
They do not identify the original build environment or grant rights to
the generator, palettes or output.

## Rebuild the packaged source offline

Check the attestation and manifest before running any code. Use the same
Rust toolchain and an isolated build environment. After preparing the
materials above, disconnect the builder from the network. The following
test builds all six programs from the two tar files in an empty Cargo home
and compares each SHA-256 with the original release. It also links the
guard again from the retained object and checks the result.

```sh
python3 -I test/release_rebuild.py ../evidence ../materials --keep ../rebuild
```

Omit `--keep` to discard scratch files. To relink with a modified library,
keep the build directory in place. Replace the library in the extracted
sysroot with a compatible build. Inspect the argument vector in
`relink.json`, then run the following from that directory. The output is
`guard-relinked`. A changed library can change the resulting digest.

```sh
python3 -I - <<'PYTHON'
import json
import subprocess
with open("relink.json") as f:
    subprocess.run(json.load(f), check=True)
PYTHON
```

The helper reads the Linux amd64 layers of the pinned Debian image as
archives. It uses their glibc 2.36-9+deb12u14 and GCC 12.2.0-14+deb12u1
link inputs and the pinned Rust toolchain's LLD. It does not start the
image. Keep the exact toolchain and image materials available for rebuilds.
Review any change of build flags, image or release targets before publishing.

### Use a local build

The rebuild above leaves the programs under
`../rebuild/target/x86_64-unknown-linux-gnu/release/`. Keep your own
executables in a directory you control, separate from the installed
release. To select a relinked guard in a new desktop session, set
`SPARK_SHELL_GUARD` to its absolute executable path in the environment
that launches the session. For example, from the checkout used above,

```sh
export SPARK_SHELL_GUARD="$(cd ../rebuild && pwd)/guard-relinked"
```

Setting the variable alone does not restart an active guard. Other
programs have the same local selection mechanism. Use
`SPARK_SHELL_DIALOG`, `SPARK_SHELL_EAR`, `SPARK_SHELL_BAR`,
`SPARK_SHELL_WALLPAPER` or `SPARK_SHELL_WINPAD` for the corresponding
executable. Supply only builds you trust. Local selections are outside
the release hash checks. Unset the variables for the next session to
return to the original release. No change to its pins or keys is needed.

## Read the evidence

The original prose here uses CC-BY-SA-4.0. The commands and Python
examples use AGPL-3.0-only. See NOTICE for credit and exceptions.
Use the rights file to distinguish inherited MIT material, new prose
and executable examples. The file-level expression lists the terms of
the separate parts. No share-alike condition attaches to the software
merely because the release also includes independent creative works.

- The manifest binds the input files and generated evidence to one commit.
  A second run into a fresh directory with the same checkout, tags, tools
  and inputs should give identical bytes. The release job attests the manifest and all other assets.
- Six CycloneDX documents separate Cargo features and dependency edges
  by binary. Normal, build and proc-macro selection come from Cargo's
  locked target trees. This identifies inputs. Link-time optimization can
  remove code. ELF dependencies, library names found in local Rust sources
  and static runtime entries are distinct evidence. A runtime reference
  alone does not prove that a host library is present or loaded.
- The installer document lists the shipped files, external downloads and
  optional package profiles. The aggregate keeps each build's own graph.
  Local packages have no crates.io identity. The dialog-only document
  remains available under its existing name.
- The rights file lists all tracked paths, hashes, first occurrence of the
  blob on each release’s first-parent history in release order, the first
  matching version tag and available
  declarations. Origins and project declarations cannot establish title.
  The sixteen comparisons in `test/release_palettes.json` identify reference
  revisions, notice bytes and local adjustments. The Nord and Solarized
  notices ship verbatim in the source and notices archive. Gruvbox has a declaration only.
  The chime test reproduces every byte without an audio sample. These
  checks do not authorize distribution. Model card declarations and runtime
  version strings need independent review. A download is distinct from
  redistribution in an image. Each image distributor needs its own
  inventory of actual packages, versions, files, notices and sources.
- The source tar includes the checkout, lockfiles, scripts and notices.
  A second tar holds project notices, a Cargo directory source prepared from
  checksum-verified archives, the full ONNX Runtime notice, Rust library
  source and notices, glibc source and Debian runtime notices. Resolution
  inputs include other targets that Cargo consults even on Linux. The
  Windows import libraries and two libloading test DLLs are excluded.
  The ledger records each omission and the original package checksum. Keep both available alongside the binaries at no
  extra charge. Check source access from the consumer's side. Review Rust
  and native runtime inputs, including the exact static glibc build and
  relinking materials for the guard. Determine whether a particular
  distribution also needs installation information for a User Product.

## Preflight and publication

Use a clean full checkout of the separate release repository at
https://github.com/forgewright-ai/sks with its original HTTPS origin.
Keep the earlier repository separate and do not redirect clients.
Check access to the matching source and installation information
without redirects. Set `CANDIDATE` to the proposed numbered heading.
The checkout must have all earlier tags from this source and no tag for that heading.

```sh
set -eu
python3 -I -B test/release_chime.py
python3 -I -B test/release_inventory.py ../out ../evidence --materials ../materials --publishers ../publishers --candidate "$CANDIDATE" --audit
python3 -I -B test/release_inventory_test.py ../out ../evidence ../schemas --publishers ../publishers
python3 -I -B test/release_rebuild.py ../evidence ../materials --keep ../rebuild
```

Repeat the inventory command in a fresh output directory. Omit
`--audit` and add `--review-rebuild ../rebuild --review-request ../review.json`.
This writes an unsigned request outside the checkout and deliberately
exits blocked. Inspect the six entries against the actual evidence.
Check the declarations and prior grants, independent works and credits,
publisher terms, native inputs, static relinking and source availability.
Keep the retained objects and link instructions. A digest or an audit
alone grants no rights.

The request binds the commit, tree, exact version, earlier tag objects,
source address, package inputs and all six reviews. Only unreleased
files are projected to the proposed version. After tagging the checker
uses recorded first releases. A different build, inventory or version
requires a new review.

After independent review and explicit approval for review signing,
the prior release authority can sign the exact request bytes in the
`spark-shell-release-review` SSH namespace. Run the strict command in a
new output directory with `--review-signature ../review.json.sig` in
place of `--review-request ../review.json`. It must succeed. The six
entries stay open in preflight until the verified tag exists. Preserve
its single `Release-Review` line verbatim in the later signed annotated
tag message. Keep approval of the tag and publication separate. The
automatic patch helper cannot supply this receipt. Do not use it here.
A pushed tag can be discovered before a release is published.

The read-only inventory job uses `--tag` after signature and chain
verification. It binds the manifest to the SSH-signed tag object and
commit. It checks the original fourteen assets and twelve new products,
including eight inventories, two source and notice archives, the rights
index and the manifest. Publish compares the entire download with the
approved bytes, including the release notes. It attests all 26 assets.
The original musl migration message and dialog inventory remain last.

After publication, read fresh GitHub `releases/latest` metadata and
download the actual assets. Put the fourteen legacy names in an empty
directory called `out` and the twelve `spark-shell-*` files in a separate
directory called `evidence`. Exclude the body text. From the verified
tag's checkout verify the metadata, names, digests and attestations.

```sh
set -eu
python3 -I -B test/release_contract.py "$TAG" ../out ../evidence --published ../latest.json
for asset in ../out/* ../evidence/*; do
    gh attestation verify "$asset" --repo "$REPOSITORY" --source-ref "refs/tags/$TAG"
done
```

Compare the consumer's actual latest download with the verified assets.
Check that earlier installations stay on their original source. Test a
fresh install, supervised transition, update, repair and recovery. Verify
earlier releases against their original attestation identity.

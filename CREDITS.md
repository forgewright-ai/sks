# Credits

The software sks installs, builds with or draws from, each with
its license. The programs come from the package manager's own
repositories; Monaspace and the model are pinned to one release.

## The logo

- The sks nested diamond and chevron in `asset/` -- the approved sks identity.
  The dark/light SVGs and 16, 19, 22 and 26 px PNGs share the same canonical geometry.

## The prompt

- starship -- https://github.com/starship/starship -- ISC.

## The tools

- bash -- https://www.gnu.org/software/bash/ -- GPL-3.0-or-later.
- ncurses-bin -- https://invisible-island.net/ncurses/ -- MIT-style.
- ncurses -- https://invisible-island.net/ncurses/ -- MIT-style.
- diffutils -- https://www.gnu.org/software/diffutils/ -- GPL-3.0-or-later.
- bat -- https://github.com/sharkdp/bat -- MIT/Apache-2.0.
- eza -- https://github.com/eza-community/eza -- EUPL-1.2.
- fzf -- https://github.com/junegunn/fzf -- MIT.
- zoxide -- https://github.com/ajeetdsouza/zoxide -- MIT.
- fd-find -- https://github.com/sharkdp/fd -- MIT/Apache-2.0.
- fd -- https://github.com/sharkdp/fd -- MIT/Apache-2.0.
- jq -- https://github.com/jqlang/jq -- MIT.
- kbd -- https://kbd-project.org/ -- GPL-2.0-or-later.

## The desktop

- sway -- https://github.com/swaywm/sway -- MIT.
- wlroots -- https://gitlab.freedesktop.org/wlroots/wlroots -- MIT.
- swaybg -- https://github.com/swaywm/swaybg -- MIT.
- foot, foot-terminfo -- https://codeberg.org/dnkl/foot -- MIT.
- DejaVu fonts -- https://dejavu-fonts.github.io -- Bitstream Vera licence.
- seatd -- https://git.sr.ht/~kennylevinsen/seatd -- MIT.
- greetd -- https://git.sr.ht/~kennylevinsen/greetd -- GPL-3.0.
- curl -- https://curl.se -- curl licence (MIT-style).
- OpenSSH (openssh, openssh-client on Debian) -- https://www.openssh.com
  -- BSD-style.
- Mesa -- https://mesa3d.org -- MIT.
- librsvg -- https://gitlab.gnome.org/GNOME/librsvg -- LGPL-2.1-or-later.
- Poppler -- https://gitlab.freedesktop.org/poppler/poppler -- GPL-2.0-or-later.
- mpv -- https://mpv.io -- GPL-2.0-or-later.
- wtype -- https://github.com/atx/wtype -- MIT.
- sherpa-onnx, the ear's engine -- https://github.com/k2-fsa/sherpa-onnx
  -- Apache-2.0; onnxruntime -- https://onnxruntime.ai -- MIT.
- FastConformer, a local file for the words as you speak. The 80 ms English encoder
  names [the streaming model from `NVIDIA`](https://api.ngc.nvidia.com/v2/models/nvidia/nemo/stt_en_fastconformer_hybrid_large_streaming_80ms).
  The catalog points to the [NGC terms](https://ngc.nvidia.com/legal/terms)
  unless another license applies. The [sherpa-onnx conversion](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-nemo-streaming-fast-conformer-transducer-en-80ms-int8.tar.bz2)
  has no confirmed redistribution terms.
- Parakeet, local files for the line read again when you stop speaking.
  [The model card from `NVIDIA`](https://huggingface.co/nvidia/parakeet-unified-en-0.6b/blob/d4ac9928f3bf238223ff0779c06b8149bf8ac4e1/README.md)
  names the [`NVIDIA Open Model License`](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/).
  The [English `ONNX` conversion](https://huggingface.co/csukuangfj2/sherpa-onnx-nemo-parakeet-unified-en-0.6b-int8-non-streaming/tree/8c3a10fb13408c7a7054f6898958bf1c64a8d6c7)
  has no confirmed redistribution terms.
- [Edge-Punct-Casing](https://huggingface.co/frankyoujian/Edge-Punct-Casing/blob/bde453bde24b544f38ffdd56398bfadcd22ce935/README.md)
  for punctuation. The upstream model card declares Apache-2.0.
  Setup checks the publisher archive against its recorded hash.

## The fonts

- Noto Color Emoji, your system's package
  -- https://github.com/googlefonts/noto-emoji -- SIL Open Font License 1.1.
- Twemoji, Fedora's package, its pictures by Twitter
  -- https://github.com/twitter/twemoji -- CC BY 4.0.
- Monaspace, the five faces Neon, Argon, Xenon, Radon and Krypton
  -- https://github.com/githubnext/monaspace -- SIL Open Font License 1.1.

## The dialog

Built with crates from crates.io, each pinned by `component/Cargo.lock`;
the release's `spark-dialog.cdx.json` lists every one with its license.

- ratatui -- https://github.com/ratatui/ratatui -- MIT.
- crossterm -- https://github.com/crossterm-rs/crossterm -- MIT.
- serde_json -- https://github.com/serde-rs/json -- MIT or Apache-2.0.
- png -- https://github.com/image-rs/image-png -- MIT or Apache-2.0.
- gif -- https://github.com/image-rs/image-gif -- MIT or Apache-2.0.
- unicode-width -- https://github.com/unicode-rs/unicode-width
  -- MIT or Apache-2.0.
- libc -- https://github.com/rust-lang/libc -- MIT or Apache-2.0.
- EmbeddingGemma 2 -- https://huggingface.co/google/embeddinggemma-2
  -- Apache-2.0.

## The palettes

Each file in `gallery/theme/` names the source of its color values.
See `test/release_palettes.json` for the upstream revisions compared.
The original import revisions are unknown. For Nord and Solarized, see
`LICENSES/palettes/nord.txt` and `LICENSES/palettes/solarized.txt`.
The release notices archive also has copies under `notices/palettes/`.

- Catppuccin -- https://github.com/catppuccin/catppuccin -- MIT.
- Dracula -- https://github.com/dracula/dracula-theme -- MIT.
- Everforest -- https://github.com/sainnhe/everforest -- MIT.
- Gruvbox -- https://github.com/morhetz/gruvbox -- the upstream
  README declares MIT/X11. No separate license file was found.
- Nord -- https://www.nordtheme.com -- MIT.
- One Light -- https://github.com/atom/atom, its One Light syntax -- MIT.
- Rose Pine -- https://github.com/rose-pine/rose-pine-theme -- MIT.
- Selenized -- https://github.com/jan-warchol/selenized -- MIT.
- Solarized -- https://ethanschoonover.com/solarized -- MIT.
- Tokyo Night -- https://github.com/folke/tokyonight.nvim -- Apache-2.0.

Earlier releases included harbor, meadowlark and nightswim. These themes
and nightswim's picture came from spark-shell-gallery, gallery-v3 (MIT).
Its portrait and second landscape were drawn here, in its style (MIT).

The Cinematic Worlds works (Atlas Awakening, The Sounding Gate, Mars
Conquest, The Pilgrim's Vow and The Late Edition), their pictures, loops
and reels, appeared in v0.244 under the project's MIT notice. Retain
that notice. The software license does not grant new media rights.

## The wallpaper drawings

- NumPy -- https://github.com/numpy/numpy -- BSD-3-Clause.
- Pillow -- https://github.com/python-pillow/Pillow -- MIT-CMU.

## sks

The project code and configuration use `AGPL-3.0-only`. Earlier releases
keep their licenses. The chime, boot pictures, transition animations and
new original prose by forgewright-ai use `CC-BY-SA-4.0`. See `NOTICE` and
`LICENSES/CC-BY-SA-4.0.txt` for the scope and attribution. The logo and
third-party works keep their separate terms.

# spark-shell

A minimal desktop for Linux, and a terminal setup for Linux and
Windows under WSL 2. One command sets up either. With a local AI
installed, you can ask for things in words; everything else works
without one.

    Super+Space opens home; held, it listens and types what you say.

Home holds apps, files, windows, notes, the calendar and the settings.
The desktop adds a bar, minimized windows, a lock screen and a login
screen. The terminal gets the everyday tools, a prompt and a color
theme.

## Install

`spark-shell on` changes your machine. It says what it will change and
asks first. It replaces your shell files and keeps yours as `.bak`
files. `--dry-run` shows every change and changes nothing.
`spark-shell off` undoes it all; the packages stay installed.
[The install guide](docs/INSTALL.md) lists every change.

The lines below use git with signature checks, ssh-keygen and Python 3.
Where git is missing, install it as root.
`apt install git` (Debian, Ubuntu), `dnf install git` (Fedora),
`zypper install git` (openSUSE), `pacman -S git` (Arch) or
`xbps-install git` (Void).

Use an empty destination for a new installation. The commands check
that the newest tag matches the published release and names the signed
commit. They stop if a review line is missing or the signature fails
against the release key from v0.246. They do not fetch old themes.

    (
    set -eu
    export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
    url=https://github.com/forgewright-ai/sks
    git -c http.followRedirects=false -c "http.$url.followRedirects=false" \
        clone --filter=blob:none --no-checkout -c http.followRedirects=false \
        -c "http.$url.followRedirects=false" "$url" ~/.spark-shell
    cd ~/.spark-shell
    test "$(git remote get-url --all origin)" = "$url"
    tag=$(git describe --abbrev=0)
    ref=refs/tags/$tag
    obj=$(git rev-parse --verify "$ref^{tag}")
    commit=$(git rev-parse --verify "$obj^{commit}")
    git show "$commit:allowed-signers" | grep '^spark-shell-release ' \
        > .git/release-key
    key=22be2ad226feff8cc783091920142d1bd83e8859b3c2d3370ed4d0d093d17a3c
    python3 -I - "$key" "$tag" <<'PYTHON'
    import hashlib, http.client, json, pathlib, re, sys
    key, tag = sys.argv[1:]
    data = pathlib.Path(".git/release-key").read_bytes()
    if hashlib.sha256(data).hexdigest() != key:
        sys.exit("unexpected release key")
    if not re.fullmatch(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)(\.[1-9]\d*)?", tag):
        sys.exit("invalid release name")
    if tuple(map(int, tag[1:].split(".")[:2])) <= (0, 246):
        sys.exit("use the separate release source")
    c = http.client.HTTPSConnection("api.github.com", timeout=20)
    c.request("GET", "/repos/forgewright-ai/sks/releases/latest",
              headers={"User-Agent": "spark-shell"})
    r = c.getresponse()
    if r.status != 200 or json.load(r)["tag_name"] != tag:
        sys.exit("wait for the published release")
    PYTHON
    git -c gpg.openpgp.program=false -c gpg.x509.program=false \
        -c gpg.format=ssh -c gpg.ssh.allowedSignersFile=.git/release-key \
        verify-tag "$obj"
    test "$(git cat-file tag "$obj" | sed -n '1p')" = "object $commit"
    test "$(git cat-file tag "$obj" | sed -n '/^$/q; s/^tag //p')" = "$tag"
    test "$(git cat-file tag "$obj" | grep -ic '^release-review')" = 1
    git cat-file tag "$obj" | grep -Eq \
        '^Release-Review: [0-9a-f]{64} [A-Za-z0-9+/=]+$'
    git checkout -q --detach "$commit"
    test "$(git rev-parse HEAD)" = "$commit"
    unset GIT_CONFIG_NOSYSTEM GIT_CONFIG_GLOBAL
    ./spark-shell on
    )

## Use it

    spark-shell status     what is set up
    spark-shell check      test it
    spark-shell update     move to the newest signed release

- `spark-shell on` shows the parts as numbered rows, each kept or
  dropped: the terminal, the desktop, the login screen, quiet boot and
  voice input.
- `spark-shell theme NAME` changes the colors and the picture.
- `spark-shell want "WORDS"` asks the local AI for a plan. In home, a
  plan waits for Enter.
- `spark-shell off` undoes the setup.

`spark-shell -h` lists every command.
[The cheatsheet](docs/CHEATSHEET.txt) has the keys on one page.

## A first hour

1. Press Super+Return for a terminal, and run `spark-shell check`.
2. Press Super+Space for home. Type the name of an app and press Enter.
3. Press Super+arrow to move between windows, and Super+q to close one.
4. In home, open **settings**, then **theme** under **appearance**.
   Press F3 to preview a work and Esc to go back.
5. Press Super+Escape to lock the screen, then log in again.

## Apps

foot and mpv are spark-shell's own apps, in your theme's colors.
A fresh install asks if you want Firefox and Thunderbird; `--yes` and
updates install neither. spark-shell installs no editor. Home opens a file,
a note, a link or a web page with your system's default app
(`xdg-open`). Where none opens that kind of file, one
line says so. Home's apps show every app your machine has.

Releases v0.224 to v0.235.2 installed Firefox and Thunderbird and
styled them. `spark-shell on` and `spark-shell off` now take that
styling back where it is as spark-shell left it, and leave the apps,
your profiles and your changes. `spark-shell notes` at a terminal
opens a note in `$EDITOR`, else your text app, nano or vi.

## Where it runs

| system                   | terminal | desktop              | login screen    |
| ------------------------ | -------- | -------------------- | --------------- |
| Debian 13                | yes      | yes                  | yes             |
| Ubuntu 24.04 or newer    | yes      | yes, proven headless | yes, not proven |
| Arch                     | yes      | yes                  | yes             |
| Void (glibc)             | yes      | yes                  | yes             |
| Fedora                   | yes      | yes, proven headless | yes, not proven |
| openSUSE Tumbleweed      | yes      | yes, proven headless | yes, not proven |
| Windows, Ubuntu on WSL 2 | yes      | no                   | no              |

"Proven headless" means CI ran the desktop in a container of that
family and no more: a screen, a keyboard and sound are a machine's
proof. The desktop's own programs are built for x86_64 alone today.

On a very new Intel laptop, read
[the install guide](docs/INSTALL.md#a-very-new-intel-laptop-on-debian-stable)
first.

## What leaves this machine

- `want`, and words you say or type for the AI, go to the model that
  spark uses. It runs on this machine unless you chose another server.
- `spark-shell update` reads the releases from github.com. Setup gets
  packages from your distribution, and spark-shell's own programs and
  fonts from github.com. With spark installed, it also gets a search
  model from huggingface.co.
- Home reads the online exhibitions from github.com, and asks you once
  before the first time.
- Publishing a theme opens a page in your browser. You add the file
  yourself, and spark-shell sends nothing.
- No model sees your clipboard history or the name of a saved password.

## Documents

On your computer, these files are in `~/.spark-shell`. For example, run
`cat ~/.spark-shell/docs/CHEATSHEET.txt`.

- [Install guide](docs/INSTALL.md): what changes, updates and the way
  back.
- [Cheatsheet](docs/CHEATSHEET.txt): commands and keys on one page.
- [Reference](docs/REFERENCE.md): the desktop, settings and themes in
  detail.
- [Contributing](docs/CONTRIBUTING.md): how to send a change.
- [Changelog](CHANGELOG.md): changes in each release.
- [Credits](CREDITS.md): the sources of artwork and other software.

## Bugs

Something does not work as written here? Open an issue with the steps:
https://github.com/forgewright-ai/sks/issues. Issues are public, so
leave out names, addresses, passwords and private paths.

## License

The project code uses the GNU Affero General Public License, version 3 only
(`AGPL-3.0-only`). Read `LICENSE` for the terms. Earlier releases keep
their licenses. See `NOTICE` and `LICENSES/MIT.txt` for inherited MIT
material, and `CREDITS.md` for the sources of artwork and other software.

Project configuration and new code examples use the code license.
New original prose, the reminder sound, boot pictures and transition
animations use [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
See `NOTICE` for attribution and exceptions. Keep the credits and license
with shared copies. Offer a theme under CC0 only if you have the rights
to every part, including pictures copied from another theme.

# sks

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

At a terminal, type this command and press Enter:

```sh
curl -fsSL https://github.com/forgewright-ai/sks/releases/latest/download/get | sh
```

It checks that the newest release is signed and published, puts it in
`~/.spark-shell` and starts setup. Where git, ssh-keygen or curl is
missing, it stops and prints the line that installs them.

Setup asks for your language and the parts to install, with their size
and license, before it changes anything. `sks off` undoes the setup; the
packages stay installed.

- **A new computer**: sks sets it up whole, with its login screen and
  quiet boot. [Start here](docs/INSTALL.md#a-new-computer).
- **A computer in use**: your apps, files, folders, settings and login
  screen stay. sks is one more choice when you log in.
  [Start here](docs/INSTALL.md#a-computer-in-use).

For a script, `--yes` asks nothing:

```sh
curl -fsSL https://github.com/forgewright-ai/sks/releases/latest/download/get | sh -s -- --yes
```

With a screen connected, `--yes` adds the desktop, and on a new computer
the login screen and quiet boot. On Arch, it includes the full system upgrade.
[The install guide](docs/INSTALL.md#install-from-a-script) shows how to
choose the parts.

To read the script before it runs, save it, read it, then start it:

```sh
curl -fsSLO https://github.com/forgewright-ai/sks/releases/latest/download/get
cat get
sh get
```

## Use it

    sks status     what is set up
    sks check      test it
    sks update     move to the newest signed release

`fsks` and `spark-shell` are the same command.

- `sks on` opens setup again, to add or drop a part.
- `sks theme NAME` changes the colors and the picture.
- `sks do "WORDS"` asks the local AI for a plan. In home, a
  plan waits for Enter.
- `sks off` undoes the setup.

`sks -h` lists every command.
[The cheatsheet](docs/CHEATSHEET.txt) has the keys on one page.

## A first hour

1. Press Super+Return for a terminal, and run `sks check`.
2. Press Super+Space for home. Type the name of an app and press Enter.
3. Press Super+arrow to move between windows, and Super+q to close one.
4. In home, open **settings**, then **theme** under **appearance**.
   Press F3 to preview a work and Esc to go back.
5. Press Super+Escape to lock the screen, then log in again.

## Apps

foot and mpv are the apps sks brings, in your theme's colors.
Setup offers Firefox and Thunderbird, and on a new computer Firefox
starts selected; plain `--yes` and updates install neither.
sks installs no editor. Home opens a file,
a note, a link or a web page with your system's default app
(`xdg-open`). Where none opens that kind of file, one
line says so. Home's apps show every app your machine has.

Releases v0.224 to v0.235.2 installed Firefox and Thunderbird and
styled them. `sks on` and `sks off` now take that
styling back where it is as sks left it, and leave the apps,
your profiles and your changes. `sks notes` at a terminal
opens a note in `$EDITOR`, else your text app, nano or vi.

## Where it runs

| system                   | terminal | desktop         | login screen    |
| ------------------------ | -------- | --------------- | --------------- |
| Debian 13                | yes      | real machine    | real machine    |
| Ubuntu 26.04             | yes      | real machine    | virtual machine |
| Ubuntu 24.04             | yes      | virtual machine | virtual machine |
| Arch                     | yes      | real machine    | real machine    |
| Void (glibc)             | yes      | real machine    | real machine    |
| Fedora 45                | yes      | virtual machine | virtual machine |
| openSUSE Tumbleweed      | yes      | virtual machine | virtual machine |
| Windows, Ubuntu on WSL 2 | yes      | no              | no              |

The desktop and the login screen say where they were proven:

- Real machine: a computer, with a screen, a keyboard and sound.
- Virtual machine: a whole system with a screen, from power on to a
  password login and the desktop. It says nothing about a real graphics
  card, sound, Wi-Fi or Bluetooth.

GitHub also tests each change in containers, which have no
screen. The table does not count them. The desktop's own programs are
built for x86_64 alone today.

On a very new Intel laptop, read
[the install guide](docs/INSTALL.md#a-very-new-intel-laptop-on-debian-stable)
first.

## What leaves this machine

- `sks do`, and words you say or type for the AI, go to the model that
  sk uses. It runs on this machine unless you chose another server.
- `sks update` reads the releases from github.com. Setup gets packages
  from your distribution, and the sks programs and fonts from
  github.com. With sk installed, it also gets a search model from
  huggingface.co.
- Home reads the online exhibitions from github.com, and asks you once
  before the first time.
- Publishing a theme opens a page in your browser. You add the file
  yourself, and sks sends nothing.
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

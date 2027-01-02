# Installing sks

[README.md](../README.md#install) has the command. `sks`, `fsks` and
`spark-shell` are the same command. If another program already has the
name `sks` or `fsks`, setup leaves it alone.

## A new computer

Any [supported system](../README.md#where-it-runs) works, and sks sets
it up whole: the desktop, sound, the login screen and quiet boot, your
shell files, and five folders named in your language. Debian 13 is a good
first choice. On a computer so new that Debian lacks its drivers, use
Arch.

1. Install the system with no desktop. In Debian's installer, clear every
   desktop on the software selection page and keep "standard system
   utilities". Make one account for yourself and leave root's password
   empty, which gives your account sudo.
2. Restart and log in. Install what the one command needs:

   ```sh
   sudo apt install -y git openssh-client curl
   ```

3. Run [the one command](../README.md#install), then restart.

sks never divides or erases a disk, and never makes an account: the
system's installer does both.

## A computer in use

sks adds the terminal tools, the desktop and sound. Your apps, files,
folders and settings stay, and so do your login screen, your boot and
your shell files. To start sks, choose it on your login screen. Your
other desktop stays in the same list.

sks takes a computer as in use when it finds a login screen or another
desktop. There, three parts start at no:

- **Login screen** replaces yours for every account, and opens sks alone.
  `sks off login` brings yours back.
- **Quiet boot** changes how the computer starts.
- **Shell files** puts sks's `.bashrc` and `.bash_profile` in place of
  yours, which stay beside them as `.bak` files.

`--yes` leaves these three out. To take one anyway, name it, as in
`--yes --with shell`.

## Remove sks

`sks off` takes out what sks set up and puts back your files and your
login screen. Packages and folders stay. It lists the packages that sks
added and the command that removes them.

## Check the script yourself

The one command downloads a short script, `get`, and runs it. The script
holds the release key. It takes only the newest release that this key
signed and GitHub has published. A failed check installs nothing.

To check the script before it runs, save it and read it:

```sh
curl -fsSLO https://github.com/forgewright-ai/sks/releases/latest/download/get
cat get
```

With `gh`, GitHub's command line, and a login, you can also check that this
repository's release job made the file:

```sh
gh attestation verify get -R forgewright-ai/sks
```

Then run `sh get`.

## Install from a script

`--yes` asks nothing. These words change what it does:

    --with NAMES       add parts, as in desktop,firefox
    --without NAMES    leave parts out
    --lang CODE        the language: en, pt or es
    --quiet            say only what goes wrong
    --plain            plain lines at a terminal, no drawn screens

The parts are terminal, desktop, login, boot, shell, firefox and
thunderbird.
The terminal is always included. For the terminal alone:

```sh
curl -fsSL https://github.com/forgewright-ai/sks/releases/latest/download/get | sh -s -- --yes --without desktop,login,boot
```

With no terminal to ask at, sks takes the defaults, as with `--yes`, and
sudo must work without a password. On Arch, `--yes` includes the full
system upgrade. A wrong word stops it with status 2, and Ctrl+C with 130.

## What changes

sks changes your machine. At a terminal, `sks on` shows the parts it can
set up: the desktop, the login screen, quiet boot, Firefox and
Thunderbird. The arrow keys move, Space changes a part and Enter
installs. A window under 56 columns shows numbered rows instead: a number
and Enter change a row.

On a new computer, the desktop, the login screen, quiet boot and Firefox
start selected. `sks on --yes` takes them too where a screen is
connected, but never Firefox. On
[a computer in use](#a-computer-in-use), only the desktop does.
`sks on terminal` sets up the terminal and no part your config does not
already hold. Before the parts, a clean clone moves to the newest signed
release.

On a new computer, `sks on` replaces your shell files and the settings
of the tools it sets up (yours are saved as `.bak` files) and installs
packages (sudo). With a color theme, it also sets the console colors, at
boot too.
`sks on desktop` makes a login on tty1 start the desktop. Where you
have another login screen, log out and choose sks there instead. On GDM,
as on Ubuntu, click your name first, then the gear icon at the bottom
right. You only do this once.
`sks on login` puts a login screen on tty1 from the next boot.
`sks quiet boot on` changes how the machine boots: GRUB's two
lines, "loading operating system" in the system's language, for two
seconds at the top left, then black until the login screen. It holds
no name of the system or the machine. Press Esc on the black to see
the messages; updates at startup show their own progress. A disk check
can keep the screen black for minutes; leave the computer on. A computer
with an encrypted disk or a serial console keeps the plain quiet boot.

Each of these says what it will change and asks first. `--dry-run`
shows every change and changes nothing. `sks off` undoes it
all; the packages stay installed. On Arch, installing the missing
packages upgrades the whole system in the same transaction. pacman asks
first, but not with `--yes`.

## Packages

The terminal needs bat, eza, fzf, zoxide, fd and the prompt, starship:
about 24 MB on Debian 13. Fedora and Ubuntu 24.04 have no starship
package, so there the prompt is the shell's own.

- jq comes with the desktop. With the terminal alone, it is installed
  the first time a theme needs it.
- kbd is installed once you set a color theme or a console font.

## Voice input

Dictation can use your own engine or the speech models you already
have. Setup keeps these files. It can also check local model files
against the recorded hashes. It no longer downloads the two speech
models or the voice library. Without the second model, dictation uses
the first pass. To supply a missing library, give its local archive
as an absolute `file:///` URL in `SPARK_SHELL_VOICE_RUNTIME_URL`.
For a local import, set `SPARK_SHELL_VOICE_MODEL_URL` to an absolute
`file:///` URL for the archive. The optional `SPARK_SHELL_VOICE_REWRITE_URL`
takes a local folder URL ending in a slash. The expected file names and
hashes are in `src/voice.sh`.

## Moving from the earlier source

If you already have an installation from the earlier source, keep the
checkout and its origin in place. Changing its remote can delete themes
before the new program runs. Use a separate directory for the new
checkout and stop before running `on`. Record the selected theme,
wallpaper and launcher targets. Make a private copy of the theme
folders, loose palettes, saved looks, kept works, gallery lists and
referenced media. A theme export can omit private motion and settings.

Check the copy by hash and restore it to an empty test profile. Compare
`theme show`, palette exports and the selected picture with the original.
Stop if anything differs or would overwrite an existing file. Switch
launchers only with explicit consent for that account. Recheck the
selection and media. Keep the original launchers available for return.

The one command does not move such a checkout: it stops and says so.

## Update

To update, run `sks update`: the clone moves forward to the
newest release signed by a key in its `allowed-signers`, never to a
commit nobody signed, and `on` runs again from it. A release that does
not hold the commit the clone is at moves nothing. Nor does a tag whose
release is not published yet: run it again a few minutes later. It ends
with what is new. The install command updates an installation too.

## Go back to an earlier release

To go back to an earlier release, replace X.Y with its number. Check
the signature before checking out the tag. Stop if the signature is
missing or invalid. Plain `on` can move the checkout forward.

Older releases can update settings and undo history before asking about
setup. The first question below asks permission for those updates.
Only y starts the selected release. It asks separately about setup.

    cd ~/.spark-shell
    git -c gpg.format=ssh -c gpg.ssh.allowedSignersFile=allowed-signers \
        verify-tag vX.Y
    git checkout -q --detach vX.Y
    (
    printf 'Allow settings and undo history updates even if setup stops? [y/N] '
    if IFS= read -r answer && [ "$answer" = y ]; then
      ./spark-shell on terminal || {
        echo 'setup stopped -- approved settings and undo updates may remain'
        exit 1
      }
    else
      echo 'setup skipped'
      exit 1
    fi
    )

Declining the first question leaves the selected checkout, settings
and undo history as they are. A tag skipped by `update` can still be
in the clone. An earlier release lacks the fixes
made since it (CHANGELOG.md). `git tag --sort=-v:refname` lists the
releases, newest first. Your settings stay as they are: one the
earlier release does not know is left alone and counts again after the
next update. A release before v0.252 has no `sks` command, so use
`spark-shell update` to move forward again.

## A very new Intel laptop on Debian stable

A stable release keeps the kernel, Mesa and the firmware it came out
with. On a laptop whose chip is newer, the desktop can end on a blank
screen and the sound can have no card. Install newer ones, which Debian
builds for its stable release too, before `sks on`. On Debian 13,
as root:

    cat > /etc/apt/sources.list.d/backports.list <<'END'
    deb http://deb.debian.org/debian trixie-backports main non-free-firmware
    END
    apt update
    apt install -t trixie-backports linux-image-amd64 libgl1-mesa-dri \
        libegl-mesa0 libgbm1 mesa-vulkan-drivers \
        firmware-intel-graphics firmware-sof-signed
    reboot

Then set up the parts one at a time: `sks on desktop`, and once
the desktop opens at a login on tty1, `sks on login` and
`sks quiet boot on`. Both hold back where they find no working
graphics driver, and `sks check` says so. Neither sees every
fault: a card can take a driver and still show nothing.

No sound card after that: `sks check` says when the chip is
there and its firmware is the likely cause. Where Debian has none new
enough yet, Intel publishes the files in the releases of
github.com/thesofproject/sof-bin: the folders `sof-ipc4` and
`sof-ipc4-tplg` go into `/lib/firmware/intel`, then restart.
sks never fetches or installs firmware itself.

If the screen stays blank, Ctrl+Alt+F2 opens the console login on tty2.
Log in there and go back to a machine that starts in text:

    sks off login
    sks quiet boot off
    sudo reboot

Where no console opens, press Esc in the first two seconds of the boot
for GRUB's menu and take the recovery entry under Advanced options, or
start a rescue system. Then by hand, as root inside the installed one:

    rm /etc/default/grub.d/zz-spark-shell-quiet*.cfg
    rm /etc/grub.d/99_spark_shell_quiet
    sed -i '/^Theme=spark-shell-quiet$/d' /etc/plymouth/plymouthd.conf
    update-alternatives --remove default.plymouth \
        /usr/share/plymouth/themes/spark-shell-quiet/spark-shell-quiet.plymouth
    update-initramfs -u -k all
    update-grub
    systemctl disable greetd
    systemctl enable getty@tty1

If the start stops, press e at the boot menu, add `plymouth.enable=0`
to the line that starts with `linux`, then press Ctrl+X to start.
Where the menu is hidden, press Esc as soon as the first line shows.
On Debian and Ubuntu, at the `(initramfs)` prompt, `echo "$REASON"`
says why the start stopped. `sks quiet boot off` leaves the
plymouth packages installed.

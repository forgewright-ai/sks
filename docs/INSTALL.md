# Installing spark-shell

The commands to install are in [README.md](../README.md#install).

## What changes

spark-shell changes your machine. `spark-shell on` shows what it can
set up as numbered rows, each kept or dropped: the terminal, the
desktop, the login screen, quiet boot and voice input. A number and
Enter changes a row. On a new machine, `spark-shell on` answered
Enter and y sets up the desktop, the login screen and quiet boot, and
so does `spark-shell on --yes`. `spark-shell on terminal` sets up the
terminal and no part your config does not already hold. Before the
rows, a clean clone moves to the newest signed release.

`spark-shell on` replaces your shell
files and the settings of the tools it sets up (yours are saved as
`.bak` files), installs packages (sudo) and sets the console colors,
also at boot.
`spark-shell on desktop` makes a login on tty1 start the desktop.
`spark-shell on login` puts a login screen on tty1 from the next boot.
`spark-shell quiet boot on` changes how the machine boots: GRUB's two
lines, "loading operating system" in the system's language, for two
seconds at the top left, then black until the login screen. It holds
no name of the system or the machine. Press Esc on the black to see
the messages; updates at startup show their own progress. A disk check
can keep the screen black for minutes; leave the computer on. A computer
with an encrypted disk or a serial console keeps the plain quiet boot.

Each of these says what it will change and asks first. `--dry-run`
shows every change and changes nothing. `spark-shell off` undoes it
all; the packages stay installed. On Arch, installing the missing
packages upgrades the whole system in the same transaction, and it
asks first.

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

## Update

To update, run `spark-shell update`: the clone moves forward to the
newest release signed by a key in its `allowed-signers`, never to a
commit nobody signed, and `on` runs again from it. A release that does
not hold the commit the clone is at moves nothing. Nor does a tag whose
release is not published yet: run it again a few minutes later.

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
next update. `spark-shell update` moves forward again.

## A very new Intel laptop on Debian stable

A stable release keeps the kernel, Mesa and the firmware it came out
with. On a laptop whose chip is newer, the desktop can end on a blank
screen and the sound can have no card. Install newer ones, which Debian
builds for its stable release too, before `spark-shell on`. On Debian 13,
as root:

    cat > /etc/apt/sources.list.d/backports.list <<'END'
    deb http://deb.debian.org/debian trixie-backports main non-free-firmware
    END
    apt update
    apt install -t trixie-backports linux-image-amd64 libgl1-mesa-dri \
        libegl-mesa0 libgbm1 mesa-vulkan-drivers \
        firmware-intel-graphics firmware-sof-signed
    reboot

Then set up the parts one at a time: `spark-shell on desktop`, and once
the desktop opens at a login on tty1, `spark-shell on login` and
`spark-shell quiet boot on`. Both hold back where they find no working
graphics driver, and `spark-shell check` says so. Neither sees every
fault: a card can take a driver and still show nothing.

No sound card after that: `spark-shell check` says when the chip is
there and its firmware is the likely cause. Where Debian has none new
enough yet, Intel publishes the files in the releases of
github.com/thesofproject/sof-bin: the folders `sof-ipc4` and
`sof-ipc4-tplg` go into `/lib/firmware/intel`, then restart.
spark-shell never fetches or installs firmware itself.

If the screen stays blank, Ctrl+Alt+F2 opens the console login on tty2.
Log in there and go back to a machine that starts in text:

    spark-shell off login
    spark-shell quiet boot off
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
says why the start stopped. `spark-shell quiet boot off` leaves the
plymouth packages installed.

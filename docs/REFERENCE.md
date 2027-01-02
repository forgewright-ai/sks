# sks reference

How each part works. [README.md](../README.md) says how to start.

## Commands

`sks -h` lists every command. `sks status` says what is
set up, and `sks check` tests it.

`sks do "WORDS"` asks sk for a plan; `sks want`, its older name, does
the same. An unresolved output device, microphone, app or window gets a
choice from the current list. A model's guess does not settle a name
shared by several current targets. If any proposed step fails a check,
the whole plan is held. In home, a proposal waits for Enter;
`sks do --json` returns it without running it. A failure while running
stops the remaining steps; earlier changes are not undone.

The CLI keeps a plan's validated JSON arguments through execution. Note
append preserves spaces, tabs and line breaks; note rename keeps the title
as supplied. Optional desktop context gives way to the request when they
approach the planner's input limit. Output schemas stay in MCP discovery
and are omitted from the CLI's planning input.

## Screens, sound, files and printers

Screens sit edge to edge: one turned off, unplugged or resized leaves no
gap, and one that comes back takes its place again. If every screen
is off at startup or after you unplug one, login and the desktop turn
one back on. They try the built-in screen first and leave your saved
choices alone. Each screen has its own brightness, through its
backlight or DDC/CI (ddcutil). A screen can
show another's picture through wl-mirror. Resolution, refresh rate,
variable refresh rate and HDR are set apart, the last two only where the
screen has them. `sks desktop screen` lists them. A touchscreen
or pen goes on one screen and turns with it; left automatic, a built-in
one stays on the built-in screen and any other spans them all.
`sks desktop touch` lists them.

The sound page lists every output device and microphone a sound card
offers, each named by its device and port: a screen's speakers over HDMI
or DisplayPort, headphones, a laptop's mic. A card plays through one
profile at a time, so picking a port of another profile switches the
card, and undo switches it back. The volume is on the page too.

Files reads an archive as a folder: what it holds by kind, the newest
and the largest. Enter extracts it beside it and Alt+F5 compresses to a
zip; undo moves what was made to the trash. An archive that writes
outside its folder, has a password or is a zip bomb is refused. 7z and
rar need bsdtar.

Storage connects network drives through gvfs, as GNOME Files does: an
SMB share or an NFS export, by its address. The password goes to the
keyring, never to a file. A saved share can connect at each login.
An encrypted USB drive unlocks with its passphrase, typed by a person
and passed only to UDisks, then mounts; lock and eject lock it again.
The disks inside are shown, to look at only. `sks desktop
storage` lists them.

**settings > power** warns at 15% and 5%, and near empty shuts down
after a minute you can cancel.

Printing works through CUPS. It adds a printer CUPS finds on the
network or one typed by its address: IPP Everywhere first, needing no
driver, else an installed driver for its model. No printer is shared.
Each printer has a page for a test page, printing on or off, its jobs,
and paper, source, two-sided, color and quality, kept for your account
alone. Adding and removing printers is for CUPS's administrators, the
lpadmin group on most systems. `sks panel printers` lists them.

Scanning works through SANE: a document in gray to a PDF in
documents/scans, a photo in color to a JPEG or a PNG in pictures/scans.
A document takes every sheet in the feeder, else the page on the glass;
add a page puts more in the same PDF until it is saved. A network
scanner is found through sane-airscan, as GNOME's Document Scanner does,
and a person allows each scan a model asks for. Network discovery is
off on a new install. Turn it on from printing or network, or add a
printer or scanner by its address without it.
`sks panel scanners` lists them.

## Network and firewall

On Linux, VPN is on Settings, Network, and the firewall is a row there that
opens its own page. In a terminal,
`sks panel vpn` and `sks panel firewall` open those same
native forms; `sks dialog vpn` and `sks dialog firewall`
also open them directly. These workflows need no model. VPN profiles use
NetworkManager's WireGuard and OpenVPN backends. Private credentials and
imported profiles stay in the human interface, with a separate review
before saving or connecting.

`sks firewall status` inspects the native state; `sks firewall
--help` lists its exact authorized commands. Changes affect Spark's managed
nftables policy and preserve other native policies. A trial restores the
previous policy unless the person explicitly keeps it after checking
connectivity. Installing the backend does not enable the firewall.

Opening Firewall starts one native status authorization, valid for at most
five minutes. Leaving the view closes it. If it ends or expires, close and
reopen Firewall to refresh. Background discovery never asks for firewall
authentication; changes require their own authorization.

## Passwords and accounts

Saved passwords live in the standard keyring (gnome-keyring's Secret
Service), opened by the login password when you log in and closed with
the lock, whose own PAM service opens it again. Passwords, in
**settings > accounts**, saves, generates, copies, renames, changes and
removes entries; a copied password leaves the clipboard after 30
seconds, and no clipboard history keeps it. A model learns whether the
keyring is locked and nothing else: no entry's name reaches it.
VS Code is told to use the keyring too, in `~/.vscode/argv.json`, unless
that file already says where its passwords go.
On Debian 13, `sks on login` adds two small files in
`~/.config/systemd/user` for an account with no keyring, so apps can use
the one its first login makes. The first desktop or `sks off login`
removes them. A computer with another desktop gets none.

Clipboard history is off until you turn it on in **settings > home dialog** or
with `sks home clipboard on`. It keeps the last 50 texts you
copied in `$XDG_STATE_HOME/spark-shell/clipboard`, mode 600, as plain
text, until you remove them. A password manager's copy is never kept,
nor one over 64 KB; any other copy is, a password copied from a browser
or a token from a terminal too.
Super+Shift+V opens it: type to filter, Enter copies an entry back,
Delete removes one, and **clear history** empties it; undo puts them
back while the dialog is open. No model sees it. Turning it off, and
`sks off desktop`, delete it.

**settings > accounts** lists the users of the computer, each with its
role: administrator (the distribution's admin group, sudo or wheel) or
standard. An administrator adds, promotes, demotes, disables, enables,
resets and removes accounts and manages the groups made here through
one root helper with fixed operations
(`/usr/local/lib/spark-shell/accounts`), allowed by sudo to administrators
alone and asked the administrator's password for each change where sudo
asks one. The last administrator, the caller, a signed-in account and the
system's accounts and groups stay as they are. A new account starts with
sks at the release the administrator's install holds, and its
desktop is set up once its password is set. `AI_ACCESS` in the config
sets how far the AI acts for an account: `off`, `read`, or `act`, where
each step waits for the person. Passwords and accounts are never a
model's, whatever it says.

The lock is part of sks, on the compositor's session lock, once
`sks on desktop` wrote its PAM service
(`/etc/pam.d/spark-shell-lock`, which includes the system's own stack);
swaylock locks where it did not. The login screen asks every question an
account's PAM stack has after the password. A touchscreen types a
password on a keypad drawn by the login screen, the lock and the dialog;
in the dialog, a tap on any line brings it, for a request or an answer.
Super+k, the bar's keyboard button and the keyboard page show or hide the
on-screen keyboard. It starts at the foot of the screen. Tap **float**
to lift it, **redock** to return it to the foot or **hide** to put it
away. Drag the grip or the floating keyboard's header to move it. Hold
near an edge to see where it will snap. Turn **header** off under
**on-screen keyboard** in **settings > input** to use the grip alone.
It remembers the last place that fits until you log out.
Login and unlock use the same keys in a fixed panel. A PIN prompt
starts with a number pad. Both screens handle input locally.

The keyboard takes up to 33% of the screen's height. It has a 65% layout
across and a 60% layout upright. Tap fn, then a key from 1 through = for
f1 through f12. The arrows, home, end, page up and down, delete and the
backtick stay on fn too. Hold a letter, backspace or an arrow to repeat.
Login draws the same keys in its own window and keeps a number pad for a
pin. It takes your answer there and never uses the desktop's keyboard.

## Keys

`sks desktop keys` lists the desktop's keys as bound, and home's
help lists them by subject. The bindings are named actions in
`~/.config/spark-shell/desktop-keys.json` and, for home,
`~/.config/spark-shell/home-keys.json`. A key you give an action in
desktop-keys.json wins over a default on the same key, which is then
unbound. The defaults: `docs/CHEATSHEET.txt` lists them.

## Config

The settings live in `~/.config/spark-shell/config`. `config.example`
lists every key with its default, and the commands write them.

## Language

Open **settings > time & language** to choose English, Spanish, Brazilian
Portuguese or the system's language. sks reads `SPARK_LANG`, then
`LANG_UI` in the config, then the first of `LC_ALL`, `LC_MESSAGES`,
`LANGUAGE` and `LANG` that names a language it has. A locale's region comes
first: `pt_BR.UTF-8` reads Brazilian Portuguese, `es_MX.UTF-8` reads Spanish.
No system locale is needed. A choice takes effect at once: home, the bar and
every open page switch without a reopen.

Every on-screen word goes through the catalog. Numbers use the language's
decimal comma or point, dates and clocks use its names, and a typed yes can
be "si" or "sim". Each language is one gettext file, `lang/es.po` or
`lang/pt_BR.po`, with English as the key. To add one, copy `lang/es.po`,
translate it and run `python3 -I test/lang_test.py`.
`test/lang_leaks.py --lang=CODE` lists any English left on a page in that
language.

## Theme settings

In **Home > settings**, choose **theme** under **appearance**. **The gallery**
has 16 works in two sections. Chromatic Nocturnes has eight dark themes.
Light & Color Studies has eight light themes. Both work offline. A move
through the list highlights a work. Press F3 to preview it and Esc to go
back. Enter opens details. **Apply theme** changes your desktop only.

**Login screen** sets the login screen's look for everyone on a managed
machine. **None** uses the built-in ground. **Colors** uses one of the
approved palettes on a solid ground, picked with the same colors list
as your theme. **Theme's own** puts the theme you wear on the login
screen in one step: its picture, up to 3840 by 2160, or its colors when
it has none. It stays until an administrator picks the row again. Only
an administrator can change it. Select a row, preview with F3 if wanted,
then choose **apply**. The terminal runs sudo once. Esc before Apply
makes no change.

Lock and idle are each person's own: they wear your theme, its picture
where it has one, else a plain ground in its colors. Changing your theme
changes them at once and never the login screen.

Upgrade a managed login screen with `sks on login` at a
terminal. An existing valid machine snapshot stays in use. Older
installations copied a desktop without a separate machine choice, so
they start with **none**. A damaged snapshot falls back to the built-in
ground. An older version does not understand snapshots and can reinstall
its desktop-derived login files. Keep the newer managed login installed
to retain isolation.

Look under **online** for optional exhibitions. Each appears when its
signed release is available. Keeping a work leaves your theme in place.
If an earlier checkout holds your pictures, keep that checkout. A direct
switch to a tree without them can remove the files your settings use.

Each work identifies its source palette. Press F4 on a work to inspect the
**Terminal palette**; select a color to copy its hex value, or choose
**Export palette** to save its colors in the downloads folder.
The same palette is available from the command line:

```sh
sks theme export nord kitty > nord.conf
```

Formats are `env` (all 20 colors), `foot`, `kitty`, `ghostty`, and
`alacritty`. With no format, the command prints `env`.

The sections are listed in `gallery/core/curation.json` and the theme
names in `gallery/core/themes.tsv`. Both ship with sks and work
offline. Every theme keeps its name, settings and command. Wallpaper and
motion, fonts and icons, and interface settings can also be changed on
their own.

`sks theme variant dark|light` switches a theme that has both.
Every theme is three pictures: one for a portrait screen and two
landscapes, so a portrait screen beside two others shows three different
pictures. `sks theme screens` says what each screen shows.

Saved themes have their own entry. Personal themes take precedence when
names match; they live in `$XDG_CONFIG_HOME/spark-shell/themes/` (default
`~/.config/spark-shell/themes/`). To add a collection of your own, put its
theme names, one per line, in the adjacent `galleries/` directory, for
example `studio.list`.

**Your themes** lists the themes you made or installed and the ways to
make one: from the theme in use, a picture or a theme file. A theme's
own page has rename, duplicate and remove. **Colors** changes
the 20 colors of the theme in use and names its other variant. Enter on
a color opens a picker: a strip of swatches each for its hue, its shade
and its strength, the theme's other colors, and the prompt for a value
typed (`#rrggbb` or a color's name). The theme page holds the wallpaper,
wallpaper motion, the screen saver, the clock over the art and the login
screen. **Interface** holds the pointer and home motion, with a theme's
own opening and closing. A bundled theme changes as a look of its own
until you save it.

The Gallery shows exhibitions online. In Home, the gallery's exhibitions
online shows the one that is open: each work's picture and size, and what
keeps it. Home asks you once before it reads them from github.com, and
`sks theme online off` makes it ask again. In the terminal,
`sks theme exhibition` shows it, `sks theme keep NAME` keeps
it, or one of its works, and `sks theme let go NAME` takes it off your
computer again. Your look does not change, what you keep works with no
network, and a work in use stays. An exhibition is taken only when the release
key signed it, and every file is checked against the sha256 that release
names.

To share a theme, `sks theme export NAME spark-theme` writes
`NAME.spark-theme` to the downloads folder: its colors, look and still
pictures. The pointer and text size stay yours. Every picture loses its
metadata: the place, camera, date, color profile, comments and small
preview. A photo that only its metadata turns upright is refused, as is a
file that cannot be cleaned.

A shared theme holds still pictures. An animated wallpaper or a dialog
animation of your own stays on your machine, its still goes, and the
answer says so. Moving pictures from a signed exhibition you kept can
go to another computer that keeps that work too. Check the license and
include the credits when you share a work.

`sks theme install FILE` reads one as data, checks it as the
gallery's themes are, and saves it in your themes; `sks theme
NAME` uses it. Only a person installs a theme file. A picture is a PNG,
or a JPG of 64 scans at most. `sks theme check FILE`
judges a theme file the same way and changes nothing.

To offer a theme of yours to everyone, choose "publish" on
its page, or `sks theme publish NAME`. It says first what that
means: the theme becomes public, your GitHub name is shown as its author,
you state it is your own work, you give it to the public domain (CC0
1.0), and it appears in the Gallery after a check and a review. Then it
writes the theme file to the downloads folder, with moving pictures of
your own left out, and opens the
[Gallery's](https://github.com/forgewright-ai/spark-shell-gallery) page
in your browser, where you add the file yourself. sks sends
nothing.

## How operations work

Audio operations live in `src/sound.sh`, display operations in
`src/screen.sh` and `src/trial.sh`, and network profile transactions in
`lib/network.py`. The CLI, MCP providers, native controls and audio keys
call these operations. They resolve a native target, check it again before
writing, and read the result back. They need no LLM. The compositor adapter
and native audio and network managers remain responsible for the platform.

Audio and display changes keep private operation receipts under
`$XDG_STATE_HOME/spark-shell/operations`; network changes use the existing
network receipt store at `$XDG_STATE_HOME/spark-shell/network`. An intent
is recorded before mutation. A completed receipt is written only after
readback. Undo compares the state with the
receipt before changing it and verifies the result. An external volume
change prevents volume undo; a later mute change is preserved. Display
undo conservatively refuses any later display or configuration change.
An interrupted or timed-out operation may have changed state: inspect it
before retrying. A failed undo remains available in the CLI journal.

Providers use MCP 2025-06-18 over stdio. Initialize, then send
`notifications/initialized` before discovery or calls. Subscriptions are
owned by their URI and released on unsubscribe or disconnect. Calls have
a deadline covering native preflight, execution and readback; progress
does not extend it. Cancellation stops the remaining
work, sends no result for the cancelled request, and does not claim to
reverse changes already made. A failure or unconfirmed result stops a
CLI or native plan.
With the Python runtime, a private transient ticker replaces repeated sleep
processes while a provider waits; completion and shutdown reap it. A failed
ticker stops the worker with an unconfirmed result. The portable runtime
retains its polling fallback.
Request IDs are unique within a session. Numeric IDs must be integers in
the exact range supported by the JSON engine, from -(2^53-1) to 2^53-1.
Input is queued in order with a 2 MiB budget (at least 4 KiB per
message). The Python reader keeps requests in memory; the recovery reader
uses private temporary files and refuses credential arguments. A full
queue closes the session. Both readers continue receiving
cancellation while another request waits to execute; no extra process
is needed.

Protected operations require a grant from the native interaction path at
the execution boundary. `clientInfo`, a tool annotation, an MCP argument
or a model's confirmation cannot grant authority. The native host passes
a private Unix socket on descriptor 9. Each grant binds one request ID,
tool and complete typed arguments, is consumed once, and is kept outside
MCP. Mutation workers close that descriptor before running native commands.
Display Keep and Back grants also bind the exact trial token. A pending
trial must be answered explicitly before another display change; an
ordinary mutation cannot implicitly keep it. Failed recovery stays available
after reconnecting. Timer expiry alone does not confirm recovery; conflicting
external changes are preserved and recorded as unconfirmed.
Credential fields are omitted from model discovery; native credentials
travel through pipes, not command arguments or operation receipts. Native
OS permissions still apply: a grant cannot confer root privileges.

An undo journal is data, not authorization. Its whole list is validated
before execution, and protected or credential-bearing entries are refused.
Client file roots cannot expose hidden folders, internal state or the host
programs. These boundaries also apply when a client names those paths as
roots rather than as files under its home.
Recursive copy, move, rename and replacement also refuse ancestors of
protected trees; browsing their public siblings remains available.

This boundary assumes the model can request MCP operations but cannot run
arbitrary code as the desktop user. A hostile same-user process can read
or replace that user's programs and files, or create its own host and
socket. Unix permissions alone do not isolate such processes. Native
managers also do not offer a transaction shared with every external editor;
readback and compare-before-write detect conflicting edits but cannot
eliminate every race with an unrelated process.

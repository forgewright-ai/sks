#!/usr/bin/env python3
"""Installer transactions in an isolated HOME, with no native package manager."""
import fcntl
import hashlib
import os
from pathlib import Path
import pty
import re
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unittest

REPO = Path(__file__).resolve().parents[1]


class FirewallDependencies(unittest.TestCase):
    def setUp(self):
        self.fixture = Install()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root
        self.native = self.fixture.native
        (self.root / 'tmp').mkdir()
        self.preset = self.native / 'usr/lib/systemd/system-preset/99-default.preset'
        self.preset.parent.mkdir(parents=True)
        self.preset.write_text('disable *\n')
        self.fixture.stub('systemd-analyze', "printf '%s\\n' /etc/systemd/system /run/systemd/transient /run/systemd/generator /etc/systemd/system.control /usr/lib/systemd/system")
        self.fixture.stub('timeout', 'shift; exec "$@"')
        self.fixture.stub('systemctl', '''
if [ "${2:-}" = is-enabled ]; then echo "${POST_ENABLE:-disabled}"; exit 1; fi
if [ "$1" = --no-pager ]; then echo "${POST_ACTIVE:-inactive}"; exit 0; fi
case "$1" in --root="$HOME"/tmp/firewall-preset.*) probe=${1#--root=} ;; *) exit 91 ;; esac
[ "$2 $3 $4 $5" = '--no-reload --preset-mode=enable-only preset nftables.service' ] || exit 92
echo inspected >> "$HOME/inspections"
case ${PRESET_FIXTURE:-disabled} in
 enabled) mkdir -p "$probe/etc/systemd/system/multi-user.target.wants"; ln -s /usr/lib/systemd/system/nftables.service "$probe/etc/systemd/system/multi-user.target.wants/nftables.service" ;;
 failed) exit 1 ;;
 changed) echo 'enable nftables.service' > "$ROOT/usr/lib/systemd/system-preset/99-default.preset" ;;
 added) mkdir -p "$ROOT/etc/systemd/system-preset"; echo 'enable nftables.service' > "$ROOT/etc/systemd/system-preset/00-local.preset" ;;
 removed) rm "$ROOT/usr/lib/systemd/system-preset/99-default.preset" ;;
 unit) mkdir -p "$ROOT/run/systemd/transient"; echo native > "$ROOT/run/systemd/transient/nftables.service" ;;
 alias) mkdir -p "$ROOT/etc/systemd/system/multi-user.target.wants"; ln -s /usr/lib/systemd/system/nftables.service "$ROOT/etc/systemd/system/multi-user.target.wants/local-firewall.service" ;;
esac
''')

    def install(self, **environment):
        script = '''. "$REPO/src/lang.sh"
. "$REPO/src/packages.sh"
PM=${MANAGER:-dnf}
pkg_installed() { [ "${INSTALLED:-no}" = yes ]; }
pkg_install() { printf '%s\\n' "$*" >> "$HOME/transactions"; }
if [ "${PRESET_ONLY:-no}" = yes ]; then pkg_firewall_preset_safe
else pkg_install_on nftables; fi
'''
        return subprocess.run(['/bin/sh', '-c', script], text=True, capture_output=True, timeout=10,
            env={**self.fixture.env, 'REPO': str(REPO), 'ROOT': str(self.native), 'TMP': str(self.root / 'tmp'), **environment})

    def test_native_preset_probe_stays_private_and_disabled_install_proceeds(self):
        for manager in ('dnf', 'zypper'):
            result = self.install(MANAGER=manager)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.fixture.transactions(), ['nftables', 'nftables'])
        self.assertEqual(self.preset.read_text(), 'disable *\n')
        self.assertEqual([f.name for f in (self.root / 'tmp').iterdir() if not f.name.startswith('pkg.')], [])

    def test_enable_unknown_and_concurrent_edits_refuse_before_package_dispatch(self):
        for mode in ('enabled', 'failed', 'changed', 'added', 'removed', 'unit', 'alias'):
            with self.subTest(mode=mode):
                self.preset.write_text('disable *\n')
                result = self.install(PRESET_FIXTURE=mode)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(self.fixture.transactions(), [])
                self.assertEqual([f.name for f in (self.root / 'tmp').iterdir() if not f.name.startswith('pkg.')], [])
                shutil.rmtree(self.native / 'run/systemd/transient', ignore_errors=True)

    def test_preexisting_native_unit_and_links_are_preserved(self):
        for suffix in ('nftables.service', 'multi-user.target.wants/nftables.service', 'multi-user.target.wants/local-firewall.service'):
            file = self.native / 'etc/systemd/system' / suffix
            file.parent.mkdir(parents=True, exist_ok=True)
            file.symlink_to('/usr/lib/systemd/system/nftables.service')
            result = self.install()
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(file.is_symlink())
            self.assertEqual(self.fixture.transactions(), [])
            file.unlink()

    def test_oversize_and_special_presets_do_not_reach_systemd(self):
        import os
        for special in (False, True):
            if special:
                self.preset.unlink(); os.mkfifo(self.preset)
            else:
                self.preset.write_text('disable *\n' + '#' * 65537)
            result = self.install()
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((self.root / 'inspections').exists())
            self.assertEqual(self.fixture.transactions(), [])

    def test_linked_unit_and_dependency_directories_are_preserved_and_refused(self):
        units = self.native / 'etc/systemd/system'
        custom = self.native / 'custom-system'
        custom.mkdir()
        (custom / 'local-firewall.service').symlink_to('/usr/lib/systemd/system/nftables.service')
        units.parent.mkdir(parents=True)
        units.symlink_to(custom, target_is_directory=True)
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(units.is_symlink())
        self.assertEqual(self.fixture.transactions(), [])
        units.unlink(); units.mkdir()
        wanted = units / 'multi-user.target.wants'
        wanted.symlink_to(custom, target_is_directory=True)
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(wanted.is_symlink())
        self.assertTrue((custom / 'local-firewall.service').is_symlink())
        self.assertEqual(self.fixture.transactions(), [])

    def test_installed_backend_skips_initial_install_preset_guard(self):
        self.fixture.stub('systemctl', 'exit 99')
        result = self.install(INSTALLED='yes')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.fixture.transactions(), ['nftables'])

    def test_unexpected_post_install_enablement_or_runtime_state_is_preserved(self):
        for settings in ({'POST_ENABLE': 'enabled'}, {'POST_ENABLE': 'unknown'}, {'POST_ACTIVE': 'active'}, {'POST_ACTIVE': 'failed'}):
            result = self.install(**settings)
            self.assertNotEqual(result.returncode, 0, result.stderr)
            self.assertIn('native changes are preserved', result.stderr)
        self.assertEqual(self.fixture.transactions(), ['nftables'] * 4)

    @unittest.skipUnless(sys.platform.startswith('linux') and shutil.which('systemctl') and shutil.which('systemd-analyze'), 'native systemd preset tool unavailable')
    def test_real_systemd_resolves_native_order_masks_and_default_enable(self):
        (self.fixture.bins / 'systemctl').unlink()
        (self.fixture.bins / 'systemctl').symlink_to(shutil.which('systemctl'))
        (self.fixture.bins / 'systemd-analyze').unlink()
        (self.fixture.bins / 'systemd-analyze').symlink_to(shutil.which('systemd-analyze'))
        local = self.native / 'etc/systemd/system-preset/00-local.preset'
        local.parent.mkdir(parents=True)
        for content, allowed in (('disable nftables.service\n', True), ('enable nftables.service\n', False),
                                 ('ignore nftables.service\n', True), ('enable nft*.service\n', False)):
            local.write_text(content)
            result = self.install(PRESET_ONLY='yes')
            self.assertEqual(result.returncode == 0, allowed, result.stderr)
        local.unlink()
        mask = local.with_name(self.preset.name)
        mask.symlink_to('/dev/null')
        result = self.install(PRESET_ONLY='yes')  # masking disable * exposes systemd's default-enable policy
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertTrue(mask.is_symlink())
        self.assertEqual(self.preset.read_text(), 'disable *\n')
        mask.unlink()
        units = self.native / 'etc/systemd/system'
        (units / 'multi-user.target.wants').mkdir(parents=True)
        for alias in (units / 'local-firewall.service', units / 'multi-user.target.wants/local-firewall.service'):
            alias.symlink_to('/usr/lib/systemd/system/nftables.service')
        self.assertNotEqual(self.install(PRESET_ONLY='yes').returncode, 0)
        # Native readback demonstrates why installing the missing target is
        # unsafe despite a disabling preset: an existing alias is enabled.
        unit = self.native / 'usr/lib/systemd/system/nftables.service'
        unit.parent.mkdir(parents=True)
        unit.write_text('[Service]\nExecStart=/bin/true\n[Install]\nWantedBy=multi-user.target\n')
        result = subprocess.run([shutil.which('systemctl'), '--root=' + str(self.native), 'is-enabled', 'local-firewall.service'],
                                capture_output=True, text=True, timeout=5)
        self.assertIn(result.stdout.strip(), ('enabled', 'alias'), result.stdout + result.stderr)


class Install(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bins = self.root / "bin"
        self.bins.mkdir()
        # An allowlist keeps host services, downloads and package managers unreachable.
        for name in ("sh", "dirname", "sed", "tr", "grep", "sort", "paste", "cut", "awk",
                     "mktemp", "rm", "mkdir", "cat", "date", "readlink", "jq", "ln", "link", "chmod",
                     "env", "head", "tail", "wc", "basename", "cp", "mv", "find", "cmp",
                     "touch", "rmdir", "python3", "cksum", "printf", "ls", "tee"):
            if path := shutil.which(name):
                (self.bins / name).symlink_to(path)
        self.stub("uname", "echo Linux")
        self.stub("id", 'case "$1" in -u) echo 0 ;; -un) echo fixture ;; *) echo fixture ;; esac')
        self.stub("sudo", '[ "${1:-}" != -n ] || shift; exec "$@"')
        self.stub("tty", "exit 1")
        self.stub("pacman", '''case "$1" in
    -Qq) [ "$2" != pulseaudio ] && [ -e "$HOME/installed" ]; exit $? ;;
esac
printf '%s\\n' "$*" >> "$HOME/transactions"
if [ -t 0 ]; then echo terminal; else echo none; fi >> "$HOME/inputs"
if [ -e "$HOME/ask" ]; then   # pacman's own question: n ends it in 1, nothing installed
    printf ':: Proceed with installation? [Y/n]'; read -r a || a=''; echo   # the line end the terminal's echo of Enter gives
    case $a in n*|N*) exit 1 ;; esac
fi
if [ -e "$HOME/fail" ] || { [ "$1" != -Syu ] && [ ! -e "$HOME/allow-stale" ]; }; then
    echo 'error: failed retrieving file: The requested URL returned error: 404' >&2
    exit 1
fi
: > "$HOME/installed"
''')
        self.stub("systemctl", 'printf "%s\\n" "$*" >> "$HOME/services"')
        self.os_release = self.root / "os-release"
        self.os_release.write_text("ID=arch\n")
        self.native = self.root / "native"
        (self.native / "run/systemd/system").mkdir(parents=True)
        self.config = self.root / ".config/spark-shell/config"
        self.env = {
            "HOME": str(self.root), "PATH": str(self.bins), "LC_ALL": "C", "TERM": "dumb",
            "XDG_CONFIG_HOME": str(self.root / ".config"),
            "XDG_STATE_HOME": str(self.root / ".local/state"),
            "XDG_DATA_HOME": str(self.root / ".local/share"),
            "SPARK_SHELL_ROOT": str(self.native), "SPARK_OS_RELEASE": str(self.os_release),
            "SPARK_SHELL_DEV": str(self.root / "dev"),
            "SPARK_SHELL_PTS_DIR": str(self.root / "pts"),
            "SPARK_SHELL_FONT_URL": "none", "SPARK_SHELL_DIALOG_URL": "none",
            "FONT": "DejaVu Sans Mono:size=12", "THEME": "none",
            "SPARK_SHELL_TEST_TTY": "1",   # a person at the terminal; the no-terminal tests clear it
            "SPARK_SHELL_MOVED": "1",   # a plain on never moves the tree under test to a release
        }

    def stub(self, name, body):
        path = self.bins / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    def run_shell(self, *args, answer="", terminal=True, **env):
        """sks with a person at a terminal: a pty on its input, ANSWER typed there. terminal=False: nobody, a pipe."""
        argv = ["/bin/sh", str(REPO / "spark-shell"), *args]
        if not terminal:
            return subprocess.run(argv, env={**self.env, **env}, input=answer, text=True, capture_output=True, timeout=30)
        ours, theirs = pty.openpty()
        try:
            run = subprocess.Popen(argv, env={**self.env, **env}, stdin=theirs, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            os.close(theirs)
            os.write(ours, answer.encode())
            out, err = run.communicate(timeout=30)
        finally:
            os.close(ours)
        return subprocess.CompletedProcess(argv, run.returncode, out, err)

    def lines(self, name):
        path = self.root / name
        return path.read_text().splitlines() if path.exists() else []

    def assert_rows_tidy(self, said):
        """No row ends in a space or holds two in its words (past the two padded columns)."""
        for line in said.splitlines():
            # the questions alone: a person's answer ends each one's line, which a pipe does not echo
            if line in ("Continue? [y/N] ", "Continue? [y/N] Install Firefox for the web? [y/N] Install Thunderbird for email? [y/N] "):
                continue
            self.assertEqual(line, line.rstrip(), "a line ends in a space: %r" % line)
            if line[:5] in ("todo ", "ok   ", "would", "skip "):
                self.assertNotIn("  ", line[20:], "two spaces in a row's words: %r" % line)

    def transactions(self):
        path = self.root / "transactions"
        return path.read_text().splitlines() if path.exists() else []

    def test_stale_database_is_refreshed_with_full_upgrade(self):
        result = self.run_shell("on", "terminal", "--yes")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(self.transactions()), 1)
        args = self.transactions()[0].split()
        self.assertEqual(args[:2], ["-Syu", "--needed"])
        self.assertNotIn("--noconfirm", args)
        self.assertEqual(self.lines("inputs"), ["terminal"], "pacman's question needs the person's terminal")
        self.assertTrue((self.root / ".bash_profile").exists())

    def test_package_failure_preserves_files_and_startup_choices(self):
        original = "DESKTOP=none\nLOGIN=no\nFONT=DejaVu Sans Mono:size=12\n"
        self.config.parent.mkdir(parents=True)
        self.config.write_text(original)
        profile = self.root / ".bash_profile"
        profile.write_text("# existing login shell\n")
        (self.root / "fail").touch()
        for args in (("on", "desktop"), ("desktop", "on"), ("on", "login"),
                     ("login", "on"), ("apply",)):
            with self.subTest(args=args):
                result = self.run_shell(*args, "--yes")
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("404", result.stderr)
                self.assertEqual(self.config.read_text(), original)
                self.assertEqual(profile.read_text(), "# existing login shell\n")
                self.assertFalse((self.root / ".config/sway/config").exists())
                self.assertFalse((self.root / "services").exists())
                self.assertNotIn("open a new shell", result.stdout)
                self.assertNotIn("render look", result.stdout)

    def test_failed_first_install_does_not_save_desktop_choice(self):
        (self.root / "fail").touch()
        result = self.run_shell("on", "desktop", "--yes")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.config.exists())
        self.assertFalse((self.root / ".bash_profile").exists())

    def test_successful_retry_commits_desktop_choice(self):
        (self.root / "fail").touch()
        self.assertNotEqual(self.run_shell("on", "desktop", "--yes").returncode, 0)
        (self.root / "fail").unlink()
        result = self.run_shell("on", "desktop", "--yes")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("DESKTOP=sway\n", self.config.read_text())
        self.assertTrue((self.root / ".config/sway/config").exists())

    def test_dry_run_does_not_install_or_save_configuration(self):
        result = self.run_shell("on", "desktop", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.transactions())
        self.assertFalse(self.config.exists())
        self.assertFalse((self.root / ".bash_profile").exists())
        self.assertIn("full system upgrade", result.stdout.lower())

    def test_installed_dependencies_do_not_trigger_upgrade(self):
        (self.root / "installed").touch()
        result = self.run_shell("on", "terminal", "--yes")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.transactions())

    def test_rejected_consent_mentions_upgrade_and_changes_nothing(self):
        for args in (("on",), ("on", "desktop"), ("on", "login")):
            with self.subTest(args=args):
                # a plain on shows its rows first (#275): Enter alone goes to the question, then the refusal
                result = self.run_shell(*args, answer="\nn\n" if args == ("on",) else "n\n")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("full system upgrade", result.stdout.lower())
                self.assertFalse(self.transactions())
                self.assertFalse(self.config.exists())
                self.assertFalse((self.root / ".bash_profile").exists())

    def test_the_failure_row_names_the_packages_and_pacmans_reason_then_the_next_step(self):
        (self.root / "fail").touch()
        reason = "(error: failed retrieving file: The requested URL returned error: 404) -- once that is fixed, "
        for args, again in ((("on",), "sks on"), (("on", "desktop"), "sks on desktop"), (("apply",), "sks on")):
            with self.subTest(args=args):
                result = self.run_shell(*args, "--yes")
                row = next(line for line in result.stdout.splitlines() if line.startswith("todo   packages"))
                self.assertRegex(row, r"^todo   packages     pacman could not install: \S")
                self.assertTrue(row.endswith(reason + again), row)
                self.assertNotIn("again", row)
                self.assertNotIn("sudo pacman -Syu", result.stdout)
                self.assert_rows_tidy(result.stdout)

    def test_no_terminal_never_reaches_pacmans_question(self):
        for stands_in in ("", "1"):   # the variable that stands in for a terminal elsewhere never opens pacman's upgrade
            result = self.run_shell("on", "terminal", "--yes", terminal=False, SPARK_SHELL_TEST_TTY=stands_in)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse(self.transactions(), "pacman asks, and nobody is here")
        self.assertIn("pacman asks before it upgrades", result.stdout)
        self.assertIn("so they go on", result.stdout)
        self.assertTrue((self.root / ".bash_profile").exists(), "update must still render")

    def test_no_at_pacmans_question_on_a_typed_on_terminal_stops_and_changes_nothing(self):
        (self.root / "ask").touch()
        result = self.run_shell("on", "terminal", "--yes", answer="n\n")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.lines("inputs"), ["terminal"], "pacman asked the person")
        self.assertIn("setup stopped before changing shell or desktop files", result.stderr)
        self.assertFalse((self.root / ".bash_profile").exists())
        self.assertFalse(self.config.exists())

    def test_no_at_pacmans_question_on_update_goes_on_with_a_todo_row(self):
        # update's on terminal --yes, after the tree moved: n at pacman's own question leaves no half update; the links
        # and renders follow the tree, and the packages row says what to do next
        (self.root / "ask").touch()
        result = self.run_shell("on", "terminal", "--yes", answer="n\n", SPARK_SHELL_UPDATING="1")
        self.assertEqual(self.lines("inputs"), ["terminal"], "pacman asked the person")
        self.assertFalse((self.root / "installed").exists())
        row = next(line for line in result.stdout.splitlines() if line.startswith("todo   packages"))
        self.assertRegex(row, r"^todo   packages     pacman could not install: \S")
        self.assertTrue(row.endswith("-- once that is fixed, sks on"), row)
        self.assertNotIn("setup stopped before", result.stderr)
        self.assertTrue((self.root / ".bash_profile").exists(), "the links and renders went on")
        self.assert_rows_tidy(result.stdout)

    def test_no_terminal_desktop_or_login_asks_nothing_under_yes(self):
        for args in (("on", "desktop"), ("on", "login")):
            with self.subTest(args=args):
                self.setUp()
                result = self.run_shell(*args, "--yes", terminal=False)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(self.transactions()[0].split()[:3], ["-Syu", "--needed", "--noconfirm"])
                self.assertIn({"desktop": "DESKTOP=sway\n", "login": "LOGIN=yes\n"}[args[1]], self.config.read_text())

    def plain_on_over_ssh(self, *, sudo_once=False, config=None):
        """A plain on --yes over ssh (#493): no terminal, a screen connected, so the desktop and the login screen are
        kept; anything fetched is recorded. sudo_once: a person who is not root, and sudo wants a password."""
        status = self.root / "sys/class/drm/card0-HDMI-A-1/status"
        status.parent.mkdir(parents=True, exist_ok=True)
        status.write_text("connected\n")
        for fetcher in ("curl", "wget"):
            self.stub(fetcher, 'printf "%s\\n" "$*" >> "$HOME/fetches"; exit 1')
        if config is not None:
            self.config.parent.mkdir(parents=True, exist_ok=True)
            self.config.write_text(config)
        if sudo_once:
            self.stub("id", 'case "$1" in -u) echo 1000 ;; *) echo fixture ;; esac')
            self.stub("sudo", "exit 1")
        return self.run_shell("on", "--yes", terminal=False, SPARK_SHELL_SYS=str(self.root / "sys"), SPARK_SHELL_TEST_TTY="")

    def assert_stopped_at_the_packages(self, result, why):
        said = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, said)
        self.assertFalse(self.transactions(), "nobody can answer the package manager")
        row = next(line for line in result.stdout.splitlines() if line.startswith("todo   packages"))
        self.assertRegex(row, r"^todo   packages     still to install: \S")
        self.assertTrue(row.endswith(" -- sks on at a terminal (%s)" % why), row)
        self.assertIn("sks: the packages are not in; setup stopped before changing shell or desktop files.", result.stderr)
        for never in ("Set up:", "Restart to reach the login screen", "the large downloads", "open a new shell", "Log out and log in"):
            self.assertNotIn(never, said)
        self.assertFalse((self.root / "fetches").exists(), "nothing is fetched for a run that cannot finish")
        self.assertFalse(self.config.exists(), "a choice was saved")
        self.assertFalse((self.root / ".bash_profile").exists())
        self.assertFalse((self.root / ".config/sway/config").exists())

    def test_no_terminal_plain_on_stops_at_its_packages_and_says_nothing_set_up(self):
        self.assert_stopped_at_the_packages(self.plain_on_over_ssh(sudo_once=True), "sudo once")

    DESKTOP_ENDING = "\nnext   login        log in on the first console (tty1) to start the desktop\n"

    def test_named_parts_language_and_quiet_for_a_script(self):
        result = self.run_shell("on", "--yes", "--with", "desktop", "--without", "login", "--lang", "pt", terminal=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.config.read_text()
        self.assertIn("DESKTOP=sway\n", text)
        self.assertIn("LANG_UI=pt_BR\n", text)
        self.assertNotIn("LOGIN=yes", text)
        self.assertRegex(result.stdout, r"(?m)^ok +pacotes +instalado$")
        for name in ("spark-shell", "sks", "fsks"):
            self.assertTrue((self.root / ".local/bin" / name).is_symlink(), name)
        # no terminal and no --yes: the defaults, as with --yes
        quiet = self.run_shell("on", "terminal", "--quiet", terminal=False, SPARK_SHELL_TEST_TTY="")
        self.assertEqual((quiet.returncode, quiet.stdout), (0, ""), quiet.stderr)

    def test_a_wrong_word_changes_nothing(self):
        for args in (("--with", "netscape"), ("--with",), ("--without", "terminal"), ("--lang", "fr"),
                     ("--with", "firefox", "--without", "desktop")):
            with self.subTest(args=args):
                result = self.run_shell("on", "--yes", *args, terminal=False)
                self.assertEqual((result.returncode, result.stdout), (2, ""), result.stderr)
                self.assertRegex(result.stderr, r"^sks: \S")
                self.assertFalse(self.transactions())
                self.assertFalse(self.config.exists())

    def keys(self, *args, typed):
        """The screens at a real terminal: each key goes once the drawing rests."""
        for name in ("stty", "sleep", "dd", "seq", "kill"):
            if (path := shutil.which(name)) and not (self.bins / name).exists():
                (self.bins / name).symlink_to(path)
        pid, fd = pty.fork()
        if pid == 0:
            os.execve("/bin/sh", ["sh", str(REPO / "spark-shell"), *args], {**self.env, "TERM": "xterm", "SPARK_SHELL_TEST_TTY": ""})
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 90, 0, 0))
        said, typed, end = b"", list(typed), time.monotonic() + 60
        while time.monotonic() < end:
            if select.select([fd], [], [], 1)[0]:
                try:
                    part = os.read(fd, 65536)
                except OSError:
                    break
                if not part:
                    break
                said += part
            elif typed:
                os.write(fd, typed.pop(0))
        os.close(fd)
        return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), said.decode("utf-8", "replace")

    def test_the_screens_ask_the_language_and_the_parts_then_draw_each_step(self):
        rc, said = self.keys("on", typed=[b"\r", b"q"])
        self.assertEqual(rc, 1, said)
        self.assertIn("What to install", said)
        self.assertIn("Noto Color Emoji, 10 MB, by Google, OFL-1.1", said)
        self.assertFalse(self.config.exists() or self.transactions(), "a cancel changed something")
        self.stub("firefox", "exit 0")   # one that is here has a row that says so, and the cursor passes it: up from the first is the last
        rc, said = self.keys("on", typed=[b"\r", b"\x1b[A", b"q"])
        self.assertRegex(said, r"Firefox\x1b\[K\x1b\[26Galready installed")
        self.assertIn("> Thunderbird", said)
        (self.bins / "firefox").unlink()
        rc, said = self.keys("on", typed=[b"\x03"])
        self.assertEqual(rc, 130, said)
        rc, said = self.keys("ver", "--plain", typed=[])
        self.assertRegex(said, r"^sks [0-9.]+\r\n$")
        rc, said = self.keys("on", "--plain", typed=[b"\r", b"n\r"])
        self.assertEqual((rc, "\x1b[" in said), (1, False), said)
        self.assertFalse(self.config.exists() or self.transactions(), "a cancel changed something")
        # down to Portuguese; down past the desktop to the login screen, which goes out; install; no restart
        (self.root / "installed").touch()
        rc, said = self.keys("on", typed=[b"\x1b[B", b"\r", b"\x1b[B", b" ", b"\r", b"n"])
        self.assertEqual(rc, 0, said)
        for words in ("O que instalar", "Instalando sks", "sks est\u00e1 pronto."):
            self.assertIn(words, said)
        text = self.config.read_text()
        self.assertIn("LANG_UI=pt_BR\n", text)
        self.assertIn("DESKTOP=sway\n", text)
        self.assertNotIn("LOGIN=yes", text)

    def test_the_ending_leaves_out_the_login_screen_when_greetd_is_not_installed(self):
        (self.root / "installed").touch()   # every package but greetd's own file: its row says what is left (#496)
        result = self.plain_on_over_ssh()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("todo   login        greetd is not installed -- sks on login (the packages)\n", result.stdout)
        self.assertNotIn("restart", result.stdout)
        self.assertTrue(result.stdout.endswith(self.DESKTOP_ENDING), result.stdout)

    def all_in(self):
        """Every package of a desktop with no login screen in: nft here, and no sound server of another's to replace."""
        (self.root / "installed").touch()
        self.stub("pacman", '[ "$1" = -Qq ] && [ "$2" != pulseaudio ] && [ "$2" != jack2 ] || exit 1')

    def test_the_ending_keeps_the_desktop_when_only_the_firewalls_package_is_missing(self):
        self.all_in()   # nft is not here: the firewall is a row of the desktop, not one of on's parts
        result = self.plain_on_over_ssh(config="DESKTOP=sway\nLOGIN=no\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("todo   firewall     the firewall needs the nftables package, which is not installed\n", result.stdout)
        self.assertTrue(result.stdout.endswith(self.DESKTOP_ENDING), result.stdout)

    def test_the_ending_of_a_run_with_everything_in_is_unchanged(self):
        self.all_in()
        self.stub("nft", "exit 0")
        result = self.plain_on_over_ssh(config="DESKTOP=sway\nLOGIN=no\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.transactions())
        self.assertNotRegex(result.stdout, r"\ntodo   (terminal|desktop|login|quiet|voice) ")   # on's own parts; the fixture has no polkit for the firewall's row
        self.assertTrue(result.stdout.endswith(self.DESKTOP_ENDING), result.stdout)

    def test_no_terminal_dry_run_says_and_stops_nothing(self):
        result = self.run_shell("on", "desktop", "--dry-run", terminal=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("still to install", result.stdout)

    def test_network_setup_installs_nothing_itself(self):
        # set up wi-fi is a terminal window's step, its yes typed there (test/steps_test.py); the command never installs,
        # --yes or not, and Arch is not on the step's list yet
        (self.root / "allow-stale").touch()
        result = self.run_shell("desktop", "network", "setup", "--yes")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("wi-fi is not set up from here on this computer", result.stdout + result.stderr)
        self.assertEqual(self.transactions(), [])


class Used(unittest.TestCase):
    """A computer in use: a login screen and another desktop are there, and sks is new on it. The desktop is added;
    the login screen, the boot, the shell files, the folders and the other programs' settings stay unless asked for."""
    stub, run_shell, lines, transactions, assert_rows_tidy = Install.stub, Install.run_shell, Install.lines, Install.transactions, Install.assert_rows_tidy
    keys = Install.keys
    BASHRC = "# mine\nexport MINE=1\n"

    def setUp(self):
        Install.setUp(self)
        (self.root / "installed").touch()
        status = self.root / "sys/class/drm/card0-HDMI-A-1/status"
        status.parent.mkdir(parents=True)
        status.write_text("connected\n")
        self.env["SPARK_SHELL_SYS"] = str(self.root / "sys")
        self.units = self.native / "etc/systemd/system"
        self.units.mkdir(parents=True)
        self.link = self.units / "display-manager.service"
        self.link.symlink_to("/usr/lib/systemd/system/gdm.service")
        self.service(self.link.readlink())
        sessions = self.native / "usr/share/wayland-sessions"
        sessions.mkdir(parents=True)
        (sessions / "gnome.desktop").write_text("[Desktop Entry]\nName=GNOME\n")
        (self.root / ".bashrc").write_text(self.BASHRC)
        self.entry = sessions / "sks.desktop"
        self.start = self.native / "usr/local/lib/spark-shell/session"

    def service(self, target):
        path = self.native / str(target).lstrip("/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    def good(self, *args, **env):
        result = self.run_shell(*args, **env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def assert_theirs(self):
        self.assertEqual(self.link.readlink().name, "gdm.service")
        self.assertEqual((self.root / ".bashrc").read_text(), self.BASHRC)
        self.assertFalse((self.root / ".bashrc").is_symlink())
        self.assertFalse((self.root / ".bash_profile").exists())
        for name in ("documents", "downloads", "music", "pictures", "videos", ".config/user-dirs.dirs", ".local/share/applications/mimeapps.list",
                     ".local/share/dbus-1/services/org.freedesktop.Notifications.service"):
            self.assertFalse((self.root / name).exists(), name)

    def test_yes_adds_the_desktop_alone_and_off_leaves_what_was_there(self):
        for args in (("on",), ("on", "desktop")):
            with self.subTest(args=args):
                self.setUp()
                result = self.good(*args, "--yes")
                config = self.config.read_text()
                self.assertIn("DESKTOP=sway\n", config)
                self.assertIn("SHELL_FILES=no\n", config)
                self.assertNotIn("LOGIN=yes", config)
                self.assert_theirs()
                self.assertTrue((self.root / ".config/sway/config").exists())
                self.assertIn("\nExec=/usr/local/lib/spark-shell/session\n", self.entry.read_text())
                self.assertTrue(os.access(self.start, os.X_OK))
                self.assertNotIn("your new shell files", result.stdout)
                if args == ("on",):
                    self.assertIn("GDM stays the login screen: sks on login changes it", result.stdout)
                self.assert_rows_tidy(result.stdout)
                self.good("on", "--yes")   # the next on changes none of it
                self.assertIn("SHELL_FILES=no\n", self.config.read_text())
                self.assert_theirs()
                self.good("off", "--yes")
                self.assert_theirs()
                self.assertFalse(self.entry.exists() or self.start.exists())

    def test_a_yes_to_the_shell_files_takes_them_and_a_no_hands_them_back(self):
        self.good("on", "--yes", "--with", "shell")
        self.assertTrue((self.root / ".bashrc").is_symlink())
        self.assertEqual((self.root / ".bashrc.bak").read_text(), self.BASHRC)
        self.good("on", "--yes", "--without", "shell")
        self.assert_theirs()

    def test_their_login_screen_comes_back(self):
        """The change of login screen (src/used.sh): their service's link is kept, and off or a greetd that cannot start puts it back."""
        script = '''REPO=$1; for m in "$1"/src/*.sh; do . "$m"; done 2>/dev/null
ROOT=$2; TMP=$3; MODE=apply; row() { :; }; ok() { :; }; root_do() { "$@"; }; root_put() { mkdir -p "${2%/*}"; cp "$1" "$2"; }
said() { printf '%s|%s|%s ' "$(readlink "$ROOT/etc/systemd/system/display-manager.service")" "$(dm_unit)" "$(login_rec dm && echo kept)"; }
init_shape() { echo systemd; }
dm_give; said; ln -s /usr/lib/systemd/system/greetd.service "$ROOT/etc/systemd/system/display-manager.service"; said; machine_used && printf 'used '
rm "$ROOT/etc/systemd/system/display-manager.service"; dm_back; said
dm_give; ln -s /x/other.service "$ROOT/etc/systemd/system/display-manager.service"; dm_back; said
rm "$ROOT/etc/systemd/system/display-manager.service"; init_shape() { echo runit; }; mkdir -p "$ROOT/var/service" "$ROOT/etc/sv/sddm"; : > "$ROOT/etc/sv/sddm/run"; ln -s /etc/sv/sddm "$ROOT/var/service/sddm"
dm_give; said; dm_back; said
'''
        for target in ("/usr/lib/systemd/system/gdm.service", "/lib/systemd/system/gdm3.service", "/usr/lib/systemd/system/sddm.service"):
            with self.subTest(target=target):
                self.setUp()
                self.link.unlink()
                self.link.symlink_to(target)
                self.service(target)
                self.service("/x/other.service")
                (self.root / "tmp").mkdir()
                result = subprocess.run(["/bin/sh", "-c", script, "sh", str(REPO), str(self.native), str(self.root / "tmp")],
                                        env=self.env, capture_output=True, text=True, timeout=30)
                unit = Path(target).stem
                self.assertEqual(result.stdout, "||kept /usr/lib/systemd/system/greetd.service||kept used %s|%s| "
                                 "/x/other.service|other| ||kept |sddm| " % (target, unit), result.stderr)

    def test_a_removed_login_screen_is_not_one(self):
        """Ubuntu leaves GDM's link behind: no name of it, and its link neither stops greetd nor comes back."""
        (self.native / "usr/lib/systemd/system/gdm.service").unlink()
        result = self.good("on", "--yes")
        self.assertFalse(self.entry.exists())
        for text in (result.stdout, self.good("status").stdout):
            self.assertNotIn("GDM", text)
        script = '''REPO=$1; for m in "$1"/src/*.sh; do . "$m"; done 2>/dev/null
ROOT=$2; TMP=$3; MODE=apply; row() { echo "$*"; }; root_do() { "$@"; }; root_put() { mkdir -p "${2%/*}"; cp "$1" "$2"; }; init_shape() { echo systemd; }
dm_give; [ -L "$ROOT/etc/systemd/system/display-manager.service" ] || echo free
mkdir -p "$ROOT/$LOGIN_ETC"; echo /usr/lib/systemd/system/gdm.service > "$ROOT/$LOGIN_ETC/dm"; dm_back; login_rec dm || echo forgotten'''
        (self.root / "tmp").mkdir()
        result = subprocess.run(["/bin/sh", "-c", script, "sh", str(REPO), str(self.native), str(self.root / "tmp")],
                                env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.stdout, "free\nforgotten\n", result.stderr)
        self.assertFalse(self.link.is_symlink())

    def test_debians_file_of_the_login_screen_names_greetd_until_off(self):
        """Removing GDM gives the boot link back to the program this file names. A switch that stopped halfway writes it at the next on."""
        script = '''REPO=$1; for m in "$1"/src/*.sh; do . "$m"; done 2>/dev/null
ROOT=$2; TMP=$3; MODE=apply; row() { :; }; root_do() { "$@"; }; root_put() { mkdir -p "${2%/*}"; cp "$1" "$2"; }; init_shape() { echo systemd; }
f=$ROOT/etc/X11/default-display-manager; said() { cat "$f" 2>/dev/null || echo none; }
dm_give; said; dm_back; said; dm_give; echo /usr/sbin/lightdm > "$f"; dm_back; said
echo /usr/sbin/gdm3 > "$f"; dm_give; rm "$ROOT/usr/sbin/gdm3"; dm_back; said; dm_give; said
touch "$ROOT/usr/sbin/gdm3"; echo /usr/sbin/gdm3 > "$f"; mkdir -p "$ROOT/$LOGIN_ETC"; echo /lib/systemd/system/gdm3.service > "$ROOT/$LOGIN_ETC/dm"
rm -f "$ROOT/etc/systemd/system/display-manager.service"; dm_give; said; dm_back; said'''
        name = self.native / "etc/X11/default-display-manager"
        name.parent.mkdir(parents=True)
        name.write_text("/usr/sbin/gdm3\n")
        for program in ("gdm3", "greetd"):
            self.service("/usr/sbin/" + program)
            (self.native / "usr/sbin" / program).chmod(0o755)
        self.stub("debconf-communicate", 'cat >> "$HOME/debconf"')   # an update of LightDM keeps a name of this list alone
        (self.root / "tmp").mkdir()
        result = subprocess.run(["/bin/sh", "-c", script, "sh", str(REPO), str(self.native), str(self.root / "tmp")],
                                env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.stdout.split(), ["/usr/sbin/greetd", "/usr/sbin/gdm3", "/usr/sbin/lightdm", "none", "none",
                         "/usr/sbin/greetd", "/usr/sbin/gdm3"], result.stderr)
        self.assertEqual((self.root / "debconf").read_text().splitlines()[:5], [
            "REGISTER shared/default-x-display-manager shared/default-x-display-manager", "REGISTER gdm3/daemon_name greetd/daemon_name",
            "SET greetd/daemon_name /usr/sbin/greetd", "UNREGISTER shared/default-x-display-manager", "UNREGISTER greetd/daemon_name"])

    def test_only_a_whole_off_lists_the_packages_to_remove(self):
        self.good("on", "--yes")
        listed = self.root / ".local/state/spark-shell/packages"
        listed.write_text("grim\n")
        for args, said in (("off", "login"), False), (("off", "desktop"), False), (("off",), True):
            self.assertEqual("to remove them: " in self.good(*args, "--yes").stdout, said, args)

    def test_a_text_login_with_their_shell_files_names_the_command(self):
        self.link.unlink()
        said = "log in on the first console (tty1) and type sks desktop"
        for name in ("sway", "swaymsg", "foot"):
            self.stub(name, "exit 0")
        self.assertIn(said, self.good("on", "--yes").stdout)
        self.assertEqual((self.root / ".bashrc").read_text(), self.BASHRC)
        self.assertIn("to start sks, log in on tty1 and type sks desktop", self.good("status").stdout)
        self.assertIn("sks is ready: log in on tty1 and type sks desktop", self.run_shell("check").stdout)
        self.assertNotIn(said, self.good("on", "--yes", "--with", "shell").stdout)

    def test_off_turns_off_a_greetd_that_its_package_alone_turned_on(self):
        shipped, changed = "[terminal]\nvt = 7\n", "[terminal]\nvt = 2\n"
        script = '''REPO=$1; for m in "$1"/src/*.sh; do . "$m"; done 2>/dev/null
ROOT=$2; TMP=$3; MODE=apply; OS=Linux; row() { :; }; ok() { :; }; root_do() { echo "$*" >> "$TMP/log"; "$@"; }; init_shape() { echo systemd; }
systemctl() { :; }; unit_enabled() { [ "$1" = greetd.service ]; }; greetd_live() { return 1; }; login_root() { :; }
: > "$TMP/log"; login_screen_off; grep -c '^systemctl disable greetd.service$' "$TMP/log"; cat "$ROOT/etc/greetd/config.toml"'''
        digest = hashlib.md5(shipped.encode()).hexdigest()
        (self.bins / "md5sum").symlink_to(shutil.which("md5sum"))
        self.stub("dpkg-query", "printf ' /etc/greetd/config.toml %s\\n'\n" % digest)
        greetd = self.native / "etc/greetd"
        greetd.mkdir(parents=True)
        for before, disabled in ((shipped, "1"), (changed, "0")):
            with self.subTest(before=before):
                (self.root / "tmp").mkdir(exist_ok=True)
                (greetd / "config.toml").write_text("# rendered by spark-shell from templates/login/config.toml\n")
                (greetd / "config.toml.spark-shell-orig").write_text(before)
                result = subprocess.run(["/bin/sh", "-c", script, "sh", str(REPO), str(self.native), str(self.root / "tmp")],
                                        env=self.env, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.stdout, disabled + "\n" + before, result.stderr)

    def test_a_new_computer_gets_the_whole(self):
        self.link.unlink()
        (self.entry.parent / "gnome.desktop").unlink()
        self.good("on", "--yes")
        config = self.config.read_text()
        self.assertIn("LOGIN=yes\n", config)
        self.assertNotIn("SHELL_FILES=no", config)
        self.assertTrue((self.root / ".bashrc").is_symlink())
        self.assertTrue((self.root / "documents").is_dir())
        self.assertFalse(self.entry.exists())

    def test_firefox_starts_selected_on_a_new_computer_alone(self):
        def marks(*args):
            """The setup page's marks as it opens."""
            said = self.keys("on", *args, typed=[b"q"] if self.config.exists() else [b"\r", b"q"])[1]   # the language is asked once
            return {app: re.search(app + r"\x1b\[K\x1b\[26G(?:\x1b\[32m)?\[(.)\]", said)[1] for app in ("Firefox", "Thunderbird")}
        none, firefox = {"Firefox": " ", "Thunderbird": " "}, {"Firefox": "x", "Thunderbird": " "}
        (self.root / "installed").unlink()   # no browser here yet
        self.assertEqual(marks(), none, "a computer in use")
        self.link.unlink()
        (self.entry.parent / "gnome.desktop").unlink()
        self.assertEqual(marks(), firefox, "a new computer")
        self.assertEqual(marks("--without", "firefox"), none)
        self.assertEqual(marks("--without", "desktop"), none)
        self.good("on", "--yes")
        self.assertFalse([t for t in self.transactions() if "firefox" in t], "--yes brings no browser")
        (self.root / "installed").unlink()
        self.assertEqual(marks(), none, "sks is set up here already")

class Families(Install):
    """The shared install path off Arch (#a6-setup-install): a failed install stops every family, and where the
    package manager's own status says the system must be upgraded first (xbps 16 and 8, zypper 4), the upgrade is
    offered at a real terminal, asked first, and never passed an answer."""
    # each stand-in records its arguments and whether its input is a terminal. $HOME/fail holds the status a failed
    # install ends with; an upgrade (xbps-install -u xbps, -Su; zypper dup) goes to $HOME/upgrades and brings the
    # system up, so the install after it goes in, unless $HOME/upgrade-fails or $HOME/still-behind say otherwise
    ACT = r"""input() { if [ -t 0 ]; then echo terminal; else echo none; fi; }
case "$*" in "-u xbps"|-Su|dup)
    printf '%s %s\n' "$(input)" "$*" >> "$HOME/upgrades"
    [ ! -e "$HOME/upgrade-fails" ] || { echo 'the upgrade stopped: no room on the disk' >&2; exit 1; }
    [ -e "$HOME/still-behind" ] || rm -f "$HOME/fail"
    exit 0 ;;
esac
printf '%s\n' "$*" >> "$HOME/transactions"
[ ! -e "$HOME/fail" ] || { echo 'it said why it failed' >&2; exit "$(cat "$HOME/fail")"; }
: > "$HOME/installed"
"""
    STUBS = {
        "debian": {"apt-get": 'case "$1" in update) exit 0 ;; esac\n%(act)s',
                   "dpkg-query": '[ -e "$HOME/installed" ] && echo "install ok installed"'},
        "void": {"xbps-install": "%(act)s",
                 "xbps-query": '[ -e "$HOME/installed" ]'},
        "fedora": {"dnf": "%(act)s", "rpm": '[ -e "$HOME/installed" ]'},
        "opensuse": {"zypper": "%(act)s", "rpm": '[ -e "$HOME/installed" ]'},
    }
    MANAGER = {"debian": "apt", "void": "xbps", "fedora": "dnf", "opensuse": "zypper"}
    BEHIND = (("void", 16, ["terminal -u xbps", "terminal -Su"], "sudo xbps-install -Su"), ("void", 8, ["terminal -Su"], "sudo xbps-install -Su"),
              ("opensuse", 4, ["terminal dup"], "sudo zypper dup"))
    # a name not found, a failed sync, a conflict, a lock, a commit error, dnf's one status for everything: none is the answer "upgrade first"
    NOT_BEHIND = (("void", 2), ("void", 1), ("void", 11), ("opensuse", 104), ("opensuse", 7), ("opensuse", 106), ("opensuse", 8),
                  ("fedora", 1), ("debian", 100))
    ANSWERS = ("-y", "--yes", "--non-interactive", "--noconfirm", "--auto-agree-with-licenses", "-n", "--assume-yes")

    def family(self, name, fail=None):
        (self.bins / "pacman").unlink()
        self.os_release.write_text("ID=%s\n" % name)
        for tool, body in self.STUBS[name].items():
            self.stub(tool, body % {"act": self.ACT} if "%(act)s" in body else body)
        if name in ('fedora', 'opensuse'):
            self.stub('systemd-analyze', "printf '%s\\n' /etc/systemd/system /usr/lib/systemd/system")
            self.stub('timeout', 'shift; exec "$@"')
            self.stub('systemctl', '''
if [ "${2:-}" = is-enabled ]; then echo disabled; exit 1; fi
if [ "$1" = --no-pager ]; then echo inactive; exit 0; fi
printf '%s\\n' "$*" >> "$HOME/services"
''')
        if fail is not None:
            (self.root / "fail").write_text("%d\n" % fail)

    def assert_nothing_done(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.config.exists(), "a choice was saved")
        self.assertFalse((self.root / ".bash_profile").exists())
        self.assertFalse((self.root / ".config/sway/config").exists())
        self.assert_rows_tidy(result.stdout)

    def test_a_failed_install_stops_each_family_and_the_retry_runs_to_the_end(self):
        for name, status in self.NOT_BEHIND:
            with self.subTest(family=name, status=status):
                self.setUp()
                self.family(name, fail=status)
                result = self.run_shell("on", "desktop", "--yes")
                self.assert_nothing_done(result)
                self.assertEqual(len(self.transactions()), 1, "the manager was asked once")
                self.assertFalse(self.lines("upgrades"), "an upgrade on a status that is no answer to upgrade")
                row = next(line for line in result.stdout.splitlines() if line.startswith("todo   packages"))
                self.assertRegex(row, r"^todo   packages     %s could not install: \S" % self.MANAGER[name])
                self.assertTrue(row.endswith("(it said why it failed) -- once that is fixed, sks on desktop"), row)
                self.assertNotIn("upgrade", row)
                self.assertNotIn("run it now", result.stdout)
                (self.root / "fail").unlink()
                result = self.run_shell("on", "desktop", "--yes")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("DESKTOP=sway\n", self.config.read_text())
                self.assertTrue((self.root / ".config/sway/config").exists())

    def test_a_terminal_alone_installs_no_jq_and_no_console_package_and_debian_brings_starship(self):
        self.family("debian")
        self.env["THEME"] = ""
        result = self.run_shell("on", "terminal", "--yes")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        asked = self.transactions()
        self.assertEqual(len(asked), 2, asked)
        self.assertEqual(asked[0].split()[-5:], ["bat", "eza", "fzf", "zoxide", "fd-find"])
        self.assertTrue(asked[1].endswith("--no-install-recommends starship"), asked[1])
        self.assertNotRegex(" ".join(asked), r"\b(jq|kbd)\b")

    def test_ubuntu_2404_is_asked_for_no_starship(self):
        self.family("debian")
        self.os_release.write_text("ID=ubuntu\nID_LIKE=debian\nUBUNTU_CODENAME=noble\n")
        self.assertEqual(self.run_shell("on", "terminal", "--yes").returncode, 0)
        self.assertNotIn("starship", " ".join(self.transactions()))

    def test_the_desktop_brings_jq(self):
        self.family("debian")
        result = self.run_shell("on", "desktop", "--dry-run")
        self.assertRegex(result.stdout, r"would  packages     install .*\bjq\b")

    def test_a_theme_or_a_console_font_in_the_config_brings_the_console_package(self):
        for setting in ({"THEME": "dracula"}, {"THEME": "none", "CONSOLE_FONT": "Terminus 16x32"}):
            with self.subTest(**setting):
                self.setUp()
                self.family("debian")
                result = self.run_shell("on", "terminal", "--dry-run", **setting)
                self.assertRegex(result.stdout, r"would  packages     install .*\bkbd\b")
                self.assertEqual(result.stdout.count("kbd"), 1, result.stdout)   # said once

    def test_a_theme_or_a_console_font_set_later_brings_the_console_package_itself(self):
        for args in (("theme", "dracula"), ("font", "Terminus", "16x32")):
            with self.subTest(args=args):
                self.setUp()
                self.family("debian")
                self.env["THEME"] = ""
                said = self.run_shell(*args, "--dry-run")
                self.assertFalse(self.transactions(), "a dry run installed")
                if args[0] == "font":
                    self.assertRegex(said.stdout, r"would  font +install kbd \(apt, sudo\)")
                result = self.run_shell(*args)
                self.assertEqual([t.split()[-1] for t in self.transactions()], ["kbd"], result.stdout + result.stderr)

    def test_the_firewall_check_stopping_the_install_is_said_as_its_own_stop_not_the_package_managers(self):
        for name in ("fedora", "opensuse"):
            with self.subTest(family=name):
                self.setUp()
                self.family(name)
                (self.bins / "systemd-analyze").unlink()   # the check's own tools are not here: it cannot be made
                result = self.run_shell("on", "desktop", "--yes")
                self.assert_nothing_done(result)
                self.assertFalse(self.transactions(), "the package manager was asked")
                row = next(line for line in result.stdout.splitlines() if line.startswith("todo   packages"))
                self.assertEqual(row, "todo   packages     the firewall check stopped the install before %s was asked -- once it passes, sks on desktop" % self.MANAGER[name])
                self.assertNotIn("could not install", result.stdout)
                self.assertIn("firewall: native service preset verification is unavailable", result.stderr)

    def test_behind_its_repository_the_upgrade_is_asked_first_then_run_at_the_terminal_and_the_install_goes_in(self):
        for name, status, upgrades, said in self.BEHIND:
            with self.subTest(family=name, status=status):
                self.setUp()
                self.family(name, fail=status)
                result = self.run_shell("on", "desktop", answer="y\nn\nn\ny\n")   # on desktop's own question, no to Firefox and to Thunderbird, then the upgrade's
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("%s brings this system up to its repository; run it now? [y/N] " % said, result.stdout)
                self.assertEqual(self.lines("upgrades"), upgrades)
                for line in upgrades:
                    self.assertFalse(set(line.split()) & set(self.ANSWERS), "the upgrade was passed an answer: %s" % line)
                self.assertEqual(len(self.transactions()), 2, "the install, then once more after the upgrade")
                self.assertIn("DESKTOP=sway\n", self.config.read_text())

    def test_the_upgrade_is_not_offered_under_yes_nor_with_no_terminal(self):
        for name, status, _, said in self.BEHIND:
            for how in ({"terminal": True}, {"terminal": False}, {"terminal": False, "SPARK_SHELL_TEST_TTY": "1"}):
                with self.subTest(family=name, status=status, how=how):
                    self.setUp()
                    self.family(name, fail=status)
                    result = self.run_shell("on", "desktop", "--yes", **how)
                    self.assert_nothing_done(result)
                    self.assertFalse(self.lines("upgrades"))
                    self.assertNotIn("run it now", result.stdout)
                    self.assertIn("-- %s brings this system up to its repository; sks on desktop at a terminal, without --yes, offers it" % said, result.stdout)

    def test_a_no_to_the_upgrade_changes_nothing(self):
        for name, status, _, _ in self.BEHIND:
            for answer in ("y\nn\nn\nn\n", "y\n\n\n\n"):   # no, and Enter alone: the default is no
                with self.subTest(family=name, status=status, answer=answer):
                    self.setUp()
                    self.family(name, fail=status)
                    result = self.run_shell("on", "desktop", answer=answer)
                    self.assert_nothing_done(result)
                    self.assertFalse(self.lines("upgrades"))
                    self.assertEqual(len(self.transactions()), 1)
                    self.assertIn("sks: nothing was changed.", result.stdout)

    def test_an_upgrade_that_fails_stops_with_its_own_reason_and_the_install_is_not_tried_again(self):
        for name, status, _, said in self.BEHIND:
            with self.subTest(family=name, status=status):
                self.setUp()
                self.family(name, fail=status)
                (self.root / "upgrade-fails").touch()
                result = self.run_shell("on", "desktop", answer="y\nn\nn\ny\n")
                self.assert_nothing_done(result)
                self.assertEqual(len(self.transactions()), 1)
                self.assertIn("%s did not finish (the upgrade stopped: no room on the disk) -- nothing of sks's was changed; once that is fixed, sks on desktop" % said, result.stdout)

    def test_after_the_upgrade_the_install_is_tried_once_never_in_a_loop(self):
        for name, status, upgrades, _ in self.BEHIND:
            with self.subTest(family=name, status=status):
                self.setUp()
                self.family(name, fail=status)
                (self.root / "still-behind").touch()
                result = self.run_shell("on", "desktop", answer="y\nn\nn\ny\n")
                self.assert_nothing_done(result)
                self.assertEqual(self.lines("upgrades"), upgrades, "one upgrade")
                self.assertEqual(len(self.transactions()), 2, "one more install")
                self.assertIn("could not install", result.stdout)

    def test_dry_run_says_the_upgrade_would_be_offered_and_runs_nothing(self):
        for name, said in (("void", "sudo xbps-install -Su"), ("opensuse", "sudo zypper dup")):
            with self.subTest(family=name):
                self.setUp()
                self.family(name)
                result = self.run_shell("on", "desktop", "--dry-run")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("says the system must be upgraded first, %s is offered, asking first" % said, result.stdout)
                self.assertFalse(self.transactions())
                self.assertFalse(self.lines("upgrades"))

    def test_nobody_to_type_a_password_on_goes_on_with_what_needs_no_root_and_a_desktop_waits(self):
        for name in self.STUBS:
            with self.subTest(family=name):
                self.setUp()
                self.family(name)
                self.stub("id", 'case "$1" in -u) echo 1000 ;; *) echo fixture ;; esac')
                self.stub("sudo", "exit 1")   # it wants a password, and nobody is here to type one
                result = self.run_shell("on", "terminal", "--yes", terminal=False)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("at a terminal (sudo once); the links and renders need no root, so they go on", result.stdout)
                self.assertFalse(self.transactions())
                self.assertTrue((self.root / ".bash_profile").exists(), "the terminal's files need no root")
                self.assertFalse(self.config.exists() and "DESKTOP=sway" in self.config.read_text())
                self.setUp()
                self.family(name)
                self.stub("id", 'case "$1" in -u) echo 1000 ;; *) echo fixture ;; esac')
                self.stub("sudo", "exit 1")
                result = self.run_shell("on", "desktop", "--yes", terminal=False)
                self.assert_nothing_done(result)
                self.assertFalse(self.transactions())

    def test_no_terminal_plain_on_off_arch_stops_at_its_packages_and_says_nothing_set_up(self):
        for name in self.STUBS:
            with self.subTest(family=name):
                self.setUp()
                self.family(name)
                self.assert_stopped_at_the_packages(self.plain_on_over_ssh(sudo_once=True), "sudo once")
                self.setUp()
                self.family(name)
                (self.root / "installed").touch()
                result = self.plain_on_over_ssh(sudo_once=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertFalse(self.transactions())
                self.assertRegex(result.stdout, r"\nok +packages +installed\n(?:.*\n)*next +(login|shell) ")


for _name in [n for n in vars(Install) if n.startswith("test_")]:
    setattr(Families, _name, None)   # the Arch tests run once, in Install


if __name__ == "__main__":
    unittest.main()

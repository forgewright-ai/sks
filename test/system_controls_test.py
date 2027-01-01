#!/usr/bin/env python3
"""Group four's pages (accounts, power, storage, printing, notifications, system, about), each read and set the way home
reads and sets it, in a scratch home with stubs (home_controls_test's Pages): nothing of this machine's is asked or
changed. No user is made or removed, nothing suspends or powers off, no drive is mounted, no printer added: the tools
each page calls are stand-ins that keep what they were told in the scratch home."""
import base64
import contextlib
import json
import os
from pathlib import Path
import select
import shutil
import signal
import socket
import subprocess
import sys
import time
import unittest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "test"))
import home_controls_test as hc  # noqa: E402
from mcp_client import Provider  # noqa: E402

# a wl-copy that leaves a holder behind, as the real one does: the holder has what it read in its memory alone and hands
# it to each who connects to its socket; copied.json says how it was started. Its 1 and 2 stay as they were given
HOLDER = '''#!/usr/bin/env python3
import json, os, socket, sys
root = os.environ["HOME"]
fds = {}
for fd in os.listdir("/proc/self/fd"):
    try: fds[fd] = os.readlink("/proc/self/fd/" + fd)
    except OSError: pass   # the listing's own
held = sys.stdin.buffer.read()
offer = socket.socket(socket.AF_UNIX)
offer.bind(root + "/clipboard.sock"); offer.listen()
pid = os.fork()
if pid:
    with open(root + "/copied.json", "w") as f:
        json.dump({"pid": pid, "args": sys.argv[1:], "fds": fds, "env": sorted(os.environ)}, f)
    os._exit(0)
while True:
    peer, _ = offer.accept()
    peer.sendall(held); peer.close()
'''
# a wl-copy that never ends, deaf to TERM
HUNG = '#!/bin/sh\ntrap "" TERM\necho $$ > "$HOME/copy.new"; mv "$HOME/copy.new" "$HOME/copy.pid"\nwhile :; do sleep 1; done\n'
# a tool that says it runs, then takes its time
SLOW = '#!/bin/sh\necho $$ > "$HOME/copy.new"; mv "$HOME/copy.new" "$HOME/copy.pid"\nexec sleep 60\n'
# a provider started as its host starts it: at the head of a group of its own, the host's endpoints at 9 (Consent) and 8,
# its lifetime pipe at 12, their names said; the pipe's other end stays open, as its end is the host's
HOSTED = '''import os, sys
end, host = os.pipe()
os.set_inheritable(host, True)
for fd, name in ((8, "SPARK_SHELL_AUTH_AGENT_FD"), (12, "SPARK_SHELL_LIFETIME_FD")):
    os.dup2(end, fd); os.environ[name] = str(fd)
os.setpgid(0, 0)
os.execvp(sys.argv[1], sys.argv[1:])
'''


# a sway that answers, keeps each window it is asked for in windows, and says each is open
SWAY_WINDOW = """#!/bin/sh
case "$*" in
    "-t get_version") echo '{"human_readable":"stand-in"}' ;;
    *subscribe*) n=$(cat "$HOME/windows" 2>/dev/null | wc -l); echo '{"first":true,"payload":""}'
        while [ "$(cat "$HOME/windows" 2>/dev/null | wc -l)" -le "$n" ]; do sleep 0.05; done
        echo '{"change":"new","container":{"id":1000}}' ;;
    "-- exec "*) echo "$*" >> "$HOME/windows"; echo '[{"success":true}]' ;;
esac
"""


class System(hc.Pages):
    def setUp(self):
        super().setUp()
        (self.root / "os-release").write_text('ID=fixture\nNAME="Fixture Linux"\nPRETTY_NAME="Fixture Linux"\n')

    def rows(self, section, uri=None, config=""):
        return json.loads(self.read(section, uri or "spark-shell://%s/rows" % section, config))["rows"]

    def by_id(self, rows):
        return {r["id"]: r for r in rows}

    # --- about
    def test_about_is_one_page_spark_shell_first_then_the_machine(self):
        rows = self.rows("system", "spark-shell://system/rows/details")
        own = [r["id"] for r in rows if r.get("group") == "sks"]
        self.assertEqual(own[0], "system:fact:version", own)
        self.assertEqual(own[-3:], ["system:project", "system:license", "system:credits"], own)
        names = [r["text"] for r in rows]
        for gone in ("battery", "screens", "sks", "spark-dialog", "license and credits", "system", "packages"):
            self.assertNotIn(gone, names, rows)
        for here in ("name", "kernel", "install folder"):
            self.assertIn(here, names, rows)
        got = self.by_id(rows)
        # the release is spark-shell's, with no v; never the dialog's crate
        dialog = [line.split('"')[1] for line in (REPO / "component/dialog/Cargo.toml").read_text().splitlines() if line.startswith("version = ")][0]
        self.assertNotIn(dialog, got["system:fact:version"]["columns"][0])
        self.assertFalse(got["system:fact:version"]["columns"][0].startswith("v"), got["system:fact:version"])
        self.assertIsNone(got["system:fact:version"].get("tool"))
        self.assertIsNone(got["system:fact:version"].get("children"))
        # project acts (the browser), license and credits open their pages, the rest are facts
        self.assertEqual(got["system:project"]["tool"]["name"], "about_site")
        self.assertEqual(got["system:license"]["columns"], ["AGPL-3.0-only"])
        for k in ("system:license", "system:credits"):
            self.assertTrue(got[k]["page"].startswith("spark-shell://system/page/"), got[k])
        self.assertEqual(rows[-1]["id"], "system:copy-details")

    def test_about_s_license_and_credits_pages_are_the_files(self):
        with Provider(["sh", str(REPO / "spark-shell"), "provide", "system"], self.env) as p:
            for k, first in (("system:license", "GNU AFFERO GENERAL PUBLIC LICENSE"), ("system:credits", None)):
                rows = json.loads(p.ask("resources/read", {"uri": "spark-shell://system/rows/details"})["result"]["contents"][0]["text"])["rows"]
                uri = next(r for r in rows if r["id"] == k)["page"]
                page = json.loads(p.ask("resources/read", {"uri": uri})["result"]["contents"][0]["text"])
                self.assertTrue(page["lines"], page)
                if first:
                    self.assertEqual(page["lines"][0].strip(), first)

    def test_copy_details_copies_every_fact(self):
        # a wl-copy stand-in keeps what it was given: battery, screens and the dialog leave the page, not the copy
        copy = self.root / "bin/wl-copy"
        copy.write_text('#!/bin/sh\ncat > "$HOME/copied"\n')
        copy.chmod(0o755)
        with Provider(["sh", str(REPO / "spark-shell"), "provide", "system"], self.env) as p:
            said = p.call("system_copy_details")
        self.assertFalse(said.get("isError"), said)
        out = (self.root / "copied").read_text()
        for word in ("sks", "version", "hardware", "operating system", "desktop", "spark-dialog", "Fixture Linux"):
            self.assertIn(word, out)

    # --- the clipboard
    def stand_in(self, name, text):
        tool = self.root / "bin" / name
        tool.write_text(text)
        tool.chmod(0o755)

    def wl_copy(self, text):
        self.stand_in("wl-copy", text)

    def ask_copy(self, p):
        """copy details asked of P, its answer not waited for; the pid of what it then waits on."""
        p.n += 1
        p.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": p.n, "method": "tools/call", "params": {"name": "system_copy_details", "arguments": {}}}) + "\n")
        p.p.stdin.flush()
        return self.hung_copy()

    def cancel(self, p):
        p.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": p.n}}) + "\n")
        p.ask("ping")

    def copied_before(self):
        """The clipboard with "earlier" on it, put there by another program."""
        self.wl_copy(HOLDER)
        subprocess.run([str(self.root / "bin/wl-copy")], input=b"earlier", env=self.env, check=True, timeout=30)
        self.copied()

    def assert_not_copied(self, said):
        """SAID is a failure, and what was on the clipboard before is still there."""
        self.assertTrue(said["isError"], said)
        self.assertNotIn("details copied", json.dumps(said))
        self.assertEqual(self.paste(), b"earlier")

    def hosted(self, **env):
        return Provider([sys.executable, "-c", HOSTED, "sh", str(REPO / "spark-shell"), "provide", "system"], {**self.env, **env})

    def end_group(self, pid):
        """The group of PID ended as a client that closes ends it: TERM, then KILL."""
        for sign in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(pid, sign)
            except ProcessLookupError:
                return
            time.sleep(0.5)

    def copied(self):
        """How the holder was started; it is ended with the case."""
        said = json.loads((self.root / "copied.json").read_text())
        self.addCleanup(self.end, said["pid"])
        return said

    def end(self, pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def paste(self):
        with socket.socket(socket.AF_UNIX) as peer:
            peer.settimeout(5)
            try:
                peer.connect(str(self.root / "clipboard.sock"))
            except ConnectionRefusedError:
                self.fail("nothing holds what was copied")
            with peer.makefile("rb") as offered:
                return offered.read()

    def hung_copy(self):
        """The pid of the stand-in that never ends (HUNG, SLOW), once it runs."""
        kept, until = self.root / "copy.pid", time.monotonic() + 30
        while not kept.exists() and time.monotonic() < until:
            time.sleep(0.02)
        pid = int(kept.read_text())
        self.addCleanup(self.end, pid)
        return pid

    def assert_ended(self, pid):
        until = time.monotonic() + 5
        while time.monotonic() < until:
            try:
                if Path("/proc/%d/stat" % pid).read_text().rsplit(") ", 1)[1][0] == "Z":
                    return
            except (FileNotFoundError, ProcessLookupError):
                return
            time.sleep(0.02)
        self.fail("the copy still runs")

    @unittest.skipUnless(Path("/proc/self/fd").exists(), "what a holder holds is read by /proc, Linux's")
    def test_copied_details_outlive_the_provider_and_hold_nothing_of_its_host_s(self):
        self.wl_copy(HOLDER)
        with self.hosted() as p:
            said = p.call("system_copy_details")
            holder = self.copied()
            self.assertEqual(said["structuredContent"]["receipt"], "details copied", said)
            before = self.paste()
            self.assertIn(b"Fixture Linux", before)
            self.end_group(p.p.pid)
            self.assertEqual(p.p.stdout.read(), "", "the provider's output ends with it")
            self.assertEqual(self.paste(), before)
        self.assertEqual(sorted(holder["fds"]), ["0", "1", "2"], holder["fds"])
        self.assertEqual([n for n in holder["env"] if n.endswith("_FD") and n.startswith("SPARK_SHELL_")], [])

    @unittest.skipUnless(Path("/proc/self/fd").exists(), "what a holder holds is read by /proc, Linux's")
    def test_a_copied_picture_and_color_outlive_the_shell_that_copied_them(self):
        self.wl_copy(HOLDER)
        run = '. "$REPO/src/core.sh"; . "$REPO/src/compositor.sh"; wm_copy "$@"; echo "status $?"; sleep 60'
        for args, what in ((["--type", "image/png"], b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 1024), ([], b"#8caaee")):
            with self.subTest(args=args):
                (self.root / "clipboard.sock").unlink(missing_ok=True)
                (self.root / "what").write_bytes(what)
                with open(self.root / "what", "rb") as given:
                    shell = subprocess.Popen(["sh", "-c", run, "copy", *args], env={**self.env, "REPO": str(REPO)}, stdin=given,
                                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
                self.assertEqual(shell.stdout.readline(), b"status 0\n")
                holder = self.copied()
                self.end_group(shell.pid)
                self.assertEqual(shell.communicate(timeout=5)[0], b"")
                self.assertEqual(holder["args"], args)
                self.assertEqual(self.paste(), what)

    def test_a_copy_that_fails_is_said_with_its_status(self):
        self.copied_before()
        self.wl_copy("#!/bin/sh\ncat >/dev/null; exit 7\n")
        with self.hosted() as p:
            said = p.call("system_copy_details")
        self.assert_not_copied(said)
        self.assertIn("cannot copy: the clipboard did not take it", json.dumps(said))
        run = '. "$REPO/src/core.sh"; . "$REPO/src/compositor.sh"; wm_copy </dev/null'
        self.assertEqual(subprocess.run(["sh", "-c", run], env={**self.env, "REPO": str(REPO)}, timeout=30).returncode, 7)

    def test_a_copy_with_no_wl_copy_says_so(self):
        self.copied_before()
        tools = self.root / "tools"   # this machine's, wl-copy left out
        tools.mkdir()
        for folder in self.env["PATH"].split(":"):
            for tool in Path(folder).iterdir() if Path(folder).is_dir() else ():
                if tool.name != "wl-copy" and not (tools / tool.name).is_symlink():
                    (tools / tool.name).symlink_to(tool)
        with self.hosted(PATH=str(tools)) as p:
            said = p.call("system_copy_details")
        self.assert_not_copied(said)
        self.assertIn("cannot copy: wl-copy is not installed", json.dumps(said))

    @unittest.skipUnless(Path("/proc/self/stat").exists(), "whether the copy still runs is read by /proc, Linux's")
    def test_a_copy_that_hangs_is_unconfirmed_and_ended(self):
        self.copied_before()
        self.wl_copy(HUNG)
        with self.hosted(SPARK_SHELL_CALL_TIMEOUT="5") as p:
            said = p.call("system_copy_details")
            self.assertEqual(said["structuredContent"]["status"], "unconfirmed", said)
            self.assert_ended(self.hung_copy())
            self.assert_not_copied(said)

    @unittest.skipUnless(Path("/proc/self/stat").exists(), "whether the copy still runs is read by /proc, Linux's")
    def test_a_call_stopped_before_the_copy_is_done_ends_the_copy(self):
        self.copied_before()
        self.wl_copy(HUNG)
        for how in ("cancelled", "the provider's group ended"):
            with self.subTest(how=how), self.hosted() as p:
                (self.root / "copy.pid").unlink(missing_ok=True)
                pid = self.ask_copy(p)
                if how == "cancelled":
                    self.cancel(p)
                else:
                    self.end_group(p.p.pid)
                self.assert_ended(pid)
                self.assertEqual(self.paste(), b"earlier")

    @unittest.skipUnless(Path("/proc/self/stat").exists(), "whether the read still runs is read by /proc, Linux's")
    def test_a_call_cancelled_while_the_details_are_read_leaves_the_clipboard(self):
        self.copied_before()
        self.wl_copy('#!/bin/sh\ncat > "$HOME/taken"\n')
        self.stand_in("df", SLOW)
        with self.hosted() as p:
            pid = self.ask_copy(p)
            self.cancel(p)
            self.assert_ended(pid)
            time.sleep(0.5)   # what a copy started by the end of the read would take
        self.assertFalse((self.root / "taken").exists(), "the part read so far was copied")
        self.assertEqual(self.paste(), b"earlier")

    def test_a_fact_that_cannot_be_read_does_not_fail_the_copy(self):
        self.wl_copy('#!/bin/sh\ncat > "$HOME/taken"\n')
        self.stand_in("df", "#!/bin/sh\nexit 1\n")
        with self.hosted() as p:
            said = p.call("system_copy_details")
        self.assertEqual(said["structuredContent"]["receipt"], "details copied", said)
        taken = (self.root / "taken").read_text()
        self.assertIn("Fixture Linux", taken)
        self.assertNotIn("  disk ", taken)

    def test_details_not_read_cleaned_and_written_whole_are_not_copied(self):
        self.copied_before()
        self.wl_copy('#!/bin/sh\ncat > "$HOME/taken"\n')
        # jq as the facts are cleaned, awk as the text is written: every other call goes through
        clean = ('#!/bin/sh\nreal=%s; [ "$1" = -Rr ] || exec "$real" "$@"\nin=$HOME/jq.$$; cat > "$in"\n'
                 'if grep -q "operating system" "$in"; then ' % shutil.which("jq"), '; else "$real" "$@" < "$in"; fi\n')
        write = '#!/bin/sh\ncase "$*" in *%-16s*) ', ' ;; esac\nexec ' + shutil.which("awk") + ' "$@"\n'
        for why, tool, text in (("the read ended partway", "df", "#!/bin/sh\nkill -KILL $PPID\n"),
                                ("the cleaning failed", "jq", "exit 5".join(clean)),
                                ("the cleaning failed after a part", "jq", 'head -n 5 "$in"; exit 5'.join(clean)),
                                ("the cleaning failed after the last line", "jq", '"$real" "$@" < "$in"; exit 5'.join(clean)),
                                ("the cleaning ended early", "jq", 'head -n 5 "$in"'.join(clean)),
                                ("the cleaning left nothing", "jq", ":".join(clean)),
                                ("the text failed after a part", "awk", "echo part; exit 2".join(write)),
                                ("the text ended early", "awk", 'printf "sks\\n  version 1\\n"; exit 0'.join(write)),
                                ("the text is empty", "awk", "exit 0".join(write))):
            with self.subTest(why=why):
                self.stand_in(tool, text)
                with self.hosted() as p:
                    said = p.call("system_copy_details")
                (self.root / "bin" / tool).unlink()
                taken = (self.root / "taken").exists()
                (self.root / "taken").unlink(missing_ok=True)
                self.assertFalse(taken, "a part was copied")
                self.assert_not_copied(said)

    def test_facts_that_stop_before_the_last_are_not_the_details(self):
        # a read that says it went well and left some out, or all: no tool does that to the provider, so the facts are given here
        first, last = r"printf 'sks\tversion\t1\n'", r"printf 'desktop\tscreens\t\ndesktop\tsk\t\n'"
        run = ('for m in "$REPO"/src/*.sh; do . "$m"; done; wm_copy_here() { :; }; wm_copy() { cat > "$HOME/taken"; }; tl() { echo "$1"; }; '
               'system_project_facts() { %s; }; system_details_facts() { %s; }; system_act copy-details')
        for project, machine, whole in ((first, last, True), (first, ":", False), (first, r"printf 'hardware\tmodel\tx\n'", False), (":", ":", False), ("false", last, False)):
            with self.subTest(project=project, machine=machine):
                (self.root / "taken").unlink(missing_ok=True)
                got = subprocess.run(["sh", "-c", run % (project, machine)], env={**self.env, "REPO": str(REPO)}, capture_output=True, text=True, timeout=30)
                self.assertEqual(got.stdout, "details copied\n" if whole else "cannot copy: the clipboard did not take it\n", got.stderr)
                self.assertEqual((self.root / "taken").exists(), whole)
                if whole:
                    self.assertEqual((self.root / "taken").read_text(), "sks\n  version          1\n")

    @unittest.skipUnless(Path("/proc/self/stat").exists(), "whether the copy still runs is read by /proc, Linux's")
    def test_the_details_read_are_the_person_s_alone_and_go_with_the_provider(self):
        scratch = self.root / "scratch"
        scratch.mkdir()
        self.wl_copy(HUNG)
        with self.hosted(TMPDIR=str(scratch)) as p:
            self.ask_copy(p)
            kept = list(scratch.glob("**/details"))
            self.assertEqual(len(kept), 1, kept)
            self.assertEqual((scratch / kept[0].relative_to(scratch).parts[0]).stat().st_mode & 0o077, 0)
            self.cancel(p)
        self.assertEqual(list(scratch.glob("**/details")), [])

    # --- system
    def test_system_is_four_rows_and_about_with_no_lines(self):
        rows = self.rows("system")
        self.assertEqual([r["id"] for r in rows], ["system:check", "system:updates", "system:running", "system:software", "system:about"])
        self.assertEqual([r["text"] for r in rows], ["check", "updates", "processes", "software", "about"])
        self.assertTrue(all(not r.get("line") for r in rows), rows)
        got = self.by_id(rows)
        self.assertRegex(got["system:updates"]["columns"][0], r"^(up to date(, \d+ days? ago)?|no release named|\S+ available)$")
        self.assertFalse(got["system:updates"]["columns"][0].startswith("v"), got["system:updates"])

    def test_processes_says_memory_in_gb_of_the_total_about_shows(self):
        (self.root / "proc/meminfo").write_text("MemTotal:       16000000 kB\nMemAvailable:   12800000 kB\n")
        rows = self.by_id(self.rows("system"))
        self.assertEqual(rows["system:running"]["columns"], ["3.1 of 15 gb memory in use"])
        about = self.by_id(self.rows("system", "spark-shell://system/rows/details"))
        self.assertEqual(about["system:fact:memory"]["columns"], ["15 gb"])

    # --- the software list: one build at a time, and a stopped one holds nobody up
    SHELLS = ("dash", "bash")
    LIMIT = 9   # the seconds a page waits for a live build at most, and waited for a stopped one's lock before

    def software_here(self):
        """A pacman that says it was asked (a line in builds each time) and answers once the file hold is gone; the
        list, its lock and the temp folder the provider is given."""
        (self.root / "os-release").write_text("ID=arch\n")
        pacman = self.root / "bin/pacman"
        pacman.write_text("""#!/bin/sh
case $1 in
    -Qi) echo asked >> "$HOME/builds"; while [ -e "$HOME/hold" ]; do sleep 0.05; done
        printf 'Name            : reader\\nVersion         : 1.0-1\\nLicenses        : MIT\\nDescription     : A reader\\nInstall Reason  : Explicitly installed\\n\\n' ;;
    -Ql) echo 'reader /usr/bin/reader' ;;
esac
""")
        pacman.chmod(0o755)
        self.hold, self.temp, self.asked = self.root / "hold", self.root / "tmp", self.root / "waiting"
        self.list = self.root / "state/spark-shell/system/software"
        self.lock = self.list.with_name("software.lock")
        self.old_list, self.old_lock = self.list.with_name("sbom"), self.list.with_name("sbom.lock")   # v0.247's
        self.temp.mkdir()
        self.list.parent.mkdir(parents=True, exist_ok=True)
        self.env.update(TMPDIR=str(self.temp), SPARK_SHELL_CONFIG_HOLD=str(self.asked))   # its .waits: a process waits for a lock

    def clean_software(self):
        for f in (self.hold, self.list, self.root / "builds", self.asked.with_name("waiting.waits")):
            f.unlink(missing_ok=True)
        shutil.rmtree(self.temp)   # a KILL leaves what it cut
        self.temp.mkdir()
        self.old_list.unlink(missing_ok=True)
        for lock in (self.lock, self.old_lock):
            if lock.is_dir():
                lock.rmdir()
            lock.unlink(missing_ok=True)

    def builds(self):
        asked = self.root / "builds"
        return len(asked.read_text().splitlines()) if asked.exists() else 0

    def until(self, there, what):
        end = time.monotonic() + 60
        while not there():
            self.assertLess(time.monotonic(), end, "not within a minute: " + what)
            time.sleep(0.02)

    def system(self, shell):
        """The system provider under SHELL in a session of its own, as sk starts it."""
        own = "import os, sys; os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])"
        return Provider([sys.executable, "-c", own, shell, str(REPO / "spark-shell"), "provide", "system"], self.env)

    def ask_software(self, provider):
        provider.n += 1
        provider.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": provider.n, "method": "resources/read",
                                           "params": {"uri": "spark-shell://system/rows/software"}}) + "\n")
        provider.p.stdin.flush()

    def software_said(self, provider):
        """The software page's rows by id."""
        got = json.loads(provider.p.stdout.readline())
        self.assertEqual(got["id"], provider.n)
        return self.by_id(json.loads(got["result"]["contents"][0]["text"])["rows"])

    def software(self, provider):
        """The software page's rows by id, and the seconds it took."""
        began = time.monotonic()
        self.ask_software(provider)
        return self.software_said(provider), time.monotonic() - began

    def group_there(self, group):
        try:
            os.killpg(group, 0)
            return True
        except ProcessLookupError:
            return False

    def stopped_build(self, shell, how):
        """A provider ended while its first build of the list is under way, with all it started: by a signal to its
        group, or as sk closes one, its input closed first and TERM to the group once it ended."""
        self.hold.touch()
        with self.system(shell) as p:
            self.until(self.builds, "the background build")
            if how == "close":
                p.p.stdin.close()
                p.p.wait(timeout=60)
                self.assertTrue(self.group_there(p.p.pid), "the build outlives its provider until the group is ended")
            os.killpg(p.p.pid, signal.SIGKILL if how == "KILL" else signal.SIGTERM)
            p.p.wait(timeout=60)
            self.until(lambda: not self.group_there(p.p.pid), "the provider's group ended")
        self.assertFalse(self.list.exists())
        self.hold.unlink()

    def test_a_stopped_build_of_the_software_list_holds_up_no_page_and_no_later_build(self):
        self.software_here()
        for shell in self.SHELLS:
            for how in ("close", "TERM", "KILL"):
                with self.subTest(shell=shell, how=how, then="the page"):
                    self.clean_software()
                    self.stopped_build(shell, how)
                    left = list(self.temp.iterdir())
                    with self.system(shell) as p:
                        rows, took = self.software(p)
                    self.assertEqual(rows["system:software:tools"]["columns"], ["1"])
                    self.assertLess(took, self.LIMIT, "the page waited for a lock nobody holds")
                    self.assertFalse(self.lock.exists())
                    if how != "KILL":
                        self.assertEqual(left, [], "a temp folder left by the stopped build")
                with self.subTest(shell=shell, how=how, then="a later background build"):
                    self.clean_software()
                    self.stopped_build(shell, how)
                    with self.system(shell):
                        self.until(self.list.exists, "a later background build")
                        self.until(lambda: not self.lock.exists(), "its lock dropped")

    def test_a_fresh_software_list_is_used_at_once_whoever_holds_its_lock(self):
        self.software_here()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_software()
                self.list.write_text("tool\treader\t1.0-1\tMIT\tchosen\tA reader\treader\t\n")
                self.lock.write_text("%d\n\n" % os.getpid())   # a live holder's
                with self.system(shell) as p:
                    rows, took = self.software(p)
                self.assertEqual(rows["system:software:tools"]["columns"], ["1"])
                self.assertLess(took, self.LIMIT)
                self.assertEqual(self.builds(), 0)
                self.assertTrue(self.lock.exists(), "a live holder's lock was taken")

    def test_a_live_build_of_the_software_list_is_waited_for_and_never_doubled(self):
        self.software_here()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_software()
                self.hold.touch()
                with self.system(shell), self.system(shell) as second:
                    try:
                        self.until(self.builds, "the background build")
                        began = time.monotonic()
                        self.ask_software(second)   # the build outlasts the limit
                        self.until(lambda: self.builds() > 1 or select.select([second.p.stdout], [], [], 0)[0], "an answer")
                        self.assertEqual(self.builds(), 1, "a second build beside the live one")
                        self.assertGreaterEqual(time.monotonic() - began, self.LIMIT - 1)
                        self.assertEqual(self.software_said(second)["system:fact:none"]["text"], "pacman did not answer in 9 seconds; open the page again to try once more")
                        waits = self.asked.with_name("waiting.waits")
                        waits.unlink()
                        self.ask_software(second)
                        self.until(waits.exists, "the page waiting for the build")
                        self.hold.unlink()   # the build ends while the page waits
                        self.assertEqual(self.software_said(second)["system:software:tools"]["columns"], ["1"])
                        self.assertEqual(self.builds(), 1)
                    finally:
                        self.hold.unlink(missing_ok=True)   # or its providers never end

    def test_a_cancelled_software_page_ends_its_own_build_alone(self):
        self.software_here()
        cancel = lambda p: (p.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": p.n}}) + "\n"), p.p.stdin.flush())
        waits = self.asked.with_name("waiting.waits")
        for shell in self.SHELLS:
            with self.subTest(shell=shell, build="the cancelled page's"):   # another page that waits for it builds the list itself
                self.clean_software()
                self.list.write_text("tool\treader\n")   # fresh, so no provider builds ahead
                with self.system(shell) as first, self.system(shell) as second:
                    try:
                        self.list.unlink()
                        self.hold.touch()
                        self.ask_software(first)
                        self.until(self.builds, "the first page's build")
                        self.ask_software(second)
                        self.until(lambda: self.builds() > 1 or waits.exists(), "the second page waiting")
                        self.assertEqual(self.builds(), 1, "a second build beside the live one")
                        cancel(first)
                        self.until(lambda: self.builds() > 1, "the second page's own build")
                        self.hold.unlink()
                        self.assertEqual(self.software_said(second)["system:software:tools"]["columns"], ["1"])
                        self.assertEqual(self.builds(), 2)
                    finally:
                        self.hold.unlink(missing_ok=True)
            with self.subTest(shell=shell, build="the one ahead"):   # the provider's, not the page's
                self.clean_software()
                self.hold.touch()
                with self.system(shell) as first:
                    try:
                        self.until(self.builds, "the background build")
                        self.ask_software(first)
                        self.until(waits.exists, "the page waiting")
                        cancel(first)
                        first.ask("ping")   # answered once the cancelled page is over
                        self.hold.unlink()
                        self.until(self.list.exists, "the background build's list")
                        self.assertEqual(self.builds(), 1)
                    finally:
                        self.hold.unlink(missing_ok=True)

    def test_v0_247_s_software_lock_is_neither_waited_for_nor_touched(self):
        """Its lock says no owner: just left by a stopped build or old and still a live one's, nothing tells."""
        self.software_here()
        for shell in self.SHELLS:
            for make in (self.old_lock.touch, self.old_lock.mkdir):
                for age in (0, 180):
                    with self.subTest(shell=shell, lock=make.__name__, age=age):
                        self.clean_software()
                        make()
                        os.utime(self.old_lock, (time.time() - age,) * 2)
                        made = self.old_lock.stat()
                        with self.system(shell) as p:
                            rows, took = self.software(p)
                        self.assertIn("system:software:tools", rows, "no list")
                        self.assertEqual(rows["system:software:tools"]["columns"], ["1"])
                        self.assertLess(took, self.LIMIT)
                        self.assertEqual(self.builds(), 1)
                        self.assertTrue(self.old_lock.exists(), "a lock that may be a live build's was cleared")
                        self.assertEqual((self.old_lock.stat().st_ino, self.old_lock.stat().st_mtime_ns), (made.st_ino, made.st_mtime_ns))

    def test_v0_247_s_software_list_is_never_read_half_written(self):
        self.software_here()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_software()
                self.old_list.write_text("app\thalf")   # as its mv across file systems leaves it for a moment, or for good when stopped
                with self.system(shell) as p:
                    rows, _took = self.software(p)
                self.assertEqual([rows["system:software:" + k]["columns"] for k in ("apps", "tools")], [["0"], ["1"]])
                self.assertEqual(self.old_list.read_text(), "app\thalf")

    def test_a_v0_247_page_s_build_with_no_lock_changes_nothing_a_new_page_reads(self):
        self.software_here()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_software()
                self.hold.touch()
                with self.system(shell) as p:
                    try:
                        self.until(self.builds, "the background build")
                        self.ask_software(p)
                        self.until(self.asked.with_name("waiting.waits").exists, "the page waiting")
                        self.old_list.write_text("app\told\n")   # that page's build ends while the new one goes on
                        self.hold.unlink()
                        rows = self.software_said(p)
                    finally:
                        self.hold.unlink(missing_ok=True)
                self.assertEqual([rows["system:software:" + k]["columns"] for k in ("apps", "tools")], [["0"], ["1"]])
                self.assertEqual(self.builds(), 1)
                self.assertTrue(self.list.read_text().startswith("tool\treader\t"), self.list.read_text())
                self.assertEqual(self.old_list.read_text(), "app\told\n")

    def test_a_software_list_built_without_a_lock_is_the_page_s_alone(self):
        self.software_here()
        link = self.root / "bin/link"   # a drive with no hard links: no lock can be made
        link.write_text("#!/bin/sh\nexit 1\n")
        link.chmod(0o755)
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_software()
                with self.system(shell) as p:
                    rows, took = self.software(p)
                self.assertEqual(rows["system:software:tools"]["columns"], ["1"])
                self.assertLess(took, self.LIMIT)
                self.assertFalse(self.list.exists(), "a list kept without the lock")

    def test_a_build_taken_over_late_stays_inside_the_page_s_time_and_goes_on_after_it(self):
        self.software_here()
        for shell in self.SHELLS:
            for late in (False, True):
                with self.subTest(shell=shell, late=late):
                    self.clean_software()
                    owner = subprocess.Popen(["sleep", "120"])   # a build that will be stopped
                    try:
                        self.lock.write_text("%d\n\n" % owner.pid)
                        if late:
                            self.hold.touch()   # and a slow computer: the next one outlasts the page
                        with self.system(shell) as p:
                            began = time.monotonic()
                            self.ask_software(p)
                            self.until(self.asked.with_name("waiting.waits").exists, "the page waiting")
                            self.until(lambda: not late or time.monotonic() - began > 6, "most of the page's time gone")
                            self.assertEqual(self.builds(), 0)
                            owner.kill()
                            owner.wait()
                            self.until(lambda: select.select([p.p.stdout], [], [], 0)[0] or time.monotonic() - began > 10, "an answer")
                            self.assertLess(time.monotonic() - began, 10, "past the time a client gives a read")
                            rows = self.software_said(p)
                            if late:
                                self.assertIn("open the page again", rows["system:fact:none"]["text"])
                                self.hold.unlink()
                                self.until(self.list.exists, "the build going on after the answer")
                                rows = self.software(p)[0]
                            self.assertEqual(rows["system:software:tools"]["columns"], ["1"])
                            self.assertEqual(self.builds(), 1)
                    finally:
                        self.hold.unlink(missing_ok=True)
                        owner.kill()
                        owner.wait()

    def test_an_empty_software_lock_a_power_cut_left_is_cleared_at_once(self):
        self.software_here()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_software()
                self.lock.touch()
                with self.system(shell) as p:
                    rows, took = self.software(p)
                self.assertEqual(rows["system:software:tools"]["columns"], ["1"])
                self.assertLess(took, self.LIMIT)
                self.assertFalse(self.lock.exists())

    # --- the check: a person starts it, one at a time, and reading its page starts nothing
    OLD = ("warn   tools        missing: fzf -- spark-shell on", "ok     rc           sourced")
    NEW = ("ok     rc           sourced", "FAIL   look         out of date: sgr.sh -- spark-shell on", "ok     font         na (not set)")

    def check_here(self):
        """A copy of spark-shell whose tests are a stand-in: each run is a line in checks, goes on while the file hold
        is there, stops halfway when the file stop is, else gives NEW's rows, without the FAIL when the file fine is, and one with what the file name holds; one that starts beside a live one says so
        in overlaps. All around them is the real command."""
        self.shell_copy = self.root / "copy"
        self.shell_copy.mkdir()
        for part in REPO.iterdir():
            if part.name not in (".git", "src"):
                (self.shell_copy / part.name).symlink_to(part)
        (self.shell_copy / "spark-shell").unlink()
        shutil.copy(REPO / "spark-shell", self.shell_copy)
        shutil.copytree(REPO / "src", self.shell_copy / "src")
        with (self.shell_copy / "src/setup.sh").open("a") as f:
            f.write("""
cmd_check_lines() {
    fails=0; echo run >> "$HOME/checks"
    ! kill -0 "$(cat "$HOME/checking" 2>/dev/null)" 2>/dev/null || echo "$$ beside it" >> "$HOME/overlaps"
    echo "$$" > "$HOME/checking"
    while [ -e "$HOME/hold" ]; do sleep 0.05; done
    chk rc ok sourced
    [ ! -e "$HOME/stop" ] || exit 1
    [ -e "$HOME/fine" ] || chk -t look fail 'out of date:%s' 'spark-shell on' ' sgr.sh'
    chk font ok 'na (not set)'
    [ ! -e "$HOME/name" ] || chk builds ok "$(cat "$HOME/name")"
    rm -f "$HOME/checking"
}
""")
        self.hold, self.stop = self.root / "hold", self.root / "stop"
        self.state = self.root / "state/spark-shell"
        self.record, self.ran, self.lock = (self.state / n for n in ("check.last", "check.run", "check.lock"))
        self.env.update(SPARK_SHELL_PROVIDE_POLL="1")

    def clean_check(self, old=True):
        for f in (self.hold, self.stop, self.root / "checks", self.root / "checking", self.root / "overlaps", self.root / "name", self.root / "fine"):
            f.unlink(missing_ok=True)
        shutil.rmtree(self.state, ignore_errors=True)
        self.state.mkdir(parents=True)
        if old:
            self.old_at = int(time.time()) - 3 * 86400
            self.record.write_text("\n".join((str(self.old_at), *self.OLD)) + "\n")

    @contextlib.contextmanager
    def check_held(self):
        """The stand-in goes on until hold is taken away: innermost, or the providers around it never end."""
        self.hold.touch()
        try:
            yield
        finally:
            self.hold.unlink(missing_ok=True)

    def checks(self):
        ran = self.root / "checks"
        return len(ran.read_text().splitlines()) if ran.exists() else 0

    def system_copy(self, shell):
        own = "import os, sys; os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])"
        return Provider([sys.executable, "-c", own, shell, str(self.shell_copy / "spark-shell"), "provide", "system"], self.env)

    def check_command(self, shell, *words):
        p = subprocess.Popen([shell, str(self.shell_copy / "spark-shell"), "check", *words], env=self.env, text=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        self.addCleanup(lambda: (p.stdout.close(), p.stderr.close()))
        return p

    def check_read(self, provider):
        return json.loads(provider.ask("resources/read", {"uri": "spark-shell://system/rows/check"})["result"]["contents"][0]["text"])

    def check_page(self, provider):
        page = self.check_read(provider)
        again = page["rows"][0]   # in every state: first, the same row, ready to press; its name says whether a check was completed
        self.assertEqual((again["id"], again["text"], again["tool"], again.get("muted")),
                         ("system:check-again", "check again" if self.record.exists() else "check system",
                          {"name": "system_check", "arguments": {}}, None), page["rows"])
        return page["state"], [[r["text"], *r["columns"]] for r in page["rows"] if r["text"]]

    def record_rows(self):
        """The kept check's rows, without what it keeps beside them for other languages."""
        return [line for line in self.record.read_text().splitlines()[1:] if not line.startswith("said\t")]

    def send_check(self, provider):
        provider.n += 1
        provider.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": provider.n, "method": "tools/call",
                                           "params": {"name": "system_check", "arguments": {}}}) + "\n")
        provider.p.stdin.flush()

    def check_said(self, provider):
        """The action's answer: its status and what it says."""
        self.assertTrue(select.select([provider.p.stdout], [], [], 30)[0], "no answer within 30 seconds")
        got = json.loads(provider.p.stdout.readline())
        self.assertEqual(got["id"], provider.n)
        said = got["result"]["structuredContent"]
        self.assertEqual(got["result"]["isError"], said["status"] != "succeeded")
        return said["status"], said["receipt"]

    def at(self, epoch):
        return time.strftime("%H:%M" if time.strftime("%F", time.localtime(epoch)) == time.strftime("%F") else "%Y-%m-%d %H:%M", time.localtime(epoch))

    def started(self):
        return self.at(int(self.ran.read_text().split()[0]))

    def old_rows(self):
        return [["previous result", self.at(self.old_at) + ", 1 problem"], ["programs", "missing: fzf"], ["fix and recheck", "spark-shell on"], ["1 passed"]]

    def test_reading_the_check_page_starts_no_check(self):
        self.check_here()
        for shell in self.SHELLS:
            for old in (False, True):
                with self.subTest(shell=shell, old=old):
                    self.clean_check(old)
                    glance = "spark-shell://system/page/" + base64.urlsafe_b64encode(b"system:check").decode().rstrip("=")
                    with self.system_copy(shell) as p:
                        for _ in range(2):
                            state, rows = self.check_page(p)
                            if old:
                                self.assertEqual((state, rows), ("1 problem", [["check again", "checked at " + self.at(self.old_at)]] + self.old_rows()[1:]))
                            else:
                                self.assertEqual((state, rows), ("not checked yet", [["check system"], ["not checked yet"]]))
                            p.ask("resources/read", {"uri": glance})
                            self.assertEqual(self.by_id(p.rows("system"))["system:check"]["columns"], [state])
                        time.sleep(1)   # one started apart has said so by then
                    self.assertEqual(self.checks(), 0)

    def test_the_check_action_says_done_only_for_its_new_result(self):
        self.check_here()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_check()
                with self.system_copy(shell) as p:
                    self.stop.touch()
                    self.send_check(p)
                    self.assertEqual(self.check_said(p), ("failed", "check failed: stopped before the last test"))
                    self.assertEqual(self.record.read_text().splitlines()[1:], list(self.OLD), "a check cut short was kept")
                    self.assertEqual(self.check_page(p), ("", [["check again"], ["check failed: stopped before the last test"]] + self.old_rows()))
                    self.stop.unlink()
                    before = int(time.time())
                    self.send_check(p)
                    self.assertEqual(self.check_said(p), ("succeeded", "checked: 1 problem"))
                    at = self.record.read_text().split()[0]
                    self.assertGreaterEqual(int(at), before)
                    self.assertEqual(self.record_rows(), list(self.NEW))
                    self.assertEqual(self.check_page(p), ("1 problem", [["check again", "checked at " + self.at(int(at))], ["config files", "out of date: sgr.sh"],
                                                                      ["fix and recheck", "spark-shell on"], ["1 passed"], ["1 not applicable"]]))
                self.assertEqual(self.checks(), 2)
                self.assertFalse(self.lock.exists())

    def test_one_check_runs_for_every_page_and_the_command_and_outlives_the_page_that_began_it(self):
        self.check_here()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_check()
                with self.system_copy(shell) as second, self.system_copy(shell) as first, self.check_held():
                    began = time.monotonic()
                    self.send_check(first)
                    self.until(self.checks, "the first page's check")
                    self.send_check(second)
                    command = self.check_command(shell)
                    for p in (first, second):
                        self.assertEqual(self.check_said(p), ("unconfirmed", "still checking, started at " + self.started()))
                    self.assertLess(time.monotonic() - began, 10, "past a client's limit")
                    self.assertEqual(self.check_page(second), ("checking", [["check again"], ["checking this computer, started at " + self.started()]] + self.old_rows()))
                    first.p.stdin.close()   # as sk closes one: its input, then TERM and KILL to its group
                    first.p.wait(timeout=60)
                    for how in (signal.SIGTERM, signal.SIGKILL):
                        try:
                            os.killpg(first.p.pid, how)
                        except ProcessLookupError:
                            pass
                    # as old as a check of ten minutes: its age says nothing while it runs
                    ago = time.time() - 600
                    who = self.ran.read_text().splitlines()[0].split(" ", 1)[1]
                    self.ran.write_text("%d %s\n\n" % (ago, who))
                    for f in (self.ran, self.lock):
                        os.utime(f, (ago, ago))
                    self.assertEqual(self.check_page(second)[0], "checking")
                    self.send_check(second)
                    time.sleep(1)
                    self.assertEqual(self.checks(), 1, "a second check beside the live one")
                    self.hold.unlink()
                    self.assertEqual(self.check_said(second), ("succeeded", "checked: 1 problem"))
                    out, err = command.communicate(timeout=60)
                self.assertEqual(out.splitlines(), list(self.NEW[:2]))
                self.assertRegex(err, r"^a check is running, started at \d\d:\d\d: its result follows\n$")
                self.assertEqual(command.returncode, 1, "a FAIL is the exit of the one that joined too")
                self.assertEqual(self.checks(), 1)

    def test_a_stopped_check_is_said_and_the_next_one_takes_over(self):
        self.check_here()
        for shell in self.SHELLS:
            for how in (signal.SIGTERM, signal.SIGKILL, signal.SIGINT):
                with self.subTest(shell=shell, how=how.name):
                    self.clean_check()
                    with self.system_copy(shell) as p, self.check_held():
                        owner = self.check_command(shell)
                        self.until(self.checks, "the command's check")
                        self.assertEqual(self.check_page(p)[0], "checking")
                        os.killpg(owner.pid, how)
                        owner.wait(timeout=60)
                        self.assertEqual(self.check_page(p), ("", [["check again"], ["check failed: stopped before the last test"]] + self.old_rows()))
                        # one that waits for a check that is stopped runs its own
                        owner = self.check_command(shell)
                        self.until(lambda: self.checks() == 2, "the command's second check")
                        self.send_check(p)
                        joined = self.check_command(shell)
                        self.assertTrue(joined.stderr.readline().startswith("a check is running"))
                        os.killpg(owner.pid, how)
                        owner.wait(timeout=60)
                        self.until(lambda: self.checks() == 3, "a check after the stopped one")
                        self.hold.unlink()
                        status, said = self.check_said(p)   # its own, or the one that began before it
                        self.assertEqual(status, "succeeded")
                        self.assertRegex(said, r"^(checked|a newer check answered, started at \d\d:\d\d): 1 problem$")
                        self.assertEqual(joined.communicate(timeout=60)[0].splitlines(), list(self.NEW[:2]))
                        # a page's check may start as the joined command's ends, never beside it
                        self.assertIn(self.checks(), (3, 4))
                        self.assertFalse((self.root / "overlaps").exists(), "two checks at once")

    def run_named(self, shell, name):
        """A whole check whose result holds NAME."""
        (self.root / "name").write_text(name)
        out = self.check_command(shell).communicate(timeout=60)[0]
        self.assertIn(name, out)

    def test_who_waited_for_a_check_is_given_that_one_s_result_or_told_of_a_newer(self):
        self.check_here()
        for shell in self.SHELLS:
            for newer in ("running", "done"):
                with self.subTest(shell=shell, newer=newer):
                    self.clean_check()
                    (self.root / "name").write_text("run A")
                    with self.system_copy(shell) as p:
                        with self.check_held():
                            first = self.check_command(shell)
                            self.until(self.checks, "the first check")
                            joined = self.check_command(shell)
                            self.assertTrue(joined.stderr.readline().startswith("a check is running"))
                            self.send_check(p)
                            time.sleep(1)   # the page waits for it too
                            for pid in (joined.pid, p.p.pid):   # neither looks again until the next check is there
                                os.killpg(pid, signal.SIGSTOP)
                        try:
                            self.assertIn("run A", first.communicate(timeout=60)[0])
                            with self.check_held() if newer == "running" else contextlib.nullcontext():
                                if newer == "running":
                                    second = self.check_command(shell)
                                    self.until(lambda: self.checks() == 2, "the second check")
                                    (self.root / "name").write_text("run B")
                                else:
                                    self.run_named(shell, "run B")
                                began = self.at(int(self.ran.read_text().split()[0]))
                                for pid in (joined.pid, p.p.pid):
                                    os.killpg(pid, signal.SIGCONT)
                                out, err = joined.communicate(timeout=6)
                                said = self.check_said(p)
                        finally:
                            for pid in (joined.pid, p.p.pid):
                                with contextlib.suppress(ProcessLookupError):
                                    os.killpg(pid, signal.SIGCONT)
                        if newer == "running":
                            self.assertIn("run A", out)
                            self.assertEqual((err, said), ("", ("succeeded", "checked: 1 problem")))
                            second.wait(timeout=60)
                        else:
                            self.assertIn("run B", out)
                            self.assertEqual((err, said), ("a newer check answered, started at %s\n" % began,
                                                           ("succeeded", "a newer check answered, started at %s: 1 problem" % began)))
                    self.assertEqual(self.checks(), 2)

    def test_a_check_abandoned_as_it_began_is_not_the_one_before_it(self):
        self.check_here()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_check()
                self.ran.write_text("%d 1\ndone\n" % self.old_at)   # an earlier success
                gone = subprocess.Popen(["sleep", "60"])   # it holds the lock and ends before it has written anything
                self.addCleanup(lambda p=gone: (p.kill(), p.wait()))
                self.lock.write_text("%d\n" % gone.pid)
                joined = self.check_command(shell)
                self.assertTrue(joined.stderr.readline().startswith("a check is running"))
                gone.kill()
                gone.wait()
                out, err = joined.communicate(timeout=60)
                self.assertEqual((out.splitlines(), err), (list(self.NEW[:2]), ""), "the earlier result as the abandoned check's")
                self.assertEqual(self.checks(), 1)

    def test_a_check_that_follows_the_page_s_own_at_once_is_no_failure(self):
        # another that waited for the lock takes it as the page's own check ends, before the page has looked
        self.check_here()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_check()
                next_one = subprocess.Popen(["sleep", "60"])
                self.addCleanup(lambda p=next_one: (p.kill(), p.wait()))
                with self.system_copy(shell) as p, self.check_held():
                    self.send_check(p)
                    self.until(self.checks, "the page's check")
                    self.hold.unlink()
                    end = time.monotonic() + 30
                    while self.lock.exists() and time.monotonic() < end:
                        pass
                    self.lock.write_text("%d\n" % next_one.pid)
                    self.ran.write_text("%d %d\n\n" % (time.time(), next_one.pid))
                    time.sleep(1.5)
                    self.ran.write_text("%d %d\ndone\n" % (time.time(), next_one.pid))
                    self.lock.unlink()
                    self.assertEqual(self.check_said(p), ("succeeded", "checked: 1 problem"))

    def test_an_empty_check_lock_a_power_cut_left_is_cleared(self):
        self.check_here()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_check()
                self.lock.touch()
                with self.system_copy(shell) as p:
                    self.assertEqual(self.check_page(p)[0], "1 problem")
                    self.send_check(p)
                    self.assertEqual(self.check_said(p), ("succeeded", "checked: 1 problem"))
                self.assertFalse(self.lock.exists())

    def test_an_open_check_page_is_told_when_another_s_check_starts_and_stops(self):
        self.check_here()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_check()
                with self.system_copy(shell) as p, self.check_held():
                    p.ask("resources/subscribe", {"uri": "spark-shell://system/rows"})
                    owner = self.check_command(shell)
                    for state in ("checking", ""):   # a failed one is said by its row
                        self.assertTrue(select.select([p.p.stdout], [], [], 30)[0], "nothing said of: " + (state or "check failed"))
                        self.assertEqual(json.loads(p.p.stdout.readline())["method"], "notifications/resources/updated")
                        self.assertEqual(self.check_page(p)[0], state)
                        if state == "checking":
                            os.killpg(owner.pid, signal.SIGKILL)
                            owner.wait(timeout=60)
                    self.assertEqual(self.by_id(p.rows("system"))["system:check"]["columns"], ["check failed"], "the menu's row stands alone")

    def test_the_first_check_is_named_for_what_it_does_until_one_completed(self):
        self.check_here()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_check(old=False)
                self.stop.touch()
                with self.system_copy(shell) as p:
                    first = self.check_read(p)["rows"][0]
                    self.assertEqual((first["text"], first["line"]), ("check system", "check system \u00b7 runs every test"))
                    self.send_check(p)
                    self.assertEqual(self.check_said(p)[0], "failed")
                    self.assertEqual(self.check_page(p)[1], [["check system"], ["check failed: stopped before the last test"]])
                    self.stop.unlink()
                    self.send_check(p)
                    self.assertEqual(self.check_said(p)[0], "succeeded")
                    again = self.check_read(p)["rows"][0]
                    self.assertEqual((again["id"], again["text"]), (first["id"], "check again"))

    def test_a_fix_is_confirmed_only_by_a_check_that_began_after_it(self):
        self.check_here()
        sway = self.root / "bin/swaymsg"
        sway.write_text(SWAY_WINDOW)
        sway.chmod(0o755)
        self.env["SWAYSOCK"] = str(self.root / "run/sway-ipc.sock")
        for shell in self.SHELLS:
            for stopped in (False, True):
                with self.subTest(shell=shell, stopped=stopped):
                    self.clean_check()
                    self.record.write_text("%d\nwarn   tools        missing: fzf -- spark-shell help\n" % (time.time() - 60))
                    fixes, waits = [], []
                    with self.system_copy(shell) as p, self.check_held():
                        owner = self.check_command(shell)
                        self.until(self.checks, "the check from before the fix")
                        for n in range(2):   # two fixes at once: the check that follows is one for both
                            self.assertFalse(p.call("system_fix", command="spark-shell help")["isError"])
                            script = (self.root / "windows").read_text().splitlines()[-1].split()[-1]
                            fixes.append(subprocess.Popen([shell, script], env=self.env, text=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                          stderr=subprocess.PIPE, start_new_session=True))
                            waits.append(fixes[-1].stderr.readline())
                        self.assertEqual(self.checks(), 1, "a check beside the older one")
                        if stopped:
                            os.killpg(owner.pid, signal.SIGKILL)
                            owner.wait(timeout=60)
                            self.until(lambda: self.checks() == 2, "the check after the fix")
                            time.sleep(1.5)   # the other window has joined it by then
                    for fix in fixes:
                        out, _ = fix.communicate(timeout=60)
                        self.assertEqual([line for line in out.splitlines() if line in self.NEW], list(self.NEW[:2]))
                    owner.wait(timeout=60)
                    self.assertGreaterEqual(self.checks(), 2, "the older check stood for the fix")
                    for wait in waits:
                        self.assertRegex(wait, r"^an earlier check is running, started at \d\d:\d\d: a new one follows\n$")
                    if stopped:
                        self.assertEqual(self.checks(), 2, "the second fix did not join the first one's check")
                    self.assertFalse((self.root / "overlaps").exists(), "two checks at once")

    def test_a_joined_check_is_read_in_the_language_of_who_joined(self):
        self.check_here()
        for shell in self.SHELLS:
            for lang, late in (("en", "out of date: sgr.sh"), ("pt_BR", "desatualizado: sgr.sh"), ("es", "desactualizado: sgr.sh")):
                with self.subTest(shell=shell, lang=lang):
                    self.clean_check()
                    self.env["SPARK_LANG"] = lang
                    with self.check_held():
                        owner = self.check_command(shell, "-v")
                        self.until(self.checks, "the check to join")
                        joined = self.check_command(shell, "-v")
                        joined.stderr.readline()
                    ran, read = owner.communicate(timeout=60)[0], joined.communicate(timeout=60)[0]
                    self.assertEqual(read, ran, "another's result does not read as its own")
                    self.assertIn(late + " -- spark-shell on\n", read)
                    self.assertEqual(self.checks(), 1)
                    self.assertEqual(self.record_rows(), list(self.NEW))
                    # one an older release runs keeps the rows alone: they are read as before
                    self.clean_check()
                    held = subprocess.Popen(["sleep", "60"])
                    self.addCleanup(held.kill)
                    self.lock.write_text("%d\n" % held.pid)
                    self.ran.write_text("%d %d\n\n" % (time.time(), held.pid))
                    joined = self.check_command(shell, "-v")
                    joined.stderr.readline()
                    self.record.write_text("\n".join(("%d %d %d %d" % (time.time(), time.time(), held.pid, held.pid), *self.NEW)) + "\n")
                    self.ran.write_text("%d %d\ndone\n" % (time.time(), held.pid))
                    self.lock.unlink()
                    held.kill()
                    held.wait()
                    self.assertIn("out of date: sgr.sh -- spark-shell on\n", joined.communicate(timeout=60)[0])
                    self.assertEqual(self.checks(), 0)

    @unittest.skipIf(os.getuid() == 0, "root writes to a closed folder")
    def test_a_check_whose_result_cannot_be_saved_is_no_success(self):
        self.check_here()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_check()
                with self.system_copy(shell) as p:
                    p.ask("resources/read", {"uri": "spark-shell://system/rows/updates"})   # the words are kept there too, before it closes
                    self.state.chmod(0o500)
                    try:
                        self.send_check(p)
                        self.assertEqual(self.check_said(p), ("failed", "check failed: could not save the result"))
                        command = self.check_command(shell)
                        self.assertEqual(command.communicate(timeout=60)[0].splitlines(), list(self.NEW[:2]), "the tests still run")
                        self.assertEqual(self.record.read_text().splitlines()[1:], list(self.OLD))
                    finally:
                        self.state.chmod(0o700)

    @unittest.skipIf(os.getuid() == 0, "root writes to a closed folder")
    def test_one_check_runs_where_the_state_folder_is_closed(self):
        # closed all along, or closed or opened once the first check runs: both callers find the one lock
        self.check_here()
        cannot = "could not save the result\n"
        for shell in self.SHELLS:
            for first_mode, then in ((0o500, 0o500), (0o700, 0o500), (0o500, 0o700)):
                with self.subTest(shell=shell, first=oct(first_mode), then=oct(then)):
                    self.clean_check()
                    (self.root / "fine").touch()
                    try:
                        with self.check_held():
                            self.state.chmod(first_mode)
                            first = self.check_command(shell)
                            self.until(self.checks, "the first check")
                            self.state.chmod(then)
                            second = self.check_command(shell)
                            time.sleep(2)   # a second one would have begun
                            self.assertEqual((self.checks(), second.poll()), (1, None), "a second check beside the live one")
                        out, err = first.communicate(timeout=60)
                        if (first_mode, then) == (0o700, 0o500):   # rm says its lock could not be taken away either
                            err = "".join(line for line in err.splitlines(True) if not line.startswith("rm: "))
                        self.assertEqual((out.splitlines(), err, first.returncode), ([self.NEW[0]], "" if then == 0o700 else cannot, 0))
                        out, err = second.communicate(timeout=60)
                        self.assertRegex(err, r"^a check is running, started at \d\d:\d\d: its result follows\n")
                        if then == 0o700:   # it could be saved by then
                            self.assertEqual((out.splitlines(), second.returncode), ([self.NEW[0]], 0))
                        elif first_mode == 0o500:
                            self.assertEqual((out, err.splitlines()[1:], second.returncode), ("", ["check failed: " + cannot.strip()], 1))
                        else:   # the first held the state folder's lock and left it: this one runs its own
                            self.assertEqual((out.splitlines(), second.returncode), ([self.NEW[0]], 0))
                    finally:
                        self.state.chmod(0o700)
                    self.assertFalse((self.root / "overlaps").exists(), "two checks at once")

    @unittest.skipIf(os.getuid() == 0, "root writes to a closed folder")
    def test_the_page_joins_the_check_of_a_closed_state_folder(self):
        self.check_here()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_check()
                with self.system_copy(shell) as p:
                    p.ask("resources/read", {"uri": "spark-shell://system/rows/updates"})   # the words are kept there too, before it closes
                    self.state.chmod(0o500)
                    try:
                        with self.check_held():
                            command = self.check_command(shell)
                            self.until(self.checks, "the first check")
                            self.assertRegex(json.dumps(self.check_read(p)), r"checking this computer, started at \d\d:\d\d")
                            self.send_check(p)
                            time.sleep(2)   # the page waits for it by now
                        command.communicate(timeout=60)
                        self.assertEqual(self.check_said(p), ("failed", "check failed: could not save the result"))
                        self.assertEqual(self.checks(), 1, "the page began a check of its own")
                    finally:
                        self.state.chmod(0o700)

    @unittest.skipIf(os.getuid() == 0, "root writes to a closed folder")
    def test_no_check_runs_where_no_lock_can_be_made(self):
        self.check_here()
        self.env.pop("XDG_RUNTIME_DIR")
        self.env["TMPDIR"] = str(self.root)   # no runtime folder of this machine's is found
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                self.clean_check()
                self.state.chmod(0o500)
                try:
                    command = self.check_command(shell)
                    self.assertEqual(command.communicate(timeout=60), ("", "check failed: cannot write to %s, nothing ran\n" % self.state))
                    self.assertEqual((command.returncode, self.checks()), (1, 0))
                finally:
                    self.state.chmod(0o700)

    def test_the_check_page_is_said_in_every_language(self):
        self.check_here()
        for lang, failed, last, checking in (
                ("pt_BR", "a verificação falhou: parou antes do último teste", "resultado anterior", "verificando este computador, início: "),
                ("es", "la comprobación falló: no llegó a la última prueba", "resultado anterior", "comprobando este equipo, inicio: ")):
            with self.subTest(lang=lang):
                self.clean_check()
                self.env["SPARK_LANG"] = lang
                self.stop.touch()
                with self.system_copy("dash") as p:
                    self.send_check(p)
                    self.assertEqual(self.check_said(p), ("failed", failed))
                    said = [r[0] for r in self.check_page(p)[1]]
                    self.assertEqual(said[1:3], [failed, last])
                    self.stop.unlink()
                    with self.system_copy("dash") as other, self.check_held():
                        self.send_check(p)
                        self.until(lambda: self.checks() == 2, "the second check")
                        self.assertEqual(self.check_page(other)[1][1], [checking + self.started()])
                    self.assertEqual(self.check_said(p)[0], "succeeded")

    # --- notifications
    def notifications_here(self, history=()):
        """A session bus (its socket in the runtime folder) and a dbus-send that keeps what it was asked; with HISTORY,
        a server of ours that runs (a sleep, its state file by its pid and start) with those (id, app, summary)."""
        import socket, subprocess
        bus = socket.socket(socket.AF_UNIX)
        bus.bind(str(self.root / "run/bus"))
        self.addCleanup(bus.close)
        send = self.root / "bin/dbus-send"
        send.write_text('#!/bin/sh\necho "$*" >> "$HOME/dbus.log"\ncase "$*" in *.Restore*) echo "   boolean true" ;; esac\n')
        send.chmod(0o755)
        if history:
            sleeper = subprocess.Popen(["sleep", "60"])
            self.addCleanup(sleeper.wait)
            self.addCleanup(sleeper.kill)
            born = Path("/proc/%d/stat" % sleeper.pid).read_text().rsplit(") ", 1)[1].split()[19]
            (self.root / "run/spark-shell-notifications.state").write_text(json.dumps(
                {"pid": sleeper.pid, "born": born, "drawer": True, "shown": [],
                 "history": [{"id": i, "app": a, "summary": t} for i, a, t in history]}))

    def test_do_not_disturb_is_a_switch_and_clear_all_is_dimmed_with_nothing_on_the_screen(self):
        self.notifications_here()
        rows = self.rows("notifications")
        self.assertEqual([r["id"] for r in rows], ["notifications:switch:do_not_disturb", "notifications:row:clear-all"], rows)
        self.assertEqual(rows[0]["text"], "do not disturb")
        self.assertFalse(rows[0].get("line"), rows[0])
        self.assertEqual((rows[1]["text"], rows[1].get("muted"), rows[1].get("row_kind")), ("clear all", True, "does"))   # in place, not a note apart
        done, _ = self.walk("notifications", "")
        self.assertEqual(done, ["notifications:switch:do_not_disturb"])
        self.assertIn("DO_NOT_DISTURB=yes", (self.root / "config/spark-shell/config").read_text())

    @unittest.skipUnless(Path("/proc/self/stat").exists(), "a running server is read by /proc, Linux's")
    def test_a_history_row_shows_that_one_again_its_app_at_the_end(self):
        self.notifications_here(history=[(7, "thunderbird", "Lunch on Friday?"), (5, "foot", "Build finished")])
        rows = self.rows("notifications")
        hist = [r for r in rows if r.get("group") == "history"]
        self.assertEqual([(r["text"], r["columns"], r.get("end"), r["tool"]) for r in hist],
                         [("Lunch on Friday?", ["thunderbird"], True, {"name": "notifications_restore", "arguments": {"id": "7"}}),
                          ("Build finished", ["foot"], True, {"name": "notifications_restore", "arguments": {"id": "5"}})])
        self.assertNotIn("show the last one again", [r["text"] for r in rows])
        self.config("")
        with Provider(["sh", str(REPO / "spark-shell"), "provide", "notifications"], self.env) as p:
            p.rows("notifications")
            said = p.call("notifications_restore", id="5")
            self.assertFalse(said.get("isError"), said)
            self.assertTrue(p.call("notifications_restore", id="99").get("isError"), "not in the history")
        self.assertIn("Restore uint32:5", (self.root / "dbus.log").read_text())

    # --- power
    def power_here(self):
        """A runit machine (the fixture's) that can suspend, its restart and shut down through sudo's rule (sudo a stub
        that refuses: nothing here acts), in a session, with a battery at 80% that discharges."""
        (self.root / "state/spark-shell").mkdir(parents=True, exist_ok=True)
        (self.root / "state/spark-shell/power.sudoers").write_text("%wheel ALL=(root) NOPASSWD: /usr/bin/true\n")
        (self.root / "sys/power").mkdir(parents=True, exist_ok=True)
        (self.root / "sys/power/state").write_text("freeze mem disk\n")
        b = self.root / "sys/class/power_supply/BAT0"
        b.mkdir(parents=True, exist_ok=True)
        for k, v in {"type": "Battery", "present": "1", "capacity": "80", "status": "Discharging", "energy_now": "40000000",
                     "energy_full": "50000000", "energy_full_design": "60000000", "power_now": "20000000", "cycle_count": "123"}.items():
            (b / k).write_text(v + "\n")
        self.env.update({"WAYLAND_DISPLAY": "wayland-9", "SWAYSOCK": str(self.root / "run/no-sway.sock")})

    def test_power_is_five_steps_with_no_headings_then_the_battery_and_its_two_switches(self):
        self.power_here()
        rows = self.rows("power")
        self.assertEqual([(r["id"], r["text"], r.get("group")) for r in rows], [
            ("power:lock", "lock", None), ("power:logout", "log out", None),
            ("power:suspend", "suspend", ""), ("power:restart", "restart", ""), ("power:shutdown", "shut down", ""),
            ("power:row:charge", "charge", "battery"), ("power:row:capacity", "maximum capacity", "battery"),
            ("power:row:cycles", "charge cycles", "battery"), ("power:row:power", "power draw", "battery"),
            ("power:switch:battery_warning", "warn at 15%", "low battery"), ("power:switch:battery_shutdown", "shut down at 3%", "low battery")])
        by = self.by_id(rows)
        self.assertEqual(by["power:row:charge"]["columns"], ["80% \u00b7 discharging \u00b7 2:00"])
        self.assertEqual([by["power:row:" + k]["columns"] for k in ("capacity", "cycles", "power")], [["83%"], ["123"], ["20.0 w"]])
        self.assertFalse(any(by["power:row:" + k].get("muted") for k in ("charge", "capacity", "cycles", "power")))
        self.assertEqual([by["power:" + k].get("key") for k in ("lock", "logout", "restart", "shutdown")], ["Super+Esc", "Super+Shift+E", "F11", "F12"])
        for k in ("logout", "restart", "shutdown"):   # what the step closes is its sentence, not a column
            self.assertEqual((by["power:" + k]["columns"], by["power:" + k].get("line")), ([], "nothing open to close"), k)
        self.assertNotIn("power:row:battery", by)

    def test_power_s_low_battery_switches_walk_and_land_in_the_config(self):
        self.power_here()
        done, calls = self.walk("power", "")
        self.assertEqual(done, ["power:switch:battery_warning", "power:switch:battery_shutdown"])
        self.assertEqual([c[0] for c in calls], ["power_battery_warning", "power_battery_shutdown"])
        conf = (self.root / "config/spark-shell/config").read_text()
        self.assertIn("BATTERY_WARNING=no", conf)
        self.assertIn("BATTERY_SHUTDOWN=no", conf)

    def test_desktop_power_turns_the_low_battery_switches_as_the_page_does(self):
        import subprocess
        (self.root / "config/spark-shell/config").write_text("DESKTOP=sway\n")
        run = lambda *a: subprocess.run(["sh", str(REPO / "spark-shell"), "desktop", "power", *a], env=self.env, capture_output=True, text=True, timeout=30)
        off, bad = run("battery-shutdown", "off"), run("battery-warning", "maybe")
        self.assertEqual((off.returncode, off.stdout.strip()), (0, "shut down at low battery off"), off.stderr)
        self.assertEqual((bad.returncode, bad.stdout.strip()), (1, "battery-warning takes on or off"))
        self.assertIn("BATTERY_SHUTDOWN=no", (self.root / "config/spark-shell/config").read_text())

    def test_the_charge_says_its_time_left_in_every_language(self):
        """The charge row's time left is the time alone, in en, es and pt_BR (es and pt_BR put their word first)."""
        self.power_here()
        for lang, state in (("en", "discharging"), ("es", "descargando"), ("pt_BR", "descarregando")):
            rows = self.rows("power", config="LANG_UI=%s\n" % lang)
            charge = next(r for r in rows if r["id"] == "power:row:charge")
            self.assertEqual(charge["columns"][0].split(" \u00b7 "), ["80%", state, "2:00"], lang)

    def test_power_with_no_battery_has_no_battery_group(self):
        rows = self.rows("power")
        self.assertFalse([r for r in rows if r.get("group") in ("battery", "low battery")], rows)

    # --- storage
    def storage_here(self):
        """A machine of three disks inside (the system one, an nvme; a WD of no partition; a Seagate of two, one mounted),
        a USB stick of one volume, mounted, and an encrypted one unlocked and mounted,
        lsblk and df stubs that answer so; udisksctl a stub that refuses: nothing is mounted or ejected. Two network
        drives saved, one to connect at login; gvfs answers nothing here, so neither is connected."""
        import json
        bins = self.root / "bin"
        blk = {"blockdevices": [
          {"name": "/dev/nvme0n1", "path": "/dev/nvme0n1", "type": "disk", "rm": False, "hotplug": False, "size": 512110190592, "start": None, "model": "Samsung SSD 980", "vendor": None, "label": None, "fstype": None, "mountpoints": [None], "uuid": None, "partuuid": None, "maj:min": "259:0", "serial": "S1", "wwn": None,
           "children": [{"name": "/dev/nvme0n1p2", "path": "/dev/nvme0n1p2", "type": "part", "rm": False, "hotplug": False, "size": 511000000000, "start": 2048, "model": None, "vendor": None, "label": None, "fstype": "ext4", "mountpoints": ["/"], "uuid": "u1", "partuuid": "p1", "maj:min": "259:2", "serial": None, "wwn": None}]},
          {"name": "/dev/sda", "path": "/dev/sda", "type": "disk", "rm": False, "hotplug": False, "size": 1000204886016, "start": None, "model": "WDC WD10", "vendor": "ATA", "label": None, "fstype": None, "mountpoints": [None], "uuid": None, "partuuid": None, "maj:min": "8:0", "serial": "W1", "wwn": None, "children": []},
          {"name": "/dev/sdd", "path": "/dev/sdd", "type": "disk", "rm": False, "hotplug": False, "size": 2000398934016, "start": None, "model": "ST2000", "vendor": "ATA", "label": None, "fstype": None, "mountpoints": [None], "uuid": None, "partuuid": None, "maj:min": "8:48", "serial": "S2", "wwn": None,
           "children": [{"name": "/dev/sdd1", "path": "/dev/sdd1", "type": "part", "rm": False, "hotplug": False, "size": 1000000000000, "start": 2048, "model": None, "vendor": None, "label": "photos", "fstype": "ext4", "mountpoints": ["/srv/photos"], "uuid": "u4", "partuuid": "p4", "maj:min": "8:49", "serial": None, "wwn": None},
                        {"name": "/dev/sdd2", "path": "/dev/sdd2", "type": "part", "rm": False, "hotplug": False, "size": 900000000000, "start": 1953125000, "model": None, "vendor": None, "label": None, "fstype": "ntfs", "mountpoints": [None], "uuid": "u5", "partuuid": "p5", "maj:min": "8:50", "serial": None, "wwn": None}]},
          {"name": "/dev/sdc", "path": "/dev/sdc", "type": "disk", "rm": True, "hotplug": True, "size": 31000000000, "start": None, "model": "Safe", "vendor": "USB", "label": None, "fstype": None, "mountpoints": [None], "uuid": None, "partuuid": None, "maj:min": "8:32", "serial": "U2", "wwn": None,
           "children": [{"name": "/dev/sdc1", "path": "/dev/sdc1", "type": "part", "rm": True, "hotplug": True, "size": 30900000000, "start": 2048, "model": None, "vendor": None, "label": None, "fstype": "crypto_LUKS", "mountpoints": [None], "uuid": "u6", "partuuid": "p6", "maj:min": "8:33", "serial": None, "wwn": None,
             "children": [{"name": "/dev/mapper/luks-u6", "path": "/dev/mapper/luks-u6", "type": "crypt", "rm": True, "hotplug": True, "size": 30880000000, "start": None, "model": None, "vendor": None, "label": "SAFE", "fstype": "ext4", "mountpoints": ["/run/media/ada/SAFE"], "uuid": "u7", "partuuid": None, "maj:min": "254:0", "serial": None, "wwn": None}]}]},
          {"name": "/dev/sdb", "path": "/dev/sdb", "type": "disk", "rm": True, "hotplug": True, "size": 15500000000, "start": None, "model": "Flash", "vendor": "USB", "label": None, "fstype": None, "mountpoints": [None], "uuid": None, "partuuid": None, "maj:min": "8:16", "serial": "U1", "wwn": None,
           "children": [{"name": "/dev/sdb1", "path": "/dev/sdb1", "type": "part", "rm": True, "hotplug": True, "size": 15400000000, "start": 2048, "model": None, "vendor": None, "label": "STICK", "fstype": "vfat", "mountpoints": ["/run/media/ada/STICK"], "uuid": "u2", "partuuid": "p2", "maj:min": "8:17", "serial": None, "wwn": None}]}]}
        (self.root / "lsblk.json").write_text(json.dumps(blk))
        (bins / "lsblk").write_text('#!/bin/sh\ncat "$HOME/lsblk.json"\n'); (bins / "lsblk").chmod(0o755)
        (bins / "df").write_text('#!/bin/sh\nfor a; do m=$a; done\necho "Filesystem 1024-blocks Used Available Capacity Mounted on"\ncase $m in /) echo "/dev/nvme0n1p2 500000000 300000000 200000000 60% /" ;; *) echo "/dev/sdb1 15000000 2000000 13000000 13% $m" ;; esac\n'); (bins / "df").chmod(0o755)
        (bins / "udisksctl").write_text("#!/bin/sh\nexit 1\n"); (bins / "udisksctl").chmod(0o755)
        (self.root / "native/usr/share/gvfs/mounts").mkdir(parents=True, exist_ok=True)
        (self.root / "native/usr/share/gvfs/mounts/smb.mount").write_text("[Mount]\n")
        import subprocess
        for a, l in (("smb://nas.local/media", "login"), ("smb://nas.local/backup", "-")):
            subprocess.run(["python3", "-I", str(REPO / "lib/netdrive.py"), "save", str(self.root / "config/spark-shell/netdrives"), a, "--user=ada", "--login=" + l], check=True, capture_output=True)

    def test_storage_is_the_system_disk_then_a_row_a_disk_and_drive_then_the_network_drives(self):
        self.storage_here()
        rows = self.rows("storage")
        self.assertEqual([(r["text"], r.get("group"), r.get("columns")) for r in rows], [
            ("system disk", None, ["190.7 gb free of 476.8 gb"]), ("ATA WDC WD10", None, ["931.5 gb"]),
            ("photos", "ATA ST2000", ["12.4 gb free"]), ("sdd2", "ATA ST2000", ["838.2 gb"]),   # partitions apart where a disk has two
            ("SAFE", None, ["12.4 gb free"]), ("STICK", None, ["12.4 gb free"]),
            ("media", "network drives", ["not connected"]), ("backup", "network drives", ["not connected"]),   # by the share alone
            ("connect to server", "network drives", [])])
        disk, safe, stick, media = rows[0], rows[4], rows[5], rows[6]
        self.assertEqual(disk["children"], "spark-shell://system/rows/space")
        # an unlocked encrypted volume: lock is among its actions, never a row of its own beside unlock
        self.assertEqual([m["name"] for m in safe["more"]], ["storage_lock", "storage_eject"])
        self.assertFalse([r for r in rows if r["text"].startswith(("lock ", "unlock "))], rows)
        self.assertEqual([m["name"] for m in stick["more"]], ["storage_eject"], "eject is a drive's one action")
        self.assertEqual(stick["sign"], "dot")
        self.assertEqual([(m["name"], m.get("said")) for m in media["more"]], [("storage_view", "view")])
        self.assertTrue(media["more"][0]["children"].startswith("spark-shell://storage/rows/drive/"))
        self.assertNotIn("page", media)

    def test_an_unlocked_volume_with_no_file_system_inside_keeps_its_row_lock_and_eject(self):
        """Unlocked, but nothing listed inside it (no file system yet): no row takes its lock, so its own row stays,
        lock and eject its actions; the drive never vanishes (v0.238 said "lock sdc1")."""
        import json
        self.storage_here()
        blk = json.loads((self.root / "lsblk.json").read_text())
        inner = next(d for d in blk["blockdevices"] if d["name"] == "/dev/sdc")["children"][0]["children"][0]
        inner.update(fstype=None, label=None, mountpoints=[None], uuid=None)
        (self.root / "lsblk.json").write_text(json.dumps(blk))
        rows = self.rows("storage")
        self.assertEqual([r["text"] for r in rows if r.get("group") is None], ["system disk", "ATA WDC WD10", "sdc1", "STICK"])
        safe = next(r for r in rows if r["text"] == "sdc1")
        self.assertEqual([(m["name"], m["said"]) for m in safe["more"]], [("storage_lock", "lock"), ("storage_eject", "eject")], safe)
        self.assertTrue(safe["more"][0]["arguments"]["name"].startswith("fs:"))
        self.assertIsNone(safe.get("tool"))

    def test_a_network_drive_s_page_is_its_address_user_connect_at_login_and_forget(self):
        self.storage_here()
        uri = next(r for r in self.rows("storage") if r["text"] == "media")["more"][0]["children"]
        rows = self.rows("storage", uri)
        self.assertEqual([(r["text"], r.get("columns"), (r.get("switch") or {}).get("on")) for r in rows], [
            ("address", ["smb://nas.local/media"], None), ("user", ["ada"], None), ("connect at login", [], True), ("forget", [], None)])
        done, calls = self.walk("storage", "", uri=uri)
        self.assertEqual(done, ["storage:drive:login"])
        self.assertEqual([(c[0], c[1]) for c in calls], [("storage_login", {"address": "smb://nas.local/media", "state": "off"})])
        self.assertNotIn("login", (self.root / "config/spark-shell/netdrives").read_text().split("smb://nas.local/media")[1].splitlines()[0])

    def test_two_drives_of_one_share_name_are_told_apart_by_their_host(self):
        """A drive is named by its share alone; where two saved drives have the same share name, the host tells them
        apart, as partitions are. One not connected says so, with no dot."""
        import subprocess
        self.storage_here()
        subprocess.run(["python3", "-I", str(REPO / "lib/netdrive.py"), "save", str(self.root / "config/spark-shell/netdrives"), "smb://backup.local/media", "--user=ada", "--login=-"], check=True, capture_output=True)
        rows = [r for r in self.rows("storage") if r.get("group") == "network drives"]
        self.assertEqual([(r["text"], r.get("sign"), r.get("columns")) for r in rows], [
            ("media on nas.local", "blank", ["not connected"]), ("backup", "blank", ["not connected"]),
            ("media on backup.local", "blank", ["not connected"]), ("connect to server", "blank", [])])

    def test_updates_says_how_old_up_to_date_is_past_a_day_since_the_last_fetch(self):
        """Up to date is known as of the clone's last fetch that worked (update's stamp, else git's FETCH_HEAD where it
        holds lines): within a day it says so, past a day with its age in the firewall's words ("up to date, 3 days
        ago"); a fetch that failed leaves the age as it was. A clone of one release, here."""
        import subprocess
        import time
        clone = self.root / "clone"
        clone.mkdir()
        git = lambda *a: subprocess.run(["git", "-C", str(clone), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "one")
        git("tag", "v0.1")
        fetched = clone / ".git/FETCH_HEAD"
        fetched.write_text("0000000000000000000000000000000000000000\t\ttag 'v0.1' of origin\n")
        state = self.root / "fetch-state"
        said = lambda: subprocess.run(["sh", "-c", "STATE_DIR=%s; . src/dialog.sh; . src/system.sh\n" % state +
                                       "tl() { _f=$1; shift; printf \"$_f\" \"$@\"; }\n"
                                       "tln() { if [ \"$1\" = 1 ]; then printf \"$2\" \"$1\"; else printf \"$3\" \"$1\"; fi; }\n"
                                       "panel_version() { echo 0.1; }\nsystem_updates_state"],
                                      cwd=str(REPO), env=dict(self.env, REPO=str(clone)), capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(said(), "up to date")
        os.utime(fetched, (time.time() - 3 * 86400 - 60,) * 2)
        self.assertEqual(said(), "up to date, 3 days ago")
        os.utime(fetched, (time.time() - 86400 - 60,) * 2)
        self.assertEqual(said(), "up to date, 1 day ago")
        # a fetch that worked keeps its time; one that failed empties FETCH_HEAD and keeps nothing: the age stays
        subprocess.run(["sh", "-c", "STATE_DIR=%s; . src/dialog.sh; release_fetch_kept" % state], cwd=str(REPO), check=True)
        (state / "release.fetched").write_text("%d\n" % (time.time() - 5 * 86400 - 60))
        git("remote", "add", "origin", str(self.root / "gone"))
        subprocess.run(["git", "-C", str(clone), "fetch", "-q", "origin"], capture_output=True)
        self.assertEqual(fetched.stat().st_size, 0, "git empties FETCH_HEAD before it connects")
        self.assertEqual(said(), "up to date, 5 days ago")

    # --- accounts
    def accounts_here(self):
        """A fake world of three accounts: getent, id and pgrep read files of this home, and sudo is a stub that never
        runs anything: for the helper's role, enable and disable it edits those files, as the helper would, and logs
        every other step. Nothing of this machine's accounts is read or changed. The person running is ada."""
        import getpass
        me = getpass.getuser()
        homes = str(self.root / "homes")
        (self.root / "passwd").write_text("%s:x:1000:1000:Ada Lovelace,,,:%s/%s:/bin/bash\ngrace:x:1001:1001:Grace Hopper:%s/grace:/bin/bash\n"
                                          "linus:x:1002:1002::%s/linus:/usr/sbin/nologin\n" % (me, homes, me, homes, homes))
        (self.root / "group").write_text("%s:x:1000:\ngrace:x:1001:\nlinus:x:1002:\nfamily:x:1003:%s,grace\nwheel:x:10:%s\n" % (me, me, me))
        b = self.root / "bin"
        stubs = {
            "getent": 'case $1 in passwd) cat "$HOME/passwd" ;; group) cat "$HOME/group" ;; *) exit 2 ;; esac',
            "id": '[ "$1" = -nG ] || exec /usr/bin/id "$@"\nawk -F: -v n="$2" \'$1 == n { g = $1 } { split($4, m, ","); for (i in m) if (m[i] == n) g = g " " $1 } END { print g }\' "$HOME/group"',
            "pgrep": '[ "$2" = "%s" ]' % me,
            "sudo": 'echo "$*" >> "$HOME/sudo.log"\nwhile [ "${1#-}" != "$1" ]; do [ "$1" != -p ] || shift; shift; done\nshift\ncat > /dev/null\n'
                    'case $1 in\n  check) exit 0 ;;\n'
                    '  role) if [ "$3" = admin ]; then sed -i.b "s/^wheel:x:10:\\(.*\\)$/wheel:x:10:\\1,$2/" "$HOME/group"; else sed -i.b "/^wheel:/s/,$2//" "$HOME/group"; fi ;;\n'
                    '  disable) sed -i.b "/^$2:/s#:/bin/bash\\$#:/usr/sbin/nologin#" "$HOME/passwd" ;;\n'
                    '  enable) sed -i.b "/^$2:/s#:/usr/sbin/nologin\\$#:/bin/bash#" "$HOME/passwd" ;;\n'
                    # the helper's list of the accounts that run downloaded programs, root's (here the home's) and 0644
                    '  downloads) l="$SPARK_SHELL_ROOT/var/lib/spark-shell-accounts"; mkdir -p "$l"; chmod 0755 "$l"; touch "$l/downloads"\n'
                    '    { grep -v "^$2:" "$l/downloads"; [ "$3" != on ] || echo "$2:$(awk -F: -v n="$2" \'$1 == n { print $3 }\' "$HOME/passwd")"; } > "$l/new"; mv "$l/new" "$l/downloads"; chmod 0644 "$l/downloads" ;;\n'
                    'esac\necho "accounts: done"'}
        for name, text in stubs.items():
            (b / name).write_text("#!/bin/sh\n" + text + "\n")
            (b / name).chmod(0o755)
        helper = self.root / "native/usr/local/lib/spark-shell/accounts"
        helper.parent.mkdir(parents=True, exist_ok=True)
        helper.write_text("#!/bin/sh\nexit 1\n")
        helper.chmod(0o755)
        return me


    def test_accounts_is_the_users_first_then_your_account_and_groups(self):
        me = self.accounts_here()
        self.config("")
        with Provider(["sh", str(REPO / "spark-shell"), "provide", "accounts"], self.env) as p:
            rows = p.rows("accounts")
        users = sorted([("grace", "", ["standard"]), (me, "", ["administrator, logged in"]), ("linus", "", ["standard, disabled"])])   # by name
        self.assertEqual([(r["text"], r.get("group"), r.get("columns")) for r in rows], users + [
            ("add a user", "", []), ("ai access", "your account", []), ("change password", "your account", []),
            ("family", "groups", ["%s, grace" % me]), ("add a group", "groups", [])])
        grace = next(r for r in rows if r["text"] == "grace")
        self.assertEqual((grace["sign"], grace.get("tool"), grace.get("more"), grace.get("page")), ("opens", None, [], None))
        self.assertTrue(grace["children"].startswith("spark-shell://accounts/rows/user/"))
        self.assertEqual([v["shown"] for v in rows[4]["step"]["values"]], ["off", "read only", "acts after you approve"])
        self.assertEqual(walk_controls_ids(self, Provider, self.env), ["accounts:ai"])

    def test_a_user_s_page_walks_its_account_type_and_log_in_your_own_is_facts(self):
        me = self.accounts_here()
        self.config("")
        with Provider(["sh", str(REPO / "spark-shell"), "provide", "accounts"], self.env) as p:
            rows = {r["text"]: r for r in p.rows("accounts")}
            read = lambda uri: json.loads(p.ask("resources/read", {"uri": uri})["result"]["contents"][0]["text"])["rows"]
            page = lambda: read(rows["grace"]["children"])
            self.assertEqual([(r["text"], r.get("columns"), r.get("row_kind")) for r in page()], [
                ("name", ["grace"], "fact"), ("full name", ["Grace Hopper"], "fact"), ("account type", [], "choice"), ("log in", [], "switch"),
                ("run downloaded programs", [], "switch"), ("set password", [], "does"), ("groups", ["grace, family"], "fact"), ("remove", [], "does")])
            remove = page()[-1]
            self.assertEqual((remove["tool"], remove["more"]), ({"name": "accounts_remove", "arguments": {"name": "grace", "home": "keep"}, "ask": []}, []))
            # one remove: the dialog asks before it runs (destructive), keep working lit first, so Enter alone removes
            # nothing (component/dialog/tests/removal.rs); its two answers do what they say
            spec = next(t for t in p.ask("tools/list")["result"]["tools"] if t["name"] == "accounts_remove")
            self.assertTrue(spec["annotations"]["destructiveHint"])
            self.assertNotIn("remove grace", (self.root / "sudo.log").read_text() if (self.root / "sudo.log").exists() else "")
            for home in ("delete", "keep"):
                p.call("accounts_remove", name="linus", home=home)
                self.assertIn("remove linus %s" % home, (self.root / "sudo.log").read_text())
            from mcp_client import walk_controls
            done = walk_controls(self, p, "accounts", page=page)
            self.assertEqual(done, ["accounts:user:grace:type", "accounts:user:grace:login", "accounts:user:grace:downloads"])
            # an administrator's own page: its one control is the switch, after account type
            own = [(r["text"], r.get("row_kind")) for r in read(rows[me]["children"])]
            self.assertEqual(own, [("name", "fact"), ("full name", "fact"), ("account type", "fact"), ("run downloaded programs", "switch"), ("groups", "fact")])
            mine = lambda: read(rows[me]["children"])
            self.assertEqual(walk_controls(self, p, "accounts", page=mine), ["accounts:user:%s:downloads" % me])
        said = (self.root / "sudo.log").read_text()
        self.assertIn("role grace admin", said)
        self.assertIn("disable grace", said)
        self.assertIn("downloads grace on", said)
        self.assertIn("downloads %s on" % me, said)

    def test_run_downloaded_programs_is_off_on_every_install_and_root_s_list_alone_turns_it_on(self):
        """The switch (the security reviewer's terms A): off with no list, on only for a name in root's list, never
        from a list anybody can write or a link; a standard account's own page shows it as a fact, and no tool of a
        standard account's own turns it on: the helper runs for administrators alone (sudo's rule)."""
        me = self.accounts_here()
        self.config("")
        lst = self.root / "native/var/lib/spark-shell-accounts"
        with Provider(["sh", str(REPO / "spark-shell"), "provide", "accounts"], self.env) as p:
            rows = {r["text"]: r for r in p.rows("accounts")}
            switch = lambda who: next(r for r in json.loads(p.ask("resources/read", {"uri": rows[who]["children"]})["result"]["contents"][0]["text"])["rows"]
                                      if r["text"] == "run downloaded programs")
            self.assertFalse(switch("grace")["switch"]["on"])   # no list: off
            lst.mkdir(parents=True)
            (lst / "downloads").write_text("grace:1001\nlinus:1007\n")
            os.chmod(lst, 0o755)
            os.chmod(lst / "downloads", 0o644)
            self.assertTrue(switch("grace")["switch"]["on"])
            # linus's line names another number: a linus removed outside home and made again starts off
            self.assertFalse(switch("linus")["switch"]["on"])
            for mode in (0o666, 0o664):   # a list others may write is no list
                os.chmod(lst / "downloads", mode)
                self.assertFalse(switch("grace")["switch"]["on"], oct(mode))
            os.chmod(lst / "downloads", 0o644)
            os.chmod(lst, 0o777)
            self.assertFalse(switch("grace")["switch"]["on"])
            os.chmod(lst, 0o755)
            (lst / "downloads").rename(lst / "real")
            (lst / "downloads").symlink_to(lst / "real")
            self.assertFalse(switch("grace")["switch"]["on"])
        # turning it on or off is a person's step: a model's call, with no local grant, is refused and changes nothing
        with Provider(["sh", str(REPO / "spark-shell"), "provide", "accounts"], self.env) as p:
            import mcp_client
            mcp_client.PROTECTED.discard("accounts_downloads")   # no local grant: the call as a model's channel sends it
            try:
                refused = p.ask("tools/call", {"name": "accounts_downloads", "arguments": {"name": "linus", "to": "on"}})
            finally:
                mcp_client.PROTECTED.add("accounts_downloads")
            self.assertTrue("error" in refused or refused.get("result", {}).get("isError"), refused)
        self.assertNotIn("downloads linus", (self.root / "sudo.log").read_text() if (self.root / "sudo.log").exists() else "")
        # a standard account's own page: the fact, its value the catalog's on or off; nothing to set
        (self.root / "group").write_text((self.root / "group").read_text().replace("wheel:x:10:%s" % me, "wheel:x:10:"))
        with Provider(["sh", str(REPO / "spark-shell"), "provide", "accounts"], self.env) as p:
            rows = {r["text"]: r for r in p.rows("accounts")}
            own = json.loads(p.ask("resources/read", {"uri": rows[me]["children"]})["result"]["contents"][0]["text"])["rows"]
            fact = next(r for r in own if r["text"] == "run downloaded programs")
            self.assertEqual((fact["row_kind"], fact["columns"], fact.get("switch")), ("fact", ["off"], None))
            self.assertEqual([r["text"] for r in own][:4], ["name", "full name", "account type", "run downloaded programs"])

    def test_where_sudo_asks_the_account_type_pick_asks_the_password_and_changes_with_it(self):
        """sudo that asks for a password (no NOPASSWD rule): the account type pick carries the password request, as
        log in, set password and remove do; with the password the role changes, without it nothing does."""
        me = self.accounts_here()
        sudo = self.root / "bin/sudo"
        kept = sudo.read_text()
        # -n: sudo would have to ask, so it refuses; -S: the first line in is the password, s3cret or a refusal
        sudo.write_text(kept.replace('echo "$*" >> "$HOME/sudo.log"\n',
                                     'echo "$*" >> "$HOME/sudo.log"\ncase " $* " in *" -n "*) exit 1 ;; esac\n'
                                     'IFS= read -r pw; [ "$pw" = s3cret ] || { echo "Sorry, try again." >&2; exit 1; }\n', 1))
        self.config("")
        with Provider(["sh", str(REPO / "spark-shell"), "provide", "accounts"], self.env) as p:
            rows = {r["text"]: r for r in p.rows("accounts")}
            page = json.loads(p.ask("resources/read", {"uri": rows["grace"]["children"]})["result"]["contents"][0]["text"])["rows"]
            kind = {r["text"]: r for r in page}
            self.assertEqual(kind["account type"]["step"]["set"]["ask"], ["password"])
            self.assertEqual(kind["log in"]["switch"]["turn_off"]["ask"], ["password"])
            self.assertEqual(kind["run downloaded programs"]["switch"]["turn_on"]["ask"], ["password"])
            self.assertEqual(kind["remove"]["tool"]["ask"], ["password"])
            bare = p.call("accounts_role", name="grace", role="admin")
            self.assertTrue(bare["isError"], bare)
            self.assertNotIn("grace", (self.root / "group").read_text().split("wheel:x:10:")[1])
            done = p.call("accounts_role", name="grace", role="admin", password="s3cret")
            self.assertFalse(done["isError"], done)
            self.assertIn("grace", (self.root / "group").read_text().split("wheel:x:10:")[1])

    def config(self, text):
        (self.root / "config/spark-shell/config").write_text("DESKTOP=sway\n" + text)


def walk_controls_ids(test, provider, env):   # the accounts page walked as home walks it: ai access, its one control
    from mcp_client import walk_controls
    with provider(["sh", str(REPO / "spark-shell"), "provide", "accounts"], env) as p:
        return walk_controls(test, p, "accounts")


def load_tests(loader, tests, pattern):   # group four's cases alone: the pages Pages walks run in home_controls_test
    return unittest.TestSuite(System(n) for n in System.__dict__ if n.startswith("test_"))


if __name__ == "__main__":
    unittest.main()

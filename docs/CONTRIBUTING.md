# Contributing to spark-shell

The dialog, bar and winpad share the Rust library in `component/theme`.
It defines native palette colors, terminal slots and icon sets.
The shell reads the palette files in `gallery/theme`, manages saved looks
and applies them through `spark-shell theme`. From `component/theme`,
`cargo test --locked` compares every shipped palette with the shell.

    git config core.hooksPath .githooks
    sh test/gate.sh

The pre-push hook runs `sh test/gate.sh --push`, the lint job's checks,
in about a minute. The one full test of a commit is CI's. Before a
release `sh test/prove.sh --box` runs the 12 checks CI does not run in
full. To look into a failure, `sh test/gate.sh` runs every check CI
runs, on this machine. `sh test/prove.sh` adds
the suite as CI's containers run it and the desktop's proofs, each in
a home of its own with sudo refused. `sh test/lane.sh` names the jobs
CI runs for a change. The suite,
`sh test/shell_test.sh`, runs in a throwaway HOME and never touches
yours. Report a problem at
https://github.com/forgewright-ai/sks/issues.

## Send a change from a fork

You need Linux, git, Python 3 and shellcheck. A change to a program in
`component/` needs Rust too, and GitHub builds it as well.

1. Pick an issue, or open one that says what you want to change.
2. Press Fork on https://github.com/forgewright-ai/sks.
3. Clone your fork, turn the hooks on and make a branch. Use your GitHub
   name for YOU:

   ```sh
   git clone https://github.com/YOU/sks.git
   cd sks
   git config core.hooksPath .githooks
   git switch -c my-change
   ```

4. Make the change, then run `sh test/gate.sh --push`. It takes about a
   minute and does not touch your desktop.
5. Commit, then run `git push -u origin my-change`.
6. Open the pull request from the link that the push prints. Its text is
   three lines: what, test, run. The maintainer starts GitHub's full test
   for a first change, and approves the pull request.

An AI agent can help. `AGENTS.md` holds its rules, and GitHub Copilot
reads that file in VS Code and in its command line. In another editor,
ask it to read `AGENTS.md` first. Read every line it changed, and run
the commands yourself: the change is yours.

## Measurements and proofs

The release checks remain `test/gate.sh` and `test/prove.sh`. For manual
measurements, `python3 test/provider_measure.py PATH/TO/spark-shell`
reports startup, discovery and idle process costs. Use the same script
for both revisions on an idle machine. `test/planner_measure.py` compares
synthetic proposals through a local model without executing them.
`python3 test/audio_native_proof.py` checks real PipeWire operations in a
private runtime on Linux with WirePlumber 0.5; hardware discovery is off.
Its optional `--spark PATH` executes and undoes a compound request using
the configured local model. History and memory are disabled for the proof.
`python3 test/network_native_proof.py` checks NetworkManager in a private
network namespace with a dummy interface. It requires bwrap and accepts
`--native-root PATH` for extracted native packages, without installing them.
The full proof runner runs these checks when their dependencies are present.
`test/desktop_measure.py` measures an isolated headless desktop with explicit
component binaries: installation with dependencies already present, sampled
CPU, RSS, process counts and section request latency. It uses the existing
desktop proof's namespace fence and does not change the running desktop.

### Voice

Every word a person reads follows this rule. English is plain ASCII.
Spanish and Portuguese use their own letters and accents.

1. One fact a line, present tense. Software is not a person.
2. Lowercase. A question, a name and a key take a capital. Labels and
   values stay lowercase, key names, bluetooth and wi-fi included; a key
   drawn as a key and a shortcut to press keep the key's spelling.
3. No final period outside docs.
4. No semicolons.
5. Cause, then " -- fix" if you can act. Cuts drop the fix, never the
   cause. In home the fix is a key or row, not a command.
6. Unknown word: the usage line. Known word: its values, from one table.
7. Fit the budget. Drop whole words, never abbreviate.
8. What happened, not how. Keep any doubt.
9. Never turn unknown into yes or no.
10. One term per concept. Bans bind new text, not literals.
11. A terminal command comes last, in full: "-- run spark-shell check".
12. Press keys, select items, type text, turn on or off.
13. Digits. Counts by msgid_plural with %d, never "(s)".
14. Loss, sudo and administrator prompts keep the whole consequence.
15. Never translate an argument or use it as a format. Code never
    branches on words.
16. Cover the hint. If nothing is lost, delete it.
17. Check the claim against the code.

Spanish says tu, Portuguese says voce. Screen readers and AI tools
follow the same rule.

Budgets in characters (provisional): status row or hint 53, key bar
sentence 27, row name 18, row value 22, key bar word 7, card title 22,
card body 50, terminal line 56, help description 40.

Never say: please, sorry, successfully, simply, just, easily, our, we,
its own, of yours, so that, wear, the look, lit, hand back, let go,
sign-in, launch. Nor a success in view, progress or the typed command.

Glossary: login screen, log in, log out, lock screen, idle screen,
screen saver, home (not dialog or panel), settings, apps, folder,
delete, remove, move to trash, forget, open (not launch), close,
update, computer, system (the OS), device (hardware), you, users
(accounts), select, press, turn on or off, selected (not lit),
minimized windows (not pad).

`python3 -I test/voice_check.py` checks rules 2 to 7, 10 and 13 and
the letters. `test/voice.known` lists the messages that break them
today; a new or changed message passes, and the list only shrinks.
`test/voice.allow` holds the names and keys that take a capital,
`test/voice.never` every form of each word never said, checked in
README.md, docs/, the help and what template/ prints too.

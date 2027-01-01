// A provider rests once home has read it, and a use starts it again: real processes, each a small shell script that
// writes down what it is asked.
mod common;
use common::*;
use ratatui::crossterm::event::KeyCode;
use serde_json::json;
use spark_dialog::app::{App, Item, View, READ_AT_ONCE};
use spark_dialog::mcp::{Incoming, Server};
use std::path::PathBuf;
use std::sync::mpsc::Receiver;
use std::time::{Duration, Instant};

/// It says what it is asked in DIR/LABEL, holds DIR/LABEL.on while it runs, and answers initialize with the version in
/// DIR/version. Where DIR/broken is, it ends at once; DIR/slow holds how long its start takes.
const STUB: &str = r#"
d=$1 l=$2; say() { echo "$1" >> "$d/$l"; }
say start; [ ! -e "$d/broken" ] || exit 1
[ ! -e "$d/slow" ] || sleep "$(cat "$d/slow")"
: > "$d/$l.on"; say "on $(ls "$d" | grep -c '\.on$')"
while IFS= read -r m; do
    id=${m#*'"id":'}; id=${id%%,*}; r=
    case $m in
        *'"method":"initialize"'*) r='"protocolVersion":"2025-06-18","capabilities":{},"serverInfo":{"name":"'$l'","title":"","version":"'$(cat "$d/version")'"}' ;;
        *'"method":"notifications/initialized"'*) echo '{"jsonrpc":"2.0","id":"roots","method":"roots/list"}' ;;
        *'"id":"roots"'*) say roots ;;
        *'"method":"tools/list"'*) r='"tools":[{"name":"'$l'_go","title":"go","inputSchema":{"type":"object"},"annotations":{"destructiveHint":false}}]' ;;
        *'"method":"resources/read"'*) say read; r='"contents":[{"uri":"x","text":"{\"title\":\"'$l'\",\"rows\":[{\"id\":\"'$l':go\",\"text\":\"go '$l'\",\"tool\":{\"name\":\"'$l'_go\",\"arguments\":{}}},{\"id\":\"'$l':light\",\"text\":\"light '$l'\",\"row_kind\":\"switch\",\"switch\":{\"on\":false,\"turn_on\":{\"name\":\"'$l'_go\",\"arguments\":{}},\"turn_off\":{\"name\":\"'$l'_go\",\"arguments\":{}}}}]}"}]' ;;
        *'"method":"tools/call"'*) say call; r='"content":[{"type":"text","text":"went"}],"structuredContent":{"receipt":"went"}' ;;
        *'"method":"resources/'*) say subscribe; r=' ' ;;
    esac
    [ -z "$r" ] || printf '{"jsonrpc":"2.0","id":%s,"result":{%s}}\n' "$id" "$r"
done
rm "$d/$l.on"; say end
"#;

struct Home {
    a: App,
    rx: Receiver<Incoming>,
    dir: PathBuf,
}

impl Home {
    fn open(name: &str, labels: &[&str]) -> Home {
        let dir = std::env::temp_dir().join(format!("spark-dialog-rest-{}-{}", name, std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(dir.join("version"), "1").unwrap();
        let (mut a, rx, tx) = app_with(labels);
        for (i, l) in labels.iter().enumerate() {
            let argv: Vec<String> = ["/bin/sh", "-c", STUB, "stub", dir.to_str().unwrap(), l].map(String::from).into();
            a.servers.push(Server::resting(i, l, &argv, tx.clone(), None).unwrap());
        }
        a.start();
        let mut h = Home { a, rx, dir };
        h.until(|a| a.home_ready());
        h
    }

    fn until(&mut self, done: impl Fn(&App) -> bool) {
        assert!(pump(&mut self.a, &self.rx, done), "{:?}", self.a.reply);
    }

    fn said(&self, label: &str) -> Vec<String> {
        std::fs::read_to_string(self.dir.join(label))
            .unwrap_or_default()
            .lines()
            .map(String::from)
            .collect()
    }

    fn count(&self, label: &str, what: &str) -> usize {
        self.said(label).iter().filter(|l| *l == what).count()
    }

    /// The row's step run from what home keeps, as Enter on a found row does.
    fn go(&mut self, p: usize) {
        self.enter("go", p);
    }

    fn enter(&mut self, word: &str, p: usize) {
        self.a.view = View::Home;
        self.a.in_list = false;
        while !self.a.input.is_empty() {
            press(&mut self.a, KeyCode::Backspace);
        }
        for c in format!("{word} {}", self.a.providers[p].label).chars() {
            press(&mut self.a, KeyCode::Char(c));
        }
        let n = self
            .a
            .picks()
            .iter()
            .position(|i| matches!(i, Item::Row(q, _) if *q == p))
            .expect("the row of a section at rest is found");
        self.a.light(n);
        self.a.in_list = true;
        press(&mut self.a, KeyCode::Enter);
    }

    /// Home closes at once, as Esc there does: what it says was not done, once every provider has ended.
    fn leave(&mut self) -> Vec<(String, String)> {
        let rx = &self.rx;
        let not_done = self.a.leave(|wait| rx.recv_timeout(wait).ok());
        for s in self.a.servers.iter_mut() {
            s.close_stdin();
        }
        let late = Instant::now() + Duration::from_secs(5);
        while std::fs::read_dir(&self.dir)
            .unwrap()
            .flatten()
            .any(|f| f.path().extension().is_some_and(|e| e == "on"))
        {
            assert!(Instant::now() < late, "a provider outlives home");
            std::thread::sleep(Duration::from_millis(10));
        }
        not_done
    }

    fn reply(&self) -> String {
        self.a.reply.as_ref().map(|r| r.text.clone()).unwrap_or_default()
    }
}

impl Drop for Home {
    fn drop(&mut self) {
        for s in self.a.servers.iter_mut() {
            s.close_stdin();
        }
        let _ = std::fs::remove_dir_all(&self.dir);
    }
}

#[test]
fn sections_read_a_few_at_a_time_then_rest_with_their_rows_kept() {
    let labels = [
        "clock", "theme", "mouse", "media", "bar", "power", "notes", "storage", "about", "wifi", "keyboard", "printers",
    ];
    let mut h = Home::open("few", &labels);
    h.until(|a| a.servers.iter().filter(|s| !s.resting_now()).count() == 1);
    for (i, l) in labels.iter().enumerate() {
        assert_eq!((h.count(l, "start"), h.count(l, "read")), (1, 1), "{l}: started and read once");
        assert!(
            h.said(l).iter().position(|w| w == "roots") < h.said(l).iter().position(|w| w == "read"),
            "{l}: it reads with the roots"
        );
        // one that ends may still be on its way out as the next starts
        let most = h.said(l).iter().find_map(|w| w.strip_prefix("on ")?.parse::<usize>().ok()).unwrap();
        assert!(most <= 2 * READ_AT_ONCE, "{l}: {most} at once");
        let p = &h.a.providers[i];
        assert!(
            p.ready && p.dead.is_none() && p.rows.rows.len() == 2 && p.tools.len() == 1,
            "{l}: kept, and not stopped"
        );
        // its rows name the session of the process that listed them
        assert_eq!(h.a.servers[i].resting_now(), *l != "wifi", "{l}");
    }
}

#[test]
fn a_page_opened_or_a_step_run_starts_its_section_again_and_it_stays() {
    let mut h = Home::open("again", &["clock", "mouse"]);
    h.until(|a| a.servers.iter().all(|s| s.resting_now()));
    h.a.view = View::Section(0);
    h.until(|a| a.servers[0].start() == 2 && a.servers[0].pending.is_empty());
    h.go(1);
    h.until(|a| a.running.is_none());
    assert_eq!(h.reply(), "", "no refusal");
    assert_eq!((h.count("mouse", "start"), h.count("mouse", "call")), (2, 1), "sent once, to the new process");
    h.a.view = View::Home;
    for _ in 0..3 {
        h.a.tick(Instant::now());
    }
    assert!(h.a.servers.iter().all(|s| !s.resting_now()), "one that was used keeps what its undo needs");
}

#[test]
fn a_late_word_of_the_process_before_is_not_the_new_ones() {
    let mut h = Home::open("late", &["mouse"]);
    h.until(|a| a.servers[0].resting_now());
    h.go(0);
    h.until(|a| a.servers[0].start() == 2);
    let id = h.a.running.as_ref().expect("the step runs").1;
    let old = |m| Incoming::Of(1, Box::new(m));
    assert!(!h.a.incoming(old(Incoming::Msg(
        0,
        json!({"jsonrpc": "2.0", "id": id, "error": {"code": 1, "message": "old"}})
    ))));
    assert!(!h.a.incoming(old(Incoming::Gone(0, "it ended".into()))));
    assert!(h.a.running.is_some() && h.a.providers[0].dead.is_none());
    h.until(|a| a.running.is_none());
    assert_eq!(
        (h.reply(), h.count("mouse", "call")),
        (String::new(), 1),
        "answered by the new one, with no refusal"
    );
}

#[test]
fn another_release_is_asked_nothing_and_the_step_says_it_was_not_done() {
    let mut h = Home::open("updated", &["mouse"]);
    h.until(|a| a.servers[0].resting_now());
    std::fs::write(h.dir.join("version"), "2").unwrap();
    for starts in [2, 3] {
        h.go(0);
        h.until(|a| a.running.is_none());
        assert!(h.reply().contains("sks was updated"), "{}", h.reply());
        assert_eq!((h.count("mouse", "start"), h.count("mouse", "call")), (starts, 0));
        assert!(h.a.providers[0].dead.is_none() && h.a.providers[0].rows.rows.len() == 2, "it did not stop");
    }
}

#[test]
fn a_step_whose_section_does_not_start_was_not_done() {
    let mut h = Home::open("broken", &["mouse"]);
    h.until(|a| a.servers[0].resting_now());
    std::fs::write(h.dir.join("broken"), "").unwrap();
    h.go(0);
    h.until(|a| a.running.is_none());
    h.until(|a| a.providers[0].dead.is_some());
    assert!(!h.reply().contains("may or may not"), "it was never sent: {}", h.reply());
}

#[test]
fn a_step_or_a_switch_goes_out_when_home_closes_while_its_section_starts() {
    let mut h = Home::open("leave", &["clock", "mouse"]);
    h.until(|a| a.servers.iter().all(|s| s.resting_now()));
    std::fs::write(h.dir.join("slow"), "0.5").unwrap();
    h.go(0);
    h.enter("light", 0); // the same section: its answer to the step must still have a reader
    h.enter("light", 1); // waits behind the first switch
    assert_eq!(h.count("clock", "call"), 0, "still starting");
    assert_eq!(h.leave(), [], "nothing was refused");
    assert_eq!((h.count("clock", "call"), h.count("mouse", "call")), (2, 1), "each once");
}

#[test]
fn what_could_not_be_sent_as_home_closes_is_said() {
    for (why, word, file, text) in [
        ("stopped", "go", "broken", ""),
        ("stopped", "light", "broken", ""),
        ("updated", "go", "version", "2"),
    ] {
        let mut h = Home::open("unsaid", &["mouse"]);
        h.until(|a| a.servers[0].resting_now());
        std::fs::write(h.dir.join(file), text).unwrap();
        h.enter(word, 0);
        let not_done = h.leave();
        assert_eq!(not_done.len(), 1, "{word} {file}");
        assert!(not_done[0].0 == "go" && not_done[0].1.contains(why), "{not_done:?}");
        assert_eq!(h.count("mouse", "call"), 0);
    }
}

#[test]
fn the_time_of_a_request_is_counted_from_when_it_is_sent() {
    let mut h = Home::open("limit", &["mouse"]);
    h.until(|a| a.servers[0].resting_now());
    h.a.view = View::Section(0);
    h.a.tick(Instant::now());
    h.a.tick(Instant::now() + Duration::from_secs(6));
    h.until(|a| a.servers[0].pending.is_empty());
    assert_eq!(h.count("mouse", "subscribe"), 1, "the open page follows changes after a start of 6 s");
}

//! An input acts only on what the last frame showed: every input against every change of the row it is on, by the code
//! main.rs runs for a press, a slide and a release, with a provider that records what it is asked.
use super::{pressed, release, slide, Press};
use common::*;
use ratatui::crossterm::event::{KeyCode, KeyEvent, KeyEventKind, KeyModifiers};
use serde_json::{json, Value};
use spark_dialog::app::{App, Config, HintKey, Mode, Provider, View};
use spark_dialog::mcp::Incoming;
use spark_dialog::model;
use spark_dialog::scene::{self, Scene, Target};
use std::sync::mpsc::Receiver;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

#[path = "../tests/common.rs"]
mod common;

/// The page of a provider that says its rows and records the calls it gets.
struct Page {
    a: App,
    rx: Receiver<Incoming>,
    rows: Arc<Mutex<Value>>,
    calls: Receiver<Value>,
    /// The jobs of the start itself, no input's.
    begun: usize,
}

fn said(rows: &[Value]) -> Value {
    json!({"title": "output", "rows": rows})
}

impl Page {
    fn new(rows: &[Value]) -> Self {
        let (mut a, rx, tx) = app_with(&["output"]);
        let (heard, calls) = std::sync::mpsc::channel();
        let shared = Arc::new(Mutex::new(said(rows)));
        let now = shared.clone();
        let tool = |n: &str| json!({"name": n, "title": n.replace('_', " "), "inputSchema": {"type": "object"}, "annotations": {"destructiveHint": false}});
        let tools = json!([
            "output_level",
            "output_turn",
            "output_run",
            "output_more",
            "output_drop",
            "output_show",
            "display_position"
        ]
        .map(tool));
        let script: Script = Box::new(move |v, send| {
            if v["method"] == "tools/call" {
                let _ = heard.send(v["params"].clone()); // a page may be over first
            }
            if let Some(r) = ordinary("output", v, &tools, &now.lock().unwrap()) {
                send(r);
            }
        });
        a.servers.push(stub(0, "output", script, tx));
        a.start();
        assert!(pump(&mut a, &rx, |a| a.providers[0].ready && a.providers[0].tools.len() == 7));
        (a.view, a.came_from) = (View::Section(0), vec![View::Home]);
        (a.pixels, a.window_focused, a.framed) = (true, true, true);
        a.pane_fits = scene::splits(&M, 600.0);
        let begun = a.jobs.len();
        Page {
            a,
            rx,
            rows: shared,
            calls,
            begun,
        }
    }

    /// The provider says its rows changed, and the page reads them again: no frame is drawn.
    fn reread(&mut self, rows: &[Value]) {
        *self.rows.lock().unwrap() = said(rows);
        let uri = json!({"uri": "spark-shell://output/rows"});
        let note = json!({"jsonrpc": "2.0", "method": "notifications/resources/updated", "params": uri});
        self.a.incoming(Incoming::Msg(0, note));
        let want = model::rows(&said(rows).to_string()).unwrap().rows;
        assert!(pump(&mut self.a, &self.rx, |a| a.providers[0].rows.rows == want), "read again");
    }

    fn frame(&mut self) -> Scene {
        self.a.say_hint();
        frame(&mut self.a, 600.0, 834.0)
    }

    fn key(&mut self, code: KeyCode) {
        for kind in [KeyEventKind::Press, KeyEventKind::Release] {
            let k = KeyEvent::new_with_kind(code, KeyModifiers::NONE, kind);
            if !self.a.takes(&k) {
                continue;
            }
            match (self.a.cfg.keys.action(k), code) {
                (Some(action), _) => self.a.hint_key(action),
                (None, KeyCode::F(n)) => {
                    self.a.function_key(&format!("F{n}"));
                }
                (None, KeyCode::Char(c)) => self.a.text_key(c),
                _ => {}
            }
        }
    }

    /// The one call that came, and no other after it.
    fn call(&self) -> Option<Value> {
        let first = self.calls.recv_timeout(Duration::from_secs(2)).ok();
        assert!(self.calls.recv_timeout(Duration::from_millis(60)).is_err(), "one call alone");
        first.map(|v| json!([v["name"], v["arguments"]]))
    }

    /// Whether anything is under way, asked, opened or shown by an input.
    fn ran(&self) -> bool {
        let a = &self.a;
        let went = a.view != View::Section(0) || a.preview.is_some() || a.panel.is_some();
        went || a.mode != Mode::Normal || a.under_way() || !a.queue.is_empty() || a.jobs.len() > self.begun
    }
}

/// A button or a finger down at a place of the frame.
fn down(a: &App, s: &Scene, target: Target, held: Duration) -> Press {
    let h = s
        .hits
        .iter()
        .find(|h| h.target == target)
        .unwrap_or_else(|| panic!("no {target:?} among {:?}", s.hits));
    let (x0, y0) = (h.x + h.w / 2.0, h.y + h.h / 2.0);
    Press {
        key: s.lists.first().map(|l| l.at.key.clone()).unwrap_or_default(),
        x0,
        y0,
        off0: 0.0,
        most: 0.0,
        row: pressed(a, &target),
        target: Some(target),
        moved: false,
        at: Instant::now().checked_sub(held).unwrap(),
    }
}

/// The kinds of row an input is for.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Kind {
    Amount,
    Switch,
    Runs,
    Object,
    Opens,
    Map,
}

/// A row of a kind, all it does said with `to`.
fn a_row(kind: Kind, id: &str, to: &str) -> Value {
    let call = |name: &str| json!({"name": name, "arguments": {"to": to}, "said": name});
    let mut row = json!({"id": id, "text": "level", "sign": "blank"});
    let more = json!([
        {"name": "output_more", "arguments": {"to": to}, "said": "more", "key": "F7"},
        {"name": "output_show", "arguments": {"to": to}, "said": "show"}
    ]);
    match kind {
        Kind::Amount => {
            let values = ["10", "20", "40", "90"].map(|v| json!({"shown": v, "sent": v}));
            row["step"] =
                json!({"values": values, "at": 0, "set": {"name": "output_level", "arguments": {"to": to}}, "key": "value", "words": ["less", "more"]});
        }
        Kind::Switch => {
            row["switch"] = json!({"on": false, "turn_on": {"name": "output_turn", "arguments": {"to": to, "on": true}}, "turn_off": {"name": "output_turn", "arguments": {"to": to, "on": false}}});
        }
        Kind::Runs | Kind::Object => {
            (row["tool"], row["more"], row["delete"], row["key"]) = (call("output_run"), more, call("output_drop"), json!("F11"));
            row["object"] = json!(kind == Kind::Object);
        }
        Kind::Opens => {
            row["children"] = json!(format!("spark-shell://output/rows/{to}"));
            row["page"] = json!(format!("spark-shell://output/page/{to}"));
        }
        Kind::Map => {
            let screen = |name: &str, x: i32| json!({"name": name, "text": name, "x": x, "y": 0, "w": 1920, "h": 1080, "on": true, "main": x == 0, "children": format!("spark-shell://output/rows/{to}/{name}")});
            row["screens"] = json!([screen("DP-1", 0), screen("DP-2", 1920)]);
            row["move"] = json!({"name": "display_position", "arguments": {"to": to}});
        }
    }
    row
}

fn rows_of(kind: Kind) -> Vec<Value> {
    let mut spare = a_row(kind, "spare", "spare");
    spare["text"] = json!("spare");
    if kind == Kind::Map {
        spare = json!({"id": "spare", "text": "spare", "sign": "blank", "children": "spark-shell://output/rows/spare"});
    }
    vec![a_row(kind, "first", "first"), spare]
}

const CHANGES: [&str; 7] = [
    "replaced row",
    "changed value",
    "changed destination",
    "changed steps",
    "changed role",
    "removed row",
    "duplicate id",
];

/// The rows after a change of the first of them.
fn changed(kind: Kind, change: &str) -> Vec<Value> {
    let mut rows = rows_of(kind);
    let r = &mut rows[0];
    match (change, kind) {
        ("replaced row", _) => *r = a_row(kind, "other", "other"),
        ("changed destination", _) => *r = a_row(kind, "first", "elsewhere"),
        ("changed value", Kind::Amount) => r["step"]["at"] = json!(1),
        ("changed value", Kind::Switch) => r["switch"]["on"] = json!(true),
        ("changed value", Kind::Map) => r["screens"][1]["x"] = json!(-1920),
        ("changed value", Kind::Runs | Kind::Object) => r["tool"]["arguments"]["amount"] = json!(2),
        ("changed value", Kind::Opens) => r["value"] = json!("2"),
        ("changed steps", Kind::Amount) => r["step"]["values"][2]["sent"] = json!("50"),
        ("changed steps", Kind::Runs | Kind::Object) => r["more"].as_array_mut().unwrap().reverse(),
        ("changed steps", _) => r["more"] = json!([{"name": "output_more", "arguments": {}, "said": "more"}]),
        // what sets the row in place now has nothing to set, or what was its own action is one of its others
        ("changed role", Kind::Runs | Kind::Object) => {
            let own = r["tool"].take();
            r["more"].as_array_mut().unwrap().insert(0, own);
            r.as_object_mut().unwrap().remove("tool");
        }
        ("changed role", _) => r["sign"] = json!("check"),
        ("removed row", _) => {
            rows.remove(0);
        }
        ("duplicate id", _) => rows.insert(0, a_row(kind, "first", "twin")),
        _ => unreachable!("{change}"),
    }
    rows
}

/// An input: what it does before the change, and what ends it.
type Input = (&'static str, Kind, fn(&mut Page, &mut dyn FnMut(&mut Page)));

const FINGER: Duration = Duration::from_millis(700);

fn lit(p: &mut Page) {
    p.key(KeyCode::Down);
    p.frame();
}

fn held(p: &mut Page, target: Target, finger: Option<Duration>, change: &mut dyn FnMut(&mut Page)) {
    let s = p.frame();
    p.a.finger = finger.is_some();
    let press = down(&p.a, &s, target, finger.unwrap_or_default());
    change(p);
    p.frame();
    release(&mut p.a, press, None);
}

/// Every input on a row: its name, the row it is for, the input.
const INPUTS: [Input; 28] = [
    ("Right", Kind::Amount, |p, change| {
        lit(p);
        change(p);
        p.key(KeyCode::Right);
    }),
    ("a tap on an arrow", Kind::Amount, |p, change| {
        p.frame();
        change(p);
        p.a.step_at(0, true);
    }),
    ("a tap on an option", Kind::Amount, |p, change| {
        p.frame();
        change(p);
        p.a.option_at(0, 2);
    }),
    ("a press on an option let go", Kind::Amount, |p, change| {
        held(p, Target::Option(0, 2), None, change)
    }),
    ("a finger on an option let go", Kind::Amount, |p, change| {
        held(p, Target::Option(0, 2), Some(Duration::ZERO), change)
    }),
    ("a slide", Kind::Amount, |p, change| {
        let s = p.frame();
        let press = down(&p.a, &s, Target::Option(0, 0), Duration::ZERO);
        change(p);
        p.frame();
        let (press, _) = slide(&mut p.a, press, Some(&Target::Option(0, 2)));
        if let Some(press) = press {
            p.frame();
            release(&mut p.a, press, None);
        }
    }),
    ("Enter on a switch", Kind::Switch, |p, change| {
        lit(p);
        change(p);
        p.key(KeyCode::Enter);
    }),
    ("Space", Kind::Switch, |p, change| {
        lit(p);
        change(p);
        p.key(KeyCode::Char(' '));
    }),
    ("a tap on a switch's side", Kind::Switch, |p, change| {
        p.frame();
        change(p);
        p.a.option_at(0, 1);
    }),
    ("a press on a switch let go", Kind::Switch, |p, change| held(p, Target::Pick(0), None, change)),
    ("Enter", Kind::Runs, |p, change| {
        lit(p);
        change(p);
        p.key(KeyCode::Enter);
    }),
    ("Enter on the words' row", Kind::Opens, |p, change| {
        "level".chars().for_each(|c| p.a.text_key(c));
        p.frame();
        change(p);
        p.key(KeyCode::Enter);
    }),
    ("a key held by a pointer let go", Kind::Runs, |p, change| {
        lit(p);
        held(p, Target::Key(HintKey::Enter), None, change);
    }),
    ("a tap", Kind::Runs, |p, change| {
        p.frame();
        change(p);
        p.a.clicked(0, Instant::now());
    }),
    ("a press let go", Kind::Runs, |p, change| held(p, Target::Pick(0), None, change)),
    ("a finger let go", Kind::Runs, |p, change| {
        held(p, Target::Pick(0), Some(Duration::ZERO), change)
    }),
    ("a long press", Kind::Runs, |p, change| held(p, Target::Pick(0), Some(FINGER), change)),
    ("a right click", Kind::Runs, |p, change| {
        p.frame();
        change(p);
        p.a.right_clicked(0);
    }),
    ("a double click", Kind::Object, |p, change| {
        p.frame();
        let t = Instant::now();
        p.a.clicked(0, t);
        p.frame();
        change(p);
        p.frame();
        p.a.clicked(0, t + Duration::from_millis(55));
    }),
    ("the panel's Enter", Kind::Runs, |p, change| {
        lit(p);
        p.key(KeyCode::F(9));
        p.frame();
        change(p);
        p.key(KeyCode::Enter);
    }),
    ("the panel's tap", Kind::Runs, |p, change| {
        lit(p);
        p.key(KeyCode::F(9));
        held(p, Target::Act(0), None, change);
    }),
    ("the panel's preview", Kind::Opens, |p, change| {
        lit(p);
        p.key(KeyCode::F(9));
        p.key(KeyCode::Down);
        p.frame();
        change(p);
        p.key(KeyCode::Enter);
    }),
    ("the view key", Kind::Opens, |p, change| {
        lit(p);
        change(p);
        p.a.hint_key(HintKey::View);
    }),
    ("a row's own key", Kind::Runs, |p, change| {
        p.frame();
        change(p);
        p.key(KeyCode::F(11));
    }),
    ("a step's own key", Kind::Runs, |p, change| {
        lit(p);
        change(p);
        p.key(KeyCode::F(7));
    }),
    ("the delete key", Kind::Runs, |p, change| {
        lit(p);
        change(p);
        p.key(KeyCode::F(8));
    }),
    ("a screen dragged", Kind::Map, |p, change| {
        p.frame();
        p.a.map_press(0, "DP-2", (0.0, 0.0), 0.1);
        p.a.map_drag((-300.0, 0.0));
        change(p);
        p.a.map_drag((-420.0, 0.0));
        p.a.map_release(Instant::now());
    }),
    ("a second tap on a screen", Kind::Map, |p, change| {
        let t = Instant::now();
        for (n, at) in [t, t + Duration::from_millis(55)].into_iter().enumerate() {
            if n == 1 {
                change(p);
            }
            p.frame();
            p.a.map_press(0, "DP-2", (0.0, 0.0), 0.1);
            p.a.map_release(at);
        }
    }),
];

/// Each input on a page of its own thread: a provider takes its time to say its rows again.
fn each_input(check: impl Fn(&Input) -> Vec<String> + Sync) -> Vec<String> {
    std::thread::scope(|on| {
        let runs: Vec<_> = INPUTS.iter().map(|input| on.spawn(|| check(input))).collect();
        runs.into_iter().flat_map(|run| run.join().unwrap()).collect()
    })
}

#[test]
fn no_input_acts_on_a_row_that_changed_under_it() {
    let acted = each_input(|(name, kind, input)| {
        let acts = |change: &&str| {
            let mut p = Page::new(&rows_of(*kind));
            input(&mut p, &mut |p: &mut Page| p.reread(&changed(*kind, change)));
            let ran = p.ran().then(|| format!("{:?} {:?} {:?}", p.a.view, p.a.mode, p.a.reply));
            // a call may still be on its way
            let called = p.calls.recv_timeout(Duration::from_millis(200)).ok().map(|v| format!("called {v}"));
            called.or(ran).map(|what| format!("{name}, {change}: {what}"))
        };
        CHANGES.iter().filter_map(acts).collect()
    });
    let all = INPUTS.len() * CHANGES.len();
    assert!(acted.is_empty(), "{} of {all} acted:\n{}", acted.len(), acted.join("\n"));
}

#[test]
fn an_input_acts_where_nothing_or_only_what_is_shown_changed() {
    // the words beside a row change by themselves: a time left, a level, a progress
    let shown = |kind: Kind| {
        let mut rows = rows_of(kind);
        rows[0]["columns"] = json!(["4:59 left"]);
        rows[0]["line"] = json!("level, 4:59 left");
        rows
    };
    let still = each_input(|(name, kind, input)| {
        let stays = |(what, rows): (&str, Vec<Value>)| {
            let mut p = Page::new(&rows_of(*kind));
            input(&mut p, &mut |p: &mut Page| p.reread(&rows));
            (!p.ran()).then(|| format!("{name}, {what} changed: {:?}", p.a.reply))
        };
        [("nothing", rows_of(*kind)), ("its words", shown(*kind))]
            .into_iter()
            .filter_map(stays)
            .collect()
    });
    assert!(still.is_empty(), "{}", still.join("\n"));
}

#[test]
fn a_fresh_press_after_a_cancelled_one_acts() {
    let mut p = Page::new(&rows_of(Kind::Amount));
    held(&mut p, Target::Option(0, 2), None, &mut |p: &mut Page| {
        p.reread(&changed(Kind::Amount, "changed steps"))
    });
    assert!(!p.ran());
    held(&mut p, Target::Option(0, 2), None, &mut |_: &mut Page| {});
    assert_eq!(p.call(), Some(json!(["output_level", {"to": "first", "value": "50"}])));
}

/// The value a slide sets is its own: the provider's rows come again with it, and the slide goes on. One another hand set
/// ends it.
#[test]
fn a_slide_goes_on_over_its_own_values_and_ends_at_anothers() {
    let at = |n: usize| {
        let mut rows = rows_of(Kind::Amount);
        rows[0]["step"]["at"] = json!(n);
        rows
    };
    let mut p = Page::new(&at(0));
    let s = p.frame();
    let press = down(&p.a, &s, Target::Option(0, 0), Duration::ZERO);
    let (press, set) = slide(&mut p.a, press, Some(&Target::Option(0, 1)));
    assert!(set);
    p.reread(&at(1));
    p.frame();
    // over the same option again nothing is set, and the press stands
    let (press, set) = slide(&mut p.a, press.unwrap(), Some(&Target::Option(0, 1)));
    assert!(!set);
    let (press, set) = slide(&mut p.a, press.unwrap(), Some(&Target::Option(0, 2)));
    assert!(set && press.is_some());
    assert_eq!(p.a.providers[0].rows.rows[0].step.as_ref().unwrap().at, 2);
    // another hand moves it: the row of the page is no longer the one the slide left
    p.frame();
    p.a.providers[0].rows.rows[0].step.as_mut().unwrap().at = 0;
    p.frame();
    let (press, set) = slide(&mut p.a, press.unwrap(), Some(&Target::Option(0, 3)));
    assert!(!set && press.is_none());
    assert_eq!(p.a.providers[0].rows.rows[0].step.as_ref().unwrap().at, 0);
}

/// An option drawn beside the settings is one of that page's rows, whatever row of the settings has its number.
#[test]
fn an_option_beside_the_settings_is_held_to_its_own_page() {
    let sound = |at: usize, to: &str| {
        let values = ["10", "20", "40"].map(|v| json!({"shown": v, "sent": v}));
        let step = json!({"values": values, "at": at, "set": {"name": "sound_volume", "arguments": {"to": to}}, "key": "value", "words": ["less", "more"]});
        let rows = json!({"title": "sound", "rows": [{"id": "sound:volume", "text": "volume", "step": step}, {"id": "sound:more", "text": "more", "children": "spark-shell://output/rows/more"}]});
        model::rows(&rows.to_string()).unwrap()
    };
    let mut a = App::new(Config::default(), &[]);
    let mut p = Provider::new("output");
    (p.ready, p.rows) = (true, sound(0, "first"));
    a.providers = vec![p];
    a.view = View::Dest(spark_dialog::app::SETTINGS_DEST);
    (a.pixels, a.wide) = (true, true);
    a.in_list = true;
    let at = (0..a.picks().len()).find(|n| {
        a.sel = *n;
        a.option_spot(0).0 == spark_dialog::known::List::Setting && a.snapshot(a.option_spot(0)).is_some()
    });
    assert!(at.is_some(), "a setting whose page is the sound's");
    a.say_hint();
    let held = pressed(&a, &Target::Option(0, 1));
    assert_eq!(held.as_ref().and_then(|r| r.id.given()), Some("sound:volume"), "the row it is drawn on");
    a.providers[0].rows = sound(0, "elsewhere");
    a.option_at(0, 1);
    assert!(a.reply.is_none(), "{:?}", a.reply);
    a.say_hint();
    assert_ne!(pressed(&a, &Target::Option(0, 1)), held);
    a.option_at(0, 1);
    assert!(a.reply.is_some(), "seen, it is set (no provider runs here, and the reply says so)");
}

#[test]
fn a_second_enter_opens_no_result_a_frame_has_not_shown() {
    for framed in [false, true] {
        let mut p = Page::new(&rows_of(Kind::Opens));
        if framed {
            p.frame();
        }
        "level".chars().for_each(|c| p.a.text_key(c));
        // each a press of its own, faster than a frame
        p.key(KeyCode::Enter);
        p.key(KeyCode::Enter);
        assert!(!p.ran(), "{framed}: {:?}", p.a.view);
        p.frame();
        p.key(KeyCode::Enter);
        assert_eq!(p.a.view, View::Folder(0, "spark-shell://output/rows/first".into()), "shown, it opens");
    }
}

/// The 15 cases of the independent review, each with the result it asks for.
mod controls {
    use super::*;

    fn level(id: &str, to: &str) -> Vec<Value> {
        let values = ["10", to, "90"].map(|v| json!({"shown": v, "sent": v}));
        let step = json!({"values": values, "at": 0, "set": {"name": "output_level", "arguments": {"target": id}}, "key": "to", "words": ["less", "more"]});
        vec![json!({"id": id, "text": "level", "sign": "blank", "step": step})]
    }

    /// The gauge focused, changed to `id` and `to` while the input is under way -> the one call it made.
    fn transfer(route: &str, id: &str, to: &str) -> Option<Value> {
        let mut p = Page::new(&level("first", "20"));
        lit(&mut p);
        let s = p.frame();
        let press = down(&p.a, &s, Target::Option(0, usize::from(route == "release")), Duration::ZERO);
        assert!(press.row.is_some());
        if (id, to) != ("first", "20") {
            p.reread(&level(id, to));
        }
        if route == "key" {
            p.key(KeyCode::Right);
        } else {
            let now = p.frame();
            let onto = down(&p.a, &now, Target::Option(0, 1), Duration::ZERO);
            assert_eq!(onto.y0, press.y0);
            let hit = now.hit(onto.x0, onto.y0);
            if route == "drag" {
                slide(&mut p.a, press, hit);
            } else {
                release(&mut p.a, press, hit);
            }
        }
        assert!(p.a.queue.is_empty());
        let quiet = !p.a.under_way();
        let call = if quiet {
            p.calls.recv_timeout(Duration::from_millis(120)).ok()
        } else {
            p.call()
        };
        assert_eq!(call.is_none(), quiet);
        call
    }

    fn first_20() -> Option<Value> {
        Some(json!(["output_level", {"target": "first", "to": "20"}]))
    }

    #[test]
    fn unchanged_release() {
        assert_eq!(transfer("release", "first", "20"), first_20());
    }
    #[test]
    fn replaced_release() {
        assert_eq!(transfer("release", "other", "40"), None);
    }
    #[test]
    fn changed_release() {
        assert_eq!(transfer("release", "first", "40"), None);
    }
    #[test]
    fn changed_right_key() {
        assert_eq!(transfer("key", "first", "40"), None);
    }
    #[test]
    fn replaced_drag() {
        assert_eq!(transfer("drag", "other", "40"), None);
    }
    #[test]
    fn unchanged_drag() {
        assert_eq!(transfer("drag", "first", "20"), first_20());
    }
    #[test]
    fn changed_drag() {
        assert_eq!(transfer("drag", "first", "40"), None);
    }

    fn page(label: &str, rows: &[Value]) -> Provider {
        let mut p = Provider::new(label);
        (p.ready, p.rows) = (true, model::rows(&json!({"title": label, "rows": rows}).to_string()).unwrap());
        p
    }

    fn window(view: View, providers: Vec<Provider>) -> Page {
        let mut p = Page::new(&[]);
        (p.a.view, p.a.providers) = (view, providers);
        p
    }

    fn opens(name: &str) -> Value {
        json!({"id": format!("notes:{name}"), "text": name, "sign": "opens", "children": format!("spark-shell://notes/rows/{name}")})
    }

    fn words(p: &mut Page) {
        "memo".chars().for_each(|c| p.a.typed(c));
    }

    #[test]
    fn conflicting_hint_same_id() {
        let two = ["memo A", "memo B"].map(|n| {
            let mut r = opens(n);
            (r["id"], r["text"]) = (json!("shared"), json!("memo"));
            r
        });
        let mut p = window(View::Section(0), vec![page("notes", &two)]);
        words(&mut p);
        p.frame();
        let places = p.a.key_places(1).unwrap();
        assert_eq!((places.enter.word.as_str(), places.enter.name.as_str()), ("list", ""), "the hint names neither");
        p.key(KeyCode::Enter);
        assert_eq!(p.a.view, View::Section(0));
        // the same row offered twice is no conflict
        let mut p = window(View::Section(0), vec![page("notes", &[two[0].clone(), two[0].clone()])]);
        words(&mut p);
        p.frame();
        p.key(KeyCode::Enter);
        assert_eq!(p.a.view, View::Folder(0, "spark-shell://notes/rows/memo A".into()));
    }

    #[test]
    fn panel_matches_provider() {
        let step = |n: &str| json!({"name": n, "arguments": {}, "said": n});
        let rows = [json!({"id": "shared", "text": "memo", "more": [step("first"), step("second")]})];
        let mut p = window(View::Home, vec![page("notes", &rows), page("calendar", &rows)]);
        words(&mut p);
        p.key(KeyCode::Down);
        p.frame();
        p.key(KeyCode::F(9));
        p.frame();
        let owner = p.a.panel().unwrap().prov;
        p.a.providers[owner].rows.rows.clear();
        assert!(p.a.known(p.a.sel).is_some() && p.a.panel().is_none());
        p.key(KeyCode::Enter);
        assert!(p.a.reply.is_none() && p.a.panel.is_none() && p.a.running.is_none() && p.a.view == View::Home);
    }

    #[test]
    fn panel_change_preview() {
        let mut row = opens("memo");
        row["page"] = json!("spark-shell://notes/page/original");
        let mut p = window(View::Section(0), vec![page("notes", &[row])]);
        lit(&mut p);
        p.key(KeyCode::F(9));
        p.frame();
        p.key(KeyCode::Down);
        p.frame();
        assert!(p.a.panel().unwrap().act_at(1).is_some());
        p.a.providers[0].rows.rows[0].page = Some("spark-shell://notes/page/new".into());
        assert!(p.a.panel().is_none() && p.a.panel_page().is_none());
        p.frame();
        assert!(p.a.panel.is_none());
    }

    fn keyed(label: &str) -> Provider {
        let step = |n: &str| json!({"name": n, "arguments": {"item": label}});
        let row =
            json!({"id": label, "text": label, "key": "F11", "children": format!("spark-shell://storage/rows/{label}"), "more": [step("info"), step("show")]});
        page("storage", &[row])
    }

    #[test]
    fn assigned_key_before_new_frame() {
        let mut p = window(View::Section(0), vec![keyed("before")]);
        lit(&mut p);
        p.a.providers[0] = keyed("after");
        assert!(p.a.function_key("F11"));
        assert_eq!(p.a.view, View::Section(0));
    }

    #[test]
    fn right_key_does_not_run() {
        let mut p = window(View::Section(0), vec![keyed("before")]);
        lit(&mut p);
        p.a.providers[0] = keyed("after");
        p.a.right_clicked(0);
        assert!(p.a.view == View::Section(0) && p.a.running.is_none() && p.a.jobs.len() == p.begun && p.a.reply.is_none());
    }

    #[test]
    fn double_click_changed_destination() {
        let mut row = opens("memo");
        row["object"] = json!(true);
        let mut p = window(View::Section(0), vec![page("notes", &[row])]);
        let t = Instant::now();
        p.a.clicked(0, t);
        assert_eq!(p.a.view, View::Section(0));
        p.frame();
        p.a.providers[0].rows.rows[0].children = Some("spark-shell://notes/rows/new".into());
        p.frame();
        p.a.clicked(0, t + Duration::from_millis(55));
        assert_eq!(
            (&p.a.view, p.a.in_list, p.a.sel),
            (&View::Section(0), true, 0),
            "the second click alone focuses"
        );
    }

    #[test]
    fn saved_query_transition() {
        let mut p = window(View::Section(0), vec![page("storage", &[opens("memo old"), opens("other")])]);
        words(&mut p);
        p.frame();
        p.a.go(View::Home);
        p.frame();
        p.a.providers[0] = page("storage", &[opens("memo new"), opens("other")]);
        p.a.go(View::Section(0));
        assert_eq!(p.a.input, "memo");
        p.key(KeyCode::Enter);
        assert_eq!((&p.a.view, p.a.input.as_str()), (&View::Section(0), "memo"));
    }

    #[test]
    fn duplicate_role() {
        let info = json!({"name": "info", "arguments": {"item": "memo"}});
        let mut p = window(
            View::Section(0),
            vec![page("storage", &[json!({"id": "entry", "text": "memo", "more": [info]})])],
        );
        lit(&mut p);
        let r = &mut p.a.providers[0].rows.rows[0];
        r.tool = r.more.pop();
        p.key(KeyCode::Enter);
        assert!(p.a.reply.is_none(), "{:?}", p.a.reply);
    }
}

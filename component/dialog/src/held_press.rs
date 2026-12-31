//! A press held over a question ends with it: letting go answers no question that came after. By the code main.rs runs
//! for each event and for a release, with a provider that records what it is asked and does nothing.
use super::{act, kept, keypad_press, release, settled, Press, DRAG_SLOP};
use common::*;
use ratatui::crossterm::event::MouseEventKind;
use serde_json::{json, Value};
use spark_dialog::app::{App, HintKey, Item, Mode, Picking, Staged, Step, View, Who};
use spark_dialog::files::{Conflicts, Form, Page, Peek, Transfer, Verb};
use spark_dialog::mcp::{Incoming, T_CALL};
use spark_dialog::model;
use spark_dialog::plan::Change;
use spark_dialog::scene::{self, Scene, Target};
use std::sync::mpsc::Receiver;
use std::time::{Duration, Instant};

#[path = "../tests/common.rs"]
mod common;

/// The page of a stub provider, and what the loop of main.rs keeps between two events.
struct Loop {
    a: App,
    rx: Receiver<Incoming>,
    calls: Receiver<Value>,
    press: Option<Press>,
    at: (f64, f64),
}

fn row(name: &str, tool: &str) -> Value {
    json!({"id": format!("output:{name}"), "sign": "blank", "text": name, "tool": {"name": tool, "arguments": {"name": name}}})
}

fn rows_of(rows: &Value) -> model::Rows {
    model::rows(&rows.to_string()).unwrap()
}

fn step(name: &str) -> Step {
    Step {
        contract: None,
        prov: 0,
        call: model::call(&json!({"name": "output_end", "arguments": {"name": name}})).unwrap(),
        who: Who::Person,
        line: name.into(),
        typed: false,
    }
}

const RISKY: &str = "output_end";

impl Loop {
    fn new() -> Self {
        Self::of("output", RISKY)
    }

    /// Two rows that ask, and one that acts at once.
    fn of(label: &str, risky: &'static str) -> Self {
        let (mut a, rx, tx) = app_with(&[label]);
        let (heard, calls) = std::sync::mpsc::channel();
        let tool =
            |n: &str, ends: bool| json!({"name": n, "title": n.replace('_', " "), "inputSchema": {"type": "object"}, "annotations": {"destructiveHint": ends}});
        let tools = json!([tool(risky, true), tool("output_show", false)]);
        let mut first = row("first", risky);
        first["more"] = json!([{"name": risky, "arguments": {"name": "more"}, "said": "Finish"}]);
        let rows = json!({"title": label, "rows": [first, row("second", risky), row("third", "output_show")]});
        let name = label.to_string();
        let script: Script = Box::new(move |v, send| {
            if v["method"] == "tools/call" {
                let _ = heard.send(v["params"].clone());
                // a log out is never answered here: its question ends by the clock or with its provider
                if v["params"]["name"] != "power_logout" {
                    send(result(&v["id"], json!({"content": [], "structuredContent": {}})));
                }
            } else if let Some(r) = ordinary(&name, v, &tools, &rows) {
                send(r);
            }
        });
        a.servers.push(stub(0, label, script, tx));
        a.start();
        (a.view, a.came_from) = (View::Section(0), vec![View::Home]);
        assert!(pump(&mut a, &rx, |a| a.providers[0].tools.len() == 2 && a.providers[0].rows.rows.len() == 3));
        (a.pixels, a.window_focused, a.framed) = (true, true, true);
        a.pane_fits = scene::splits(&M, 600.0);
        Loop {
            a,
            rx,
            calls,
            press: None,
            at: (0.0, 0.0),
        }
    }

    /// One event, and the loop's top after it.
    fn event(&mut self, does: impl FnOnce(&mut App)) {
        does(&mut self.a);
        self.press = settled(&mut self.a, self.press.take());
    }

    fn keys(&mut self, keys: &[HintKey]) {
        for k in keys {
            self.event(|a| a.hint_key(*k));
        }
    }

    /// The question of row `n`, opened by keyboard.
    fn ask(&mut self, n: usize) {
        self.event(|a| a.light(n));
        self.keys(&[HintKey::Enter]);
        assert!(matches!(self.a.mode, Mode::Confirm(_)), "row {n} asks: {:?}", self.a.mode);
    }

    fn frame(&mut self) -> Scene {
        frame(&mut self.a, 600.0, 834.0)
    }

    /// The button or a finger down on a place of the frame, which waits to be let go.
    fn down(&mut self, target: Target, finger: bool) {
        let s = self.frame();
        let h = s.hits.iter().find(|h| h.target == target).unwrap_or_else(|| panic!("{target:?} is drawn"));
        self.at = (h.x + h.w / 2.0, h.y + h.h / 2.0);
        let on_pad = keypad_press(&mut self.a, Some(&target), true, finger);
        self.press = Press::begin(&self.a, &s, self.at, on_pad);
        assert!(self.press.is_some(), "a press here waits for its release");
        self.event(|_| {});
    }

    /// Let go where the pointer is, over what the page shows now.
    fn up(&mut self) {
        let (s, at, press) = (self.frame(), self.at, self.press.take());
        self.event(|a| {
            if let Some(p) = press {
                release(a, p, &s, at);
            }
        });
    }

    /// The question's yes, or its no.
    fn answer(&self, yes: bool) -> Target {
        Target::Pick(self.a.picks().iter().position(|it| *it == Item::Question(yes)).expect("a question's row"))
    }

    /// Whom the provider was asked to act on.
    fn acted(&self) -> Vec<String> {
        let mut names = vec![];
        while let Ok(v) = self.calls.recv_timeout(Duration::from_millis(80)) {
            names.push(v["arguments"]["name"].as_str().unwrap().to_string());
        }
        names
    }
}

const NONE: [String; 0] = [];
const POINTERS: [bool; 2] = [false, true];

#[test]
fn a_yes_held_through_esc_is_no_yes_for_the_next_question() {
    for finger in POINTERS {
        // the second row's question, and the first's again
        for next in [1, 0] {
            let mut l = Loop::new();
            l.ask(0);
            let yes = l.answer(true);
            l.down(yes.clone(), finger);
            l.keys(&[HintKey::Escape]);
            assert_eq!(l.a.mode, Mode::Normal);
            l.ask(next);
            let at = l.at;
            assert_eq!(l.frame().hit(at.0, at.1), Some(&yes), "the next yes is under the pointer");
            l.up();
            assert_eq!(l.acted(), NONE, "a finger {finger}, then row {next}");
            assert!(matches!(l.a.mode, Mode::Confirm(_)), "the question shown still waits");
            // and it still takes a click of its own, once
            l.down(yes, finger);
            l.up();
            l.up();
            assert_eq!(l.acted(), [["first", "second"][next]]);
        }
    }
}

#[test]
fn a_yes_held_while_the_question_is_answered_by_key_answers_no_other() {
    for finger in POINTERS {
        let mut l = Loop::new();
        l.ask(0);
        l.down(l.answer(true), finger);
        l.keys(&[HintKey::Up, HintKey::Enter]);
        assert_eq!(l.acted(), ["first"], "its own key");
        assert!(pump(&mut l.a, &l.rx, |a| a.running.is_none()));
        l.event(|_| {});
        l.ask(1);
        l.up();
        assert_eq!(l.acted(), NONE, "a finger {finger}");
    }
}

#[test]
fn a_yes_held_while_the_question_goes_or_is_replaced_by_itself_does_nothing() {
    for finger in POINTERS {
        for closes_first in [true, false] {
            let mut l = Loop::new();
            l.ask(0);
            l.down(l.answer(true), finger);
            if closes_first {
                l.event(|a| a.mode = Mode::Normal);
            }
            // nothing else of the page changes: its rows, its light and its view stand
            l.event(|a| a.mode = Mode::Confirm(step("second")));
            l.up();
            assert_eq!(l.acted(), NONE, "a finger {finger}, closed first {closes_first}");
        }
    }
}

#[test]
fn a_yes_held_while_the_question_is_put_away_from_outside_answers_no_other() {
    for finger in POINTERS {
        let mut l = Loop::new();
        l.ask(0);
        l.down(l.answer(true), finger);
        // a place asked for on the bar lets the question go, with no key
        l.event(|a| {
            a.go_to("output");
        });
        assert_eq!(l.a.mode, Mode::Normal);
        l.event(|a| a.view = View::Section(0));
        l.ask(1);
        l.up();
        assert_eq!(l.acted(), NONE, "a finger {finger}");
    }
}

#[test]
fn a_yes_held_while_its_provider_stops_or_is_late_answers_no_other() {
    for finger in POINTERS {
        for late in [true, false] {
            let mut l = Loop::of("power", "power_logout");
            l.ask(0);
            l.down(l.answer(true), finger);
            l.keys(&[HintKey::Up, HintKey::Enter]);
            assert!(
                l.a.logging_out() && matches!(l.a.mode, Mode::Confirm(_)),
                "the question stays while it is under way"
            );
            assert_eq!(l.acted(), ["first"], "its own key");
            assert!(l.press.is_some(), "and so does the press");
            l.event(|a| {
                if late {
                    a.tick(Instant::now() + T_CALL + Duration::from_secs(1));
                } else {
                    a.incoming(Incoming::Gone(0, "it ended".into()));
                }
            });
            assert_eq!(l.a.mode, Mode::Normal, "late {late}");
            l.event(|a| a.mode = Mode::Confirm(step("second")));
            l.up();
            assert!(
                matches!(l.a.mode, Mode::Confirm(_)),
                "late {late}, a finger {finger}: the question shown still waits"
            );
            assert_eq!(l.acted(), NONE);
        }
    }
}

#[test]
fn a_press_on_a_row_or_in_its_actions_answers_no_question_that_opens() {
    for finger in POINTERS {
        // on the row where the question's yes comes to stand, and on another
        for n in 0..3 {
            let mut l = Loop::new();
            l.down(Target::Pick(n), finger);
            l.ask(0);
            l.up();
            assert_eq!(l.acted(), NONE, "row {n}, a finger {finger}");
            assert!(matches!(l.a.mode, Mode::Confirm(_)), "row {n}: the question still waits");
        }
        let mut l = Loop::new();
        l.event(|a| a.light(0));
        l.keys(&[HintKey::Actions]);
        assert!(l.a.panel().is_some());
        l.down(Target::Act(1), finger);
        l.keys(&[HintKey::Enter]);
        assert!(matches!(l.a.mode, Mode::Confirm(_)), "the action lit asks first");
        assert!(l.press.is_none(), "the press on the panel is over");
        l.up();
        assert_eq!(l.acted(), NONE, "an action, a finger {finger}");
        assert!(matches!(l.a.mode, Mode::Confirm(_)));
    }
}

/// Files' list, two files whose actions hold "move to trash", which acts at once.
fn trashable() -> Loop {
    let mut l = files();
    let mut tool = l.a.providers[0].tools[1].clone();
    tool.name = "files_trash".into();
    l.a.providers[0].tools.push(tool);
    let file = |n: &str| json!({"id": format!("files:/a/{n}"), "sign": "blank", "text": n, "object": true, "tool": {"name": "files_open", "arguments": {"name": "opened"}}, "more": [{"name": "files_trash", "arguments": {"path": format!("/a/{n}"), "name": n}, "said": "trash"}]});
    let rows = json!({"title": "a", "here": "/a", "rows": [file("one"), file("two")]});
    l.event(|a| a.folder.as_mut().unwrap().2 = rows_of(&rows));
    l
}

#[test]
fn an_action_held_through_esc_acts_on_no_other_row() {
    let trash = |a: &App| pick_of(a, |it| matches!(it, Item::Files(l) if l.label == "move to trash"));
    let act = |_: &App| Target::Act(0);
    let show = |name: &str| json!({"id": name, "sign": "blank", "text": name, "tool": {"name": "output_show", "arguments": {"name": name}}, "more": [{"name": "output_show", "arguments": {"name": "more"}}]});
    let section = || {
        let mut l = Loop::new();
        l.event(|a| a.providers[0].rows = rows_of(&json!({"title": "output", "rows": [show("one"), show("two")]})));
        l
    };
    type Case<'a> = (&'a str, &'a dyn Fn() -> Loop, &'a dyn Fn(&App) -> Target);
    let cases: [Case; 2] = [("files", &trashable, &trash), ("a section", &section, &act)];
    for (what, page, button) in cases {
        for finger in POINTERS {
            // the other row's actions, and the same row's again
            for next in [1, 0] {
                let mut l = page();
                l.event(|a| a.light(0));
                l.keys(&[HintKey::Actions]);
                let held = button(&l.a);
                l.down(held.clone(), finger);
                l.keys(&[HintKey::Escape]);
                l.event(|a| a.light(next));
                l.keys(&[HintKey::Actions]);
                let at = l.at;
                assert_eq!(l.frame().hit(at.0, at.1), Some(&held), "{what}: the same action is under the pointer");
                l.up();
                assert_eq!(l.acted(), NONE, "{what}: a finger {finger}, then row {next}");
                // and the actions shown still take a click of their own, once
                l.down(held, finger);
                l.event(|a| a.tick(Instant::now()));
                l.up();
                l.up();
                assert_eq!(l.acted(), [["one", "two"][next]], "{what}: a finger {finger}");
            }
        }
    }
}

/// Full screen, the actions stand beside the list with no panel: the first by its key, the others by their place.
#[test]
fn an_action_held_beside_the_list_acts_on_no_row_lit_after_it() {
    let buttons: [fn(&Target) -> bool; 2] = [|t| *t == Target::Shown(HintKey::Enter), |t| matches!(t, Target::Act(_))];
    for (button, does) in buttons.into_iter().zip(["one", "more"]) {
        for finger in POINTERS {
            for moves in [true, false] {
                let mut l = Loop::new();
                let page = "spark-shell://output/page";
                let row = |name: &str| json!({"id": name, "sign": "blank", "text": name, "page": page, "tool": {"name": "output_show", "arguments": {"name": name}}, "more": [{"name": "output_show", "arguments": {"name": "more"}}]});
                l.a.wide = true;
                l.a.providers[0].rows = rows_of(&json!({"title": "output", "rows": [row("one"), row("two")]}));
                l.a.files.peek = Some(Peek {
                    uri: page.into(),
                    page: Some(Default::default()),
                });
                l.event(|a| a.light(0));
                let s = frame(&mut l.a, 1920.0, 1080.0);
                let h = s
                    .hits
                    .iter()
                    .find(|h| button(&h.target))
                    .unwrap_or_else(|| panic!("{does}: an action beside the list"));
                l.at = (h.x + h.w / 2.0, h.y + h.h / 2.0);
                let on_pad = keypad_press(&mut l.a, Some(&h.target), true, finger);
                let p = Press::begin(&l.a, &s, l.at, on_pad).expect("a press here waits for its release");
                if moves {
                    l.keys(&[HintKey::Down]);
                }
                let s = frame(&mut l.a, 1920.0, 1080.0);
                release(&mut l.a, p, &s, l.at);
                let want: &[&str] = if moves { &[] } else { &[does] };
                assert_eq!(l.acted(), want, "{does}: a finger {finger}, the light moves {moves}");
            }
        }
    }
}

#[test]
fn a_question_that_opens_ends_a_press_on_the_list_and_a_screens_drag() {
    let mut l = Loop::new();
    l.down(Target::Pick(2), false);
    l.event(|a| a.map_press(2, "one", (0.0, 0.0), 1.0));
    assert!(l.press.is_some() && l.a.map_held());
    l.event(|a| a.mode = Mode::Confirm(step("first")));
    assert!(l.press.is_none() && !l.a.map_held());
}

/// Files' list, a folder of two, with nothing behind it that runs.
fn files() -> Loop {
    let mut l = Loop::of("files", RISKY);
    folder(&mut l.a, "a");
    l.event(|_| {});
    l
}

fn folder(a: &mut App, name: &str) {
    let uri = format!("spark-shell://files/{name}");
    let file = |n: &str| json!({"id": format!("files:/{name}/{n}"), "sign": "blank", "text": n, "children": format!("{uri}/{n}")});
    let rows = json!({"title": name, "here": format!("/{name}"), "rows": [file("one"), file("two")]});
    a.view = View::Folder(0, uri.clone());
    a.folder = Some((0, uri, rows_of(&rows)));
}

fn conflict(name: &str, at: usize) -> Page {
    let transfer = |n: &str| Transfer {
        step: Some(step(n)),
        name: format!("{name} {n}"),
        conflict: true,
        answer: None,
        refused: None,
    };
    Page::Conflict(Box::new(Conflicts {
        verb: Verb::Copy,
        dest_title: "there".into(),
        items: ["one", "two", "three"].map(transfer).into(),
        at,
    }))
}

fn picking(name: &str) -> Picking {
    Picking {
        back: View::Home,
        depth: 0,
        prov: 0,
        tool: "files_move".into(),
        types: vec![],
        arguments: Default::default(),
        step: Some(step(name)),
        field: "to".into(),
        what: name.into(),
    }
}

fn plan(a: &mut App, name: &str) {
    let rows = rows_of(&json!({"title": "output", "rows": [row(name, "output_show")]}));
    let change = Change {
        prov: 0,
        was: "off".into(),
        will: rows.rows[0].clone(),
        back: step(name).call,
    };
    a.view = View::Conversation;
    a.input = "words".into();
    a.staged = Some(Staged {
        text: "words".into(),
        steps: vec![step(name)],
        draft: String::new(),
        changes: Some(vec![Some(change)]),
    });
    (a.in_list, a.sel) = (true, 0);
}

fn pick_of(a: &App, want: impl Fn(&Item) -> bool) -> Target {
    Target::Pick(
        a.picks()
            .iter()
            .position(want)
            .unwrap_or_else(|| panic!("the answer is a row: {:?}", a.picks())),
    )
}

/// Asks, by a turn: the first question, and another in its place.
type Asks = fn(&mut App, bool);
type Button = fn(&Item) -> bool;

#[test]
fn an_answer_held_on_any_other_question_answers_no_later_one() {
    let taken: Asks = |a, next| a.files.page = conflict(if next { "b" } else { "a" }, 0);
    let taken_next: Asks = |a, next| a.files.page = conflict("a", usize::from(next));
    let pick: Asks = |a, next| a.picking = Some(picking(if next { "second" } else { "first" }));
    let pick_elsewhere: Asks = |a, next| {
        folder(a, if next { "b" } else { "a" });
        a.picking = Some(picking("first"));
    };
    let planned: Asks = |a, next| plan(a, if next { "second" } else { "first" });
    let first: Button = |_| true;
    let here: Button = |it| *it == Item::Here;
    let cases: [(&str, Asks, Button); 5] = [
        ("name_conflict", taken, first),
        ("next_conflict", taken_next, first),
        ("choose_folder", pick, here),
        ("changed_parent_folder", pick_elsewhere, here),
        ("a plan", planned, |it| matches!(it, Item::Planned(_))),
    ];
    let asked = |a: &App| (a.files.page.clone(), a.picking.clone(), a.staged.clone());
    for (what, ask, button) in cases {
        for finger in POINTERS {
            // the button answers its own question, asked and drawn again with nothing changed
            let mut l = files();
            l.event(|a| ask(a, false));
            l.down(pick_of(&l.a, button), finger);
            let (was, number) = (asked(&l.a), l.a.question);
            l.event(|a| ask(a, false));
            assert!(l.press.is_some() && l.a.question == number, "{what}: the same question");
            l.up();
            assert_ne!(asked(&l.a), was, "{what}: a finger {finger} answers it");

            let mut l = files();
            l.event(|a| ask(a, false));
            l.down(pick_of(&l.a, button), finger);
            l.event(|a| ask(a, true));
            let was = asked(&l.a);
            l.up();
            assert_eq!(asked(&l.a), was, "{what}: a finger {finger} answers nothing");
        }
    }
}

#[test]
fn a_form_and_a_file_to_attach_end_a_press_as_they_open_change_and_close() {
    let form = |name: &str| {
        Page::Form(Box::new(Form {
            step: step(name),
            field: "name".into(),
            words: "rename".into(),
        }))
    };
    let app_form = |id: &str| spark_dialog::apps::Page::Form(spark_dialog::apps::Form::RenameApp(id.into()));
    let mut l = files();
    type Change<'a> = Box<dyn Fn(&mut App) + 'a>;
    let changes: [(&str, Change); 8] = [
        ("a form", Box::new(|a| a.files.page = form("first"))),
        ("switch_file_form", Box::new(|a| a.files.page = form("second"))),
        ("close_file_form", Box::new(|a| a.files.page = Page::List)),
        ("open_app_form", Box::new(|a| a.apps.page = app_form("one"))),
        ("switch_app_form", Box::new(|a| a.apps.page = app_form("two"))),
        ("close_app_form", Box::new(|a| a.apps.page = Default::default())),
        ("choose_attachment", Box::new(|a| a.attaching = Some((View::Home, 0)))),
        ("none", Box::new(|a| a.attaching = None)),
    ];
    for (what, change) in changes {
        // a form's rows take no click, but its list may be held to scroll
        let s = l.frame();
        let at = (s.lists[0].x + 1.0, s.lists[0].y + 1.0);
        l.press = Press::begin(&l.a, &s, at, false);
        l.event(|_| {});
        assert!(l.press.is_some(), "before {what}");
        l.event(change);
        assert!(l.press.is_none(), "{what}");
    }
}

#[test]
fn a_press_stands_while_no_question_opens_and_while_its_own_is_drawn_again() {
    for finger in POINTERS {
        let mut l = Loop::new();
        l.ask(0);
        l.down(l.answer(true), finger);
        // the provider's rows come again with other words, a receipt shows, the clock goes on
        let again = json!({"title": "output", "rows": [row("first", RISKY), row("new", RISKY), row("second", RISKY)]});
        l.event(|a| a.providers[0].rows = rows_of(&again));
        l.event(|a| a.tick(Instant::now()));
        l.frame();
        l.up();
        assert_eq!(l.acted(), ["first"], "yes, a finger {finger}");

        let mut l = Loop::new();
        l.down(Target::Pick(2), finger);
        // the microphone starts and stops, the wheel turns: nothing is asked
        l.event(|a| a.mode = Mode::Listening);
        l.event(|a| a.mode = Mode::Normal);
        l.event(|a| a.tick(Instant::now()));
        l.up();
        assert_eq!(l.acted(), ["third"], "a row, a finger {finger}");
    }
}

#[test]
fn a_press_let_go_on_its_own_question_or_row_acts_once() {
    for finger in POINTERS {
        let mut l = Loop::new();
        l.ask(1);
        l.down(l.answer(true), finger);
        l.up();
        l.up();
        assert_eq!(l.acted(), ["second"], "yes, a finger {finger}");

        let mut l = Loop::new();
        l.ask(1);
        l.down(l.answer(false), finger);
        l.up();
        assert_eq!((l.a.mode.clone(), l.acted()), (Mode::Normal, vec![]), "no, a finger {finger}");

        let mut l = Loop::new();
        l.ask(1);
        l.down(l.answer(true), finger);
        l.keys(&[HintKey::Escape]);
        l.up();
        assert_eq!((l.a.mode.clone(), l.acted()), (Mode::Normal, vec![]), "canceled, a finger {finger}");

        let mut l = Loop::new();
        l.down(Target::Pick(2), finger);
        l.up();
        assert_eq!(l.acted(), ["third"], "a row of the list, a finger {finger}");
    }
}

#[test]
fn a_drag_and_a_slide_stand_while_no_question_changes() {
    let mut l = Loop::new();
    l.down(Target::Pick(2), true);
    let to = (l.at.0, l.at.1 + 4.0 * DRAG_SLOP);
    l.press.as_mut().unwrap().drag(to);
    l.event(|a| a.wheel(1));
    assert!(l.press.as_ref().is_some_and(|p| p.moved), "a drag goes on");
    l.up();
    assert_eq!(l.acted(), NONE, "a drag is no click");
    l.down(Target::Pick(2), true);
    l.press.as_mut().unwrap().hit.as_mut().unwrap().target = Target::Option(2, 0);
    l.event(|a| a.option_at(2, 1));
    assert!(l.press.is_some(), "a slide goes on");
    l.event(|a| a.map_press(2, "one", (0.0, 0.0), 1.0));
    l.event(|a| {
        a.map_drag((40.0, 0.0));
    });
    assert!(l.a.map_held(), "and a screen's drag");
}

#[test]
fn an_answer_needs_its_own_question_and_its_own_button() {
    // the question asked again within one event, before the loop has seen it: the press knows its question by number
    let mut l = Loop::new();
    l.ask(0);
    l.down(l.answer(true), false);
    let (held, first) = (l.press.take().unwrap(), l.a.question);
    l.a.hint_key(HintKey::Escape);
    l.a.light(0);
    l.a.hint_key(HintKey::Enter);
    assert!(matches!(l.a.mode, Mode::Confirm(_)) && l.a.question != first);
    let (s, at) = (l.frame(), l.at);
    release(&mut l.a, held, &s, at);
    assert_eq!(l.acted(), NONE);
    for finger in POINTERS {
        for (from, to) in [(true, false), (false, true)] {
            let mut l = Loop::new();
            l.ask(0);
            l.down(l.answer(from), finger);
            // let go on the other answer, or on none, within the few pixels a click may move
            let onto = l.answer(to);
            let s = l.frame();
            let h = s.hits.iter().find(|h| h.target == onto).unwrap();
            l.at = (h.x + h.w / 2.0, h.y + 1.0);
            l.up();
            assert_eq!(l.acted(), NONE, "down on yes {from}, a finger {finger}");
            assert!(matches!(l.a.mode, Mode::Confirm(_)), "the question still waits");
        }
    }
}

#[test]
fn a_press_after_a_dropped_one_is_a_click_of_its_own() {
    let mut l = Loop::new();
    l.ask(0);
    l.down(l.answer(true), false);
    l.keys(&[HintKey::Escape]);
    l.ask(1);
    // the button is still down and moves, and then its release is lost: a new press begins clean
    l.press = kept(l.press.take(), MouseEventKind::Moved);
    l.down(l.answer(true), false);
    l.up();
    assert_eq!(l.acted(), ["second"]);
    // a place that acts as it is pressed is unchanged
    let mut l = Loop::new();
    l.ask(0);
    l.event(|a| act(a, Target::Key(HintKey::Escape)));
    assert_eq!((l.a.mode.clone(), l.acted()), (Mode::Normal, vec![]));
}

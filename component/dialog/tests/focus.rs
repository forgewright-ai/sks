// One focus at any moment: the search or one row. What a frame paints, what the keys do and what the key row says agree.
mod common;
use common::*;
use ratatui::crossterm::event::{KeyCode, KeyEvent, KeyEventKind, KeyModifiers};
use serde_json::json;
use spark_dialog::app::{App, Config, Helper, HintKey, Item, Mode, Provider, Talk, View, DESTS};
use spark_dialog::draw::Step;
use spark_dialog::model;
use spark_dialog::scene::{self, Scene};
use std::sync::mpsc::Receiver;
use std::time::{Duration, Instant};

const GALLERY: &str = include_str!("look_opens_on/gallery.json");

#[derive(Debug, PartialEq)]
enum Focus {
    Search,
    Row(String),
}

fn row(name: &str) -> Focus {
    Focus::Row(name.into())
}

fn window(view: View, providers: Vec<Provider>) -> App {
    let mut a = App::new(
        Config {
            band: false,
            ..Config::default()
        },
        &[],
    );
    a.providers = providers;
    a.view = view;
    (a.pixels, a.window_focused, a.framed) = (true, true, true);
    a.pane_fits = scene::splits(&M, 600.0);
    a.size = scene::size(&a, &M, 600.0, 834.0);
    a
}

fn home() -> App {
    window(View::Home, vec![])
}

fn provider(label: &str, rows: &serde_json::Value) -> Provider {
    let mut p = Provider::new(label);
    p.ready = true;
    p.rows = model::rows(&rows.to_string()).unwrap();
    p
}

/// A page of rows that each open a list of their own, named as the row.
fn page(names: &[&str]) -> App {
    let mut a = window(View::Section(0), vec![provider("notes", &rows(names))]);
    a.came_from = vec![View::Home];
    a
}

fn rows(names: &[&str]) -> serde_json::Value {
    let opens = |n: &&str| json!({"id": format!("notes:{n}"), "text": n, "sign": "opens", "children": format!("spark-shell://notes/rows/{n}")});
    json!({"title": "notes", "rows": names.iter().map(opens).collect::<Vec<_>>()})
}

fn gallery() -> App {
    let uri = "spark-shell://theme/rows/gallery";
    let mut a = window(View::Folder(0, uri.into()), vec![provider("theme", &json!({"title": "theme", "rows": []}))]);
    a.came_from = vec![View::Home, View::Section(0)];
    a.folder = Some((0, uri.into(), model::rows(GALLERY).unwrap()));
    a.folder_opens_on();
    a
}

/// A frame as main.rs draws one, the lists where the last one left them.
fn paint(a: &mut App, was: &[scene::Scrolled], w: f64, h: f64) -> Scene {
    a.say_hint();
    a.size = scene::size(a, &M, w, h);
    scene::build(a, &nord(), &M, w, h, was)
}

/// What a frame shows as focused: the search by its caret and rule, a row by its bar with its ground and its name in bold. Fails
/// where a frame shows neither or both, and where the keys, by the test state, are elsewhere.
fn painted(a: &App, s: &Scene) -> Focus {
    let accent = fills(s, ACCENT);
    let search = accent.iter().any(|f| f.2 > 300.0 && f.3 == 2.0 && f.1 < 97.0);
    let bars: Vec<_> = accent.iter().filter(|f| f.2 == 3.0 && f.3 > 30.0).collect();
    let grounds = fills(s, LIT).iter().filter(|f| f.0 == 0.0 && f.3 > 30.0).count();
    let caret = s
        .steps
        .iter()
        .any(|st| matches!(st, Step::Fill { y, w, h, .. } if (*w, *h) == (M.cw, M.ch) && *y < 55.0));
    assert_eq!(caret, search, "the caret and the rule go together");
    assert_eq!(usize::from(search) + bars.len(), 1, "one focus: search {search}, rows {bars:?}");
    assert_eq!(grounds, bars.len(), "a ground under the focused row alone");
    let list = s.lists.first();
    let bold = s.steps.iter().find_map(|st| match st {
        Step::Text { text, y, bold: true, .. } if bars.iter().any(|b| *y >= b.1 && *y < b.1 + b.3) => Some(text.clone()),
        _ => None,
    });
    assert_eq!(bold.is_some(), !search, "the focused row's name alone is bold");
    assert_eq!(a.test_state().text().contains("focus=list"), !search, "the keys are where the frame says");
    if let (Some(b), Some(l)) = (bars.first(), list) {
        assert!(b.1 >= l.y && b.1 + b.3 <= l.y + l.h + 0.5, "the focused row in view: {b:?} in {l:?}");
    }
    bold.map_or(Focus::Search, Focus::Row)
}

fn focus(a: &mut App) -> Focus {
    let s = paint(a, &[], 600.0, 834.0);
    painted(a, &s)
}

fn type_words(a: &mut App, words: &str) {
    words.chars().for_each(|c| a.typed(c));
}

#[test]
fn home_goes_from_the_search_to_each_row_and_back_with_the_draft() {
    let mut a = home();
    assert_eq!(focus(&mut a), Focus::Search);
    a.down();
    assert_eq!(focus(&mut a), row("apps"), "the first Down skips no row");
    a.down();
    assert_eq!(focus(&mut a), row("files"));
    a.up();
    assert_eq!(focus(&mut a), row("apps"));
    a.up();
    assert_eq!(focus(&mut a), Focus::Search);
    // a draft and its cursor are as they were left
    type_words(&mut a, "file");
    a.left();
    a.left();
    assert_eq!((focus(&mut a), a.cursor), (Focus::Search, 2));
    a.down();
    assert!(matches!(focus(&mut a), Focus::Row(_)));
    while focus(&mut a) != Focus::Search {
        a.up();
    }
    assert_eq!((a.input.as_str(), a.cursor), ("file", 2));
}

#[test]
fn enter_at_the_empty_search_goes_to_the_row_and_the_next_opens_it() {
    let mut a = home();
    a.enter();
    assert_eq!((focus(&mut a), a.view.clone()), (row("apps"), View::Home), "nothing opens yet");
    a.enter();
    assert_eq!(a.view, View::Apps);
}

#[test]
fn left_and_right_at_the_empty_search_are_the_words() {
    let mut a = home();
    a.right();
    assert_eq!((focus(&mut a), a.view.clone()), (Focus::Search, View::Home));
}

#[test]
fn the_gallery_goes_to_the_theme_in_use_and_changes_no_theme() {
    let mut a = gallery();
    assert_eq!(focus(&mut a), Focus::Search);
    a.down();
    assert_eq!(focus(&mut a), row("Nord"), "the theme in use");
    let at = a.sel;
    a.down();
    assert_ne!(focus(&mut a), row("Nord"));
    a.up();
    focus(&mut a);
    // F3 looks at the work and Esc is back at the same row
    a.hint_key(HintKey::View);
    assert_eq!(a.view, View::Preview);
    a.escape();
    assert_eq!((focus(&mut a), a.sel), (row("Nord"), at));
    for _ in 0..at {
        a.up();
    }
    a.up();
    assert_eq!(focus(&mut a), Focus::Search);
    a.enter();
    a.enter();
    assert!(
        matches!(&a.view, View::Folder(_, uri) if uri.ends_with("/gallery/online") || uri.contains("/collection/")),
        "{:?}",
        a.view
    );
    assert!(
        a.running.is_none() && a.queue.is_empty() && a.reply.is_none(),
        "no theme changed: {:?}",
        a.reply
    );
}

#[test]
fn a_menu_under_a_menu_has_the_same_focus_and_gives_the_parents_back() {
    let mut a = page(&["alpha", "beta", "gamma"]);
    a.down();
    a.down();
    assert_eq!(focus(&mut a), row("beta"));
    a.enter();
    let View::Folder(p, uri) = a.view.clone() else { panic!("{:?}", a.view) };
    a.folder = Some((p, uri, model::rows(&rows(&["one", "two"]).to_string()).unwrap()));
    assert_eq!(focus(&mut a), Focus::Search);
    a.down();
    assert_eq!(focus(&mut a), row("one"));
    a.down();
    a.up();
    a.up();
    assert_eq!(focus(&mut a), Focus::Search);
    a.escape();
    assert_eq!(focus(&mut a), row("beta"), "Esc gives the parent's focus back");
}

#[test]
fn a_value_steps_by_the_arrows_only_while_its_row_is_focused() {
    let step = json!({"values": [{"shown": "10", "sent": "10"}, {"shown": "11", "sent": "11"}], "at": 0,
        "set": {"name": "theme_size", "arguments": {}}, "key": "to", "words": ["less", "more"]});
    let page = json!({"title": "type", "rows": [{"id": "type:size", "text": "size", "step": step}]});
    let mut a = window(View::Section(0), vec![provider("type", &page)]);
    a.right();
    assert!(a.reply.is_none(), "at the search Right moves the cursor: {:?}", a.reply);
    a.down();
    a.right();
    assert!(
        a.reply.is_some(),
        "on the row it steps the value (no provider runs here, and the reply says so)"
    );
}

#[test]
fn down_from_typed_words_goes_to_the_best_match_and_up_stays_in_the_search() {
    // the words are the start of the last name and are only inside the others
    let mut a = page(&["a memo", "the memo", "memo"]);
    type_words(&mut a, "memo");
    assert_eq!(focus(&mut a), Focus::Search);
    a.up();
    assert_eq!((focus(&mut a), a.input.as_str()), (Focus::Search, "memo"), "Up stays");
    a.down();
    assert_eq!(focus(&mut a), row("memo"), "the best match, though it is the last");
    // more lines than one: Up and Down go between them first
    let mut a = home();
    type_words(&mut a, "one");
    a.newline();
    type_words(&mut a, "two");
    a.up();
    assert_eq!((focus(&mut a), a.cursor), (Focus::Search, 3));
    a.down();
    assert_eq!((focus(&mut a), a.cursor), (Focus::Search, 7));
}

#[test]
fn up_reveals_each_row_of_a_scrolled_list_before_it_returns_to_the_search() {
    let names: Vec<String> = (0..40).map(|n| format!("note {n:02}")).collect();
    let mut a = page(&names.iter().map(String::as_str).collect::<Vec<_>>());
    let was = |s: &Scene| s.lists.iter().map(|l| l.at.clone()).collect::<Vec<_>>();
    let mut at = vec![];
    for n in &names {
        a.down();
        let s = paint(&mut a, &at, 600.0, 500.0);
        assert_eq!(painted(&a, &s), row(n));
        at = was(&s);
    }
    assert!(at[0].off > 0.0, "the list scrolled");
    for n in names.iter().rev().skip(1) {
        a.up();
        let s = paint(&mut a, &at, 600.0, 500.0);
        assert_eq!(painted(&a, &s), row(n), "the row before, brought into view");
        at = was(&s);
    }
    a.up();
    let s = paint(&mut a, &at, 600.0, 500.0);
    assert_eq!(painted(&a, &s), Focus::Search);
}

/// A window with a microphone, a word heard by it.
fn heard(mut a: App, said: Result<&str, ()>) -> App {
    (a.cfg.talk, a.voice_on, a.talk) = (true, true, Talk::Click);
    a.chip(3);
    assert_eq!(a.mode, Mode::Listening);
    if said.is_err() {
        a.escape();
    }
    a.helper(Helper::Listen, said.map(str::to_owned).map_err(|()| String::new()));
    a
}

#[test]
fn typed_pasted_and_heard_words_name_the_same_row_and_open_nothing() {
    let typed = |mut a: App| {
        type_words(&mut a, "memo");
        a
    };
    let pasted = |mut a: App| {
        a.paste("memo");
        a
    };
    let hear = |a: App| heard(a, Ok("memo\n"));
    let ways: [(&str, &dyn Fn(App) -> App); 3] = [("typed", &typed), ("pasted", &pasted), ("heard", &hear)];
    for (way, enter) in ways {
        let mut a = enter(page(&["a memo", "the memo", "memo"]));
        assert_eq!((focus(&mut a), a.input.as_str()), (Focus::Search, "memo"), "{way}");
        assert_eq!(a.view, View::Section(0), "{way}: nothing opens");
        assert_eq!(a.test_state().lit, Some(2), "{way}: the words name the last row");
        a.down();
        assert_eq!(focus(&mut a), row("memo"), "{way}");
        a.enter();
        assert_eq!(a.view, View::Folder(0, "spark-shell://notes/rows/memo".into()), "{way}");
    }
}

#[test]
fn a_cancelled_dictation_changes_nothing() {
    let mut a = home();
    type_words(&mut a, "fil");
    let (before, hint) = (focus(&mut a), a.hint());
    let mut a = heard(a, Err(()));
    assert_eq!((focus(&mut a), a.input.as_str(), a.cursor), (before, "fil", 3));
    assert_eq!(a.hint(), hint);
}

#[test]
fn enter_never_opens_a_row_that_took_the_named_ones_place_unseen() {
    let mut a = page(&["memo one", "other"]);
    type_words(&mut a, "memo");
    assert_eq!(focus(&mut a), Focus::Search);
    // replaced after the frame, before Enter: the new row takes the focus and stays shut
    a.providers[0].rows = model::rows(&rows(&["memo two", "other"]).to_string()).unwrap();
    a.enter();
    assert_eq!((a.view.clone(), focus(&mut a)), (View::Section(0), row("memo two")));
    a.enter();
    assert_eq!(a.view, View::Folder(0, "spark-shell://notes/rows/memo two".into()), "seen, it opens");
    // gone: Enter opens nothing and keeps the words
    let mut a = page(&["memo one", "other"]);
    type_words(&mut a, "memo");
    focus(&mut a);
    a.providers[0].rows = model::rows(&rows(&["other"]).to_string()).unwrap();
    a.enter();
    assert_eq!((a.view.clone(), a.input.as_str()), (View::Section(0), "memo"));
    assert!(a.reply.is_some(), "and says so");
}

#[test]
fn words_with_no_match_stay_in_the_search_and_quick_enter_opens_a_named_one() {
    let mut a = page(&["alpha", "beta"]);
    type_words(&mut a, "zzqx");
    assert!(a.picks().is_empty());
    a.down();
    assert_eq!((focus(&mut a), a.input.as_str()), (Focus::Search, "zzqx"));
    let mut a = page(&["alpha", "beta"]);
    type_words(&mut a, "beta");
    assert_eq!(a.picks().len(), 1);
    assert_eq!(focus(&mut a), Focus::Search);
    a.enter();
    assert_eq!(a.view, View::Folder(0, "spark-shell://notes/rows/beta".into()));
}

#[test]
fn a_tap_gives_the_search_its_focus_back_and_the_wheel_there_moves_none() {
    let mut a = home();
    a.down();
    a.down();
    a.focus_prompt();
    assert_eq!(focus(&mut a), Focus::Search);
    for d in [1, 1, -1] {
        a.wheel(d);
        assert_eq!((focus(&mut a), a.sel), (Focus::Search, 1), "the row it left is remembered");
    }
    a.down();
    assert_eq!(focus(&mut a), row("files"));
    a.wheel(1);
    assert_eq!(focus(&mut a), row("workspaces"), "in the list the wheel is the arrows");
    // a click on a row opens it, as it did
    let mut a = home();
    let settings = a
        .picks()
        .iter()
        .position(|it| matches!(it, Item::Dest(d) if DESTS[*d].name == "settings"))
        .unwrap();
    a.clicked(settings, Instant::now());
    assert_ne!(a.view, View::Home);
}

#[test]
fn the_wheel_scrolls_the_list_under_the_search() {
    let names: Vec<String> = (0..40).map(|n| format!("note {n:02}")).collect();
    let mut a = page(&names.iter().map(String::as_str).collect::<Vec<_>>());
    let s = paint(&mut a, &[], 600.0, 500.0);
    assert!(a.wheel_scrolls());
    let l = &s.lists[0];
    let (key, off) = s.wheeled((l.x + 10.0, l.y + 10.0), 72.0).expect("a list under the pointer");
    let mut at = vec![l.at.clone()];
    assert!(scene::scroll_to(&mut at, &key, off));
    let s = paint(&mut a, &at, 600.0, 500.0);
    assert_eq!((s.lists[0].at.off, painted(&a, &s)), (72.0, Focus::Search), "it stays where the wheel left it");
    assert_eq!(s.wheeled((l.x, l.y), -500.0).unwrap().1, 0.0, "never past its top");
    a.down();
    assert!(!a.wheel_scrolls());
    let s = paint(&mut a, &[s.lists[0].at.clone()], 600.0, 500.0);
    assert_eq!(painted(&a, &s), row("note 00"), "and Down brings its row into view");
}

#[test]
fn the_key_row_says_what_has_the_focus() {
    focus_is_said_in_the_language();
}

/// A key of the keyboard as main.rs takes it: pressed, held (its repeats) or let go.
fn key(a: &mut App, code: KeyCode, kind: KeyEventKind) {
    let k = KeyEvent::new_with_kind(code, KeyModifiers::NONE, kind);
    if !a.takes(&k) {
        return;
    }
    match (a.cfg.keys.action(k), code) {
        (Some(action), _) => a.hint_key(action),
        (None, KeyCode::Char(c)) => a.text_key(c),
        _ => {}
    }
}

fn press(a: &mut App, code: KeyCode) {
    key(a, code, KeyEventKind::Press);
    key(a, code, KeyEventKind::Release);
}

fn hold(a: &mut App, code: KeyCode, repeats: usize) {
    key(a, code, KeyEventKind::Press);
    for _ in 0..repeats {
        focus(a);
        key(a, code, KeyEventKind::Repeat);
    }
}

/// A nested menu with its rows in, the search focused.
fn nested(names: &[&str]) -> App {
    let mut a = page(&["alpha", "beta"]);
    press(&mut a, KeyCode::Down);
    press(&mut a, KeyCode::Enter);
    refresh(&mut a, names);
    a
}

#[test]
fn space_flips_no_switch_that_took_the_focused_ones_place() {
    let switches = |names: &[&str]| {
        let one = |n: &&str| {
            json!({"id": format!("notes:{n}"), "text": n, "switch": {"on": false,
                "turn_on": {"name": "notes_set", "arguments": {"on": "yes"}}, "turn_off": {"name": "notes_set", "arguments": {"on": "no"}}}})
        };
        json!({"title": "notes", "rows": names.iter().map(one).collect::<Vec<_>>()})
    };
    for bound in [true, false] {
        let mut a = window(View::Section(0), vec![provider("notes", &switches(&["one", "two"]))]);
        press(&mut a, KeyCode::Down);
        assert_eq!(focus(&mut a), row("one"));
        a.providers[0].rows = model::rows(&switches(&["two"]).to_string()).unwrap();
        let space = |a: &mut App| if bound { press(a, KeyCode::Char(' ')) } else { a.typed(' ') };
        space(&mut a);
        assert!(a.reply.is_none(), "{:?}", a.reply);
        assert_eq!(focus(&mut a), row("two"));
        space(&mut a);
        assert!(a.reply.is_some(), "seen, it is the one flipped (no provider runs here, and the reply says so)");
    }
}

/// The rows of the page shown read again.
fn refresh(a: &mut App, names: &[&str]) {
    let fresh = model::rows(&rows(names).to_string()).unwrap();
    match a.view.clone() {
        View::Folder(p, uri) => a.folder = Some((p, uri, fresh)),
        _ => a.providers[0].rows = fresh,
    }
}

type Menu<'a> = (&'a str, &'a dyn Fn(&[&str]) -> App);
const MENUS: [Menu; 2] = [("a menu", &page), ("a menu under it", &nested)];

#[test]
fn a_refresh_keeps_the_focus_on_the_same_row_wherever_it_moves() {
    let changes: [(&str, &[&str]); 3] = [
        ("inserted above", &["new", "one", "two", "three"]),
        ("removed above", &["two", "three"]),
        ("reordered", &["three", "one", "two"]),
    ];
    for (menu, open) in MENUS {
        for (what, names) in changes {
            for framed in [true, false] {
                let mut a = open(&["one", "two", "three"]);
                press(&mut a, KeyCode::Down);
                press(&mut a, KeyCode::Down);
                assert_eq!(focus(&mut a), row("two"));
                refresh(&mut a, names);
                if framed {
                    assert_eq!(focus(&mut a), row("two"), "{menu}: {what}");
                }
                press(&mut a, KeyCode::Enter);
                assert_eq!(
                    a.view,
                    View::Folder(0, "spark-shell://notes/rows/two".into()),
                    "{menu}: {what}, a frame between: {framed}"
                );
            }
        }
    }
}

#[test]
fn a_row_that_takes_the_focused_ones_place_is_shown_before_enter_opens_it() {
    for (menu, open) in MENUS {
        for (names, next) in [(["one", "three"].as_slice(), "three"), (&["one"], "one")] {
            let mut a = open(&["one", "two", "three"]);
            press(&mut a, KeyCode::Down);
            press(&mut a, KeyCode::Down);
            assert_eq!(focus(&mut a), row("two"));
            refresh(&mut a, names);
            let view = a.view.clone();
            press(&mut a, KeyCode::Enter);
            assert_eq!((a.view.clone(), focus(&mut a)), (view, row(next)), "{menu}: Enter opens nothing");
            press(&mut a, KeyCode::Enter);
            assert_eq!(a.view, View::Folder(0, format!("spark-shell://notes/rows/{next}")), "{menu}: seen, it opens");
        }
    }
}

#[test]
fn a_list_with_no_rows_leaves_the_keys_to_the_search_until_the_row_is_back() {
    let emptied = || {
        let mut a = nested(&["one", "two", "three"]);
        press(&mut a, KeyCode::Down);
        press(&mut a, KeyCode::Down);
        focus(&mut a);
        refresh(&mut a, &[]);
        assert_eq!(focus(&mut a), Focus::Search, "no row to show");
        a
    };
    let mut a = emptied();
    refresh(&mut a, &["new", "one", "two"]);
    // back, but not shown yet: Enter opens nothing
    let view = a.view.clone();
    press(&mut a, KeyCode::Enter);
    assert_eq!((a.view.clone(), focus(&mut a)), (view.clone(), row("two")));
    press(&mut a, KeyCode::Enter);
    assert_eq!(a.view, View::Folder(0, "spark-shell://notes/rows/two".into()));
    // another row in its place takes no focus, nor does the row take it from a person who went on typing
    let mut a = emptied();
    refresh(&mut a, &["other"]);
    assert_eq!(focus(&mut a), Focus::Search);
    let mut a = emptied();
    type_words(&mut a, "o");
    refresh(&mut a, &["one", "two"]);
    assert_eq!((focus(&mut a), a.input.as_str()), (Focus::Search, "o"));
}

#[test]
fn the_gallery_read_again_keeps_the_focused_work() {
    let mut a = gallery();
    press(&mut a, KeyCode::Down);
    press(&mut a, KeyCode::Down);
    let Focus::Row(work) = focus(&mut a) else { panic!("a work has the focus") };
    let (_, _, fresh) = a.folder.as_mut().unwrap();
    let at = fresh.rows.iter().position(|r| r.text == work).unwrap();
    let other = (0..fresh.rows.len())
        .rfind(|n| *n != at && fresh.rows[*n].group == fresh.rows[at].group)
        .unwrap();
    fresh.rows.swap(at, other);
    assert_eq!(focus(&mut a), row(&work));
    a.folder.as_mut().unwrap().2.rows.retain(|r| r.text != work);
    let before = (a.view.clone(), a.jobs.len());
    press(&mut a, KeyCode::Enter);
    assert_eq!((a.view.clone(), a.jobs.len()), before, "a work gone: Enter opens and applies nothing");
    assert!(a.running.is_none() && a.queue.is_empty(), "{:?}", a.reply);
    assert!(matches!(focus(&mut a), Focus::Row(_)));
}

#[test]
fn homes_results_read_again_keep_the_focused_one() {
    let mut a = home();
    a.providers = vec![provider("notes", &rows(&["memo one", "memo two", "memo three"]))];
    type_words(&mut a, "memo");
    press(&mut a, KeyCode::Down);
    press(&mut a, KeyCode::Down);
    let was = focus(&mut a);
    let Focus::Row(name) = &was else { panic!("a result has the focus") };
    let mut names = vec!["memo new", "memo one", "memo two", "memo three"];
    names.retain(|n| n != name);
    names.push(name);
    a.providers[0].rows = model::rows(&rows(&names).to_string()).unwrap();
    assert_eq!(focus(&mut a), was);
    names.pop();
    a.providers[0].rows = model::rows(&rows(&names).to_string()).unwrap();
    press(&mut a, KeyCode::Enter);
    assert_eq!(a.view, View::Home, "gone: Enter opens nothing");
}

#[test]
fn left_right_and_space_in_an_empty_nested_search_stay_in_it() {
    let mut a = nested(&["one", "two"]);
    let view = a.view.clone();
    for code in [KeyCode::Left, KeyCode::Right, KeyCode::Left] {
        press(&mut a, code);
        assert_eq!((a.view.clone(), focus(&mut a)), (view.clone(), Focus::Search), "{code:?}");
        assert!(a.reply.is_none(), "{code:?}: {:?}", a.reply);
    }
    let hints = a.key_places(1).unwrap();
    let left = |p: &spark_dialog::key_row::Place| p.live && p.actions.contains(&HintKey::Left);
    assert!(![&hints.esc, &hints.enter, &hints.third, &hints.actions].into_iter().any(left), "{hints:?}");
    press(&mut a, KeyCode::Char(' '));
    assert_eq!((a.view.clone(), focus(&mut a), a.input.as_str()), (view, Focus::Search, " "));
    press(&mut a, KeyCode::Backspace);
    // on a row Left is still the way back, and Esc is from the search
    press(&mut a, KeyCode::Down);
    focus(&mut a);
    press(&mut a, KeyCode::Left);
    assert_eq!(a.view, View::Section(0));
    let mut a = nested(&["one", "two"]);
    press(&mut a, KeyCode::Esc);
    assert_eq!(a.view, View::Section(0));
}

#[test]
fn a_held_enter_moves_the_focus_once_and_opens_nothing() {
    let mut a = home();
    hold(&mut a, KeyCode::Enter, 5);
    assert_eq!((a.view.clone(), focus(&mut a)), (View::Home, row("apps")));
    press(&mut a, KeyCode::Enter);
    assert_eq!(a.view, View::Apps, "a press of its own opens it");
    // the Enter that opens a menu goes no further into it
    let mut a = page(&["alpha", "beta"]);
    press(&mut a, KeyCode::Down);
    key(&mut a, KeyCode::Enter, KeyEventKind::Press);
    refresh(&mut a, &["one", "two"]);
    let view = a.view.clone();
    for _ in 0..5 {
        key(&mut a, KeyCode::Enter, KeyEventKind::Repeat);
        assert_eq!((a.view.clone(), focus(&mut a)), (view.clone(), Focus::Search));
    }
    // a named result that another replaced: the press shows it, its repeats do not open it
    let mut a = page(&["memo one", "other"]);
    type_words(&mut a, "memo");
    focus(&mut a);
    refresh(&mut a, &["memo two", "other"]);
    hold(&mut a, KeyCode::Enter, 5);
    assert_eq!((a.view.clone(), focus(&mut a)), (View::Section(0), row("memo two")));
}

#[test]
fn a_held_down_then_enter_opens_the_row_it_reached_once() {
    let mut a = page(&["alpha", "beta", "gamma"]);
    hold(&mut a, KeyCode::Down, 1);
    assert_eq!(focus(&mut a), row("beta"));
    hold(&mut a, KeyCode::Enter, 3);
    assert_eq!(a.view, View::Folder(0, "spark-shell://notes/rows/beta".into()));
    refresh(&mut a, &["one"]);
    key(&mut a, KeyCode::Enter, KeyEventKind::Repeat);
    assert_eq!(focus(&mut a), Focus::Search);
}

#[test]
fn the_keypads_enter_moves_the_focus_and_the_next_opens() {
    use spark_dialog::keypad::Press;
    let mut a = home();
    a.finger = true;
    a.focus_prompt();
    a.pad_press(Press::Enter);
    assert_eq!((a.view.clone(), focus(&mut a)), (View::Home, row("apps")));
    a.pad_press(Press::Enter);
    assert_eq!(a.view, View::Apps);
}

#[test]
fn a_held_backspace_clears_the_words_and_stops_at_the_empty_search() {
    let typed = |a: &mut App| type_words(a, "memo");
    // dictated words come in as pasted ones do
    let pasted = |a: &mut App| a.paste("two pasted\nor spoken lines");
    for words in [&typed as &dyn Fn(&mut App), &pasted] {
        let mut a = nested(&["one", "two"]);
        let view = a.view.clone();
        words(&mut a);
        let letters = a.input.chars().count();
        hold(&mut a, KeyCode::Backspace, letters + 5);
        assert_eq!((a.view.clone(), focus(&mut a), a.input.as_str()), (view, Focus::Search, ""));
        key(&mut a, KeyCode::Backspace, KeyEventKind::Release);
        // a press of its own goes back, one level however long it is held
        hold(&mut a, KeyCode::Backspace, 5);
        assert_eq!(a.view, View::Section(0));
    }
}

#[test]
fn the_keypads_backspace_clears_a_letter_a_tap_and_goes_back_from_the_empty_search() {
    use spark_dialog::keypad::Press;
    let mut a = nested(&["one", "two"]);
    let view = a.view.clone();
    type_words(&mut a, "me");
    for left in ["m", ""] {
        a.pad_press(Press::Delete);
        assert_eq!((a.view.clone(), a.input.as_str()), (view.clone(), left));
    }
    a.pad_press(Press::Delete);
    assert_eq!(a.view, View::Section(0));
}

#[test]
fn a_row_of_another_provider_with_the_same_id_is_another_row() {
    let found = |label: &str, opens: &str| {
        let r = json!({"id": "row:1", "text": format!("memo {opens}"), "children": format!("spark-shell://{label}/rows/{opens}")});
        provider(label, &json!({"title": label, "rows": [r]}))
    };
    let mut a = window(View::Home, vec![found("notes", "mine"), found("calendar", "theirs")]);
    type_words(&mut a, "memo");
    press(&mut a, KeyCode::Down);
    let Focus::Row(first) = focus(&mut a) else { panic!("a result has the focus") };
    let (gone, next) = if first == "memo mine" { (0, "memo theirs") } else { (1, "memo mine") };
    a.providers[gone].rows.rows.clear();
    press(&mut a, KeyCode::Enter);
    assert_eq!((a.view.clone(), focus(&mut a)), (View::Home, row(next)), "shown, not opened");
}

#[test]
fn enter_goes_to_one_of_two_rows_of_a_name_and_opens_neither() {
    let two = json!({"title": "notes", "rows": [
        {"id": "a", "text": "memo", "children": "spark-shell://notes/rows/a"},
        {"id": "b", "text": "memo", "children": "spark-shell://notes/rows/b"}]});
    let mut a = window(View::Section(0), vec![provider("notes", &two)]);
    type_words(&mut a, "memo");
    assert_eq!(focus(&mut a), Focus::Search);
    let places = a.key_places(1).unwrap();
    assert_eq!((places.enter.word.as_str(), places.enter.name.as_str()), ("list", ""), "the hint names neither");
    press(&mut a, KeyCode::Enter);
    assert_eq!((a.view.clone(), focus(&mut a)), (View::Section(0), row("memo")));
    press(&mut a, KeyCode::Enter);
    assert_eq!(a.view, View::Folder(0, "spark-shell://notes/rows/a".into()));
    // one row listed twice is no other row
    let one = json!({"id": "a", "text": "memo", "children": "spark-shell://notes/rows/a"});
    let mut a = window(View::Section(0), vec![provider("notes", &json!({"title": "notes", "rows": [one, one]}))]);
    type_words(&mut a, "memo");
    focus(&mut a);
    press(&mut a, KeyCode::Enter);
    assert_eq!(a.view, View::Folder(0, "spark-shell://notes/rows/a".into()));
}

#[test]
fn enter_only_goes_to_the_list_where_the_hint_said_so() {
    let two = |second: &str| {
        let row = |id: &str, name: &str| json!({"id": id, "text": name, "children": format!("spark-shell://notes/rows/{id}")});
        json!({"title": "notes", "rows": [row("a", "memo"), row("b", second)]})
    };
    let mut one = two("memo");
    one["rows"].as_array_mut().unwrap().pop();
    // the name is one row's alone by the time Enter is pressed: the other was renamed, or removed
    for (what, now) in [("renamed", two("memo second")), ("removed", one)] {
        let mut a = window(View::Section(0), vec![provider("notes", &two("memo"))]);
        type_words(&mut a, "memo");
        assert_eq!(focus(&mut a), Focus::Search);
        assert_eq!(a.key_places(1).unwrap().enter.word, "list", "{what}");
        a.providers[0].rows = model::rows(&now.to_string()).unwrap();
        press(&mut a, KeyCode::Enter);
        assert_eq!((a.view.clone(), focus(&mut a)), (View::Section(0), row("memo")), "{what}");
        press(&mut a, KeyCode::Enter);
        assert_eq!(a.view, View::Folder(0, "spark-shell://notes/rows/a".into()), "{what}");
    }
}

/// A way to the list, by its name.
type Way = (&'static str, fn(&mut App));

/// A page of settings, an amount and a pick, by a provider whose calls are heard.
fn settings(muted: bool) -> (App, Receiver<serde_json::Value>) {
    let row = |id: &str, row_kind: &str, kind: &str| {
        let values = ["10", "20", "30"].map(|v| json!({"shown": v, "sent": v}));
        json!({"id": id, "text": id, "muted": muted, "row_kind": row_kind, "step": {"kind": kind, "values": values, "at": 1, "set": {"name": "sound_set", "arguments": {"id": id}}, "key": "value", "words": ["less", "more"]}})
    };
    let page = json!({"title": "sound", "rows": [row("other", "amount", "amount"), row("volume", "amount", "amount"), row("device", "choice", "pick")]});
    let mut p = provider("sound", &page);
    p.tools = model::tools(&json!({"tools": [{"name": "sound_set", "inputSchema": {"type": "object"}, "annotations": {"destructiveHint": false}}]}));
    let mut a = window(View::Section(0), vec![p]);
    let (heard, calls) = std::sync::mpsc::channel();
    let (tx, _) = std::sync::mpsc::sync_channel(8);
    let script: Script = Box::new(move |v, _| {
        if v["method"] == "tools/call" {
            let _ = heard.send(v.clone());
        }
    });
    a.servers.push(stub(0, "sound", script, tx));
    (a, calls)
}

#[test]
fn a_setting_found_takes_the_focus_by_enter_down_and_the_hint_and_keeps_the_words() {
    let click = |a: &mut App| {
        let action = a.key_places(1).unwrap().enter.actions[0];
        a.hint_key(action);
    };
    let ways: [Way; 3] = [
        ("Enter", |a| press(a, KeyCode::Enter)),
        ("Down", |a| press(a, KeyCode::Down)),
        ("the hint", click),
    ];
    for (name, muted) in [("volume", false), ("volume", true), ("device", false), ("device", true)] {
        for (way, go) in ways {
            let what = format!("{way} on {name}, muted {muted}");
            let (mut a, calls) = settings(muted);
            type_words(&mut a, name);
            a.left();
            a.left();
            assert_eq!((focus(&mut a), a.key_places(1).unwrap().enter.word.as_str()), (Focus::Search, "list"), "{what}");
            go(&mut a);
            assert_eq!(focus(&mut a), row(name), "{what}");
            assert_eq!((a.input.as_str(), a.cursor), (name, name.len() - 2), "{what}: the words and the cursor stay");
            press(&mut a, KeyCode::Up);
            assert_eq!(
                (focus(&mut a), a.input.as_str(), a.cursor),
                (Focus::Search, name, name.len() - 2),
                "{what}, then Up"
            );
            assert!(calls.recv_timeout(Duration::from_millis(60)).is_err(), "{what}: nothing is set");
        }
    }
}

#[test]
fn the_next_enter_on_a_setting_found_opens_a_picks_names_and_sets_nothing() {
    for (name, muted, opens) in [
        ("volume", false, false),
        ("volume", true, false),
        ("device", false, true),
        ("device", true, false),
    ] {
        let (mut a, calls) = settings(muted);
        type_words(&mut a, name);
        focus(&mut a);
        press(&mut a, KeyCode::Enter);
        focus(&mut a);
        assert_eq!(
            a.key_places(1).unwrap().enter.word == "open",
            opens,
            "{name}, muted {muted}: the key row says it"
        );
        press(&mut a, KeyCode::Enter);
        assert_eq!(matches!(a.view, View::Folder(..)), opens, "{name}, muted {muted}");
        if !opens {
            assert_eq!(focus(&mut a), row(name), "{name}, muted {muted}");
            let n = a.sel;
            a.clicked(n, std::time::Instant::now());
            assert_eq!(
                (focus(&mut a), a.input.as_str()),
                (row(name), name),
                "{name}, muted {muted}: a click keeps the words too"
            );
            press(&mut a, KeyCode::Up);
            assert_eq!(
                (focus(&mut a), a.input.as_str(), a.cursor),
                (Focus::Search, name, name.len()),
                "{name}, muted {muted}"
            );
        }
        assert!(calls.recv_timeout(Duration::from_millis(60)).is_err(), "{name}, muted {muted}: nothing is set");
    }
    let (mut a, calls) = settings(false);
    type_words(&mut a, "volume");
    press(&mut a, KeyCode::Down);
    press(&mut a, KeyCode::Right);
    assert!(calls.recv_timeout(Duration::from_secs(2)).is_ok(), "a call made is heard");
}

#[test]
fn a_muted_row_found_does_what_the_hint_says() {
    let switch = |id: &str| json!({"id": id, "text": "night light", "muted": true, "row_kind": "switch", "switch": {"on": false, "turn_on": {"name": "light_on"}, "turn_off": {"name": "light_off"}}});
    for (rows, list) in [(json!([switch("a")]), false), (json!([switch("a"), switch("b")]), true)] {
        let mut a = window(View::Section(0), vec![provider("light", &json!({"title": "light", "rows": rows}))]);
        type_words(&mut a, "night");
        focus(&mut a);
        let enter = a.key_places(1).unwrap().enter;
        assert_eq!((enter.word == "list", enter.live), (list, list), "{enter:?}");
        press(&mut a, KeyCode::Enter);
        assert_eq!((focus(&mut a) == row("night light"), a.input.as_str()), (list, "night"));
        assert_eq!((a.reply.clone(), a.under_way()), (None, false), "nothing turns");
    }
}

/// Every row of every recorded page by its own words, as it is and muted: where the key row says Enter goes to the list,
/// the focus moves and nothing else does.
#[test]
fn enter_moves_the_focus_alone_wherever_the_hint_says_list() {
    let mut said = 0;
    for (label, rows) in page_fixtures() {
        for muted in [false, true] {
            let mut page = page_app(&label, &rows, 600.0, 834.0);
            page.providers[0].rows.rows.iter_mut().for_each(|r| r.muted |= muted);
            let mut words: Vec<String> = page.providers[0].rows.rows.iter().map(|r| r.text.to_lowercase()).collect();
            words.extend([String::new(), " ".into()]);
            for words in words {
                let mut a = page_app(&label, &rows, 600.0, 834.0);
                a.providers[0].rows = page.providers[0].rows.clone();
                type_words(&mut a, &words);
                a.left();
                a.say_hint();
                if !a.line_focus() || a.key_places(1).is_none_or(|p| p.enter.word != "list") {
                    continue;
                }
                said += 1;
                let what = format!("{label}, {words:?}, muted {muted}");
                let state = |a: &App| {
                    (
                        a.view.clone(),
                        a.mode.clone(),
                        a.input.clone(),
                        a.cursor,
                        a.reply.clone(),
                        a.jobs.len(),
                        a.under_way(),
                    )
                };
                let was = state(&a);
                press(&mut a, KeyCode::Enter);
                assert!(a.list_focus(), "{what}: the list has the keys");
                assert_eq!(state(&a), was, "{what}");
            }
        }
    }
    assert!(said > 200, "{said} times");
}

/// The same rows with the list holding the keys: where the key row offers no Enter, Enter changes nothing, words typed
/// or none, and Up goes back to the words.
#[test]
fn enter_changes_nothing_on_a_row_whose_hint_offers_none() {
    let mut said = (0, 0);
    let mut wrong = vec![];
    for (label, rows) in page_fixtures() {
        for muted in [false, true] {
            let mut page = page_app(&label, &rows, 600.0, 834.0);
            page.providers[0].rows.rows.iter_mut().for_each(|r| r.muted |= muted);
            let mut words: Vec<String> = page.providers[0].rows.rows.iter().map(|r| r.text.to_lowercase()).collect();
            words.push(String::new());
            for words in words {
                let mut a = page_app(&label, &rows, 600.0, 834.0);
                a.providers[0].rows = page.providers[0].rows.clone();
                type_words(&mut a, &words);
                a.left();
                let cursor = a.cursor;
                press(&mut a, KeyCode::Down);
                for n in 0..a.picks().len() {
                    let at = focus(&mut a);
                    let enter = a.key_places(1).map(|p| p.enter).unwrap_or_default();
                    if a.list_focus() && (!enter.live || (enter.word.is_empty() && enter.name.is_empty())) {
                        let state = |a: &App| {
                            (
                                a.view.clone(),
                                a.mode.clone(),
                                a.input.clone(),
                                a.cursor,
                                a.reply.clone(),
                                a.jobs.len(),
                                a.under_way(),
                            )
                        };
                        let was = state(&a);
                        press(&mut a, KeyCode::Enter);
                        said.0 += 1;
                        said.1 += usize::from(!words.is_empty());
                        if state(&a) != was || focus(&mut a) != at {
                            wrong.push(format!("{label}, {words:?}, muted {muted}, row {n} {at:?}: {:?}", state(&a)));
                            break;
                        }
                    }
                    press(&mut a, KeyCode::Down);
                }
                for _ in 0..a.picks().len() {
                    press(&mut a, KeyCode::Up);
                }
                if a.input != words || a.cursor != cursor {
                    wrong.push(format!("{label}, {words:?}, muted {muted}: Up finds {:?} at {}", a.input, a.cursor));
                }
            }
        }
    }
    assert!(wrong.is_empty(), "{} wrong\n{}", wrong.len(), wrong.join("\n"));
    assert!(said.0 > 150 && said.1 > 80, "{said:?} times");
}

#[test]
fn a_downloaded_model_keeps_the_focus_wherever_it_moves() {
    let models = |names: &[(&str, &str)]| names.iter().map(|(n, s)| (n.to_string(), s.to_string())).collect::<Vec<_>>();
    let mut a = window(View::Models, vec![]);
    a.came_from = vec![View::Home];
    a.models = models(&[("small", "serving"), ("medium", "downloaded"), ("large", "downloaded")]);
    press(&mut a, KeyCode::Down);
    press(&mut a, KeyCode::Down);
    assert_eq!(focus(&mut a), row("medium"));
    a.models = models(&[("large", "downloaded"), ("small", "serving"), ("medium", "serving")]);
    assert_eq!(focus(&mut a), row("medium"), "its place and its state are others, not the model");
    a.models = models(&[("large", "downloaded"), ("small", "serving")]);
    let jobs = a.jobs.len();
    press(&mut a, KeyCode::Enter);
    assert_eq!(a.jobs.len(), jobs, "gone: no other is chosen");
}

/// The page of a provider that answers for its rows, and those rows, to change.
struct Served {
    a: App,
    rx: std::sync::mpsc::Receiver<spark_dialog::mcp::Incoming>,
    names: std::sync::Arc<std::sync::Mutex<Vec<&'static str>>>,
}

impl Served {
    fn new(names: &[&'static str]) -> Self {
        let (mut a, rx, tx) = app_with(&["storage"]);
        let names = std::sync::Arc::new(std::sync::Mutex::new(names.to_vec()));
        let now = names.clone();
        let script: Script = Box::new(move |v, send| {
            if let Some(r) = ordinary("storage", v, &json!([]), &rows(&now.lock().unwrap())) {
                send(r);
            }
        });
        a.servers.push(stub(0, "storage", script, tx));
        a.start();
        assert!(pump(&mut a, &rx, |a| a.providers[0].ready));
        (a.view, a.came_from) = (View::Section(0), vec![View::Home]);
        (a.pixels, a.window_focused, a.framed) = (true, true, true);
        Served { a, rx, names }
    }

    /// The provider says its rows changed, and the page reads them again.
    fn refresh(&mut self, names: &[&'static str]) {
        *self.names.lock().unwrap() = names.to_vec();
        let said = json!({"jsonrpc": "2.0", "method": "notifications/resources/updated", "params": {"uri": "spark-shell://storage/rows"}});
        self.a.incoming(spark_dialog::mcp::Incoming::Msg(0, said));
        let read = |a: &App| a.providers[0].rows.rows.iter().map(|r| r.text.clone()).collect::<Vec<_>>() == names;
        assert!(pump(&mut self.a, &self.rx, read), "read again");
    }
}

/// What a frame shows with nothing done before it: the handler alone left the focus right.
fn painted_as_left(a: &mut App) -> Focus {
    a.say_hint(); // as the loop does before a frame
    let s = frame(a, 600.0, 834.0);
    painted(a, &s)
}

#[test]
fn the_found_row_removed_by_a_refresh_leaves_the_focus_in_the_search_with_its_words() {
    let mut p = Served::new(&["one", "two", "three"]);
    type_words(&mut p.a, "two");
    press(&mut p.a, KeyCode::Down);
    assert_eq!(focus(&mut p.a), row("two"));
    p.refresh(&["one", "three"]);
    assert_eq!((painted_as_left(&mut p.a), p.a.input.as_str()), (Focus::Search, "two"));
}

#[test]
fn down_goes_back_to_the_row_the_list_remembers_wherever_a_refresh_moved_it() {
    let mut p = Served::new(&["one", "two", "three"]);
    press(&mut p.a, KeyCode::Down);
    press(&mut p.a, KeyCode::Down);
    assert_eq!(focus(&mut p.a), row("two"));
    p.a.focus_prompt();
    assert_eq!(focus(&mut p.a), Focus::Search);
    p.refresh(&["new", "one", "two", "three"]);
    press(&mut p.a, KeyCode::Down);
    assert_eq!(painted_as_left(&mut p.a), row("two"));
}

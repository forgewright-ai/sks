// One focus at any moment: the search or one row. What a frame paints, what the keys do and what the key row says agree.
mod common;
use common::*;
use serde_json::json;
use spark_dialog::app::{App, Config, Helper, HintKey, Item, Mode, Provider, Talk, View, DESTS};
use spark_dialog::draw::Step;
use spark_dialog::model;
use spark_dialog::scene::{self, Scene};
use std::time::Instant;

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

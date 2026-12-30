//! Home's own keypad and what it leaves of the window: it has its room under the results, never over them.
mod common;
use common::*;
use ratatui::crossterm::event::{KeyCode, KeyEvent, KeyEventKind, KeyModifiers};
use serde_json::json;
use spark_dialog::app::{App, Dock, Helper, HintKey, Mode, View};
use spark_dialog::scene::{self, Scene, Scrolled, Target};

fn home(rows: usize) -> App {
    keypad_home(&(0..rows).map(|n| format!("memo {n:02}")).collect::<Vec<_>>())
}

fn paint(a: &mut App, (w, h): (f64, f64), was: &[Scrolled]) -> Scene {
    a.say_hint();
    a.size = scene::size(a, &M, w, h);
    scene::build(a, &nord(), &M, w, h, was)
}

fn at(s: &Scene) -> Vec<Scrolled> {
    s.lists.iter().map(|l| l.at.clone()).collect()
}

fn key(a: &mut App, code: KeyCode, kind: KeyEventKind) {
    let k = KeyEvent::new_with_kind(code, KeyModifiers::NONE, kind);
    if a.takes(&k) {
        a.hint_key(a.cfg.keys.action(k).unwrap());
    }
}

#[test]
fn every_result_is_seen_reached_and_tapped_over_the_keypad() {
    results_stand_over_the_keypad();
}

#[test]
fn the_control_with_the_keys_is_seen_over_the_keypad() {
    the_focus_on_the_line_is_seen(false);
}

#[test]
fn a_name_is_cut_as_before_with_no_keypad() {
    let mut a = home(1);
    a.attachment = Some("/data/quarterly-report-for-the-board-final.pdf".into());
    (a.cfg.plus, a.providers[0].label) = (true, "files".into());
    a.keypad_away();
    let s = paint(&mut a, (360.0, 640.0), &[]);
    let name = spark_dialog::scrub::cut_middle("quarterly-report-for-the-board-final.pdf", 16);
    assert!(words(&s).iter().any(|w| w.0 == name));
}

#[test]
fn keys_are_a_fingers_and_set_by_the_window_alone() {
    let high = |size: (f64, f64), rows: usize| {
        let mut a = home(rows);
        let s = paint(&mut a, size, &[]);
        let keys: Vec<_> = s.hits.iter().filter(|h| matches!(h.target, Target::Pad(_))).cloned().collect();
        let least = |f: &dyn Fn(&scene::Hit) -> f64| keys.iter().map(f).fold(f64::INFINITY, f64::min);
        (least(&|k| k.w), least(&|k| k.h))
    };
    for (size, want) in [
        ((512.0, 670.0), (46.0, 44.0)),
        ((360.0, 640.0), (36.0, 44.0)),
        ((360.0, 400.0), (36.0, 37.0)),
        ((670.0, 400.0), (46.0, 37.0)),
        ((800.0, 512.0), (46.0, 44.0)),
    ] {
        for rows in [0, 1, 40] {
            assert_eq!(high(size, rows), want, "{size:?}, {rows} results");
        }
    }
}

#[test]
fn a_window_under_the_five_sizes_keeps_one_whole_result() {
    for points in [6.0, 8.0, 9.0, 10.0, 11.0] {
        let m = at_points(points);
        let (w, h) = (spark_dialog::app::MIN_WIDTH as f64 * m.cw, spark_dialog::app::MIN_HEIGHT as f64 * m.ch);
        let mut a = home(12);
        a.say_hint();
        a.size = scene::size(&a, &m, w, h);
        let s = scene::build(&a, &nord(), &m, w, h, &[]);
        let pad = s.hits.iter().find(|h| h.target == Target::PadAir).expect("the keypad").y;
        let l = &s.lists[0];
        assert!(l.y + l.h <= pad && l.h >= 44.0, "{points}: {l:?} over {pad}");
        assert!(s.hits.iter().any(|h| h.target == Target::Pick(0) && h.h >= 44.0), "{points}");
        let k = s.hits.iter().find(|h| h.target == Target::Pad(spark_dialog::keypad::Press::Char('q'))).unwrap();
        assert!(k.w > 0.0 && k.h > 0.0);
    }
}

#[test]
fn esc_puts_the_keypad_away_first_and_held_does_no_more() {
    let mut a = keypad_search("a");
    a.left();
    let s = paint(&mut a, (512.0, 670.0), &[]);
    let mut was = at(&s);
    scene::scroll_to(&mut was, &s.lists[0].at.key, 44.0);
    let s = paint(&mut a, (512.0, 670.0), &was);
    assert!(words(&s).iter().any(|w| w.0 == "hide" && w.2 > 600.0), "the key row says what Esc does");
    let stood = (a.input.clone(), a.cursor, a.sel, a.in_list);
    key(&mut a, KeyCode::Esc, KeyEventKind::Press);
    assert!(!a.keypad_up());
    for _ in 0..20 {
        let s = paint(&mut a, (512.0, 670.0), &was);
        assert_eq!(s.lists[0].at.off, 44.0, "the list stands where it was");
        was = at(&s);
        key(&mut a, KeyCode::Esc, KeyEventKind::Repeat);
        assert_eq!((a.input.clone(), a.cursor, a.sel, a.in_list), stood);
    }
    key(&mut a, KeyCode::Esc, KeyEventKind::Release);
    // it comes back over the same words and the same place
    a.focus_prompt();
    let s = paint(&mut a, (512.0, 670.0), &was);
    assert!(a.keypad_up());
    assert_eq!((s.lists[0].at.off, a.input.as_str()), (44.0, "a"));
    key(&mut a, KeyCode::Esc, KeyEventKind::Press);
    key(&mut a, KeyCode::Esc, KeyEventKind::Release);
    key(&mut a, KeyCode::Esc, KeyEventKind::Press);
    assert_eq!((a.input.as_str(), a.view.clone()), ("", View::Home), "a new Esc clears the words");
    // a held Esc with no keypad is as it was
    a.set_draft("memo");
    key(&mut a, KeyCode::Esc, KeyEventKind::Repeat);
    assert_eq!(a.input, "");
}

#[test]
fn esc_on_a_secret_cancels_at_once() {
    let mut a = home(1);
    a.mode = Mode::Pair {
        prov: 0,
        id: json!(1),
        message: "pair".into(),
        kind: "passkey".into(),
    };
    a.focus_prompt();
    assert!(a.keypad_up());
    a.hint_key(HintKey::Escape);
    assert_eq!((&a.mode, a.keypad_up()), (&Mode::Normal, false));
}

#[test]
fn the_focused_row_is_whole_over_the_keypad_as_the_arrows_move_it() {
    let mut a = home(12);
    let size = (360.0, 400.0);
    let mut was = vec![];
    for back in [false, true] {
        for _ in 0..a.picks().len() - usize::from(back) {
            if back {
                a.up();
            } else {
                a.down();
            }
            let s = paint(&mut a, size, &was);
            assert!(a.keypad_up() && a.list_focus());
            let (l, pad) = (&s.lists[0], s.hits.iter().find(|h| h.target == Target::PadAir).unwrap());
            let row = s.hits.iter().find(|h| h.target == Target::Pick(a.sel)).expect("the focused row is drawn");
            assert!(
                row.h >= 44.0 && row.y >= l.y && row.y + row.h <= (l.y + l.h).min(pad.y),
                "{row:?} in {l:?} over {pad:?}"
            );
            was = at(&s);
        }
    }
}

#[test]
fn a_docked_keyboard_and_a_mouse_leave_the_window_whole() {
    let plain = |a: &mut App| {
        a.keypad_away();
        paint(a, (512.0, 670.0), &[]).icon_clip
    };
    let whole = plain(&mut home(12));
    // a click on the line
    let mut a = home(12);
    a.keypad_away();
    a.finger = false;
    a.focus_prompt();
    assert_eq!(paint(&mut a, (512.0, 670.0), &[]).icon_clip, whole);
    // the desktop's keyboard comes: home's own takes no room as well
    let asked = || {
        let mut a = home(12);
        a.keypad_away();
        (a.dock_able, a.cfg.spark_shell) = (true, "/nowhere/spark-shell".into());
        a.focus_prompt();
        assert_eq!((&a.dock, a.keypad_up()), (&Dock::Asked, false));
        a
    };
    let mut a = asked();
    assert_eq!(paint(&mut a, (512.0, 670.0), &[]).icon_clip, whole);
    a.helper(Helper::Dock, Ok("home is above the on-screen keyboard".into()));
    let s = paint(&mut a, (512.0, 670.0), &[]);
    assert!(s.icon_clip == whole && !s.hits.iter().any(|h| h.target == Target::PadAir));
    // refused: home's own, its room taken once
    let mut a = asked();
    a.helper(Helper::Dock, Err("too little room".into()));
    let s = paint(&mut a, (512.0, 670.0), &[]);
    assert_eq!(s.icon_clip, paint(&mut home(12), (512.0, 670.0), &[]).icon_clip);
    assert_eq!(s.icon_clip.3, whole.3 - 245.0);
}

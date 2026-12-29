//! What a row is, wherever its list moves it, and which one the person was last shown under the keys. Rows are read
//! again at any time: a key, a click and the hint find their row by this, never by its place or its words.
use crate::app::{ClickPage, Found, Item};
use crate::display::screens::{Map, Screen};
use crate::model::{Call, Row, Step, StepValue};

/// What a row is: two are the same row when these are equal, whatever their place, their words or their count.
#[derive(Clone, Debug, PartialEq)]
pub enum RowId {
    /// A provider's row, by whose it is and its id there: another provider may use the same id.
    Of(usize, String),
    App(crate::apps::Action),
    File(crate::files::Action),
    Model(String),
    /// A step of a row, or of a plan.
    Step(Call),
    More(Found),
    /// A line of the details beside a list, by the row they are of.
    Detail(Box<RowId>, usize),
    /// A row of the dialog's own, which says all it is.
    Own(Item),
}

impl RowId {
    /// The id its provider gave it.
    pub fn given(&self) -> Option<&str> {
        match self {
            RowId::Of(_, id) => Some(id),
            _ => None,
        }
    }
}

/// Everything an input on a row could do, as the row stood at one moment. A `RowId` says which row has the focus; this
/// alone says whether an input may act: the two are never used for one another.
#[derive(Clone, Debug, PartialEq)]
pub struct ActionSnapshot<'a> {
    pub id: RowId,
    does: Does<'a>,
}

#[derive(Clone, Debug, PartialEq)]
pub(crate) enum Does<'a> {
    /// What a provider's row does.
    Row(RowAction<'a>),
    /// A switch of the dialog's own, and the way it stands.
    Switch(bool),
    /// An app opened: its launcher, and how it is to open.
    Launch(String, String),
    /// A line of a file's actions, and the file it is of.
    Line(crate::files::Action, Option<RowAction<'a>>),
    /// All it does is in its id.
    Itself,
}

impl<'a> ActionSnapshot<'a> {
    pub(crate) fn new(id: RowId, does: Does<'a>) -> Self {
        ActionSnapshot { id, does }
    }

    /// The provider's row it is of; none for a line of the dialog's own.
    pub(crate) fn row(&self) -> Option<&Row> {
        match &self.does {
            Does::Row(row) => Some(row.row()),
            _ => None,
        }
    }

    /// Kept past the rows it was taken from.
    pub fn keep(self) -> ActionSnapshot<'static> {
        let does = match self.does {
            Does::Row(row) => Does::Row(row.keep()),
            Does::Line(action, row) => Does::Line(action, row.map(RowAction::keep)),
            Does::Switch(on) => Does::Switch(on),
            Does::Launch(launcher, mode) => Does::Launch(launcher, mode),
            Does::Itself => Does::Itself,
        };
        ActionSnapshot { id: self.id, does }
    }
}

/// A provider's row, equal to another where an input on either does the same.
#[derive(Clone, Debug)]
pub(crate) enum RowAction<'a> {
    Now(&'a Row),
    Kept(Box<Row>),
}

impl RowAction<'_> {
    fn row(&self) -> &Row {
        match self {
            RowAction::Now(row) => row,
            RowAction::Kept(row) => row,
        }
    }

    fn keep(self) -> RowAction<'static> {
        RowAction::Kept(match self {
            RowAction::Now(row) => Box::new(row.clone()),
            RowAction::Kept(row) => row,
        })
    }
}

impl PartialEq for RowAction<'_> {
    /// Every field of a row counts but those named here as shown only. There is no `..`: a field added to `Row` does not
    /// build until it is put on one side or the other.
    fn eq(&self, other: &Self) -> bool {
        let Row {
            id,
            sign, // "check" on a row set in place: Enter has nothing to set
            tool,
            watch,
            job,
            more,
            children,
            group,  // files offer other steps under "recent", and "this folder" lends its own
            swatch, // the color a picker starts from, as `chip` and `against` are
            against,
            pick,
            date,
            chip,
            step,
            switch,
            place,
            skip,
            quiet,
            look,
            delete,
            preview,
            page,
            film,
            key,
            value,
            at,
            muted,
            end,
            back,
            choice,
            object,
            when_model,
            map,
            kind,
            state,
            signal,
            // shown only: the words of a row change by themselves (a window's title, a stopwatch), and what it acts on is
            // in its id and its calls; a question says the name it finds when it is asked
            text: _,
            also: _,    // the words a search finds it by
            columns: _, // a time left, a size, a job's progress
            wide: _,    // the same, in a wide list
            line: _,    // its words in the status row
            until: _,   // what its time left is counted to
            since: _,   // what its time run is counted from
            front: _,   // where the light starts, before any input
        } = self.row();
        let o = other.row();
        *id == o.id
            && *sign == o.sign
            && *tool == o.tool
            && *watch == o.watch
            && *job == o.job
            && *more == o.more
            && *children == o.children
            && *group == o.group
            && *swatch == o.swatch
            && *against == o.against
            && *pick == o.pick
            && *date == o.date
            && *chip == o.chip
            && same(step, &o.step, same_step)
            && *switch == o.switch
            && *place == o.place
            && *skip == o.skip
            && *quiet == o.quiet
            && *look == o.look
            && *delete == o.delete
            && *preview == o.preview
            && *page == o.page
            && *film == o.film
            && *key == o.key
            && *value == o.value
            && *at == o.at
            && *muted == o.muted
            && *end == o.end
            && *back == o.back
            && *choice == o.choice
            && *object == o.object
            && *when_model == o.when_model
            && same(map, &o.map, same_map)
            && *kind == o.kind
            && *state == o.state
            // its level moves by itself; its lock says a password is asked
            && signal.map(|s| s.lock) == o.signal.map(|s| s.lock)
    }
}

fn same<T>(a: &Option<T>, b: &Option<T>, one: fn(&T, &T) -> bool) -> bool {
    match (a, b) {
        (Some(a), Some(b)) => one(a, b),
        (None, None) => true,
        _ => false,
    }
}

fn same_step(a: &Step, b: &Step) -> bool {
    let Step {
        values,
        at,
        set,
        key,
        words,
        number,
        kind,
        none,
    } = a;
    values.len() == b.values.len()
        && values.iter().zip(&b.values).all(|(a, b)| same_value(a, b))
        && *at == b.at
        && *set == b.set
        && *key == b.key
        && *words == b.words
        && *number == b.number
        && *kind == b.kind
        && *none == b.none
}

fn same_value(a: &StepValue, b: &StepValue) -> bool {
    let StepValue {
        shown,
        sent,
        specimen,
        tool,
        columns: _, // the time in a zone, which moves by itself
        group,
        more,
    } = a;
    *shown == b.shown && *sent == b.sent && *specimen == b.specimen && *tool == b.tool && *group == b.group && *more == b.more
}

fn same_map(a: &Map, b: &Map) -> bool {
    let Map { screens, step } = a;
    *step == b.step && screens.len() == b.screens.len() && screens.iter().zip(&b.screens).all(|(a, b)| same_screen(a, b))
}

fn same_screen(a: &Screen, b: &Screen) -> bool {
    let Screen {
        name,
        text,
        rect,
        on,
        main,
        picture: _, // what the screen shows now
        children,
    } = a;
    *name == b.name && *text == b.text && *rect == b.rect && *on == b.on && *main == b.main && *children == b.children
}

/// The lists a frame draws rows of: a row's number counts within its own.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum List {
    /// The page's own.
    Page,
    /// The page of the setting lit, drawn beside the settings.
    Setting,
    /// The other pane of files.
    OtherPane,
    /// The list that waits beside open details.
    Behind,
    /// The details beside a list.
    Details,
    /// The one row whose page is shown.
    Shown,
}

/// A row by where it is drawn: its list, and its number there.
pub type Spot = (List, usize);

/// What the last frame showed a person: every row an input could be meant for, and what it did. Only a frame writes it;
/// a key does not, since what a key brings has not been seen yet.
#[derive(Clone, Debug)]
pub(crate) struct Frame {
    pub page: Page,
    pub keys: Keys,
    /// The row with the keys, or the one the words were said to name.
    pub lit: Option<ActionSnapshot<'static>>,
    /// The action lit in the panel, where one stood.
    pub panel: Option<usize>,
    pub lists: Vec<(List, Vec<ActionSnapshot<'static>>)>,
}

impl Frame {
    pub fn rows(&self, list: List) -> &[ActionSnapshot<'static>] {
        self.lists.iter().find(|(l, _)| *l == list).map_or(&[], |(_, rows)| rows)
    }
}

/// Who holds the keys, as Enter finds them.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Keys {
    /// The list, on its row.
    List,
    /// The line, whose words name a row.
    Words,
    /// The line: the list only remembers a row.
    Line,
}

/// The page a row is on, and whether a file or a folder is picked there.
pub(crate) type Page = (ClickPage, bool);

/// Where the focus was left: the page, who held the keys, and the row, the one the list remembers too. It keeps the
/// focus on its row, and lets nothing act.
#[derive(Clone, Debug)]
pub(crate) struct Left {
    pub page: Page,
    pub keys: Keys,
    pub at: usize,
    pub row: Option<RowId>,
}

#[cfg(test)]
mod tests {
    use crate::app::{App, Config, HintKey, Provider, View};
    use serde_json::json;

    /// The lists built while the row with the keys is found again among `n` rows, moved to the other end, and Enter
    /// opens it.
    fn builds(n: usize) -> usize {
        let row = |k: usize| json!({"id": format!("r{k}"), "text": format!("row {k}"), "children": format!("spark-shell://notes/rows/{k}")});
        let mut a = App::new(Config::default(), &[]);
        let mut p = Provider::new("notes");
        p.ready = true;
        p.rows = crate::model::rows(&json!({"title": "notes", "rows": (0..n).map(row).collect::<Vec<_>>()}).to_string()).unwrap();
        a.providers = vec![p];
        (a.view, a.pixels) = (View::Section(0), true);
        a.hint_key(HintKey::Down);
        a.say_hint();
        a.providers[0].rows.rows.reverse();
        a.lists_built.set(0);
        a.say_hint();
        a.hint_key(HintKey::Enter);
        assert_eq!(a.view, View::Folder(0, "spark-shell://notes/rows/0".into()));
        a.lists_built.get()
    }

    #[test]
    fn finding_a_row_again_builds_no_list_for_each_row() {
        assert_eq!(builds(100), builds(3));
        assert!(builds(100) < 40, "{}", builds(100));
    }
}

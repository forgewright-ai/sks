//! What a row is, wherever its list moves it, and which one the person was last shown under the keys. Rows are read
//! again at any time: a key, a click and the hint find their row by this, never by its place or its words.
use crate::app::{ClickPage, Found, Item};
use crate::model::{Call, Row};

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

/// A row as it was shown: what it is, what it opens, and the steps it runs, in the order its actions list them.
#[derive(Clone, Debug, PartialEq)]
pub struct Known {
    pub id: RowId,
    opens: Option<String>,
    runs: Vec<Call>,
}

impl Known {
    /// A row whose own id says what it does.
    pub fn plain(id: RowId) -> Self {
        Known { id, opens: None, runs: vec![] }
    }

    pub fn of(id: RowId, row: &Row) -> Self {
        Known {
            id,
            opens: row.children.clone(),
            runs: row
                .switch
                .iter()
                .map(|s| s.flip())
                .chain(row.tool.iter().chain(&row.more).chain(&row.delete).cloned())
                .collect(),
        }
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

/// What the person last saw or did: the page, who held the keys, and the row, the one the list remembers too.
#[derive(Clone, Debug)]
pub(crate) struct Shown {
    pub page: Page,
    pub keys: Keys,
    pub at: usize,
    pub row: Option<Known>,
}

impl Shown {
    /// The row the words were shown to name.
    pub fn named(&self) -> Option<&Known> {
        self.row.as_ref().filter(|_| self.keys == Keys::Words)
    }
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

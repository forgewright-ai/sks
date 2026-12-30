//! What an input does, decided whole before any of it runs: the rows and the calls themselves, never a place in a list
//! to look up again.
use crate::app::{Held, Item, Picking, Step, View};
use crate::model::{Call, Pick, Row};
use crate::preview::Preview;

/// What the prompt and the light give up first, in this order, then the act.
#[derive(Default)]
pub(crate) struct Operation {
    /// The row the words named is forgotten: a later answer put another in its place.
    pub(crate) forget_hint: bool,
    /// The pick that takes the light, where the words of a file pick find one.
    pub(crate) light: Option<usize>,
    pub(crate) drop_staged: bool,
    pub(crate) drop_words: bool,
    pub(crate) act: Act,
}

impl From<Act> for Operation {
    fn from(act: Act) -> Self {
        Operation { act, ..Operation::default() }
    }
}

#[derive(Default)]
pub(crate) enum Act {
    #[default]
    Nothing,
    Refuse(String),
    /// The last step has not answered: it is said, and the words come back.
    Wait,
    Escape,
    /// The yes to a question, with the step it runs.
    Answer(Box<Step>),
    /// What the line holds goes to the prompt that asked for it. The words stay in the line: they may be a password.
    Submit,
    Chip(usize),
    /// Every step of spark's plan runs.
    Plan,
    /// The commands in the box run, in order.
    Staged,
    EnterList,
    AskFromRow,
    Request(String),
    /// A step of a provider, with the words of its row.
    Run(usize, Call, String),
    Stage(Box<Step>),
    Fill(usize, String, String),
    Flip(Flip),
    /// An amount found by words stays lit, by its id.
    LightAmount(String),
    Values(usize, Box<Row>),
    /// The file of the preview in its app.
    OpenFile(usize, Option<Call>, String),
    Preview(Box<Preview>),
    /// The preview of the lit row of a list of steps, by the row's id.
    StepPreview(String),
    /// The page of a row, by its id.
    Read(String),
    /// A step of the row whose steps are shown, with the row's id and its words.
    StepOfRow(usize, Call, String, String),
    Steps(usize, Box<Row>),
    StartPick(usize, Pick),
    /// The step that waited for a folder, and the folder.
    Land(Box<Step>, String, usize),
    /// The file picked for the tool the pick names: the pick, its arguments' call, the row's words.
    Picked(Box<Picking>, Call, String),
    Go(View),
    OpenChildren(usize, String),
    OpenSub(crate::subpages::Sub),
    HelpOpen(usize),
    HelpGo(crate::help::Go),
    Back,
    /// Back where the list was opened, then the step.
    BackRun(usize, Call, String),
    /// Back where the list of names was opened, then the name set on its row.
    BackSet(usize, String, Held, Call),
    /// A model picked, to be confirmed.
    Model(String),
    PlanUndo,
    CalcCopy(String),
    Apps(crate::apps::Action),
    AppsHeading(String),
    AppsUndo,
    Files(crate::files::Action),
    FilesSubmit,
    FilesActions(Box<Row>),
}

/// What a switch, or a value kept in place, does.
pub(crate) enum Flip {
    Own(Item, bool),
    Muted,
    /// One whose tool asks first goes the way of every step.
    Run(usize, String, Call, String),
    Set(usize, String, Held, Call),
    /// The one in use already.
    Kept(String),
}

//! The MCP client: one provider is one child on stdio, JSON-RPC a line
//! (MCP 2025-06-18). No shell starts it, its environment is a named
//! list, every line it writes is capped, and every request it is sent
//! has a deadline. Its lines are queued and written by a thread of its
//! own, so a provider that stops reading never blocks the dialog.
//!
//! A provider with nothing to do rests: its process ends, and a request starts a new one. Each process has a
//! number, and what it says carries it, so a late line of an old one is never taken for the new one's.

use serde_json::{json, Value};
use std::collections::{HashMap, VecDeque};
use std::io::{BufRead, BufReader, Read, Write};
use std::os::fd::AsRawFd;
use std::os::unix::net::UnixStream;
use std::os::unix::process::CommandExt;
use std::process::{Command, Stdio};
use std::sync::mpsc::SyncSender;
use std::sync::{Arc, Condvar, Mutex, MutexGuard, PoisonError};
use std::time::{Duration, Instant};

pub const PROTOCOL: &str = "2025-06-18";
/// A line longer than this from a provider closes it; the dialog never writes a longer one. Twice
/// RESOURCE_MAX: a resource's text comes inside one line, its quotes escaped (a preview's page, #120).
pub const LINE_MAX: usize = 1048576;
/// A resource's text longer than this is not drawn, and the provider is closed: a folder's page of a
/// thousand rows fits (#123).
pub const RESOURCE_MAX: usize = 524288;
/// The most bytes queued for a provider, the line being written included: the longest line and as much again
/// behind it. A provider with more than this unread has stopped reading, and is closed (#28).
pub const QUEUE_MAX: usize = 2 * LINE_MAX;
/// A line is written in pieces this long, and a close is seen between two, so it cuts a long line short.
const PIECE: usize = libc::PIPE_BUF;
/// Why a provider is gone when its queue is full or a write to it fails.
const DEAF: &str = "it stopped reading";
pub const T_INIT: Duration = Duration::from_secs(5);
pub const T_LIST: Duration = Duration::from_secs(5);
pub const T_READ: Duration = Duration::from_secs(10);
/// A step's ceiling, whatever its progress says: spark do's STEP_TIMEOUT.
pub const T_CALL: Duration = Duration::from_secs(120);

/// The environment a provider gets, a named line each; nothing else is passed.
pub const ENV_KEEP: &[(&str, &str)] = &[
    ("HOME", "where its config and state live"),
    ("PATH", "the tools it runs"),
    ("LANG", "the language of its words"),
    ("LC_ALL", "the same"),
    ("LC_CTYPE", "the same"),
    ("TERM", "what a tool it runs may ask of the terminal"),
    ("XDG_CONFIG_HOME", "its config"),
    ("XDG_STATE_HOME", "its state"),
    ("XDG_DATA_HOME", "its data"),
    ("XDG_CACHE_HOME", "its cache"),
    ("XDG_RUNTIME_DIR", "the session's sockets"),
    ("WAYLAND_DISPLAY", "the desktop"),
    ("SWAYSOCK", "sway's own socket, for the windows"),
    ("DBUS_SESSION_BUS_ADDRESS", "the session bus"),
    ("SPARK_DIALOG_OWN_WINDOW", "how the place of a video is counted"),
];
/// Prefixes passed whole: the palette spark-shell hands down, and the seams its tests set.
pub const ENV_KEEP_PREFIX: &[(&str, &str)] = &[
    ("HEX_", "the palette"),
    ("PANEL_", "the surface's shades"),
    ("SPARK_SHELL_", "the seams spark-shell's tests set (a fixture /sys, a throwaway root)"),
    ("SPARK_OS_RELEASE", "the distro fixture of the same tests"),
];

pub fn env_kept(name: &str) -> bool {
    // the two private channels are the dialog's own to give, never passed through
    name != "SPARK_SHELL_AUTH_FD"
        && name != "SPARK_SHELL_AUTH_AGENT_FD"
        && (ENV_KEEP.iter().any(|(k, _)| *k == name) || ENV_KEEP_PREFIX.iter().any(|(p, _)| name.starts_with(p)))
}

/// What a provider says, as the reader thread hands it on.
#[derive(Debug)]
pub enum Incoming {
    Msg(usize, Value),
    Gone(usize, String),
    /// What process number N of a provider says: App drops it once that process is not the one in use.
    Of(u64, Box<Incoming>),
}

impl Incoming {
    /// The provider it comes from.
    pub fn idx(&self) -> usize {
        match self {
            Incoming::Msg(idx, _) | Incoming::Gone(idx, _) => *idx,
            Incoming::Of(_, said) => said.idx(),
        }
    }
}

/// Where a process's threads say what came: with its number, or as it is for pipes already open.
#[derive(Clone)]
struct Say {
    tx: SyncSender<Incoming>,
    start: u64,
}

impl Say {
    fn send(&self, m: Incoming) -> bool {
        let m = if self.start == 0 { m } else { Incoming::Of(self.start, Box::new(m)) };
        self.tx.send(m).is_ok()
    }
}

#[derive(Clone, Debug, PartialEq)]
pub enum Kind {
    Init,
    Tools,
    Read,
    Folder,
    /// A preview's page (#120).
    Page,
    /// The page of the file lit in a list of files, for its details beside the list: what the file shows.
    Peek,
    /// The rows a provider found for the words typed at Home: files by name, notes by what they say (#169).
    Hits,
    /// A sound's play or stop in a preview: a key, not a turn (#120).
    Quiet,
    /// A value set in place (#183): no turn, a refusal puts the value back.
    Set,
    /// A row's watch (#a4-archive-jobs): a look at work going on apart, no turn and no record; the page is read
    /// again when it answers.
    Watch,
    Subscribe,
    Call(u64),
}

impl Kind {
    /// What the person asked to be done, not read.
    fn is_step(&self) -> bool {
        matches!(self, Kind::Call(_) | Kind::Set)
    }
}

/// A tool result has its own envelope even when its tool declares no output
/// schema. A malformed reply is an unknown outcome, never evidence of success.
pub fn tool_result_ok(value: &Value) -> bool {
    let string = |v: &Value, k: &str| v.get(k).is_some_and(Value::is_string);
    value.is_object()
        && value.get("isError").is_none_or(Value::is_boolean)
        && value.get("structuredContent").is_none_or(Value::is_object)
        && value.get("content").and_then(Value::as_array).is_some_and(|items| {
            items.iter().all(|item| match item.get("type").and_then(Value::as_str) {
                Some("text") => string(item, "text"),
                Some("image" | "audio") => string(item, "data") && string(item, "mimeType"),
                Some("resource_link") => string(item, "uri") && string(item, "name"),
                Some("resource") => item
                    .get("resource")
                    .is_some_and(|r| string(r, "uri") && (string(r, "text") || string(r, "blob"))),
                _ => false,
            })
        })
}

#[derive(Debug)]
pub struct Pending {
    pub kind: Kind,
    pub deadline: Instant,
    pub token: Option<String>,
    /// When it was asked: the progress indicator stands once the wait is felt.
    pub since: Instant,
    /// How many times it was asked again after running out of time.
    pub tries: u8,
}

/// The lines queued for one provider. The dialog's thread only queues a line and never waits. The provider's
/// writer thread writes them, so a provider that stops reading blocks that thread, not the dialog (#28).
#[derive(Default)]
struct Outbox {
    state: Mutex<Waiting>,
    more: Condvar,
}

struct Outbound {
    id: Option<u64>,
    line: Vec<u8>,
    approval: Option<Vec<u8>>,
}

impl Outbound {
    fn bytes(&self) -> usize {
        self.line.len() + self.approval.as_ref().map_or(0, Vec::len)
    }
}

#[derive(Default)]
struct Waiting {
    /// The lines not started yet, each with the id of the request it carries.
    lines: VecDeque<Outbound>,
    /// The bytes of `lines` plus the line being written.
    bytes: usize,
    closed: bool,
}

/// Why a line was not queued.
enum Refused {
    Closed,
    Full,
}

impl Outbox {
    fn state(&self) -> MutexGuard<'_, Waiting> {
        self.state.lock().unwrap_or_else(PoisonError::into_inner)
    }

    fn put(&self, id: Option<u64>, line: Vec<u8>, approval: Option<Vec<u8>>) -> Result<(), Refused> {
        let mut q = self.state();
        if q.closed {
            return Err(Refused::Closed);
        }
        let message = Outbound { id, line, approval };
        if q.bytes + message.bytes() > QUEUE_MAX {
            return Err(Refused::Full);
        }
        q.bytes += message.bytes();
        q.lines.push_back(message);
        drop(q);
        self.more.notify_one();
        Ok(())
    }

    /// Removes a request that is still queued, so it is never sent. False when its line was already started.
    fn withdraw(&self, id: u64) -> bool {
        let mut q = self.state();
        let Some(at) = q.lines.iter().position(|m| m.id == Some(id)) else {
            return false;
        };
        if let Some(message) = q.lines.remove(at) {
            q.bytes -= message.bytes();
        }
        true
    }

    /// Stops sending: the queued lines are dropped, the line being written stops at its next piece, and the
    /// writer thread closes the provider's input. True when the queue was open.
    fn close(&self) -> bool {
        let mut q = self.state();
        let open = !q.closed;
        q.closed = true;
        let dropped: usize = q.lines.drain(..).map(|m| m.bytes()).sum();
        q.bytes -= dropped;
        drop(q);
        self.more.notify_one();
        open
    }
}

type Agent = Option<std::sync::mpsc::Sender<crate::agent::Handover>>;

#[derive(Clone, Copy, Debug, PartialEq)]
enum Stage {
    /// No process: the next request starts one.
    Rest,
    /// Its process starts. What it is asked waits until it has the roots, so files answers with them.
    Starting,
    Up,
}

pub struct Server {
    pub argv: Vec<String>,
    pub idx: usize,
    pub label: String,
    outbox: Arc<Outbox>,
    say: Say,
    next: u64,
    pub pending: HashMap<u64, Pending>,
    pub alive: bool,
    stage: Stage,
    agent: Agent,
    /// Requests asked while it starts: the id, the request, and whether the person approved it. None was sent.
    held: Vec<(u64, Value, bool)>,
    /// Asked for more than its tools and rows. It may keep what an undo needs, so it never rests again.
    used: bool,
}

/// Dropping a server closes its provider's input, as `close_stdin` does: the writer thread holds the pipe.
impl Drop for Server {
    fn drop(&mut self) {
        self.outbox.close();
    }
}

/// argv words, the first an absolute path: never a shell string.
pub fn argv_ok(argv: &[String]) -> Result<(), String> {
    match argv.first() {
        None => Err("a provider needs a command".into()),
        Some(p) if !p.starts_with('/') => Err(format!("{}: a provider is an absolute path", p)),
        Some(p) if p.chars().any(|c| c.is_control()) => Err("a provider's path holds a control character".into()),
        _ => Ok(()),
    }
}

impl Server {
    /// A provider started at once; its initialize is the caller's.
    pub fn spawn(idx: usize, label: &str, argv: &[String], tx: SyncSender<Incoming>, agent: Agent) -> Result<Server, String> {
        let mut server = Server::resting(idx, label, argv, tx, agent)?;
        server.launch()?;
        server.stage = Stage::Up;
        Ok(server)
    }

    /// A provider with no process yet: the first request starts it.
    /// `agent`: where a privileged change asks for the terminal, when the dialog may hand it over (agent.rs).
    pub fn resting(idx: usize, label: &str, argv: &[String], tx: SyncSender<Incoming>, agent: Agent) -> Result<Server, String> {
        argv_ok(argv)?;
        let mut server = Server::idle(idx, label, tx);
        server.argv = argv.to_vec();
        server.agent = agent;
        Ok(server)
    }

    fn idle(idx: usize, label: &str, tx: SyncSender<Incoming>) -> Server {
        Server {
            argv: vec![],
            idx,
            label: label.to_string(),
            outbox: Arc::new(Outbox::default()),
            say: Say { tx, start: 0 },
            next: 1,
            pending: HashMap::new(),
            alive: true,
            stage: Stage::Rest,
            agent: None,
            held: vec![],
            used: false,
        }
    }

    /// Its process started and asked to initialize. False when it cannot start: it is reported gone.
    pub fn wake(&mut self) -> bool {
        if !self.alive || self.stage != Stage::Rest {
            return self.alive;
        }
        let started = self.launch();
        self.stage = Stage::Starting;
        if let Err(why) = started {
            self.gone(why);
            return false;
        }
        self.request("initialize", init_params(), Kind::Init, T_INIT).is_some()
    }

    /// It has the roots, or needs none: what waited for its start is sent.
    pub fn started(&mut self) {
        if self.stage != Stage::Starting {
            return;
        }
        self.stage = Stage::Up;
        for (id, v, approved) in std::mem::take(&mut self.held) {
            // its time is counted from now: a slow start takes none of it
            if let Some(p) = self.pending.get_mut(&id) {
                p.deadline += p.since.elapsed();
            }
            if !self.write_with_approval(Some(id), &v, approved) {
                self.alive = false;
            }
        }
    }

    /// Its process ends, and the next request starts another. What was asked and not answered is dropped.
    pub fn rest(&mut self) {
        self.outbox.close();
        self.stage = Stage::Rest;
        self.pending.clear();
        self.held.clear();
    }

    pub fn resting_now(&self) -> bool {
        self.stage == Stage::Rest
    }

    /// Whether its process answered all it was asked and keeps nothing for later. Never for pipes already open:
    /// nothing starts those again.
    pub fn may_rest(&self) -> bool {
        self.say.start > 0 && self.alive && self.stage == Stage::Up && !self.used && self.pending.is_empty()
    }

    /// At work on its tools or rows alone: one of the few that do so at once.
    pub fn reading(&self) -> bool {
        self.alive && self.stage != Stage::Rest && !self.used && !self.pending.is_empty()
    }

    /// The number of its process: 0 before the first, and for pipes already open.
    pub fn start(&self) -> u64 {
        self.say.start
    }

    /// Whether process number `start` is the one in use.
    pub fn is_now(&self, start: u64) -> bool {
        self.stage != Stage::Rest && self.say.start == start
    }

    /// Whether a request still waits for the process to start: it was not sent, so it did not happen.
    pub fn unsent(&self, id: u64) -> bool {
        self.held.iter().any(|(h, _, _)| *h == id)
    }

    /// Whether a step or a value set in place waits for the process to start.
    pub fn step_waits(&self) -> bool {
        self.pending.iter().any(|(id, p)| p.kind.is_step() && self.unsent(*id))
    }

    /// Home closes: what waits for the start and is no step is let go, as nobody will see its answer.
    pub fn keep_steps(&mut self) {
        let pending = &mut self.pending;
        self.held.retain(|(id, _, _)| {
            let keep = pending.get(id).is_some_and(|p| p.kind.is_step());
            if !keep {
                pending.remove(id);
            }
            keep
        });
    }

    /// Whether closing it now could lose a step: one is not written yet, or the process still has an answer to write
    /// before it comes to the last one. An answer written to a pipe nobody reads would end it there.
    pub fn on_its_way(&self) -> bool {
        let last = self.pending.iter().filter(|(_, p)| p.kind.is_step()).map(|(id, _)| *id).max();
        self.alive
            && self.stage != Stage::Rest
            && (self.stage == Stage::Starting
                || self.outbox.state().bytes > 0
                || self
                    .pending
                    .iter()
                    .any(|(id, p)| matches!(p.kind, Kind::Init | Kind::Tools) || Some(*id) < last))
    }

    /// A request let go: never sent when it still waits for the process to start, else its provider is told.
    pub fn cancel(&mut self, id: u64, why: &str) {
        let waited = self.held.len();
        self.held.retain(|(h, _, _)| *h != id);
        if self.held.len() == waited {
            self.notify("notifications/cancelled", json!({"requestId": id, "reason": why}));
        }
    }

    /// Reported from a thread of its own: the channel is bounded, and the dialog's thread never waits on it.
    fn gone(&self, why: String) {
        let (say, idx) = (self.say.clone(), self.idx);
        std::thread::spawn(move || say.send(Incoming::Gone(idx, why)));
    }

    fn launch(&mut self) -> Result<(), String> {
        self.say.start += 1;
        let (label, agent) = (self.label.clone(), self.agent.clone());
        let mut cmd = Command::new(&self.argv[0]);
        cmd.args(&self.argv[1..])
            .env_clear()
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            // a process group of its own: the window closing (a hangup to the terminal's group) never
            // reaches a provider in the middle of a step; it ends when its input does (#60)
            .process_group(0);
        for (k, v) in std::env::vars() {
            if env_kept(&k) {
                cmd.env(k, v);
            }
        }
        if let Ok(h) = std::env::var("HOME") {
            cmd.current_dir(h);
        }
        // An inherited, private channel carries consent for a single call. It is
        // never part of MCP, the environment, or the model's request.
        let (approval, child_approval) = UnixStream::pair().map_err(|e| e.to_string())?;
        approval.set_write_timeout(Some(Duration::from_secs(1))).map_err(|e| e.to_string())?;
        let fd = child_approval.as_raw_fd();
        cmd.env("SPARK_SHELL_AUTH_FD", "9");
        // and one where its process asks for polkit's password prompt, the terminal's for a moment (agent.rs)
        #[cfg(target_os = "linux")]
        let channel = match agent {
            Some(hand) => Some((crate::agent::channel().map_err(|e| e.to_string())?, hand)),
            None => None,
        };
        #[cfg(target_os = "linux")]
        let agent_fd = channel.as_ref().map(|((_, remote), _)| remote.as_raw_fd());
        #[cfg(not(target_os = "linux"))]
        let agent_fd: Option<std::os::fd::RawFd> = agent.and(None);
        if agent_fd.is_some() {
            cmd.env("SPARK_SHELL_AUTH_AGENT_FD", "8");
        }
        unsafe {
            cmd.pre_exec(move || {
                if libc::dup2(fd, 9) < 0 || libc::fcntl(9, libc::F_SETFD, 0) < 0 {
                    return Err(std::io::Error::last_os_error());
                }
                if let Some(a) = agent_fd {
                    if libc::dup2(a, 8) < 0 || libc::fcntl(8, libc::F_SETFD, 0) < 0 {
                        return Err(std::io::Error::last_os_error());
                    }
                }
                Ok(())
            });
        }
        // the child's pipes are kept, the handle itself is not: nothing waits for a provider (#60)
        let mut child = cmd.spawn().map_err(|e| format!("{}: {}", label, e))?;
        let out = child.stdout.take().ok_or("no stdout")?;
        let to = child.stdin.take().ok_or("no stdin")?;
        let granted = Arc::new(Mutex::new(None));
        #[cfg(target_os = "linux")]
        if let Some(((local, remote), hand)) = channel {
            drop(remote);
            crate::agent::serve(local, child.id(), label, granted.clone(), hand);
        }
        self.pipes(out, to, Some(approval), granted);
        // Reap the child without blocking the UI thread.
        std::thread::spawn(move || {
            let _ = child.wait();
        });
        Ok(())
    }

    /// A provider on a pair of pipes already open (the tests' stub servers).
    pub fn on_pipes(idx: usize, label: &str, from: impl Read + Send + 'static, to: impl Write + Send + 'static, tx: SyncSender<Incoming>) -> Server {
        Self::on_pipes_with_approval(idx, label, from, to, tx, None, Arc::new(Mutex::new(None)))
    }

    fn on_pipes_with_approval(
        idx: usize,
        label: &str,
        from: impl Read + Send + 'static,
        to: impl Write + Send + 'static,
        tx: SyncSender<Incoming>,
        approval: Option<UnixStream>,
        granted: Arc<Mutex<Option<Instant>>>,
    ) -> Server {
        let mut server = Server::idle(idx, label, tx);
        server.pipes(from, to, approval, granted);
        server.stage = Stage::Up;
        server
    }

    /// The threads that read and write one process, with a queue of its own.
    fn pipes(&mut self, from: impl Read + Send + 'static, to: impl Write + Send + 'static, approval: Option<UnixStream>, granted: Arc<Mutex<Option<Instant>>>) {
        self.outbox = Arc::new(Outbox::default());
        let idx = self.idx;
        std::thread::spawn({
            let say = self.say.clone();
            move || read_lines(idx, from, say)
        });
        std::thread::spawn({
            let (outbox, say) = (self.outbox.clone(), self.say.clone());
            move || write_lines(idx, to, outbox, say, approval, granted)
        });
    }

    /// Queues a line for the provider and never waits. False when the line is not queued: it is over LINE_MAX,
    /// the provider is closed, or the queue is full. A full queue closes the provider and reports it gone.
    fn write(&mut self, id: Option<u64>, v: &Value) -> bool {
        self.write_with_approval(id, v, false)
    }

    fn write_with_approval(&mut self, id: Option<u64>, v: &Value, approved: bool) -> bool {
        let mut line = v.to_string();
        if line.len() > LINE_MAX {
            return false;
        }
        line.push('\n');
        match self.outbox.put(
            id,
            line.into_bytes(),
            approved.then(|| {
                let mut grant = json!({"id":v["id"], "name":v["params"]["name"], "arguments":v["params"]["arguments"]})
                    .to_string()
                    .into_bytes();
                grant.push(b'\n');
                grant
            }),
        ) {
            Ok(()) => true,
            Err(Refused::Closed) => false,
            Err(Refused::Full) => {
                self.outbox.close();
                self.gone(DEAF.into());
                false
            }
        }
    }

    /// A request with its deadline; the id, or None when the provider is gone. The deadline covers the time in
    /// the queue and the write (#28). A request queued and only partly sent keeps its id: it ends at its deadline
    /// or with its provider, and its outcome is unknown.
    pub fn request(&mut self, method: &str, params: Value, kind: Kind, timeout: Duration) -> Option<u64> {
        self.request_with_approval(method, params, kind, timeout, false)
    }

    /// Only the native interaction path may authorize a protected call.
    pub fn request_person(&mut self, params: Value, kind: Kind, timeout: Duration) -> Option<u64> {
        self.request_with_approval("tools/call", params, kind, timeout, true)
    }

    fn request_with_approval(&mut self, method: &str, params: Value, kind: Kind, timeout: Duration, approved: bool) -> Option<u64> {
        if !self.wake() {
            return None;
        }
        let first = matches!(kind, Kind::Init | Kind::Tools);
        self.used |= !first && kind != Kind::Read;
        let id = self.next;
        self.next += 1;
        let mut params = params;
        let mut token = None;
        if let Kind::Call(_) = kind {
            let t = format!("{}-{}", self.label, id);
            if let Some(o) = params.as_object_mut() {
                o.insert("_meta".into(), json!({"progressToken": t}));
            }
            token = Some(t);
        }
        let since = Instant::now();
        let deadline = since + timeout;
        let v = json!({"jsonrpc": "2.0", "id": id, "method": method, "params": params});
        let ok = if self.stage == Stage::Starting && !first {
            self.held.push((id, v, approved));
            true
        } else {
            self.write_with_approval(Some(id), &v, approved)
        };
        if !ok {
            self.alive = false;
            return None;
        }
        self.pending.insert(
            id,
            Pending {
                kind,
                deadline,
                token,
                since,
                tries: 0,
            },
        );
        Some(id)
    }

    /// A request that ran out of time asked once more: the same words, the first ask's time kept, so the progress
    /// indicator stays up through both.
    pub fn ask_again(&mut self, method: &str, params: Value, late: &Pending, timeout: Duration) -> Option<u64> {
        let id = self.request(method, params, late.kind.clone(), timeout)?;
        if let Some(p) = self.pending.get_mut(&id) {
            p.since = late.since;
            p.tries = late.tries.saturating_add(1);
        }
        Some(id)
    }

    pub fn notify(&mut self, method: &str, params: Value) {
        let _ = self.write(None, &json!({"jsonrpc": "2.0", "method": method, "params": params}));
    }

    pub fn answer(&mut self, id: &Value, result: Value) {
        let _ = self.write(None, &json!({"jsonrpc": "2.0", "id": id, "result": result}));
    }

    pub fn refuse(&mut self, id: &Value, code: i64, message: &str) {
        let _ = self.write(None, &json!({"jsonrpc": "2.0", "id": id, "error": {"code": code, "message": message}}));
    }

    /// The requests whose deadline passed: each is dead. One that waits for the start has none yet. One still queued is never sent; one sent, or partly
    /// sent, gets a cancellation.
    pub fn expired(&mut self, now: Instant) -> Vec<(u64, Pending)> {
        let late: Vec<u64> = self
            .pending
            .iter()
            .filter(|(k, p)| p.deadline <= now && !self.unsent(**k))
            .map(|(k, _)| *k)
            .collect();
        let mut out = Vec::new();
        for id in late {
            // initialize waited for once more, on the same request: a provider slow to start at a cold login
            // answers it late, and a second initialize would be refused as one too many (#a5-wifi-start)
            if let Some(p) = self.pending.get_mut(&id).filter(|p| p.kind == Kind::Init && p.tries == 0) {
                p.tries = 1;
                p.deadline = now + T_INIT;
                continue;
            }
            if let Some(p) = self.pending.remove(&id) {
                if !self.outbox.withdraw(id) {
                    self.cancel(id, "the dialog stopped waiting");
                }
                out.push((id, p));
            }
        }
        out
    }

    /// The token of a request still waiting, so progress is taken only for it.
    pub fn token_active(&self, token: &str) -> bool {
        self.pending.values().any(|p| p.token.as_deref() == Some(token))
    }

    /// When request `id` was asked, while it waits.
    pub fn asked_at(&self, id: u64) -> Option<Instant> {
        self.pending.get(&id).map(|p| p.since)
    }

    /// When the oldest read of a folder still waiting was asked.
    pub fn folder_asked(&self) -> Option<Instant> {
        self.pending.values().filter(|p| p.kind == Kind::Folder).map(|p| p.since).min()
    }

    /// Its input closed: the provider ends the request it is answering, reads the end of its input
    /// and leaves through its own EXIT trap, its temporary folder with it. Nothing waits for it (#60).
    /// What is still queued is never sent. A provider that had stopped reading sees the end of its input
    /// when it reads again (#28).
    pub fn close_stdin(&mut self) {
        self.outbox.close();
        self.alive = false;
    }
}

/// A provider's writer thread: it writes the queued lines in order, a piece at a time. It ends when the queue
/// closes or a write fails, and the provider's input closes with it. A failed write reports the provider gone.
/// `granted`: when the person's last grant went out, the only window in which its provider may ask for a password.
fn write_lines(idx: usize, mut to: impl Write, outbox: Arc<Outbox>, say: Say, mut approval: Option<UnixStream>, granted: Arc<Mutex<Option<Instant>>>) {
    loop {
        let line = {
            let mut q = outbox.state();
            loop {
                if q.closed {
                    return;
                }
                if let Some(message) = q.lines.pop_front() {
                    break message;
                }
                q = outbox.more.wait(q).unwrap_or_else(PoisonError::into_inner);
            }
        };
        let bytes = line.bytes();
        let Outbound { line, approval: grant, .. } = line;
        let mut sent = match (grant, approval.as_mut()) {
            (Some(g), Some(channel)) => channel.write_all(&g).inspect(|_| {
                *granted.lock().unwrap_or_else(PoisonError::into_inner) = Some(Instant::now());
            }),
            // A generic MCP provider does not implement this local extension.
            // Its own authorization still applies; the host already checks consent.
            _ => Ok(()),
        };
        for piece in line.chunks(PIECE) {
            if sent.is_err() {
                break;
            }
            if outbox.state().closed {
                return;
            }
            sent = to.write_all(piece);
            if sent.is_err() {
                break;
            }
        }
        outbox.state().bytes -= bytes;
        if sent.and_then(|_| to.flush()).is_err() {
            if outbox.close() {
                say.send(Incoming::Gone(idx, DEAF.into()));
            }
            return;
        }
    }
}

fn read_lines(idx: usize, out: impl Read, say: Say) {
    let mut r = BufReader::new(out);
    loop {
        let mut buf = Vec::new();
        let n = match (&mut r).take(LINE_MAX as u64 + 1).read_until(b'\n', &mut buf) {
            Ok(n) => n,
            Err(e) => {
                say.send(Incoming::Gone(idx, e.to_string()));
                return;
            }
        };
        if n == 0 {
            say.send(Incoming::Gone(idx, "it ended".into()));
            return;
        }
        if buf.last() != Some(&b'\n') && buf.len() > LINE_MAX {
            say.send(Incoming::Gone(idx, "a line over 1 MB".into()));
            return;
        }
        if buf.iter().all(|b| b.is_ascii_whitespace()) {
            continue;
        }
        match serde_json::from_slice::<Value>(&buf) {
            Ok(v) if v.get("jsonrpc") == Some(&json!("2.0")) => {
                if !say.send(Incoming::Msg(idx, v)) {
                    return;
                }
            }
            _ => {
                say.send(Incoming::Gone(idx, "a line that is not MCP".into()));
                return;
            }
        }
    }
}

/// The initialize request's params: the host's own capabilities.
pub fn init_params() -> Value {
    json!({
        "protocolVersion": PROTOCOL,
        "capabilities": {"elicitation": {}, "roots": {"listChanged": false}, "experimental": {"spark-shell/pairing": true}},
        "clientInfo": {"name": "spark-dialog", "title": "the spark dialog", "version": env!("CARGO_PKG_VERSION")}
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn argv_is_an_absolute_path_and_words() {
        assert!(argv_ok(&["/usr/bin/x".into(), "provide".into()]).is_ok());
        assert!(argv_ok(&["x".into()]).is_err());
        assert!(argv_ok(&[]).is_err());
        assert!(argv_ok(&["/x\u{1b}".into()]).is_err());
    }

    #[test]
    fn the_environment_is_a_named_list() {
        for k in ["HOME", "PATH", "SWAYSOCK", "HEX_ACCENT", "PANEL_BG", "XDG_STATE_HOME"] {
            assert!(env_kept(k), "{}", k);
        }
        assert!(env_kept("SPARK_DIALOG_OWN_WINDOW"), "a video's place is counted from it");
        for k in ["SSH_AUTH_SOCK", "SPARK_API_KEY_FILE", "GITHUB_TOKEN", "LD_PRELOAD", "AWS_SECRET_ACCESS_KEY"] {
            assert!(!env_kept(k), "{}", k);
        }
    }

    #[test]
    fn native_grants_are_exact_and_model_calls_get_none() {
        let (input, to) = std::io::pipe().unwrap();
        let (from, _output) = std::io::pipe().unwrap();
        let (approval, grants) = UnixStream::pair().unwrap();
        grants.set_read_timeout(Some(Duration::from_millis(50))).unwrap();
        let (tx, _said) = std::sync::mpsc::sync_channel(8);
        let granted = Arc::new(Mutex::new(None));
        let mut server = Server::on_pipes_with_approval(0, "fixture", from, to, tx, Some(approval), granted.clone());
        let mut input = BufReader::new(input);
        let mut grants = BufReader::new(grants);
        let params = json!({"name":"wifi_hidden","arguments":{"name":"fixture","password":"fixture secret"}});
        server.request("tools/call", params.clone(), Kind::Call(0), T_CALL).unwrap();
        let mut line = String::new();
        input.read_line(&mut line).unwrap();
        let mut grant = String::new();
        assert!(grants.read_line(&mut grant).is_err(), "model calls have no grant");
        assert!(granted.lock().unwrap().is_none(), "nor open the window for a password prompt (agent.rs)");
        let id = server.request_person(params.clone(), Kind::Set, T_CALL).unwrap();
        line.clear();
        input.read_line(&mut line).unwrap();
        grants.read_line(&mut grant).unwrap();
        assert_eq!(
            serde_json::from_str::<Value>(&grant).unwrap(),
            json!({"id":id,"name":params["name"],"arguments":params["arguments"]})
        );
        assert!(granted.lock().unwrap().is_some(), "the person's grant opens it");
        assert!(!env_kept("SPARK_SHELL_AUTH_FD"));
        assert!(!env_kept("SPARK_SHELL_AUTH_AGENT_FD"));
        server.close_stdin();
    }

    /// A guard, so a call that blocks on a provider's pipe fails the test and does not hang it. It is not a
    /// guess at how long a call takes.
    const GUARD: Duration = Duration::from_secs(10);

    /// Runs `run` on a thread of its own, as the dialog's thread would: a call that blocks fails here.
    fn in_time<T: Send + 'static>(run: impl FnOnce() -> T + Send + 'static) -> T {
        let (done, back) = std::sync::mpsc::channel();
        std::thread::spawn(move || done.send(run()));
        back.recv_timeout(GUARD).expect("the call blocked on a provider that does not read")
    }

    /// A provider that does not read: the reader of its input is held open and not read, its output is silent.
    fn deaf() -> (Server, std::io::PipeReader, std::io::PipeWriter, std::sync::mpsc::Receiver<Incoming>) {
        let (input, to) = std::io::pipe().unwrap();
        let (from, output) = std::io::pipe().unwrap();
        let (tx, said) = std::sync::mpsc::sync_channel(8);
        (Server::on_pipes(0, "deaf", from, to, tx), input, output, said)
    }

    /// Params that make a line of half LINE_MAX: more than a pipe holds.
    fn long() -> Value {
        json!({"uri": "a".repeat(LINE_MAX / 2)})
    }

    #[test]
    fn initialize_is_waited_for_once_more_on_the_same_request_then_it_ends() {
        // #a5-wifi-start: a provider slow at a cold login answers initialize late; a second initialize would be refused
        let (mut s, _input, _output, _said) = deaf();
        let id = s.request("initialize", json!({}), Kind::Init, T_INIT).expect("asked");
        let past = Instant::now() + T_INIT + Duration::from_millis(1);
        assert!(s.expired(past).is_empty(), "its first deadline: waited for once more");
        let again = s.pending.get(&id).expect("the same request waits");
        assert_eq!(again.tries, 1);
        assert!(again.deadline > past, "a new deadline, one start's time on");
        let later = again.deadline + Duration::from_millis(1);
        assert_eq!(s.expired(later).iter().map(|(n, _)| *n).collect::<Vec<_>>(), vec![id], "the second: it ends");
        // another request is never waited for twice
        let read = s.request("resources/read", json!({}), Kind::Read, T_INIT).expect("asked");
        assert_eq!(s.expired(Instant::now() + T_INIT * 2).iter().map(|(n, _)| *n).collect::<Vec<_>>(), vec![read]);
    }

    #[test]
    fn a_provider_that_never_reads_blocks_no_request_deadline_or_close() {
        // #28: the write blocked the dialog's thread on the full pipe, and the deadline started after the write
        let (mut s, mut input, _output, _said) = deaf();
        let soon = Duration::from_millis(25);
        let before = Instant::now();
        let (mut s, first) = in_time(move || {
            let id = s.request("resources/read", long(), Kind::Read, soon);
            (s, id)
        });
        let first = first.expect("the request is queued");
        // the writer thread takes the first line and blocks on the pipe; the second request stays queued
        let end = Instant::now() + GUARD;
        while !s.outbox.state().lines.is_empty() && Instant::now() < end {
            std::thread::sleep(Duration::from_millis(1));
        }
        assert!(s.outbox.state().lines.is_empty(), "the writer thread took the first line");
        let second = s.request("tools/list", json!({}), Kind::Tools, soon).expect("the second is queued");
        assert!(s.expired(before).is_empty(), "nothing expires early");
        // both expire on time: the deadline covers the time in the queue and the write
        let last = s.pending.values().map(|p| p.deadline).max().unwrap();
        std::thread::sleep(last.saturating_duration_since(Instant::now()));
        let (mut s, late) = in_time(move || {
            let late = s.expired(Instant::now());
            (s, late)
        });
        let mut ids: Vec<u64> = late.iter().map(|(id, _)| *id).collect();
        ids.sort();
        assert_eq!(ids, vec![first, second]);
        // the queued request is never sent; the partly sent one gets a cancellation
        let queued: Vec<Value> = s.outbox.state().lines.iter().map(|m| serde_json::from_slice(&m.line).unwrap()).collect();
        assert_eq!(queued.len(), 1, "{:?}", queued);
        assert_eq!(queued[0]["method"], "notifications/cancelled");
        assert_eq!(queued[0]["params"]["requestId"], first);
        // a close does not block, and the input does close: a provider that reads now gets the start of the
        // first line, then the end of its input, and nothing that was queued
        let mut s = in_time(move || {
            s.close_stdin();
            s
        });
        assert!(!s.alive && s.request("tools/list", json!({}), Kind::Tools, soon).is_none());
        let read = in_time(move || {
            let mut read = Vec::new();
            input.read_to_end(&mut read).map(|_| read)
        })
        .unwrap();
        let line = json!({"jsonrpc": "2.0", "id": first, "method": "resources/read", "params": long()}).to_string();
        assert!(read.len() < line.len() && line.as_bytes().starts_with(&read), "{} bytes", read.len());
    }

    #[test]
    fn a_full_queue_closes_the_provider_and_reports_it_gone() {
        let (mut s, _input, _output, said) = deaf();
        // three lines of half LINE_MAX fit under QUEUE_MAX; the fourth is refused and closes the provider
        let (mut s, queued) = in_time(move || {
            let queued: Vec<Option<u64>> = (0..5).map(|_| s.request("resources/read", long(), Kind::Read, T_READ)).collect();
            (s, queued)
        });
        assert_eq!(queued, vec![Some(1), Some(2), Some(3), None, None]);
        assert!(!s.alive && s.request("tools/list", json!({}), Kind::Tools, T_LIST).is_none());
        assert!(s.outbox.state().lines.is_empty(), "a closed queue holds nothing");
        match said.recv_timeout(GUARD) {
            Ok(Incoming::Gone(0, why)) => assert_eq!(why, "it stopped reading"),
            other => panic!("{:?}", other),
        }
        // the three queued are still pending: the app ends them with the provider, their outcome unknown
        assert!(queued.iter().flatten().all(|id| s.pending.contains_key(id)));
    }

    #[test]
    fn a_failed_write_reports_the_provider_gone_and_keeps_the_request_pending() {
        // the provider reads the start of a call, then closes its input: the call is partly sent
        let (mut s, mut input, _output, said) = deaf();
        let id = s.request("tools/call", long(), Kind::Call(0), T_CALL).expect("the call is queued");
        let input = in_time(move || {
            input.read_exact(&mut [0; 64]).unwrap();
            input
        });
        drop(input);
        match said.recv_timeout(GUARD) {
            Ok(Incoming::Gone(0, why)) => assert_eq!(why, "it stopped reading"),
            other => panic!("{:?}", other),
        }
        // the call is still pending, not refused: the app ends it as one that may or may not have happened
        assert!(s.pending.contains_key(&id));
        assert!(s.request("tools/list", json!({}), Kind::Tools, T_LIST).is_none() && !s.alive);
    }
}

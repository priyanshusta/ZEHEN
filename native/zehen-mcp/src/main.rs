//! zehen-mcp.exe: ZEHEN's MCP server for AI apps (Claude, Antigravity, Cursor...), the same as `python -m zehen --mcp`
//! (`mcp_bridge` in zehen.py) message for message and byte for byte, in ~2 MB and a few milliseconds instead of a
//! Python process. It answers initialize and tools/list itself and hands each tool call to the running ZEHEN app
//! over her pipe, opening her when she isn't up. Whenever it can't do exactly what the Python bridge would (a
//! zehen.py of another version beside it, or the app that won't come up), it hands the session to the Python bridge.

use serde_json::{json, Map, Value};
use std::collections::HashSet;
use std::io::{self, BufRead, Read, Write};
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{mpsc, Arc, Mutex};
use std::thread::{self, sleep};
use std::time::{Duration, Instant};

/// What zehen.py's `mcp_contract()` says, written by native/contract/gen.py: VERSION, MCP_SKILL and the tool list.
const CONTRACT: &str = include_str!("../../contract/mcp.json");

struct Contract {
    version: String,
    skill: Value,
    tools: Value,
}

fn contract() -> Contract {
    let mut c: Map<String, Value> = serde_json::from_str(CONTRACT).expect("contract/mcp.json is JSON");
    Contract {
        version: c["version"].as_str().expect("a version").to_string(),
        skill: c.remove("skill").expect("the skill"),
        tools: c.remove("tools").expect("the tools"),
    }
}

// ---- JSON as Python's json.dumps(ensure_ascii=False) writes it: ", " and ": ", floats as repr() ----

struct PyFormat;

impl serde_json::ser::Formatter for PyFormat {
    fn begin_array_value<W: ?Sized + Write>(&mut self, w: &mut W, first: bool) -> io::Result<()> {
        if first { Ok(()) } else { w.write_all(b", ") }
    }
    fn begin_object_key<W: ?Sized + Write>(&mut self, w: &mut W, first: bool) -> io::Result<()> {
        if first { Ok(()) } else { w.write_all(b", ") }
    }
    fn begin_object_value<W: ?Sized + Write>(&mut self, w: &mut W) -> io::Result<()> {
        w.write_all(b": ")
    }
    fn write_f64<W: ?Sized + Write>(&mut self, w: &mut W, v: f64) -> io::Result<()> {
        w.write_all(py_float(v).as_bytes())
    }
}

/// Python's repr() of a float: the shortest digits that read back the same, fixed between 1e-4 and 1e16.
fn py_float(v: f64) -> String {
    if v == 0.0 {
        return if v.is_sign_negative() { "-0.0" } else { "0.0" }.into();
    }
    let s = format!("{v:e}"); // shortest round-trip digits: "-1.2345e-7"
    let (mant, exp) = s.split_once('e').unwrap();
    let exp: i32 = exp.parse().unwrap();
    let (sign, mant) = mant.strip_prefix('-').map_or(("", mant), |m| ("-", m));
    let digits: String = mant.chars().filter(|c| *c != '.').collect();
    if (-4..16).contains(&exp) {
        let n = digits.len() as i32;
        if exp >= 0 {
            let int_len = exp + 1;
            if n <= int_len {
                format!("{sign}{digits}{}.0", "0".repeat((int_len - n) as usize))
            } else {
                format!("{sign}{}.{}", &digits[..int_len as usize], &digits[int_len as usize..])
            }
        } else {
            format!("{sign}0.{}{digits}", "0".repeat((-exp - 1) as usize))
        }
    } else {
        let m = if digits.len() > 1 { format!("{}.{}", &digits[..1], &digits[1..]) } else { digits };
        format!("{sign}{m}e{}{:02}", if exp < 0 { '-' } else { '+' }, exp.abs())
    }
}

fn dumps(v: &Value) -> Vec<u8> {
    let mut out = Vec::new();
    let mut ser = serde_json::Serializer::with_formatter(&mut out, PyFormat);
    serde::Serialize::serialize(v, &mut ser).expect("JSON values always serialize");
    out
}

/// One reply line to the AI app (`mcp_send`).
fn send(out: &mut impl Write, v: &Value) -> io::Result<()> {
    let mut line = dumps(v);
    line.push(b'\n');
    out.write_all(&line)?;
    out.flush()
}

// ---- Python's view of values: truthiness, `x or {}`, str() ----

fn truthy(v: Option<&Value>) -> bool {
    match v {
        None | Some(Value::Null) => false,
        Some(Value::Bool(b)) => *b,
        Some(Value::Number(n)) => n.as_f64() != Some(0.0),
        Some(Value::String(s)) => !s.is_empty(),
        Some(Value::Array(a)) => !a.is_empty(),
        Some(Value::Object(o)) => !o.is_empty(),
    }
}

/// `msg.get(key) or {}`, as an object (anything else reads as empty, where Python would have failed).
fn obj<'a>(m: &'a Map<String, Value>, key: &str) -> &'a Map<String, Value> {
    static EMPTY: std::sync::OnceLock<Map<String, Value>> = std::sync::OnceLock::new();
    match m.get(key) {
        Some(Value::Object(o)) => o,
        _ => EMPTY.get_or_init(Map::new),
    }
}

fn py_str(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        Value::Null => "None".into(),
        Value::Bool(b) => if *b { "True" } else { "False" }.into(),
        other => String::from_utf8_lossy(&dumps(other)).into_owned(),
    }
}

/// `mcp_client_name`: "claude-ai" -> "Claude", what her pill calls the app using her.
fn client_name(info: Option<&Value>) -> String {
    let raw = match info.and_then(Value::as_object).and_then(|o| o.get("name")) {
        Some(v) if truthy(Some(v)) => py_str(v),
        _ => String::new(),
    };
    let low = raw.to_lowercase();
    for (k, v) in [("claude", "Claude"), ("local-agent", "Claude"), ("antigravity", "Antigravity"),
                   ("cursor", "Cursor"), ("windsurf", "Windsurf"), ("codex", "Codex"), ("kiro", "Kiro"),
                   ("gemini", "Gemini"), ("chatgpt", "ChatGPT"), ("openai", "ChatGPT"), ("code", "VS Code")] {
        if low.contains(k) {
            return v.into();
        }
    }
    if raw.is_empty() { "AI app".into() } else { raw.chars().take(14).collect() }
}

/// `mcp_reply` for everything but a tool call: its reply, or None for a notification.
fn reply(c: &Contract, msg: &Map<String, Value>) -> Option<Value> {
    let id = msg.get("id").filter(|v| !v.is_null())?.clone();
    let params = obj(msg, "params");
    let method = msg.get("method").map_or(String::new(), py_str);
    let res = match method.as_str() {
        "initialize" => json!({
            "protocolVersion": params.get("protocolVersion").cloned().unwrap_or_else(|| json!("2025-06-18")),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "zehen", "version": c.version},
            "instructions": c.skill,
        }),
        "ping" => json!({}),
        "tools/list" => json!({"tools": c.tools}),
        _ => return Some(json!({"jsonrpc": "2.0", "id": id,
                                "error": {"code": -32601, "message": format!("method not found: {method}")}})),
    };
    Some(json!({"jsonrpc": "2.0", "id": id, "result": res}))
}

// ---- the ZEHEN app: her pipe, her key, opening her ----

/// MCP_PIPE. zehen.py passes its own (--pipe): Python's \W and Rust's alphanumeric part ways on some letters.
fn pipe_name() -> String {
    let user: String = std::env::var("USERNAME").unwrap_or_default().chars()
        .filter(|ch| ch.is_alphanumeric() || *ch == '_').collect(); // re.sub(r"\W", "", ...)
    format!(r"\\.\pipe\zehen-mcp-{}", if user.is_empty() { "me" } else { &user })
}

/// MCP_KEY, under Path.home() as Python finds it.
fn key_path() -> PathBuf {
    let home = std::env::var_os("USERPROFILE").map(PathBuf::from).unwrap_or_else(|| {
        let mut h = std::env::var_os("HOMEDRIVE").unwrap_or_default();
        h.push(std::env::var_os("HOMEPATH").unwrap_or_default());
        PathBuf::from(h)
    });
    home.join(".zehen").join("mcp.key")
}

/// `mcp_via_app`: one tool call done by the running app. None when she can't be reached (then nothing was done,
/// so it is safe to try another way).
/// stopped(): the AI app cancelled this call. The pipe is then closed, which stops the job, and Null comes back (no
/// reply is due).
fn via_app(pipe: &str, name: &Value, args: &Value, client: &str, wait: Duration, mut tick: Option<&mut dyn FnMut()>,
           stopped: &dyn Fn() -> bool) -> Option<Value> {
    let end = Instant::now() + wait;
    let pipe = loop {
        let got = std::fs::read(key_path()).and_then(|key| zpipe::client(pipe, &key, Duration::ZERO));
        match got {
            Ok(p) => break p,
            Err(_) if stopped() => return Some(Value::Null),
            Err(_) if Instant::now() >= end => return None, // not running, still starting, or an older ZEHEN
            Err(_) => sleep(Duration::from_millis(250)),
        }
    };
    let job = json!({"tool": name, "args": args, "client": client, "pid": std::process::id()});
    let closed = |kind: &str| json!({"content": [{"type": "text", "text":
        format!("ZEHEN closed before finishing ({kind}): check the screen before trying again.")}], "isError": true});
    if pipe.send(&serde_json::to_vec(&job).unwrap()).is_err() {
        return Some(closed("BrokenPipeError"));
    }
    let (mut beat, mut nap) = (Instant::now() + Duration::from_secs(5), 1);
    let got = loop {
        match pipe.ready() {
            Ok(true) => break pipe.recv(usize::MAX),
            Err(e) => break Err(e),
            Ok(false) => {}
        }
        if stopped() {
            return Some(Value::Null); // the pipe closes here: she sees that, and stops the job
        }
        if Instant::now() >= beat {
            beat = Instant::now() + Duration::from_secs(5);
            if let Some(t) = &mut tick {
                t(); // still working: tell the AI app, so it doesn't give up
            }
        }
        sleep(Duration::from_millis(nap)); // a quick answer is passed on within a millisecond or two
        nap = (nap + 1).min(25);
    };
    Some(match got {
        Ok(b) => serde_json::from_slice(&b).unwrap_or_else(|_| closed("JSONDecodeError")),
        Err(_) => closed("EOFError"), // she went away mid-job: it may be half done, so say so rather than redo it
    })
}

#[link(name = "kernel32")]
extern "system" {
    fn OpenMutexW(access: u32, inherit: i32, name: *const u16) -> isize;
    fn CloseHandle(h: isize) -> i32;
}

fn zehen_running() -> bool {
    let name: Vec<u16> = "Local\\ZEHEN-running\0".encode_utf16().collect();
    let h = unsafe { OpenMutexW(0x0010_0000, 0, name.as_ptr()) }; // SYNCHRONIZE: only_one's mutex
    if h != 0 {
        unsafe { CloseHandle(h) };
    }
    h != 0
}

struct Home {
    dir: PathBuf,
    python: PathBuf,
    pipe: String,
}

impl Home {
    /// Python started the way the AI app starts the Python bridge: from ZEHEN's folder, which it imports from.
    fn python(&self, exe: &Path) -> Command {
        let mut c = Command::new(exe);
        c.current_dir(&self.dir).env("PYTHONPATH", &self.dir);
        c
    }

    /// `zehen_start`: open the app (her pill, glow and buddy) unless she is running. True when she was started.
    fn start_app(&self) -> bool {
        if zehen_running() {
            return false;
        }
        let w = self.python.with_file_name("pythonw.exe");
        let exe = if w.exists() { w } else { self.python.clone() };
        for away in [0x0100_0000u32, 0] {
            // CREATE_BREAKAWAY_FROM_JOB: she stays open when the AI app closes (not every job lets her)
            let ok = self.python(&exe).args(["-m", "zehen"])
                .stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null())
                .creation_flags(0x0000_0008 | 0x0000_0200 | away) // DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
                .spawn();
            if ok.is_ok() {
                return true;
            }
        }
        false
    }

    /// The Python bridge takes over this session. `first`: the message it starts with (what was read since, and then
    /// the rest of stdin, follow); None: before anything was read, so it reads stdin itself.
    fn hand_over(&self, first: Option<(&[u8], &str)>, rest: Option<&mpsc::Receiver<Vec<u8>>>) -> ! {
        let mut c = self.python(&self.python);
        c.args(["-m", "zehen", "--mcp"]).stdout(Stdio::inherit()).stderr(Stdio::inherit());
        if let Some((_, client)) = first {
            c.env("ZEHEN_MCP_HANDOVER", client).stdin(Stdio::piped()); // the app was opened (or tried) already
        } else {
            c.stdin(Stdio::inherit());
        }
        let mut child = match c.spawn() {
            Ok(ch) => ch,
            Err(e) => {
                eprintln!("zehen-mcp: couldn't start {}: {e}", self.python.display());
                std::process::exit(1);
            }
        };
        if let (Some((line, _)), Some(mut stdin)) = (first, child.stdin.take()) {
            let mut ok = stdin.write_all(line).and_then(|_| stdin.flush()).is_ok();
            while let (true, Some(Ok(l))) = (ok, rest.map(|r| r.recv())) {
                ok = stdin.write_all(&l).and_then(|_| stdin.flush()).is_ok();
            }
        }
        std::process::exit(child.wait().ok().and_then(|s| s.code()).unwrap_or(1));
    }
}

/// zehen.py's VERSION, from the first lines of the file.
fn version_of(zehen_py: &Path) -> Option<String> {
    let mut head = vec![0u8; 16384];
    let n = std::fs::File::open(zehen_py).and_then(|mut f| f.read(&mut head)).ok()?;
    let text = String::from_utf8_lossy(&head[..n]).into_owned();
    let line = text.lines().find(|l| l.starts_with("VERSION = \""))?;
    Some(line["VERSION = \"".len()..].split('"').next()?.to_string())
}

fn main() {
    let c = contract();
    let mut argv = std::env::args().skip(1);
    let (mut dir, mut python, mut pipe) = (None, None, None);
    while let Some(a) = argv.next() {
        match a.as_str() {
            "--version" => {
                println!("zehen-mcp {}", c.version);
                return;
            }
            "--contract" => {
                // what it serves before the app is up: zehen.py checks it is exactly hers before linking to it
                let _ = io::stdout().write_all(CONTRACT.as_bytes());
                return;
            }
            "--dir" => dir = argv.next().map(PathBuf::from),
            "--python" => python = argv.next().map(PathBuf::from),
            "--pipe" => pipe = argv.next(),
            _ => {}
        }
    }
    let dir = dir.or_else(|| std::env::current_exe().ok()?.parent().map(Path::to_path_buf)).unwrap_or_default();
    let python = python.or_else(|| {
        let j: Value = serde_json::from_slice(&std::fs::read(dir.join("installed.json")).ok()?).ok()?;
        j["python"].as_str().map(PathBuf::from)
    }).unwrap_or_else(|| PathBuf::from("python.exe"));
    let home = Home { dir, python, pipe: pipe.unwrap_or_else(pipe_name) };

    if version_of(&home.dir.join("zehen.py")).as_deref() != Some(c.version.as_str()) {
        home.hand_over(None, None); // another ZEHEN beside us: her own bridge knows her tools
    }
    // stdin is read on a thread of its own: a ping is answered at once and a cancelled call is known at once, even
    // while another call runs. Pings stay out of the queue; a cancel notice goes on in it too, for a bridge that takes over.
    let out = Arc::new(Mutex::new(io::stdout()));
    let off: Arc<Mutex<HashSet<String>>> = Arc::default();
    let (tx, inbox) = mpsc::channel::<Vec<u8>>();
    {
        let (out, off) = (Arc::clone(&out), Arc::clone(&off));
        thread::spawn(move || {
            let mut rx = io::stdin().lock();
            loop {
                let mut line = Vec::new();
                if rx.read_until(b'\n', &mut line).unwrap_or(0) == 0 {
                    return;
                }
                let msg = serde_json::from_slice::<Value>(&line).ok();
                let method = msg.as_ref().and_then(|m| m.get("method")).and_then(Value::as_str);
                let id = msg.as_ref().and_then(|m| m.get("id")).filter(|v| !v.is_null());
                if method == Some("notifications/cancelled") {
                    if let Some(r) = msg.as_ref().and_then(|m| m.pointer("/params/requestId")) {
                        off.lock().unwrap().insert(r.to_string());
                    }
                } else if let (Some("ping"), Some(id)) = (method, id) {
                    let _ = send(&mut *out.lock().unwrap(), &json!({"jsonrpc": "2.0", "id": id, "result": {}}));
                    continue;
                }
                if tx.send(line).is_err() {
                    return;
                }
            }
        });
    }
    let say = |v: &Value| send(&mut *out.lock().unwrap(), v);
    let mut client = "AI app".to_string();
    let mut opened: Option<Instant> = None; // when she was last opened: again if she was closed since
    while let Ok(line) = inbox.recv() {
        let Ok(Value::Object(msg)) = serde_json::from_slice::<Value>(&line) else { continue };
        let method = msg.get("method").and_then(Value::as_str);
        if method == Some("initialize") {
            client = client_name(obj(&msg, "params").get("clientInfo"));
        }
        let id = msg.get("id").filter(|v| !v.is_null()).map(Value::to_string);
        let stopped = || id.as_ref().is_some_and(|i| off.lock().unwrap().contains(i));
        if stopped() {
            continue; // stopped before it began: never done
        }
        let reply_ = if method == Some("tools/call") && id.is_some() {
            let p = obj(&msg, "params");
            let name = p.get("name").cloned().unwrap_or_else(|| json!(""));
            let args = if truthy(p.get("arguments")) { p["arguments"].clone() } else { json!({}) };
            let tok = obj(p, "_meta").get("progressToken").filter(|v| !v.is_null()).cloned();
            let mut beat = 0u64;
            let mut go = |wait: Duration| {
                let mut t = || {
                    beat += 1;
                    let _ = say(&json!({"jsonrpc": "2.0", "method": "notifications/progress",
                                        "params": {"progressToken": tok, "progress": beat}}));
                };
                via_app(&home.pipe, &name, &args, &client, wait, if tok.is_some() { Some(&mut t) } else { None }, &stopped)
            };
            let mut res = go(Duration::ZERO);
            if res.is_none() && opened.is_none_or(|t| t.elapsed() > Duration::from_secs(60)) {
                // open her, again if you closed her since; a ZEHEN that is still starting gets a moment
                opened = Some(Instant::now());
                let wait = if home.start_app() { 40 } else { 8 };
                res = go(Duration::from_secs(wait));
            }
            if res.is_none() && zehen_running() {
                // she is there: a second, unseen ZEHEN would click where no Esc could stop it
                res = Some(json!({"content": [{"type": "text", "text": "ZEHEN is open but isn't answering: she is still starting, or \
busy. Nothing was done. Try again in a moment."}], "isError": true}));
            }
            match res {
                Some(Value::Null) => None, // cancelled: no reply is due
                Some(r) => Some(json!({"jsonrpc": "2.0", "id": msg["id"], "result": r})),
                None => home.hand_over(Some((&line, &client)), Some(&inbox)), // the rest of ZEHEN does it (run_mcp)
            }
        } else {
            reply(&c, &msg)
        };
        if let Some(r) = reply_ {
            if say(&r).is_err() {
                return; // the AI app has gone
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn floats_print_as_python_does() {
        for (v, want) in [(1.0, "1.0"), (0.5, "0.5"), (-2.25, "-2.25"), (1e16, "1e+16"), (1e15, "1000000000000000.0"),
                          (123456.789, "123456.789"), (0.0001, "0.0001"), (0.00001, "1e-05"), (1.5e-7, "1.5e-07"),
                          (1.2345678901234567e+300, "1.2345678901234567e+300"), (0.1 + 0.2, "0.30000000000000004"),
                          (-0.0, "-0.0"), (100.0, "100.0"), (5e-324, "5e-324")] {
            assert_eq!(py_float(v), want, "{v:e}");
        }
    }

    #[test]
    fn json_is_laid_out_as_python_does() {
        let v: Value = serde_json::from_str(r#"{"a":[1,2,{"b":"é\n\u0001"}],"c":{},"d":[],"e":null,"f":true,"g":2.5}"#).unwrap();
        assert_eq!(String::from_utf8(dumps(&v)).unwrap(),
                   r#"{"a": [1, 2, {"b": "é\n\u0001"}], "c": {}, "d": [], "e": null, "f": true, "g": 2.5}"#);
    }

    #[test]
    fn clients_are_named_as_python_names_them() {
        for (info, want) in [(json!({"name": "claude-ai"}), "Claude"), (json!({"name": "Visual Studio Code"}), "VS Code"),
                             (json!({"name": "antigravity"}), "Antigravity"), (json!({}), "AI app"),
                             (json!({"name": "a-very-long-client-name"}), "a-very-long-cl"), (json!(null), "AI app"),
                             (json!({"name": 7}), "7")] {
            assert_eq!(client_name(Some(&info)), want);
        }
        assert_eq!(client_name(None), "AI app");
    }

    #[test]
    fn replies_match_mcp_reply() {
        let c = contract();
        let m = |s: &str| serde_json::from_str::<Map<String, Value>>(s).unwrap();
        assert!(reply(&c, &m(r#"{"method":"notifications/initialized"}"#)).is_none());
        assert!(reply(&c, &m(r#"{"id":null,"method":"ping"}"#)).is_none());
        assert_eq!(reply(&c, &m(r#"{"id":3,"method":"ping"}"#)).unwrap(), json!({"jsonrpc": "2.0", "id": 3, "result": {}}));
        let r = reply(&c, &m(r#"{"id":"a","method":"initialize","params":{"protocolVersion":"2024-11-05"}}"#)).unwrap();
        assert_eq!(r["result"]["protocolVersion"], "2024-11-05");
        assert_eq!(r["result"]["serverInfo"]["version"], c.version.as_str());
        let r = reply(&c, &m(r#"{"id":1,"method":"initialize"}"#)).unwrap();
        assert_eq!(r["result"]["protocolVersion"], "2025-06-18");
        assert_eq!(reply(&c, &m(r#"{"id":1,"method":"nope"}"#)).unwrap()["error"]["message"], "method not found: nope");
        assert_eq!(reply(&c, &m(r#"{"id":1}"#)).unwrap()["error"]["message"], "method not found: ");
    }

    #[test]
    fn truthiness_matches_python() {
        for (v, want) in [(json!(null), false), (json!(0), false), (json!(0.0), false), (json!(""), false),
                          (json!([]), false), (json!({}), false), (json!(false), false), (json!(1), true),
                          (json!("x"), true), (json!([0]), true), (json!({"a": 1}), true)] {
            assert_eq!(truthy(Some(&v)), want, "{v}");
        }
    }
}

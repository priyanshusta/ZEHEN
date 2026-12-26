//! ZEHEN's named pipe, as Python's `multiprocessing.connection` speaks it on Windows, byte for byte:
//! one pipe *message* per `send_bytes`, and the key handshake (`deliver_challenge` / `answer_challenge`) in both
//! its forms: `{sha256}` (Python 3.12+) and raw HMAC-MD5 (Python 3.10 and 3.11, which ZEHEN's installer also uses).
//!
//! The server side is locked the way `mcp_listener` in zehen.py locks it: an access list for this user only,
//! remote callers refused by Windows, and a caller whose process runs as anyone else dropped before the handshake.

#![cfg(windows)]

use hmac::{Hmac, Mac};
use std::ffi::c_void;
use std::io;
use std::ptr::{null, null_mut};
use std::thread::sleep;
use std::time::{Duration, Instant};

type Handle = isize;
const INVALID: Handle = -1;

const GENERIC_READ: u32 = 0x8000_0000;
const GENERIC_WRITE: u32 = 0x4000_0000;
const OPEN_EXISTING: u32 = 3;
const PIPE_ACCESS_DUPLEX: u32 = 0x3;
const FILE_FLAG_FIRST_PIPE_INSTANCE: u32 = 0x0008_0000;
const PIPE_TYPE_MESSAGE: u32 = 0x4;
const PIPE_READMODE_MESSAGE: u32 = 0x2;
const PIPE_REJECT_REMOTE_CLIENTS: u32 = 0x8;
const PIPE_UNLIMITED_INSTANCES: u32 = 255;
const ERROR_FILE_NOT_FOUND: u32 = 2;
const ERROR_SEM_TIMEOUT: u32 = 121;
const ERROR_PIPE_BUSY: u32 = 231;
const ERROR_MORE_DATA: u32 = 234;
const ERROR_PIPE_CONNECTED: u32 = 535;
const BUFSIZE: u32 = 8192; // multiprocessing's own

#[repr(C)]
struct SecurityAttributes {
    size: u32,
    sd: *mut c_void,
    inherit: i32,
}

#[link(name = "kernel32")]
extern "system" {
    fn CreateFileW(name: *const u16, access: u32, share: u32, sa: *const c_void, disp: u32, flags: u32,
                   template: Handle) -> Handle;
    fn WaitNamedPipeW(name: *const u16, timeout_ms: u32) -> i32;
    fn PeekNamedPipe(h: Handle, buf: *mut u8, size: u32, read: *mut u32, avail: *mut u32, left: *mut u32) -> i32;
    fn SetNamedPipeHandleState(h: Handle, mode: *const u32, max_count: *const u32, timeout: *const u32) -> i32;
    fn ReadFile(h: Handle, buf: *mut u8, n: u32, read: *mut u32, ov: *mut c_void) -> i32;
    fn WriteFile(h: Handle, buf: *const u8, n: u32, written: *mut u32, ov: *mut c_void) -> i32;
    fn CloseHandle(h: Handle) -> i32;
    fn GetLastError() -> u32;
    fn CreateNamedPipeW(name: *const u16, open_mode: u32, pipe_mode: u32, max_instances: u32, out_size: u32,
                        in_size: u32, timeout_ms: u32, sa: *const SecurityAttributes) -> Handle;
    fn ConnectNamedPipe(h: Handle, ov: *mut c_void) -> i32;
    fn GetNamedPipeClientProcessId(h: Handle, pid: *mut u32) -> i32;
    fn GetCurrentProcess() -> Handle;
    fn OpenProcess(access: u32, inherit: i32, pid: u32) -> Handle;
    fn LocalFree(p: *mut c_void) -> *mut c_void;
}

#[link(name = "advapi32")]
extern "system" {
    fn OpenProcessToken(process: Handle, access: u32, token: *mut Handle) -> i32;
    fn GetTokenInformation(token: Handle, class: i32, info: *mut c_void, len: u32, ret: *mut u32) -> i32;
    fn ConvertSidToStringSidW(sid: *mut c_void, out: *mut *mut u16) -> i32;
    fn ConvertStringSecurityDescriptorToSecurityDescriptorW(s: *const u16, revision: u32, sd: *mut *mut c_void,
                                                           size: *mut u32) -> i32;
}

#[link(name = "bcrypt")]
extern "system" {
    fn BCryptGenRandom(alg: Handle, buf: *mut u8, n: u32, flags: u32) -> i32;
}

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

fn last_error() -> io::Error {
    io::Error::from_raw_os_error(unsafe { GetLastError() } as i32)
}

fn denied(msg: &str) -> io::Error {
    io::Error::new(io::ErrorKind::PermissionDenied, msg.to_string())
}

/// Cryptographically random bytes from Windows (BCRYPT_USE_SYSTEM_PREFERRED_RNG).
pub fn random_bytes(buf: &mut [u8]) -> io::Result<()> {
    if unsafe { BCryptGenRandom(0, buf.as_mut_ptr(), buf.len() as u32, 2) } != 0 {
        return Err(io::Error::other("BCryptGenRandom failed"));
    }
    Ok(())
}

/// One end of a message pipe. Messages go out whole and come in whole, as `send_bytes` / `recv_bytes` see them.
pub struct Pipe(Handle);

// A pipe handle may be used from any thread; ZEHEN never reads (or writes) it from two threads at once.
unsafe impl Send for Pipe {}
unsafe impl Sync for Pipe {}

impl Drop for Pipe {
    fn drop(&mut self) {
        unsafe { CloseHandle(self.0) };
    }
}

impl Pipe {
    /// Open the pipe `name` (`\\.\pipe\...`) as multiprocessing's `PipeClient` does. A missing pipe (the app not
    /// running yet) is retried until `wait` runs out; a busy one, up to 20 s as Python waits.
    pub fn connect(name: &str, wait: Duration) -> io::Result<Pipe> {
        let w = wide(name);
        let start = Instant::now();
        loop {
            let h = unsafe { CreateFileW(w.as_ptr(), GENERIC_READ | GENERIC_WRITE, 0, null(), OPEN_EXISTING, 0, 0) };
            if h != INVALID {
                let mode = PIPE_READMODE_MESSAGE;
                if unsafe { SetNamedPipeHandleState(h, &mode, null(), null()) } == 0 {
                    let e = last_error();
                    unsafe { CloseHandle(h) };
                    return Err(e);
                }
                return Ok(Pipe(h));
            }
            let code = unsafe { GetLastError() };
            let busy = code == ERROR_PIPE_BUSY || code == ERROR_SEM_TIMEOUT;
            let limit = if busy { wait.max(Duration::from_secs(20)) } else { wait };
            if start.elapsed() >= limit || !(busy || code == ERROR_FILE_NOT_FOUND) {
                return Err(io::Error::from_raw_os_error(code as i32));
            }
            if busy {
                unsafe { WaitNamedPipeW(w.as_ptr(), 1000) };
            } else {
                sleep(Duration::from_millis(250));
            }
        }
    }

    /// One whole message.
    pub fn send(&self, buf: &[u8]) -> io::Result<()> {
        let mut n = 0u32;
        if unsafe { WriteFile(self.0, buf.as_ptr(), buf.len() as u32, &mut n, null_mut()) } == 0 {
            return Err(last_error());
        }
        if n as usize != buf.len() {
            return Err(io::Error::new(io::ErrorKind::WriteZero, "the pipe took part of a message"));
        }
        Ok(())
    }

    /// Is there something to read? An error when the other end has closed.
    pub fn ready(&self) -> io::Result<bool> {
        let mut n = 0u32;
        if unsafe { PeekNamedPipe(self.0, null_mut(), 0, null_mut(), &mut n, null_mut()) } == 0 {
            return Err(last_error());
        }
        Ok(n > 0)
    }

    /// One whole message (however long: Windows hands it over in pieces). Longer than `max`: an error.
    pub fn recv(&self, max: usize) -> io::Result<Vec<u8>> {
        let mut out = Vec::new();
        let mut buf = vec![0u8; 65536];
        loop {
            let mut n = 0u32;
            let ok = unsafe { ReadFile(self.0, buf.as_mut_ptr(), buf.len() as u32, &mut n, null_mut()) };
            out.extend_from_slice(&buf[..n as usize]);
            if out.len() > max {
                return Err(io::Error::new(io::ErrorKind::InvalidData, "message too large"));
            }
            if ok != 0 {
                return Ok(out);
            }
            let code = unsafe { GetLastError() };
            if code != ERROR_MORE_DATA {
                return Err(io::Error::from_raw_os_error(code as i32));
            }
        }
    }

    /// The raw handle (for the checks below).
    pub fn handle(&self) -> isize {
        self.0
    }
}

const CHALLENGE: &[u8] = b"#CHALLENGE#";
const WELCOME: &[u8] = b"#WELCOME#";
const FAILURE: &[u8] = b"#FAILURE#";
const SHA256: &[u8] = b"{sha256}";
const MESSAGE_LENGTH: usize = 40; // multiprocessing's MESSAGE_LENGTH

fn hmac_sha256(key: &[u8], msg: &[u8]) -> Vec<u8> {
    let mut m = <Hmac<sha2::Sha256> as Mac>::new_from_slice(key).expect("HMAC takes any key");
    m.update(msg);
    m.finalize().into_bytes().to_vec()
}

fn hmac_md5(key: &[u8], msg: &[u8]) -> Vec<u8> {
    let mut m = <Hmac<md5::Md5> as Mac>::new_from_slice(key).expect("HMAC takes any key");
    m.update(msg);
    m.finalize().into_bytes().to_vec()
}

/// Constant-time equality, as `hmac.compare_digest`.
fn same(a: &[u8], b: &[u8]) -> bool {
    a.len() == b.len() && a.iter().zip(b).fold(0u8, |acc, (x, y)| acc | (x ^ y)) == 0
}

/// Prove we hold the key (multiprocessing's `answer_challenge`).
pub fn answer_challenge(p: &Pipe, key: &[u8]) -> io::Result<()> {
    let m = p.recv(256)?;
    let msg = m.strip_prefix(CHALLENGE).ok_or_else(|| denied("protocol error, expected challenge"))?;
    if msg.len() < 20 {
        return Err(denied("challenge too short"));
    }
    let response = if msg.starts_with(SHA256) {
        [SHA256, &hmac_sha256(key, msg)].concat() // the MAC covers the "{sha256}" prefix too
    } else if msg.len() == 20 || msg.len() == 16 {
        hmac_md5(key, msg) // a Python 3.10 or 3.11 ZEHEN
    } else {
        return Err(denied("unsupported challenge digest"));
    };
    p.send(&response)?;
    if p.recv(256)? != WELCOME {
        return Err(denied("digest sent was rejected"));
    }
    Ok(())
}

/// Make the other end prove it holds the key (multiprocessing's `deliver_challenge`).
pub fn deliver_challenge(p: &Pipe, key: &[u8]) -> io::Result<()> {
    let mut nonce = [0u8; MESSAGE_LENGTH];
    random_bytes(&mut nonce)?;
    let msg = [SHA256, &nonce[..]].concat();
    p.send(&[CHALLENGE, &msg].concat())?;
    let response = p.recv(256)?;
    let good = if let Some(mac) = response.strip_prefix(SHA256) {
        same(mac, &hmac_sha256(key, &msg))
    } else {
        response.len() == 16 && same(&response, &hmac_md5(key, &msg)) // a Python 3.10 or 3.11 caller
    };
    if !good {
        let _ = p.send(FAILURE);
        return Err(denied("digest received was wrong"));
    }
    p.send(WELCOME)
}

/// What `Client(name, family="AF_PIPE", authkey=key)` does: open, then prove ourselves, then check them.
pub fn client(name: &str, key: &[u8], wait: Duration) -> io::Result<Pipe> {
    let p = Pipe::connect(name, wait)?;
    answer_challenge(&p, key)?;
    deliver_challenge(&p, key)?;
    Ok(p)
}

/// The user a process runs as ("S-1-5-21-..."): this one (`None`) or another by id. `None` back when Windows won't
/// say (a process that is gone, or an elevated one).
pub fn process_user(pid: Option<u32>) -> Option<String> {
    unsafe {
        let proc_ = match pid {
            None => GetCurrentProcess(),
            Some(id) => OpenProcess(0x1000, 0, id), // PROCESS_QUERY_LIMITED_INFORMATION
        };
        if proc_ == 0 {
            return None;
        }
        let mut tok: Handle = 0;
        let mut out = None;
        if OpenProcessToken(proc_, 0x0008, &mut tok) != 0 {
            // TOKEN_QUERY
            let mut buf = [0usize; 64];
            let mut n = 0u32;
            if GetTokenInformation(tok, 1, buf.as_mut_ptr() as *mut c_void, (buf.len() * 8) as u32, &mut n) != 0 {
                let mut s: *mut u16 = null_mut();
                if ConvertSidToStringSidW(buf[0] as *mut c_void, &mut s) != 0 {
                    let len = (0..).take_while(|&i| *s.add(i) != 0).count();
                    out = Some(String::from_utf16_lossy(std::slice::from_raw_parts(s, len)));
                    LocalFree(s as *mut c_void);
                }
            }
            CloseHandle(tok);
        }
        if pid.is_some() {
            CloseHandle(proc_);
        }
        out
    }
}

/// A pipe server locked as `mcp_listener` is: only this user may open it, never from another PC, and a caller
/// whose process runs as anyone else is turned away before the handshake.
pub struct Listener {
    name: Vec<u16>,
    key: Vec<u8>,
    sa: SecurityAttributes,
    first: bool,
}

unsafe impl Send for Listener {}

impl Listener {
    pub fn bind(name: &str, key: &[u8]) -> io::Result<Listener> {
        let me = process_user(None).ok_or_else(|| denied("can't tell who this process runs as"))?;
        let mut sd: *mut c_void = null_mut();
        let sddl = wide(&format!("D:P(A;;GA;;;{me})")); // nothing inherited; this user, full access
        if unsafe { ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl.as_ptr(), 1, &mut sd, null_mut()) } == 0 {
            return Err(last_error());
        }
        Ok(Listener { name: wide(name), key: key.to_vec(), sa: SecurityAttributes { size: 24, sd, inherit: 0 },
                      first: true })
    }

    /// The next caller that is this user and holds the key.
    pub fn accept(&mut self) -> io::Result<Pipe> {
        let open = PIPE_ACCESS_DUPLEX | if self.first { FILE_FLAG_FIRST_PIPE_INSTANCE } else { 0 };
        let h = unsafe {
            CreateNamedPipeW(self.name.as_ptr(), open,
                             PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_REJECT_REMOTE_CLIENTS,
                             PIPE_UNLIMITED_INSTANCES, BUFSIZE, BUFSIZE, 0, &self.sa)
        };
        if h == INVALID {
            return Err(last_error());
        }
        self.first = false;
        let p = Pipe(h);
        if unsafe { ConnectNamedPipe(h, null_mut()) } == 0 && unsafe { GetLastError() } != ERROR_PIPE_CONNECTED {
            return Err(last_error());
        }
        let mut pid = 0u32;
        let them = if unsafe { GetNamedPipeClientProcessId(h, &mut pid) } != 0 { process_user(Some(pid)) } else { None };
        if them.is_none() || them != process_user(None) {
            return Err(denied("a caller running as another user was turned away"));
        }
        deliver_challenge(&p, &self.key)?; // what Listener.accept does with an authkey
        answer_challenge(&p, &self.key)?;
        Ok(p)
    }
}

impl Drop for Listener {
    fn drop(&mut self) {
        unsafe { LocalFree(self.sa.sd) };
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::thread;

    fn name() -> String {
        let mut r = [0u8; 6];
        random_bytes(&mut r).unwrap();
        format!(r"\\.\pipe\zpipe-test-{}-{:02x?}", std::process::id(), r).replace([',', ' ', '[', ']'], "")
    }

    #[test]
    fn handshake_and_messages() {
        let n = name();
        let key = b"0123456789abcdef0123456789abcdef".to_vec();
        let mut l = Listener::bind(&n, &key).unwrap();
        let k2 = key.clone();
        let n2 = n.clone();
        let t = thread::spawn(move || {
            let c = client(&n2, &k2, Duration::from_secs(5)).unwrap();
            c.send(b"hello").unwrap();
            let big = c.recv(1 << 24).unwrap();
            assert_eq!(big.len(), 300_000); // longer than one read: ERROR_MORE_DATA, put back together
            assert!(big.iter().enumerate().all(|(i, &b)| b == (i % 251) as u8));
            assert_eq!(c.recv(10).unwrap(), b""); // an empty message is a message
        });
        let s = l.accept().unwrap();
        assert_eq!(s.recv(100).unwrap(), b"hello");
        s.send(&(0..300_000).map(|i| (i % 251) as u8).collect::<Vec<_>>()).unwrap();
        s.send(b"").unwrap();
        t.join().unwrap();
    }

    #[test]
    fn wrong_key_is_refused_both_ways() {
        let n = name();
        let mut l = Listener::bind(&n, b"right key").unwrap();
        let n2 = n.clone();
        let t = thread::spawn(move || client(&n2, b"wrong key", Duration::from_secs(5)).map(|_| ()));
        assert!(l.accept().is_err());
        assert!(t.join().unwrap().is_err());
    }

    /// A bare pipe with Windows' default security, to play a Python 3.10/3.11 ZEHEN by hand.
    fn raw_server(n: &str) -> Pipe {
        let h = unsafe {
            CreateNamedPipeW(wide(n).as_ptr(), PIPE_ACCESS_DUPLEX, PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE, 1,
                             BUFSIZE, BUFSIZE, 0, null())
        };
        assert_ne!(h, INVALID);
        Pipe(h)
    }

    #[test]
    fn legacy_md5_both_ways() {
        let n = name();
        let srv = raw_server(&n);
        let n2 = n.clone();
        let t = thread::spawn(move || client(&n2, b"k", Duration::from_secs(5)).map(|_| ()));
        unsafe { ConnectNamedPipe(srv.0, null_mut()) };
        // the old server's challenge: 20 raw bytes, a raw HMAC-MD5 back
        let msg = [7u8; 20];
        srv.send(&[CHALLENGE, &msg[..]].concat()).unwrap();
        assert!(same(&srv.recv(256).unwrap(), &hmac_md5(b"k", &msg)));
        srv.send(WELCOME).unwrap();
        // our modern challenge, answered the old way: raw MD5 over the whole message, "{sha256}" and all
        let ch = srv.recv(256).unwrap();
        let body = ch.strip_prefix(CHALLENGE).unwrap();
        assert!(body.starts_with(SHA256) && body.len() == SHA256.len() + MESSAGE_LENGTH);
        srv.send(&hmac_md5(b"k", body)).unwrap();
        assert_eq!(srv.recv(256).unwrap(), WELCOME);
        t.join().unwrap().unwrap();
    }

    #[test]
    fn wrong_md5_is_refused() {
        let n = name();
        let srv = raw_server(&n);
        let n2 = n.clone();
        let t = thread::spawn(move || {
            let p = Pipe::connect(&n2, Duration::from_secs(5)).unwrap();
            deliver_challenge(&p, b"k")
        });
        unsafe { ConnectNamedPipe(srv.0, null_mut()) };
        let ch = srv.recv(256).unwrap();
        srv.send(&hmac_md5(b"not k", &ch[CHALLENGE.len()..])).unwrap();
        assert_eq!(srv.recv(256).unwrap(), FAILURE);
        assert!(t.join().unwrap().is_err());
    }

    #[test]
    fn missing_pipe_gives_up_on_time() {
        let t = Instant::now();
        assert!(Pipe::connect(&name(), Duration::from_millis(600)).is_err());
        assert!(t.elapsed() < Duration::from_secs(3));
    }

    #[test]
    fn this_process_has_a_user() {
        assert!(process_user(None).unwrap().starts_with("S-1-"));
        assert_eq!(process_user(Some(std::process::id())), process_user(None));
    }
}

"""The first five minutes: a download that breaks goes on and never counts as done by half, and the tutorial waits for
what you do, not for her own voice."""
import http.server
import io
import os
import threading
import time
import types
import zipfile

from fake_desktop import TMP, z

BLOB = os.urandom(5_000_000)


class Server(http.server.BaseHTTPRequestHandler):
    """cut: how many answers still stop part way. ranges: does it go on from the middle?"""
    cut, ranges, asked, body, tag = 0, True, [], BLOB, '"v1"'

    def do_GET(self):
        s, at = Server, 0
        s.asked.append(self.headers.get("Range"))
        if s.ranges and (r := self.headers.get("Range")):
            at = int(r[6:].rstrip("-"))
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {at}-{len(s.body) - 1}/{len(s.body)}")
        else:
            self.send_response(200)
        data = s.body[at:]
        self.send_header("Content-Length", str(len(data)))
        self.send_header("ETag", s.tag)
        self.end_headers()
        if s.cut:
            s.cut -= 1
            data = data[:1_500_000]
        self.wfile.write(data)
        self.close_connection = True

    def log_message(self, *a):
        pass


SRV = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=SRV.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{SRV.server_port}/model.bin"
z.time = types.SimpleNamespace(**{k: getattr(time, k) for k in dir(time) if not k.startswith("__")})
z.time.sleep = lambda s: time.sleep(min(s, 0.05))


def fresh(**k):
    Server.cut, Server.ranges, Server.asked, Server.body, Server.tag = k.get("cut", 0), k.get("ranges", True), [], k.get("body", BLOB), '"v1"'
    z.WHOLE.pop("model.bin", None)
    for f in TMP.glob("model*"):
        f.unlink()
    return TMP / "model.bin"


def test_a_broken_download_goes_on():
    dest, seen = fresh(cut=2), []
    z.fetch(URL, dest, progress=lambda d, n: seen.append((d, n)))
    assert dest.read_bytes() == BLOB and Server.asked == [None, "bytes=1500000-", "bytes=3000000-"], Server.asked
    assert seen[-1] == (len(BLOB), len(BLOB)) and not list(TMP.glob("*.part*"))
    dest = fresh(cut=2, ranges=False)  # a server that can't go on from the middle: from the start, and still whole
    z.fetch(URL, dest)
    assert dest.read_bytes() == BLOB
    dest = fresh(cut=99)
    try:
        z.fetch(URL, dest)
        raise AssertionError("a short file counted as done")
    except OSError as e:
        assert "stopped early" in str(e)
    assert not dest.exists() and (TMP / "model.bin.part").stat().st_size == 4_500_000  # kept for the next start
    Server.cut, Server.asked = 0, []
    z.fetch(URL, dest)
    assert dest.read_bytes() == BLOB and Server.asked == ["bytes=4500000-"]
    dest = fresh(cut=99)
    try:
        z.fetch(URL, dest)
    except OSError:
        pass
    Server.cut, Server.tag, Server.body = 0, '"v2"', BLOB[::-1]  # the file was replaced meanwhile: never half of each
    z.fetch(URL, dest)
    assert dest.read_bytes() == BLOB[::-1]


def test_what_arrives_is_checked():
    dest = fresh()
    z.WHOLE["model.bin"] = (len(BLOB), z.hashlib.sha256(BLOB).hexdigest())
    dest.write_bytes(BLOB[:1_500_000])  # what an older version left behind
    assert not z.whole(dest)
    z._fetch_all(URL[:-9], TMP, ("model.bin",), "Voice")(lambda *a: None)
    assert z.whole(dest) and dest.read_bytes() == BLOB
    Server.body = BLOB[::-1]
    try:
        z.fetch(URL, dest)
        raise AssertionError("a damaged file counted as done")
    except RuntimeError as e:
        assert "damaged" in str(e)
    assert dest.read_bytes() == BLOB and not list(TMP.glob("*.part*"))  # the good one stays


def test_two_who_want_the_same_file():
    dest = fresh()
    for t in (ts := [threading.Thread(target=z.fetch, args=(URL, dest)) for _ in range(3)]):
        t.start()
    for t in ts:
        t.join()
    assert dest.read_bytes() == BLOB and len(Server.asked) == 1, Server.asked


def test_a_model_is_unpacked_whole():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as f:
        f.writestr("model-x/a", "1" * 10)
        f.writestr("model-x/b", "2" * 10)
    fresh(body=buf.getvalue())
    dest = TMP / "model-x"
    dest.mkdir()
    (dest / "a").write_text("half")  # closed in the middle of unpacking, once
    z.WHOLE["model-x"] = (20, "")
    assert not z.whole(dest)
    z.fetch(URL, dest, unzip=True)
    assert z.whole(dest) and (dest / "b").exists() and not (TMP / "model-x.new").exists()


class V:
    def __init__(self):
        self.said, self.state, self.level, self.ready, self.enrolled_now, self.enroll_left, self.pending = [], "loading", 0.0, threading.Event(), False, 0, None
        self.error, self.enroll_deadline, self.samples = "", 0.0, []

    def say(self, text):
        self.said.append(text)

    def enroll(self, phrase=None, timeout=0.0):
        self.enroll_left, self.pending, self.enrolled_now = 3, phrase, False

    def enroll_name(self):
        return self.pending or "Hey Zehen"


def hud(**cfg):
    h, v = z.HUD.__new__(z.HUD), V()
    h.cfg, h.t = cfg, types.SimpleNamespace(voice=v, camera_on=False, cfg=cfg, error=None, state=types.SimpleNamespace(active=None, since=0, mode=None))
    h.tut, h.great_until, h.step_start, h.spoken, h.praise, h.now = 0, 0.0, 100.0, None, False, 100.0
    return h, v


def tick(h, secs=0.1):
    """HUD._tick, only the part that runs the tutorial."""
    for _ in range(max(1, round(secs * 30))):
        h.now += 1 / 30
        SRC(h, h.now)


def _tutorial_part():
    import inspect
    import textwrap
    src = inspect.getsource(z.HUD._tick)
    body = src[src.index("        if self.tut is not None and now > self.great_until:"):src.index("        self._easing = False")]
    ns = {}
    exec("def part(self, now):\n    s = self.t.state\n" + textwrap.indent(textwrap.dedent(body), "    "), z.__dict__, ns)
    return ns["part"]


SRC = _tutorial_part()
z.LOCAL_FILE = TMP / "no-brain.gguf"
z.save_config = lambda *a, **k: None


def test_the_tutorial_waits_for_you():
    h, v = hud()
    step = lambda: z.TUTORIAL[h.tut][0] if h.tut is not None and h.tut < len(z.TUTORIAL) else h.tut
    tick(h, 2)
    assert step() == "mic" and not v.said and not v.enroll_left  # still downloading: nothing asked, nothing said
    v.enroll("Hey Jarvis", 90)  # you type a name while it downloads
    v.enroll_left = 3
    v.ready.set()
    v.state = "idle"
    tick(h, 1)
    assert len(v.said) == 1 and "can I hear you" in v.said[0]
    v.state, v.level = "speaking", 0.9
    tick(h, 1)
    assert step() == "mic"  # her own voice doesn't tick it off
    v.state, v.level = "idle", 0.6
    tick(h, 3)
    assert step() == "enroll" and v.pending == "Hey Jarvis" and "Jarvis" in v.said[-1]  # the name you chose is kept
    assert len(v.said) == 2, v.said  # no gesture lessons with the camera off
    v.enroll_left, v.enrolled_now, v.level = 0, True, 0
    v.state = "speaking"
    tick(h, 5)
    assert step() == "voice" and "fun part" in v.said[-1]  # "Got it. Say Hey Zehen..." doesn't pass the next step
    v.state = "listening"
    tick(h, 2)
    assert step() == "brain"
    h.cfg["llm"] = {"api_key": "gsk_" + "x" * 30}
    n = len(v.said)
    tick(h, 4)
    assert step() == len(z.TUTORIAL) and len(v.said) == n + (n == 3)  # finished, but she never talks over your request
    v.state = "idle"
    tick(h, 4)
    assert h.tut is None and h.cfg["tutorial_done"] and v.said[-1].startswith("That's everything")


def test_time_runs_out_or_you_skip():
    h, v = hud(llm={"api_key": "gsk_" + "x" * 30})
    v.ready.set()
    v.state, v.level = "idle", 0.6
    tick(h, 3)
    v.level = 0
    assert z.TUTORIAL[h.tut][0] == "enroll" and v.enroll_left == 3
    v.enroll_left = 0  # 90 seconds went by
    tick(h, 2)
    assert z.TUTORIAL[h.tut][0] == "voice" and not h.praise
    n = len(v.said)
    h.skip_tutorial()
    tick(h, 1)
    assert h.tut is None and len(v.said) == n  # skipped: no closing speech


def test_listening_is_not_hidden_by_a_download():
    h, v = hud()
    h.t.paused, h.t.dl, h.t.reply_at, h.t.ai_job, h.t.mcp_active, h.t.setup = False, None, 0, None, lambda now: False, types.SimpleNamespace(running=True)
    v.state = "idle"
    assert h.voice_mode(1.0) == "idle"
    v.state = "loading"
    assert h.voice_mode(1.0) == "working"


def test_check_yourself():
    """The microphone, her files and her brain, really tried and said in plain words."""
    t, started, real = z.Tracker(None, {}, start=False), [], (z.setup_items, z.verify_key, z.load_config)
    t.voice, t.setup = types.SimpleNamespace(state="idle", error="", deaf_line=lambda now: ""), types.SimpleNamespace(start=lambda: started.append(1))
    z.setup_items = lambda cfg: [{"name": "Her voice (Kokoro)", "check": lambda: not gone}]
    z.load_config = lambda: dict(t.cfg)
    try:
        gone, t.cfg = [], {"llm": {"api_key": "gsk_" + "x" * 30}}
        z.verify_key = lambda *a, **k: {"ok": True, "message": "Verified."}
        assert t._agent("check yourself") == "All good. I hear you, my files are all here and Groq answers.", t._agent("check yourself")
        z.verify_key = lambda *a, **k: {"ok": False, "message": "That key was turned down."}
        gone, t.voice.state, t.voice.error = [1], "off", "no microphone found"
        said = t._agent("run a self check please")
        assert said.startswith("I can't hear you: no microphone found; I'm fetching what was missing: her voice") and "That key was turned down" in said, said
        assert started == [1]
        gone, t.cfg, t.voice.state = [], {}, "idle"
        assert "no brain for hard questions yet" in t._agent("are you working")
    finally:
        z.setup_items, z.verify_key, z.load_config = real


def test_report_a_problem():
    """Filled in for you to read and send yourself: versions and kinds of errors, never your words, key or name."""
    opened, real, conf = [], z.webbrowser.open, z.load_config
    (z.DATA / "zehen.log").write_text('[heard] open my diary\nTraceback (most recent call last):\n  File "C:\\Users\\someone\\ZEHEN\\zehen.py", line 9, in _agent\n'
                                      '    x = secret\nValueError: my diary is private\n', encoding="utf-8")
    t = z.Tracker(None, {"llm": {"api_key": "gsk_" + "x" * 30}}, start=False)
    z.webbrowser.open, z.load_config = opened.append, lambda: dict(t.cfg)
    try:
        said = t._agent("report a problem")
    finally:
        z.webbrowser.open, z.load_config = real, conf
    page = z.urllib.parse.unquote(opened[0])
    assert "I've sent nothing" in said and page.startswith(f"https://github.com/{z.REPO}/issues/new?") and "ValueError in _agent (1" in page and "Brain: Groq" in page
    assert not any(w in page for w in ("diary", "someone", "gsk_", "secret")), page


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok  ", name[5:].replace("_", " "), "|", (f.__doc__ or "").strip().split("\n")[0], flush=True)

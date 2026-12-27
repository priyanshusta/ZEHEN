"""Antigravity through its own command tool (agy): Google's official way. No window is touched, a stop ends it, an empty
or refused run is never taken for an answer. A stand-in plays agy: nothing is sent to anyone."""
import json
import sys
import threading
import time

from fake_desktop import Desk, Win, install, z

CALLS = []


def fake(status="SUCCESS", response="Paris.", error="", err="", chat="c-1", wait=0.0):
    def run(args, timeout, stop=None, cwd=None):
        CALLS.append(args)
        if args[1] == "usage":
            return 0, json.dumps({"status": "SUCCESS", "command": {"data": {"groups": [{"buckets": [
                {"window": "weekly", "remaining_fraction": 0.42}, {"window": "5h", "remaining_fraction": 1}]}]}}}), ""
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if stop is not None and stop.is_set():
                return None, "", ""
            time.sleep(0.01)
        return 0, json.dumps({"status": status, "response": response, "error": error, "conversation_id": chat}), err
    return run


def test_what_agy_says():
    z.agy_exe = lambda: "agy.exe"
    z.run_hidden = fake()
    assert z.agy_ready(True) and z._AGY["quota"] == "42% of the week left, 100% of the five hours left"
    assert z.agy_ask("capital of France?") == ("Paris.", "c-1")
    a = CALLS[-1]
    assert a[:3] == ["agy.exe", "-p", "capital of France?"] and "--dangerously-skip-permissions" not in a and "--conversation" not in a
    z.agy_ask("and Spain?", "c-1")
    assert CALLS[-1][-2:] == ["--conversation", "c-1"]
    for kw, want in (({"response": "", "err": "stalled"}, "didn't answer"), ({"status": "ERROR", "response": "", "error": "authentication required"}, "isn't signed in"),
                     ({"status": "ERROR", "response": "half", "error": "boom"}, "didn't answer")):
        z.run_hidden = fake(**kw)
        try:
            raise AssertionError(z.agy_ask("x"))
        except RuntimeError as e:
            assert want in str(e), e
    z.run_hidden = fake(status="ERROR", response="", error="weekly quota exhausted")
    assert z.agy_ask("x")[0] == z.NO_CREDITS
    assert not z._AGY["ok"]  # signed out: the next job goes the old way until it is signed in


def job(t, ask, secs=5):
    said = t._agent(ask)
    end = time.monotonic() + secs
    while t.ai_job and time.monotonic() < end:
        time.sleep(0.02)
    return said


def test_a_whole_job():
    """"Ask Antigravity ...": answered out loud, the next one goes on in the same chat, no window touched."""
    d = install(Desk(Win(1, "msedge.exe", "Chat"), Win(2, "antigravity.exe", "Antigravity"), fg=1))
    z.run_hidden, z._AGY["at"], spoken = fake(response="Use a list comprehension."), -1e9, []
    t = z.Tracker(None, {}, start=False)
    t.voice = type("V", (), {"say": lambda self, s: spoken.append(s), "alts": [], "state": "idle", "shush": lambda self, **k: None})()
    t._load_apps = t._remember = lambda *a: None
    z.load_config, z.probe_ai_app = lambda: dict(t.cfg), lambda *a, **k: {}
    assert job(t, "ask Antigravity how do I filter a list in python") == "" and spoken[-1:] == ["Use a list comprehension."], (spoken, t.reply)
    assert d.log == [] and d.fg == 1 and d.w[2].text == ""  # not a key, not a window
    job(t, "ask Antigravity what is another way to do that")
    assert CALLS[-1][-2:] == ["--conversation", "c-1"]
    z.run_hidden = fake(wait=10)
    threading.Timer(0.5, lambda: t._agent("stop")).start()
    began = time.monotonic()
    job(t, "ask Antigravity to explain decorators in python", 8)
    assert time.monotonic() - began < 2 and len(spoken) == 2  # stopped: nothing more is said


def test_typing_into_an_app_is_your_choice():
    """Off: your question is copied, the app opened, and nothing is typed or sent."""
    d, opened = install(Desk(Win(1, "msedge.exe", "Chat"), Win(3, "claude.exe", "Claude"), fg=1)), []
    z.launch, z.ai_apps = opened.append, lambda apps: {"claude": "claude-id"}
    t = z.Tracker(None, {"type_into_apps": False}, start=False)
    t._load_apps = t._remember = lambda *a: None
    said = t._hand_off("claude", "Write a poem about rain")
    assert opened == ["claude-id"] and d.clip == "Write a poem about rain" and d.log == [] and "press Ctrl+V" in said
    assert "claude" not in t.ai_have() and "antigravity" in t.ai_have()  # agy is the official way: always fine
    t.cfg["type_into_apps"] = True
    assert "claude" in t.ai_have()


def test_a_program_that_hangs_is_ended():
    code, out, _ = RUN([sys.executable, "-c", "print('hi')"], 20)
    assert (code, out.strip()) == (0, "hi")
    stop = threading.Event()
    threading.Timer(0.5, stop.set).start()
    began = time.monotonic()
    assert RUN([sys.executable, "-c", "import time; time.sleep(60)"], 30, stop)[0] is None and time.monotonic() - began < 8


RUN = z.run_hidden

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok  ", name[5:].replace("_", " "), "|", (f.__doc__ or "").strip().split("\n")[0], flush=True)

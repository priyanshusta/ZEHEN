"""Waiting for an answer from Claude or Antigravity: it is read when it is there, and she never waits for ever."""
import threading
import time as real_time
from pathlib import Path
from types import SimpleNamespace as NS

from fake_desktop import Clock, Desk, Win, install, z

ASK = "write an email to my boss saying I'm late"
WHOLE = ASK + z.AI_BRIEF


def tracker(voice=True, **cfg):
    t = z.Tracker.__new__(z.Tracker)
    t.cfg, t.apps = {"ai_reply": "speak", "screen": False, **cfg}, [("Claude", "claude.app"), ("Antigravity", "ag.app")]
    t.memory, t.ai_chats, t.ai_job, t.steps = [], {}, None, []
    t.shown, t.spoken, t.mine, t.stop_now = [], [], [], threading.Event()
    t._say = lambda s, frac=None: t.shown.append(s)
    t.voice = NS(say=t.spoken.append, alts=[], muted=False, state="", speak=t.spoken.append) if voice else None
    t._remember = lambda a, b: t.mine.append(("remembered", b))
    t._agent = lambda text: (t.mine.append(("did it herself", text)), "Here is your email.")[1]
    return t


z.facts_about, z.rules_note, z.probe_ai_app = lambda *a, **k: [], lambda *a: "", lambda *a, **k: {}
z.LOCAL_FILE = Path(__file__)  # pretend a local brain is present so _do_myself delegates to the mocked _agent


def claude(lines, picture=None, limit_s=7200):
    """Claude's window shows lines(seconds since the start). -> (what she said, seconds it took, tracker)"""
    clock = Clock()
    install(Desk(Win(1, "winword.exe", "Doc"), Win(3, "claude.exe", "Claude"), fg=1))
    shows = lambda: lines(clock.t - 1000) if callable(lines) else lines
    z.window_image = picture or (lambda h: NS(size=(1200, 900), text=tuple(shows())))
    z.image_change = lambda a, b: 255.0 if b is None or a.text != b.text else 0.0
    z.ocr = lambda im, timeout=4: [(s, (300, 200 + 30 * i, 900, 220 + 30 * i), 1.0) for i, s in enumerate(im.text)]
    t = tracker()
    job = {"app": "claude", "t0": clock.t, "cancel": threading.Event(), "sent": WHOLE, "hwnd": 3, "trail": [], "was_front": True}
    t.ai_job = job

    def cap(now):
        assert now - 1000 < limit_s, f"still waiting after {limit_s} s"
    clock.on.append(cap)
    t._watch_ai("claude", ASK, job)
    return t.spoken, clock.t - 1000, t


def test_claude_is_read_only_when_it_answered():
    said, _, t = claude(["Your ideas, amplified", "Privacy-first AI that helps you create.", "Continue with Google", "Continue with email"])
    assert said == ["Claude needs you to sign in. Open it, sign in. Here is your email."] and t.mine, said  # why, and she does it herself
    said, secs, t = claude(["Good evening, Sam", "How can I help you today?", "Opus 5.5"])
    assert said == ["Here is your email."] and secs < 60 and t.mine, (said, secs)
    # it thinks for 40 s before its first word: she waits, and says the answer, not "Done."
    said, secs, _ = claude(lambda s: [ASK] + (["Subject: Running late.", "I will be there by ten."] if s > 40 else []))
    assert said == ["Subject: Running late. I will be there by ten."] and 40 < secs < 50, (said, secs)
    # an answer that writes for 30 s and pushes her message off the screen is still read
    long = lambda s: ([ASK] if s < 20 else []) + [f"Line {i} of the answer." for i in range(int(min(s, 30) // 3))][-12:]
    said, secs, _ = claude(long)
    assert said and "Line 9 of the answer." in said[0] and 30 < secs < 42, (said, secs)
    said, secs, _ = claude(["write an email to my boss", "On it."])
    assert said == ["On it."] and secs < 9, (said, secs)  # a quick one stays quick


def test_limits_are_answered_by_herself():
    for line, words in (("5-hour limit reached - resets 3 PM", "Your Claude limit is reached until 3 PM, so I'll answer this one myself."),
                        ("You\u2019ve hit your limit for Claude messages.", "Your Claude limit is reached, so I'll answer this one myself.")):
        z.AI_TELEMETRY.clear()
        said, _, t = claude([ASK, line])
        assert said == [words, "Here is your email."] and t.mine == [("did it herself", ASK)], said
        assert "no_credits_at" in z.AI_TELEMETRY["claude"]
    for both in ({"claude"}, {"claude", "antigravity"}):  # every app at its limit: she does it, once, no loop
        Clock()
        t = tracker()
        t.ai_have = lambda: both
        z.AI_TELEMETRY.clear()
        z.AI_TELEMETRY.update({k: {"limited": True} for k in both})
        z.probe_ai_app = lambda *a, **k: {"limited": True}
        assert t._hand_off("claude", ASK) == "Here is your email." and t.mine == [("did it herself", ASK)]
        assert "no_credits_at" in z.AI_TELEMETRY["claude"]
    z.probe_ai_app = lambda *a, **k: {}
    z.time = real_time
    now = real_time.time()
    at = lambda s: real_time.strftime("%I:%M %p", real_time.localtime(now + s))
    assert z.reset_passed(at(-3600), now - 7200) and not z.reset_passed(at(3600), now - 60)
    assert not z.reset_passed("Monday at 9 AM", now - 9e5) and not z.reset_passed("", now)


def test_she_never_waits_for_ever():
    seen = [0]

    def small(h):
        seen[0] += 1
        return NS(size=(1200, 900), text=(ASK,)) if seen[0] < 4 else None
    said, secs, _ = claude([ASK], picture=small)
    assert said == ["Claude is minimised, so I can't read its answer. It's there in the app."] and secs < 40, (said, secs)
    said, secs, _ = claude([ASK])  # her message is there, and nothing ever comes
    assert said == ["Claude answered, but I couldn't read it. It's there in the app."] and secs < 200, (said, secs)


def antigravity(items, voice=True, limit_s=7200):
    clock = Clock()
    install(Desk(Win(1, "winword.exe", "Doc"), Win(2, "antigravity.exe", "chat"), fg=1))
    z._ag_controls = (lambda h: items(clock.t - 1000)) if callable(items) else (lambda h: items)
    t = tracker(voice)
    job = {"app": "antigravity", "t0": clock.t, "cancel": threading.Event(), "sent": "fix the bug in my login page", "hwnd": 2,
           "trail": [], "was_front": True}
    t.ai_job = job

    def cap(now):
        assert now - 1000 < limit_s, f"still waiting after {limit_s} s"
    clock.on.append(cap)
    t._watch_ai("antigravity", "fix the bug in my login page", job)
    return t, clock.t - 1000


def test_antigravity():
    text, button = lambda n: ("TextControl", n, None), lambda n: ("ButtonControl", n, None)
    box, done = ("ComboBoxControl", "Message input", None), ("GroupControl", "Response actions", None)
    mine = [text("fix the bug in my login page"), button("Undo to this point")]
    t, _ = antigravity([*mine, text("Model quota limit exceeded"), button("Dismiss"), box])
    assert t.mine == [("did it herself", "fix the bug in my login page")], t.spoken
    t, secs = antigravity([*mine, text("Do you allow me to run this?"), box])  # it asks something and waits for you
    assert t.spoken == ["Antigravity seems to be waiting for you. Have a look at it."] and secs < 200, (t.spoken, secs)
    # a job that works for an hour is left to work: its window keeps changing
    work = lambda s: [*mine, *([button(f"Running tests {int(s)}s")] if s < 3600 else [button("Worked for 1h"), text("Fixed it."), done]), box]
    t, secs = antigravity(work)
    assert t.spoken == ["Fixed it."] and secs > 3600, (t.spoken, secs)
    t, _ = antigravity([text("Welcome"), box], voice=False)
    assert t.shown[-1] == "Here is your email."  # done by her, and with her voice off shown on the pill


def test_esc_while_it_opens():
    clock = Clock()
    d = install(Desk(Win(1, "winword.exe", "Doc"), fg=1))
    t, opened = tracker(), []
    z.launch = lambda app: opened.append(clock.t + 3)
    focus = z.focus_window
    z.focus_window = lambda h: focus(h) if d.w[h].exe != "claude.exe" or clock.t > opened[0] + 1 else None

    def tick(now):
        if opened and now >= opened[0] and 3 not in d.w:
            d.w[3] = Win(3, "claude.exe", "Claude")
            d.order.append(3)
        if opened and now >= opened[0] + 0.3 and t.ai_job:
            t._stop_ai_job()
    clock.on.append(tick)
    assert t._hand_off("claude", "write a poem about rain") == ""
    assert not d.w[3].sent and d.w[3].alpha == 255 and 3 not in z.GHOST and t.ai_job is None and not t.spoken


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            print("ok  ", name[5:].replace("_", " "), f() or "")

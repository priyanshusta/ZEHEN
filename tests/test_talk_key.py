"""The talk key (Right Ctrl), "undo that" and "what can I say?"."""
import threading
import time

from fake_desktop import Clock, Desk, Win, install, z


def keys(*events):
    """(vk, down, at) events through the talk key, asking "held long enough?" every 50 ms."""
    k, out, t = z.TalkKey(), [], 0.0
    for vk, down, at in events:
        while t < at:
            if k.due(t):
                out.append("hold")
            t = round(t + 0.05, 2)
        if what := k.key(vk, down, at):
            out.append(what)
    return out


R, C = z.TalkKey.VK, 0x43


def test_tap_hold_and_ordinary_ctrl():
    assert keys((R, 1, 1.0), (R, 0, 1.15)) == ["tap"]
    assert keys((R, 1, 1.0), (R, 1, 1.5), (R, 1, 1.6), (R, 0, 3.0)) == ["hold", "release"]  # Windows repeats a held key
    assert keys((R, 1, 1.0), (C, 1, 1.1), (C, 0, 1.15), (R, 0, 1.2)) == []  # Ctrl+C: nothing
    assert keys((R, 1, 1.0), (C, 1, 1.6), (C, 0, 1.7), (R, 0, 2.0)) == ["hold", "spoiled"]  # a slow Ctrl+C: nothing is typed
    assert keys((C, 1, 1.0), (R, 1, 1.1), (R, 0, 1.2), (C, 0, 1.3)) == ["tap"] and keys((0xA2, 1, 1.0), (0xA2, 0, 1.1)) == []


class V:
    def __init__(self):
        self.state, self.enroll_left, self.hold, self.did, self.go, self.alts = "idle", 0, "", [], threading.Event(), []

    def listen_now(self):
        self.did.append("listen")

    def shush(self, drop=False):
        self.did.append("shush")

    def say(self, text):
        self.did.append(text)


def tracker(*wins, fg):
    d = install(Desk(*wins, fg=fg))
    d.ctrl = 0
    d.GetAsyncKeyState = lambda vk: d.ctrl
    z.password_box = lambda *a, **k: False
    t = z.Tracker(None, {}, start=False)
    t.voice, t._remember, t.ai_have, t.apps = V(), lambda *a: None, lambda: set(), [("Notepad", "n")]
    return d, t


def test_what_you_held_it_for_is_typed_where_you_were():
    doc, chat = Win(1, "winword.exe", "Report - Word"), Win(2, "msedge.exe", "Chat")
    d, t = tracker(doc, chat, fg=1)
    t.talk_key("tap")
    assert t.voice.did == ["listen"]
    t.talk_key("hold")
    assert t.voice.hold == "on" and t.voice.go.is_set()
    t.talk_key("release")
    assert t.voice.hold == "off"
    d.ctrl = 0x8000  # your finger is still on Ctrl for a moment: letters now would be shortcuts
    threading.Timer(0.2, lambda: setattr(d, "ctrl", 0)).start()
    began = time.monotonic()
    t.hold_typed("The meeting moved to Friday.")
    assert doc.text == "The meeting moved to Friday. " and time.monotonic() - began >= 0.15
    d.fg = 2  # you clicked into a chat meanwhile: never typed there, but not lost
    t.hold_typed("Second sentence.")
    assert chat.text == "" and d.clip == "Second sentence." and "Ctrl+V" in t.reply
    t.cfg["talk_key"] = False
    t.talk_key("tap")
    assert t.voice.did.count("listen") == 1
    t.cfg.clear()
    t.voice.hold = "on"
    t.talk_key("spoiled")
    assert t.voice.hold == ""


def test_undo_that():
    doc = Win(1, "winword.exe", "Report - Word", text="Hello ")
    d, t = tracker(doc, fg=1)
    d.PostMessageW = lambda h, m, *a: d.log.append(("closed", h))
    Clock()
    z.pyautogui.press = lambda k, presses=1: [d.key(k) for _ in range(presses)]
    assert t._agent("undo that") == "" and d.log[-1] == ("winword.exe", ("ctrl", "z"))  # nothing of hers: your own undo
    t._agent("type wonderful world")
    assert doc.text == "Hello wonderful world"
    assert t._agent("undo that") == "Undone." and doc.text == "Hello "
    t._agent("open a new tab")
    assert t._agent("take that back") == "Undone." and d.log[-1][1] == ("ctrl", "w")
    n = len(d.log)
    t._agent("volume up")
    t._agent("undo it")
    assert [k for _, k in d.log[n:]] == [("volumeup",)] * 5 + [("volumedown",)] * 5
    t._run_steps([{"powershell": "Write-Output 1"}])
    assert t._agent("undo that").startswith("I can't undo that one")


def test_what_can_i_say():
    d, t = tracker(Win(1, "winword.exe", "Report - Word"), fg=1)
    z._GUIDES_LIVE[0] = True
    try:
        said = t._agent("What can I say?")
    finally:
        z._GUIDES_LIVE[0] = False
    assert said.startswith("In Word, say: ") and said.count(",") >= 5 and not t.steps, said  # said and shown as words, never as a list of tasks
    d.w[1].exe, d.w[1].title = "something.exe", "Something"
    assert t._agent("what can I say here").startswith("Say: set a 10 minute timer")


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok  ", name[5:].replace("_", " "), "|", (f.__doc__ or "").strip().split("\n")[0], flush=True)

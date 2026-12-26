"""She writes into an AI app's window, or nowhere: never into the window you switch to, never over your own draft."""
import random

from fake_desktop import Clock, Desk, Win, antigravity_controls, install, job, z

PRIVATE = "write a letter about my divorce"


def desk(front="whatsapp.exe", claude="", ag="", mine="", **k):
    d = install(Desk(Win(1, front, "Mum", text=mine), Win(2, "antigravity.exe", "my-project", text=ag, **k),
                     Win(3, "claude.exe", "Claude", text=claude, **k), Win(4, "winword.exe", "Report"), fg=1))
    z._ag_controls = antigravity_controls(d)
    return d


def test_switching_windows_never_sends_to_the_wrong_one(tries=500):
    """The user clicks another window, or presses Esc, at a random key press or moment, over and over."""
    rng, sent, stopped = random.Random(1), 0, 0
    for n in range(tries):
        clock, app = Clock(), rng.choice(("claude", "antigravity"))
        d = desk(mine="hi mum", visible=rng.random() < 0.6, minimised=rng.random() < 0.3)
        j, at, left = job(app), rng.uniform(0.0, 4.0), rng.randrange(0, 6)
        esc = rng.random() < 0.25

        def leave(*_):
            j["cancel"].set() if esc else setattr(d, "fg", rng.choice((1, 4)))
        if rng.random() < 0.5:
            clock.on.append(lambda t: leave() if t - 1000 > at and not d.__dict__.setdefault("left", False)
                            and not d.__dict__.update(left=True) else None)
        else:
            d.hooks.append(lambda k: leave() if len(d.log) == left else None)
        if app == "antigravity":
            z.ag_send_background = lambda *a, **k: False  # its key-by-key way, the one that can go wrong
        out = z.send_to_ai_app(app, PRIVATE, rng.random() < 0.5, job=j)
        theirs = [w for w in d.w.values() if w.h in (1, 4)]
        assert not any(w.sent for w in theirs), (n, app, out, [w.sent for w in theirs])
        assert d.w[1].text == "hi mum" and d.w[4].text == "", (n, app, out, d.w[1].text, d.w[4].text)
        got = d.w[3 if app == "claude" else 2].sent
        assert len(got) <= 1 and (not got or PRIVATE in got[0]), (n, got)
        assert (out == "") == bool(got), (n, app, out, got)  # she says it went only when it did
        assert d.clip == "(your clipboard)", (n, d.clip)
        if j["cancel"].is_set():
            h = 3 if app == "claude" else 2
            assert d.w[h].alpha == 255 or h not in z.GHOST, (n, "left invisible after Esc")
        sent, stopped = sent + bool(got), stopped + (out != "")
    assert sent > tries * 0.15 and stopped > tries * 0.15, (sent, stopped)  # both really happened
    return f"{tries} tries: {sent} sent to the right app, {stopped} stopped, 0 wrong"


def test_your_draft_is_safe():
    Clock()
    d = desk(ag="refactor the payment module so that...")
    j = job("antigravity")
    assert z.send_to_ai_app("antigravity", "what is a black hole", False, job=j) != ""
    assert d.w[2].text == "refactor the payment module so that..." and not d.w[2].sent and "half typed" in j["say"]
    # Claude: her chat, untouched since: she goes on in it
    d = desk()
    look = z.window_image(3)
    assert z.send_to_ai_app("claude", "make it shorter", False, job=job("claude", look=look)) == ""
    assert d.w[3].sent == ["make it shorter"]
    # a draft typed there since, another chat open, or never seen: a chat of her own, and your words stay yours
    for draft, chat in (("Dear HR, I want to complain about ", None), ("I", None), ("ok", None), ("", "Holiday plans")):
        d = desk(claude=draft)
        d.w[3].chat = chat or d.w[3].chat
        assert z.send_to_ai_app("claude", "make it shorter", False, job=job("claude", look=look, fresh=" (new)")) == ""
        assert d.w[3].sent == ["make it shorter (new)"] and getattr(d.w[3], "drafts", [])[-1:] == [draft]
    d = desk(claude="my draft")  # half way through a task, a new chat would know nothing: she stops
    assert z.send_to_ai_app("claude", "{...}", False, job=job("claude", look=look, fresh=None)) and not d.w[3].sent


def test_minimised_app_goes_back_minimised():
    Clock()
    d = desk(front="winword.exe", minimised=True)
    j = job("claude")
    assert z.send_to_ai_app("claude", "hello there", True, job=j) == ""
    z.ghost(3, False, bottom=not j.get("was_front", False))
    assert d.w[3].ico and d.w[3].alpha == 255 and d.fg == 1


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            print("ok  ", name[5:].replace("_", " "), "|", f() or "")

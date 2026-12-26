"""The offline brain: her request always fits, a gigabyte is never fetched unasked or on the thread that listens, and
she says what is going on."""
import threading
import time

from fake_desktop import TMP, z

ASK = "what is the capital of France"
FULL = [{"role": "system", "content": z.ASK_SYSTEM}, {"role": "user", "content":
        "Installed apps: " + ", ".join(f"Some Program {i}" for i in range(80)) + "\nOpen windows: a; b\n" + "guide " * 900 + "\n"
        + "The user told you to remember: my brother is Raj\nEarlier: hi / hello\n" + z.ASKED + ASK}]


def test_the_request_always_fits():
    small = z.small_messages(FULL)
    assert small[0]["content"] == z.ASK_SMALL and small[-1]["content"].endswith(ASK) and "Raj" in small[-1]["content"]
    assert "Some Program" not in small[-1]["content"] and "Earlier" not in small[-1]["content"]
    total = lambda ms: sum(z._tokens(m["content"]) for m in ms)
    assert total(small) + 300 <= z.SMALL_ROOM
    for screen in ("word " * 6000, "\u0928\u092e\u0938\u094d\u0924\u0947 " * 3000):  # a screen full of text, English or Hindi
        ask = [FULL[0], {"role": "user", "content": screen + z.ASKED + "summarise this", "screen": screen}]
        s = z.small_messages(ask)
        assert total(s) + 300 <= z.SMALL_ROOM and s[-1]["content"].endswith("summarise this"), total(s)
    talk = [*FULL, *[{"role": r, "content": f"round {i} " + "x" * 1500} for i in range(8) for r in ("assistant", "user")]]
    s = z.small_messages(talk)
    assert total(s) + 300 <= z.SMALL_ROOM and any(m["content"].endswith(ASK) for m in s) and s[-1]["content"].startswith("round 7")


def test_it_never_claims_what_it_did_not_do():
    said = lambda reply, ask: z.parse_plan(z.small_honest(reply, [{}, {"role": "user", "content": ask + " /no_think"}]))[0]
    assert said('{"do": [], "say": "File saved."}', "save this file").startswith("Sorry")
    assert said('{"do": [], "say": "Volume up."}', "\u0906\u0935\u093e\u091c\u093c \u092c\u0922\u093c\u093e\u0913").startswith("Sorry")
    assert said('{"do": [], "say": "Paris."}', "what is the capital of france") == "Paris."
    assert said('{"do": [], "say": "You\'re welcome."}', "thanks a lot") == "You're welcome."
    assert said('{"do": [], "say": "The play "Hamlet" was written by Shakespeare."}', "who wrote hamlet") == "The play 'Hamlet' was written by Shakespeare."
    assert said('{"do": [], "say": "Why? "Because" it is.", "say": "A joke."}', "tell me a joke") in ("Why? 'Because' it is.", "A joke.")
    assert z.parse_plan('{"do": ["open_app", "Paint"], "say": "Opening Paint."}')[1] == [{"open_app": "Paint"}]
    assert z.parse_plan(z.small_honest('{"do": [{"open_app": "Paint"}], "say": "Opened."}', [{}, {"content": "open paint"}]))[1]


def test_no_download_in_the_middle_of_a_request():
    z.LOCAL_FILE, started = TMP / "brain.gguf", []

    def fetch(note=None, load=True):
        started.append(threading.current_thread())
        for i in range(10):
            note("Downloading brain", i / 10)
            time.sleep(0.05)
        z.LOCAL_FILE.write_bytes(b"x")
    z.local_llm, z._llama_ready = fetch, lambda: True
    for cfg, words in (({}, "get the offline brain"), ({"llm": {"api_key": "gsk_x", "provider": "Groq"}}, "Sorry, ")):
        z._ask_brain = lambda *a, **k: (_ for _ in ()).throw(z.BrainOut("free limit reached", 429, 0))
        t = time.monotonic()
        try:
            z.chat(cfg, FULL)
            raise AssertionError("it answered")
        except RuntimeError as e:
            assert str(e).startswith("Sorry") and words in str(e) and time.monotonic() - t < 0.5, e
    assert not started  # nothing was fetched: you never asked for it
    item = next(i for i in z.setup_items({}) if i["key"] == "brain")
    assert item["skip"]() and not next(i for i in z.setup_items({"offline_brain": True}) if i["key"] == "brain")["skip"]()
    # you ask for it: in the background, once, and meanwhile she says how far it is
    t = z.Tracker(None, {}, start=False)
    assert "1.1 gigabytes" in t._agent("get the offline brain") and t.cfg["offline_brain"]
    assert not z.get_offline_brain()  # already on its way: not twice
    time.sleep(0.2)
    try:
        z.chat({}, FULL)
        raise AssertionError("it answered")
    except RuntimeError as e:
        assert "still getting my offline brain" in str(e) and "percent" in str(e), e
    z._brain_job.join(5)
    assert started and started[0] is not threading.main_thread() and len(started) == 1
    assert "already here" in t._agent("get the offline brain")


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            print("ok  ", name[5:].replace("_", " "), "|", f() or "")

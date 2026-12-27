"""What she says out loud: whole sentences, numbers and prices as a person says them, never an error dump or a cut-off word."""
import threading
import time

from fake_desktop import z

SAY = {  # written -> what the voice is given to read
    "The population is 1.4 billion.": "The population is 1 point 4 billion.",
    "Normal is 98.6 degrees.": "Normal is 98 point 6 degrees.",
    "Added it for \u20b91,299.00 to your cart.": "Added it for 1299 rupees to your cart.",
    "It starts at \u20b982,900 in India.": "It starts at 82900 rupees in India.",
    "\u20b95,00,000 a year": "500000 rupees a year",
    "Rs. 500 only": "500 rupees only",
    "It costs $4.99 a month, or $1.": "It costs 4 dollars 99 cents a month, or 1 dollar.",
    "worth $1.4 billion": "worth 1 point 4 billion dollars",
    "\u20b92 lakh": "2 lakh rupees",
    "Reminder set for 5:00 PM.": "Reminder set for 5 PM.",
    "at 9:05 am": "at 9 oh 5 am", "at 5:30 PM": "at 5 30 PM", "from 9:00 to 17:00": "from 9 o'clock to 17 hundred", "open 24/7": "open 24 7", "1/2 cup": "half cup",
    "About 7\u20139 minutes": "About 7 to 9 minutes", "5-10 minutes": "5 to 10 minutes", "5-10%": "5 to 10%",
    "call 98765-43210": "call 98765-43210", "on 2026-12-27": "on 2026-12-27", "won 3-2 at home": "won 3-2 at home",
    "numbers 1,2,3": "numbers 1,2,3",
    "It hits 40\u201345\u00b0C": "It hits 40 to 45 degrees Celsius",
    "60 km/h": "60 kilometres an hour", "$20/month": "20 dollars a month",
    "See docs.python.org and my_notes.txt.": "See docs dot python dot org and my notes dot txt.",
    "Meet me at 9 a.m. Bring tea.": "Meet me at 9 a.m. Bring tea.",
}


def test_numbers_prices_and_times():
    for text, want in SAY.items():
        assert z.say_numbers(text) == want, (text, z.say_numbers(text))


def test_the_voice_really_reads_them():
    """The phonemes of the voice itself: no "one. four", no "zero zero", no "slash"."""
    from kokoro_onnx.config import EspeakConfig
    from kokoro_onnx.tokenizer import Tokenizer
    at = z.espeak_data()
    tts = type("T", (), {"tokenizer": Tokenizer(EspeakConfig(data_path=at) if at else None)})()
    read = lambda t: z.tts_phonemes(tts, t).replace("\u02c8", "").replace("\u02cc", "")
    assert "p\u0254\u026ant" in read("The population is 1.4 billion.") and "." not in read("The population is 1.4 billion.")[:-2]
    assert read("It is \u20b91,299.00 now") == read("It is 1299 rupees now") and read("at 5:00 PM") == read("at 5 PM")
    assert read("40\u00b0C") == read("40 degrees Celsius")
    for t in ("60 km/h", "Open docs.python.org", "$20/month"):
        assert "sla\u0283" not in read(t) and "sl\u00e6\u0283" not in read(t), read(t)


def test_whole_sentences():
    for text, want in {
            "J. K. Rowling wrote it, starting in 1997. It sold well. A lot.": ["J. K. Rowling wrote it, starting in 1997.", "It sold well.", "A lot."],
            "Dr. B. R. Ambedkar chaired the committee. He was a jurist.": ["Dr. B. R. Ambedkar chaired the committee.", "He was a jurist."],
            "It costs Rs. 500 today. Buy it.": ["It costs Rs. 500 today.", "Buy it."],
            "\u0928\u092e\u0938\u094d\u0924\u0947\u0964 \u0915\u0948\u0938\u0947 \u0939\u0948\u0902?": ["\u0928\u092e\u0938\u094d\u0924\u0947\u0964", "\u0915\u0948\u0938\u0947 \u0939\u0948\u0902?"],
            "It ends in 1997. Then more.": ["It ends in 1997.", "Then more."]}.items():
        assert z.sentences(text) == want, (text, z.sentences(text))
    steps = z.split_sentences("Here is how:\n1. Boil a cup of water\n2. Add tea leaves\n- Then milk")
    assert steps == ["Here is how: 1. Boil a cup of water.", "2. Add tea leaves.", "Then milk"], steps
    assert z.clean_for_speech("[Python Tutorial](https://docs.python.org/3/tutorial/). It's free [1].") == "Python Tutorial. It's free."
    assert z.clean_for_speech(r"Saved to C:\Users\makwa\My Files\report.pdf now") == "Saved to report.pdf now"
    assert z.clean_for_speech("Open C:\\Users\\me\\Downloads\\.") == "Open Downloads."
    long = "Plants make their food from light, water and air, in the tiny green parts inside each leaf called chloroplasts. " * 2
    assert z.parse_plan('{"say": "%s", "do": []}' % long.strip())[0] == long.strip()  # two full sentences: whole
    cut = z.parse_plan('{"say": "%s", "do": []}' % (long * 9).strip())[0]
    assert len(cut) <= z.SAY_MAX and cut.endswith("chloroplasts.")
    assert z.fit_said("word " * 50, 23) == "word word word word"


def test_hindi_is_read_as_hindi():
    fake = type("T", (), {"tokenizer": type("K", (), {"phonemize": staticmethod(lambda t, lang: f"<{lang}:{t.strip()}>")})})()
    said = z.tts_phonemes(fake, "\u0907\u0938\u0915\u0940 \u0915\u0940\u092e\u0924 \u20b91,299 \u0939\u0948, Amazon \u092a\u0930\u0964")
    assert "<hi:1299>" in said and "<en-us:, Amazon>" in said and "rupee" not in said, said
    assert z.in_hindi("\u0906\u092a\u0915\u093e Notepad \u0916\u0941\u0932 \u0917\u092f\u093e \u0939\u0948\u0964") and not z.in_hindi(f"I'm {z.HER_NAME}. Say Zehen!")


def agent(reply):
    t = z.Tracker(None, {}, start=False)
    t._remember, t.ai_have, z.chat = lambda *a: None, lambda: set(), lambda cfg, msgs, note=None: reply
    return t


def test_her_answers_keep_every_character():
    t, real = z.Tracker, z.chat
    try:
        for said, want in {
                "About 7\u20139 minutes, 5\u20136 if runny.": None, "I\u2019m fine: it costs \u20b982,900.": "I'm fine: it costs \u20b982,900.",
                "Paris\u2014the City of Light.": None, "\u0938\u0941\u092a\u094d\u0930\u092d\u093e\u0924": None, "It is in my_notes.txt.": None,
                "2 + 2 = 4.": None, "**Sure** \U0001f600 it works \u2728": "Sure it works",
                "J. K. Rowling wrote it. It was 1997. And more.": "J. K. Rowling wrote it. It was 1997."}.items():
            got = agent(z.json.dumps({"say": said, "do": []}))._agent("please tell me about that thing")
            assert got == (want or said), (said, got)
    finally:
        z.Tracker, z.chat = t, real


def test_a_look_at_the_page_is_read_before_she_answers():
    """"Here's the weather:" together with reading the screen isn't an answer yet: she reads it, then says it."""
    plans, seen, real = [{"say": "Here's the weather:", "do": [{"read_screen": ""}], "done": True}, {"say": "31 degrees and sunny.", "do": [], "done": True}], [], (z.chat, z.screen_text)
    t = agent("")
    z.chat, z.screen_text = lambda cfg, msgs, note=None: (seen.append(str(msgs[-1]["content"])), z.json.dumps(plans.pop(0)))[1], lambda n=0: "Mumbai 31\u00b0C sunny"
    try:
        assert t._agent("is it hot in mumbai today, look at this page") == "31 degrees and sunny." and "Mumbai 31" in seen[1]
    finally:
        z.chat, z.screen_text = real


def test_after_you_confirm():
    """"Done." or "That didn't work.": never the command's output."""
    t = z.Tracker(None, {}, start=False)
    for cmd, want in (("Write-Output 'C:\\x\\y'", "Done."), ("Remove-Item C:\\no\\such\\file-zehen", "That didn't work."), ("exit 3", "That didn't work.")):
        t.pending_action = {"kind": "powershell", "v": cmd, "desc": "delete it", "time": time.monotonic()}
        t.stop_now.set()  # an Esc from before
        assert t._agent("confirm") == want, cmd
    assert z.speak_back("smart", "confirm", "Done.")


def test_when_she_speaks():
    loud = {"open gmail and tell me if there's anything important": "Two new emails.", "open the calculator and work out 15 percent of 2400": "That's 360.",
            "google how old is virat kohli": "He's 38.", "show my reminders": "Your reminders: call mom.", "skip the ad": "There's no skip button yet.",
            "turn on the camera": "Allow the camera in the window I opened, and your hands are on."}
    for ask, reply in loud.items():
        assert z.speak_back("smart", ask, reply), ask
    for ask in ("remind me at 6 to call mom", "set a 10 minute timer", "remember that my wifi is Home", "move my downloads to D drive", "make a folder called tax"):
        assert z.speak_back("smart", ask, "Done that."), ask  # you can't see it happen: said
    for ask in ("open spotify", "Can you open Notepad?", "search for flights to Goa", "youtube kholo", "open notepad and write a note"):
        assert not z.speak_back("smart", ask, "Opened it."), ask


def test_her_voice_comes_back():
    """One failed load is not robot voice until restart; and the spare voice stops when you say stop."""
    loads, said, now, killed = [], [], [1000.0], []
    v = z.Voice.__new__(z.Voice)
    v.cfg, v.tts_retry, v.talk, v._drops, v.state, v.partial, v._stop_speak = {}, 0.0, threading.Lock(), 0, "idle", "", threading.Event()

    class P:
        def __init__(self, cmd, env, **k):
            said.append(env["ZEHEN_SAY"])
            self.on = True

        def poll(self):
            return None if self.on else 0

        def kill(self):
            self.on = False
            killed.append(1)
    real = z.tts_engine, z.subprocess.Popen, z._tts

    def broken():
        loads.append(1)
        raise MemoryError("mkl_malloc")
    z.tts_engine, z.subprocess.Popen, z._tts = broken, P, object()
    try:
        for i in range(2):
            threading.Timer(0.3, v._stop_speak.set).start()
            t = time.monotonic()
            with z.contextlib.suppress(AttributeError):  # what follows the talking needs a whole Voice
                v.speak(f"I am {z.HER_NAME}, number {i}.")
            assert time.monotonic() - t < 2 and len(killed) == i + 1
            v.talk = threading.Lock()
        assert len(loads) == 1 and said[0] == f"I am {z.HER_NAME_EN}, number 0."
        v.tts_retry = time.monotonic() - 1  # a minute later
        threading.Timer(0.2, v._stop_speak.set).start()
        with z.contextlib.suppress(AttributeError):
            v.speak("Again.")
        assert len(loads) == 2  # her own voice is tried again
    finally:
        z.tts_engine, z.subprocess.Popen, z._tts = real
    assert now


def test_her_name_is_clear():
    """Said the same way however it is written, inside its sentence; the words that sound like it stay as they are."""
    me = z.HER_NAME_EN
    said = {f"I'm {me}, not you nor me. {me}'s here, the normal {me}, up north.":
            "aɪm nˈɔːɹ, nˌɑːt juː nˈɔːɹ mˌiː. nˈɔːɹz hˈɪɹ, ðə nˈɔːɹməl nˈɔːɹ, ˌʌp nˈɔːɹθ."}
    tts = type("T", (), {"tokenizer": type("K", (), {"phonemize": staticmethod(lambda t, lang: said.get(t, t))})})
    want = "aɪm nˈuːɹ, nˌɑːt juː nˈɔːɹ mˌiː. nˈuːɹz hˈɪɹ, ðə nˈɔːɹməl nˈuːɹ, ˌʌp nˈɔːɹθ."
    for way in (me, me.upper(), me.lower(), z.HER_NAME):
        got = z.tts_phonemes(tts, f"I'm {way}, not you nor me. {way}'s here, the normal {way}, up north.")
        assert got == want, (way, got)
    assert z.tts_phonemes(tts, "neither you nor me") == "neither you nor me"


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok  ", name[5:].replace("_", " "), "|", (f.__doc__ or "").strip().split("\n")[0])

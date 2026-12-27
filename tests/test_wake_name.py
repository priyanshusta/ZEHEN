"""Her name without any key, AI or internet: how it is learned, matched and never confused with a request. (How often she
wakes is measured by tests/wake/bench.py on hundreds of recordings.)"""
import json

import numpy as np

from fake_desktop import TMP, z


def test_spellings_that_may_wake_her():
    t = lambda s: tuple(s.split())
    assert z.fair_spelling(t("\u2581RO D \u2581YOU"), "raju") and z.fair_spelling(t("\u2581CA VI A"), "kavya") and z.fair_spelling(t("\u2581ZE \u2581HIM"), "zehen", 3)
    for bad in ("\u2581IS \u2581THAT \u2581YOU", "\u2581YOU \u2581HAD \u2581TO", "\u2581RA"):  # woke her in ordinary talk
        assert not z.fair_spelling(t(bad), "raju"), bad
    for bad in ("\u2581GO T \u2581IT", "\u2581YOU \u2581DON ' T", "\u2581JO HN \u2581IS", "\u2581JO B \u2581IS"):  # from one voice's three samples of "Jarvis"
        assert not z.fair_spelling(t(bad), "jarvis", need=0.6), bad
    for name in ("zehen", "jarvis", "friday", "nova"):  # ready-made: she knows them from the first second
        own, made = z.wake_spellings([name])
        assert not own and len(made) >= 10, (name, made)
    z.keep_spellings(["raju"], "made", [t("\u2581RO D J U")])
    z.keep_spellings(["raju"], "own", [t("\u2581RA J U"), t("\u2581RO D J U")])
    assert z.wake_spellings(["raju"]) == (["\u2581RA J U", "\u2581RO D J U"], [])
    assert json.loads(z.WAKE_NAMES.read_text(encoding="utf-8"))["raju"]["made"] == ["\u2581RO D J U"] and z.WAKE_NAMES.parent == TMP


def test_the_name_in_what_an_ear_wrote():
    said = lambda s: z.name_heard(s, True)
    z.set_wake("Hey Zehen")
    z.WAKE_SAID[:] = [z.re.sub("[^a-z]", "", s.lower()) for s in z.wake_spellings(["zehen"])[1]]
    for heard, rest in (("Hezzi Hain.", ""), ("I hate Zehen, open Notepad", "open Notepad"), ("He's a him, what's the time?", "what's the time?"),
                        ("Hey Zehen, open Paint", "open Paint")):
        assert said(heard) == (rest, True), (heard, said(heard))
    for other in ("Then he said nothing at all.", "Hey there, what's up?", "The nurse was very kind.", "He is a he."):
        assert not said(other)[1], other
    assert z.name_after("Here's Zehen, open WhatsApp.") == ("open WhatsApp.", True) and not z.name_after("Here's the hint.")[1]
    z.set_wake("Hey Raju")
    z.WAKE_SAID[:] = ["rodyou", "raju", "rogue"]
    assert said("Hey, Rod, you. Open Notepad") == ("Open Notepad", True) and not said("Are you coming home")[1]
    z.set_wake(z.DEFAULT_WAKE)
    z.WAKE_SAID[:] = []


class Name:
    """A made-up speaker: the same melody each time, a little different. seed: another word or another voice."""

    def __init__(self, seed):
        r = np.random.default_rng(seed)
        self.f, self.a = r.uniform(120, 2400, 14), r.uniform(0.4, 1.0, 14)

    def say(self, k, loud=6000):
        r, n = np.random.default_rng(1000 + k), 1150
        x = np.concatenate([a * sum(np.sin(2 * np.pi * f * h * np.arange(n) / 16000) / h for h in (1, 2, 3)) for f, a in zip(self.f * r.uniform(0.99, 1.01), self.a)])
        return ((x + r.normal(size=len(x)) * 0.02) * loud / 2).clip(-32000, 32000).astype(np.int16).tobytes()


def voice(phrase="Hey Raju"):
    v, said = z.Voice.__new__(z.Voice), []
    v.cfg, v.muted, v.kws, v.enroll_hearing, v.say, v.words, v._learn_voice = {}, False, None, False, said.append, [], lambda *a: None
    v.enroll(phrase, timeout=90)
    return v, said


def test_learned_by_its_sound():
    """Three tries that sound alike are how you say it, even when every ear spells it wrong."""
    me, tv = Name(1), Name(2)
    v, said = voice()
    for k in range(3):
        v._take_sample_pcm(me.say(k), "hey rod you", 32)
    assert v.enrolled_now and not v.enroll_left and v.cfg["wake_phrase"] == "Hey Raju" and "Say Hey Raju whenever" in said[-1], said
    v, said = voice()  # the TV butts in twice: the three that are you win
    for pcm in (me.say(0), tv.say(1), me.say(2), Name(3).say(0), me.say(4)):
        v._take_sample_pcm(pcm, "something else", 32)
    assert v.enrolled_now and len(v.samples) == 3 and all(p in (me.say(0), me.say(2), me.say(4)) for p in v.samples)
    v, said = voice()  # never twice the same: she says so, and starts again instead of learning a mess
    for k in range(5):
        v._take_sample_pcm(Name(10 + k).say(0), "what", 32)
    assert not v.enrolled_now and v.enroll_left == 3 and "sounded too different" in said[-1] and "wake_phrase" not in v.cfg


def test_three_times_heard_is_learned():
    """What real tries looked like in the log: "hello" heard three times, 22 to 43 apart by their sound (15 was the limit),
    with a TV's words between them. Refused again and again; now the third one heard is the last one needed."""
    rng, said = np.random.default_rng(3), []

    def clip():  # nothing like the one before it, as far as the sound comparison goes
        t, k = np.arange(16000 + int(rng.integers(0, 8000))), rng.uniform(0.02, 0.6, 3)
        return (sum(np.sin(t * f) for f in k) * rng.uniform(1500, 5000) * (t % int(rng.integers(1500, 5000)) < 1200) + rng.normal(size=len(t)) * 400).astype(np.int16).tobytes()

    def teach(name, heard):
        """The tries, by what an ear wrote for each. -> how many it took (0: never), and her."""
        z.keep_out(TMP)
        v = z.Voice.__new__(z.Voice)
        v.cfg, v.muted, v.kws, v.enroll_hearing, v.say, v._learn_voice = {"wake_phrase": "Hey Zehen"}, False, None, False, said.append, lambda *a: None
        v.enroll(name, timeout=90)
        for i, words in enumerate(heard, 1):
            v._take_sample_pcm(clip(), words, 40)
            if v.enrolled_now:
                return i, v
        return 0, v
    n, v = teach("Hello", ["hello", "hello", "hello"])
    far = [z.dtw(a, b)[0] for a in v.tpl for b in v.tpl if a is not b]
    assert n == 3 and v.cfg["wake_phrase"] == "Hello" and max(far) > 15, (n, far)
    assert v.thr <= 10  # samples unlike each other never wake her by their sound alone
    assert teach("Jarvis", ["oh", "jarvis", "jarvis", "jarvis"])[0] == 4
    assert teach("Hello", ["hello", "and no", "hello", "hello"])[0] == 4
    assert teach("Hello", ["hello", "hello", "and no", "a lot", "that's good", "hello"])[0] == 6  # two good ones are never thrown away
    n, v = teach("Hello", ["and no", "", "a lot", "that's good", "open notepad", "what time is it"])
    assert n == 0 and v.enroll_left == 3  # a TV teaches her nothing
    z.set_wake(z.DEFAULT_WAKE)


def test_honest_reasons():
    v, said = voice()
    v._take_sample_pcm(Name(1).say(0), "hey raju open notepad and", 90)
    assert "longer than the name" in said[-1] and v.enroll_line() == "too long: only the name"
    v._take_sample_pcm(Name(1).say(0), "", 120)
    assert "like a TV. Tap my pill" in said[-1]
    v, said = voice()
    v._take_sample_pcm(Name(1).say(0, loud=60), "", 32)
    assert "very quiet" in said[-1] and v.enroll_line() == "too quiet: come closer"


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok  ", name[5:].replace("_", " "), "|", (f.__doc__ or "").strip().split("\n")[0], flush=True)

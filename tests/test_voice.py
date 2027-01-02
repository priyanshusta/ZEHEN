"""Her ears, for real: the listening loop, voice detector, wake ear and speech-to-text run on a pretend microphone that
behaves like Windows' (devices come and go, block, or send dead silence). No sound is played and no real microphone is
opened. Needs the models an installed ZEHEN has; takes about two minutes."""
import os
import pathlib
import shutil
import sys
import tempfile
import threading
import time
import types

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.argv = sys.argv[:1]
import zehen as z  # noqa: E402

TMP = pathlib.Path(tempfile.mkdtemp(prefix="zehen-test-"))
CLIPS = pathlib.Path(tempfile.gettempdir()) / "zehen-test-clips"  # her own voice engine makes them once
z.keep_out(TMP)  # never your own settings, memory or voice samples
z.CONFIG, REAL_DATA, z.save_config = TMP / "c.json", z.DATA, lambda cfg, plain=False: None
REAL_WHISPER, z.whisper = z.whisper, lambda cfg, pcm, spare=False: ""  # no cloud
engine = z.tts_engine


class PortAudioError(Exception):
    pass


class Device(dict):
    pass


def mic(name, **k):
    return Device(name=name, max_input_channels=1, max_output_channels=0, default_samplerate=16000.0, hostapi=0, **k)


class SoundCard(types.ModuleType):
    """sounddevice, with PortAudio's rule: the list of devices only changes when it is restarted."""
    PortAudioError = PortAudioError

    def __init__(self, *devices):
        super().__init__("sounddevice")
        self.real, self.snap, self.pcm, self.pos, self.opened = list(devices), list(devices), b"", 0, []
        self.default = types.SimpleNamespace(hostapi=0)
        self.lock = threading.Lock()

    def query_hostapis(self, i=0):
        return {"name": "MME"}

    def query_devices(self, d=None, kind=None):
        if d is None and kind is None:
            return self.snap
        if isinstance(d, str):
            i = next((i for i, x in enumerate(self.snap) if f"{x['name']}, MME" == d), None)
            if i is None:
                raise ValueError(f"No input device matching {d!r}")
        else:
            i = next((i for i, x in enumerate(self.snap) if x["max_input_channels"]), -1) if d is None else d
        if not 0 <= i < len(self.snap):
            raise PortAudioError(f"Error querying device {i}")
        return self.snap[i]

    def check_input_settings(self, device=None, **k):
        self.query_devices(device, "input")

    def _terminate(self):
        pass

    def _initialize(self):
        self.snap = list(self.real)

    def stop(self):
        pass

    def RawInputStream(self, device=None, samplerate=16000, blocksize=512, callback=None, **k):
        d = self.query_devices(device, "input")
        if d not in self.real or d.get("blocked"):
            raise PortAudioError("Unanticipated host error [PaErrorCode -9999]")
        self.opened.append(d["name"])
        card, on = self, [False]

        def run():
            status, t = types.SimpleNamespace(input_overflow=False), time.monotonic()
            rng = np.random.default_rng(1)
            while on[0] and d in card.real:  # unplugged: the sound just stops coming
                with card.lock:
                    b, card.pcm = card.pcm[:blocksize * 2], card.pcm[blocksize * 2:]
                if d.get("muted"):
                    b = b"\0" * (blocksize * 2)
                elif len(b) < blocksize * 2:
                    b += rng.normal(0, 14, blocksize - len(b) // 2).astype(np.int16).tobytes()
                callback(b, blocksize, None, status)
                t += blocksize / samplerate
                time.sleep(max(0, t - time.monotonic()))
        s = types.SimpleNamespace(latency=0.03, close=lambda: on.__setitem__(0, False))
        s.start = lambda: (on.__setitem__(0, True), threading.Thread(target=run, daemon=True).start())
        return s

    def say(self, *clips, gap=0.6):
        """What you say into it, with a pause after each."""
        sound = b"".join(clip(c) + np.random.default_rng(2).normal(0, 14, int(16000 * gap)).astype(np.int16).tobytes() for c in clips)
        with self.lock:
            self.pcm += sound


def clip(text, voice="am_michael"):
    CLIPS.mkdir(exist_ok=True)
    f = CLIPS / ("".join(ch if ch.isalnum() else "_" for ch in f"{voice} {text}")[:80] + ".npy")
    if not f.exists():
        e = engine()
        a, r = e.create(z.tts_phonemes(e, text), voice=voice, speed=1.0, is_phonemes=True)
        a = np.interp(np.arange(0, len(a), r / 16000), np.arange(len(a)), a)
        np.save(f, (a / max(1e-3, np.abs(a).max()) * 16000).astype(np.int16))
    return np.load(f).tobytes()


def ears(card, on_text=lambda t: "", **cfg):
    """Her listening loop on this sound card. v.said: what she says."""
    sys.modules["sounddevice"] = card
    v = z.Voice({"greeting": True, "language": "en", **cfg}, on_text, lambda: False)
    v.said, v.greeted = [], []
    v._warm_ears = v._prewarm = lambda: None
    v._warm_voice = lambda: v.greeted.append(1)
    v.speak = v.say = v.said.append
    threading.Thread(target=v._run, daemon=True).start()
    return v


def until(f, s=20, what=""):
    t = time.monotonic()
    while not f():
        assert time.monotonic() - t < s, what or "it never happened"
        time.sleep(0.02)
    return time.monotonic() - t


def test_a_microphone_plugged_in_later_works():
    card = SoundCard(Device(name="Speakers", max_input_channels=0, max_output_channels=2, default_samplerate=48000.0, hostapi=0))
    v = ears(card)
    until(lambda: v.state == "off" and v.error == "no microphone found")
    time.sleep(4)
    assert len(v.said) == 1 and "can't find a microphone" in v.said[0], v.said  # said once, not every try
    card.real.insert(0, mic("USB headset"))
    s = until(lambda: v.state == "idle", 12, "she never noticed the headset")
    assert v.error == "" and len(v.greeted) == 1
    got = []
    v.on_text = lambda t: got.append(t) or ""
    card.say("Hey Zehen, open the calculator.", gap=2)
    until(lambda: got, 15, "deaf after the headset came")
    return f"listening {s:.0f} s after it was plugged in"


def test_your_chosen_microphone_by_name():
    card = SoundCard(mic("Webcam"), mic("USB Mic"))
    v = ears(card, mic_device=1)  # an older version's number
    until(lambda: v.state == "idle")
    assert card.opened == ["USB Mic"] and v.cfg["mic_device"] == "USB Mic, MME"
    card.real.pop(1)  # unplugged: Windows' own meanwhile, your choice kept
    until(lambda: card.opened[-1] == "Webcam", 20, card.opened)
    until(lambda: v.state == "idle", 5, "not listening again")  # it opens first, and listens a moment later
    assert v.mic_away == "USB Mic, MME" and v.state == "idle" and v.cfg["mic_device"] == "USB Mic, MME"
    card.real.append(mic("USB Mic"))
    v.new_mic = True  # picked again in Settings
    until(lambda: card.opened[-1] == "USB Mic", 5, card.opened)
    assert not v.mic_away
    sys.modules["sounddevice"] = card
    assert z.list_input_devices() == [(None, "System Default"), ("Webcam, MME", "Webcam"), ("USB Mic, MME", "USB Mic")]


def test_a_muted_microphone_is_told():
    card = SoundCard(mic("Mic", muted=True))
    v = ears(card)
    until(lambda: v.state == "idle")
    assert not v.deaf_line(time.monotonic())
    v.sound_at -= 11
    assert "muted" in v.deaf_line(time.monotonic())
    card.snap[0].pop("muted")
    until(lambda: not v.deaf_line(time.monotonic()), 3)


def test_skipping_the_voice_step_leaves_her_listening():
    got, card = [], SoundCard(mic("Mic"))
    v = ears(card, lambda t: got.append(t) or "")
    until(lambda: v.state == "idle")
    v.enroll()  # the tutorial's step
    hud = z.HUD.__new__(z.HUD)
    hud.t = types.SimpleNamespace(voice=v)
    hud.skip_tutorial()
    assert not v.enroll_left
    v._take_sample_pcm(clip("Hey Zehen."), "zane", 30)  # one that was still being judged
    assert v.enroll_left == 0
    card.say("Hey Zehen, open the calculator.", gap=2)
    until(lambda: got, 15, "deaf after Skip")
    v.enroll("Hey Jarvis", timeout=90)
    hud.skip_tutorial()
    assert v.enroll_left == 3  # a name you typed yourself isn't thrown away


def test_nothing_you_dictate_is_lost():
    lines = ["The meeting is on Tuesday.", "Seven people are coming from Delhi.", "Please bring your laptop.", "Lunch is at one."]
    got, card = [], SoundCard(mic("Mic"))
    slow = z.hear_local
    z.hear_local = lambda *a, **k: (time.sleep(1.0), slow(*a, **k))[1]  # a slow PC, or the time a cloud ear takes
    try:
        v = ears(card, lambda t: got.append(t) or "")
        v.keep = lambda: True  # dictating
        until(lambda: v.state == "idle")
        v.follow_pending = True
        until(lambda: v.state == "listening")
        card.say(*lines, gap=0.7)
        with_all = lambda: " ".join(got).lower()
        until(lambda: "lunch" in with_all(), 40, got)
        text = with_all()
        assert all(w in text for w in ("tuesday", "seven people", "delhi", "laptop", "lunch")), got
    finally:
        z.hear_local = slow
        v.keep = lambda: False
        v.paused = lambda: True


def test_an_ear_that_hears_nothing_is_believed():
    """Her ear writes nothing for noise; the small wake ear always guesses. Its guess is never a request, and never a yes."""
    card, got = SoundCard(mic("Mic")), []

    def answer(text):
        got.append(text)
        v.expects = True  # as after "Say send it, or cancel": she listens on without her name
        return ""
    v = ears(card, answer)
    until(lambda: v.state == "idle")
    real, tries = z.hear_local, []
    assert isinstance(z.ear_engine(), z.TinyEar)

    def say(words, tap):
        n, before = len(tries), len(v.said)
        if tap:
            v.listen_now()
        until(lambda: v.state == "listening", 8, "not listening: " + words)
        card.say(words, gap=2)
        until(lambda: len(tries) > n, 15, "never heard: " + words)
        time.sleep(0.8)
        return "say that again" in " ".join(v.said[before:])
    z.hear_local = lambda *a, **k: tries.append(1) or ""
    try:
        assert say("Send it.", tap=True) and not got  # you tapped to talk: asked again, nothing sent
        assert not say("Send it.", tap=False) and not got  # once only
        say("Scroll down.", tap=True)
        assert got == ["scroll down"]  # a plain command the small ear is good at still works
        assert not say("A lot of them are going there on Sunday.", tap=False) and got == ["scroll down"]  # the TV, while she waits
    finally:
        z.hear_local = real


def test_a_dead_internet_never_keeps_her_waiting():
    """A Groq key and no internet: Windows looks an address up for 12 s. Her own ears hear you first, so nothing is asked."""
    import socket
    import urllib.error
    key, looked = {"llm": {"api_key": "gsk_" + "x" * 30, "base_url": "https://api.groq.com/openai/v1"}}, []
    real_look, real_hear = socket.getaddrinfo, z.hear_local

    def dead(*a, **k):
        looked.append(a[0])
        time.sleep(12)
        raise socket.gaierror(11001, "getaddrinfo failed")
    socket.getaddrinfo, z.whisper = dead, REAL_WHISPER
    try:
        assert z.own_ears(key)
        card, got = SoundCard(mic("Mic")), []
        v = ears(card, lambda t: got.append((t, time.monotonic())) or "", **key)
        until(lambda: v.state == "idle")
        card.say("Hey Zehen, open the calculator.", gap=3)
        until(lambda: len(card.pcm) < 3 * 32000, 10)
        spoken = time.monotonic()  # your last word is out
        until(lambda: got, 6, "kept waiting")
        took = got[0][1] - spoken
        assert "calculator" in got[0][0] and took < 3 and not looked, (got, took, looked)
        t = time.monotonic()  # a brain that is asked gives up after 4 s, and at once the next time
        for limit in (4.8, 0.5):
            try:
                z.http_post("https://api.groq.com/openai/v1/x", b"{}", {}, 20) if not z.net_down("https://api.groq.com/") else None
                assert limit == 0.5
            except urllib.error.URLError:
                assert limit == 4.8
            assert time.monotonic() - t < limit, time.monotonic() - t
            t = time.monotonic()
        z._NET_DOWN.clear()
        asked = []  # her own ears broken: then the service may hear you
        z.hear_local, z.whisper = (lambda *a, **k: 1 / 0), lambda cfg, pcm, spare=False: asked.append(spare) or ("Open the calculator." if spare else "")
        v.listen_now()
        until(lambda: v.state == "listening", 5)
        card.say("Open the calculator.", gap=2)
        until(lambda: len(got) == 2, 10, "the spare was never asked")
        assert asked == [False, True], asked
        return f"heard {took:.1f} s after the last word"
    finally:
        socket.getaddrinfo, z.hear_local, z.whisper = real_look, real_hear, lambda cfg, pcm, spare=False: ""
        z._NET_DOWN.clear()


def test_her_own_ear_wakes_her():
    """Five real "Hey Jarvis": the name spotter heard one, her English ear all five. With every older wake check deaf, the ear
    alone still wakes her, for a lone call and for one with the request in the same breath; talk doesn't."""
    real = z.KeywordWake.feed, z.Voice._heard_wake, z.Voice._dtw_wake_pcm
    z.KeywordWake.feed, z.Voice._heard_wake = lambda self, *a, **k: False, lambda self, *a: False
    z.Voice._dtw_wake_pcm = lambda self, pcm: (False, None)
    try:
        for phrase, name in (("hey jarvis", "Hey Jarvis"), ("", "Hey Zehen")):
            card, got = SoundCard(mic("Mic")), []
            v = ears(card, lambda t: got.append(t) or "", **({"wake_phrase": phrase} if phrase else {}))
            until(lambda: v.state == "idle")
            card.say("The meeting is on Tuesday.", "Seven people are coming from Delhi.", gap=1.5)
            until(lambda: not card.pcm, 15)
            time.sleep(1.5)
            assert not got and v.state == "idle", (name, got)
            card.say(f"{name}, open the calculator.", gap=2)
            until(lambda: got, 12, "deaf to: " + name)
            assert "calculator" in got[0], got
            until(lambda: v.state == "idle", 5)
            card.say(f"{name}.", gap=0.1)
            until(lambda: v.state == "listening" or len(got) > 1, 12, "deaf to a lone " + name)
            v.go.clear()
            card.say("What time is it?", gap=2)
            until(lambda: len(got) == 2, 12, "the request after the name was lost")
            assert "time" in got[1] and not v.alts, (got, v.alts)  # a sentence she heard is hers: the small ear's version is not tried
    finally:
        z.KeywordWake.feed, z.Voice._heard_wake, z.Voice._dtw_wake_pcm = real
        z.set_wake("Hey Zehen")


def test_what_is_not_for_her():
    """Sister is "behen" in Hindi, a hum is no word, and a guess from noise never presses a key."""
    for said, mine in (("Hey Zehene, find the best phones", True), ("Jay Zehene open it", True), ("My behen is coming home.", False), ("Mary Behen Arahai High.", False),
                       ("Hey Jane, where are you", False), ("The hen laid an egg", False)):
        assert z.ear_calls(said) == mine, said
    assert z.name_after("हे ज़हीन आज मौसम कैसा है.") == ("आज मौसम कैसा है.", True) and not z.name_after("मेरी बहन आ रही है।")[1]
    card, got = SoundCard(mic("Mic")), []
    v = ears(card, lambda t: got.append(t) or "")
    until(lambda: v.state == "idle")
    real, tries, says = z.hear_local, [], [""]
    z.hear_local = lambda *a, **k: tries.append(1) or says[0]
    try:
        for said, heard, want, asked in (("Press enter.", "", [], True), ("Press enter.", "", [], False), ("Scroll down.", "", ["scroll down"], False),
                                         ("Play music now.", "Play Beyonc\u00e9", ["scroll down"], True), ("Play music now.", "Play Beyonc\u00e9", ["scroll down", "Play Beyonc\u00e9"], False)):
            says[0], n, before = heard, len(tries), len(v.said)
            until(lambda: v.state in ("idle", "listening"), 10)
            if v.state == "idle":
                v.listen_now()
            until(lambda: v.state == "listening", 8, "not listening: " + said)
            card.say(said, gap=2)
            until(lambda: len(tries) > n, 15, "never heard: " + said)
            time.sleep(0.8)
            assert got == want and ("say that again" in " ".join(v.said[before:])) == asked, (said, heard, got, v.said[before:])
    finally:
        z.hear_local = real


def test_stop_is_heard_while_she_works():
    ended, card, ran = threading.Event(), SoundCard(mic("Mic")), []

    def long_job(text):
        ran.append(text)
        ended.wait(25)
        return "Here is everything I found about that."
    v = ears(card, long_job)
    v.on_stop = ended.set
    until(lambda: v.state == "idle")
    card.say("Hey Zehen, find the best phones.", gap=2)
    until(lambda: ran, 15)
    card.say("Do not stop the car there.", gap=1.5)  # the word in the middle of other talk isn't for her
    time.sleep(3.5)
    assert not ended.is_set(), "stopped by talk that wasn't for her"
    card.say("Stop.", gap=2)
    s = until(ended.is_set, 6, "'stop' wasn't heard while she worked")
    until(lambda: v.state == "idle", 5)
    time.sleep(0.5)
    assert v.said == [], v.said  # what you stopped isn't read out
    # and one that fails says so, with her ears still open
    v.on_text = lambda t: 1 / 0
    card.say("Hey Zehen, open the calculator.", gap=2)
    until(lambda: v.said, 15)
    assert v.said == ["Sorry, that didn't work."] and v.state != "off"
    return f"stopped {s:.1f} s after the word began"


def test_paused_means_the_microphone_is_off():
    card, paused, got = SoundCard(mic("Laptop mic")), [False], []
    v = ears(card, lambda t: got.append(t) or "")
    v.paused = lambda: paused[0]
    until(lambda: v.state == "idle")
    live = lambda: sum(t.name.startswith("Thread") and "(run)" in t.name for t in threading.enumerate())
    before, paused[0] = live(), True
    until(lambda: live() < before, 3, "the microphone stayed open while she was paused")
    card.say("Hey Zehen, open the calculator.", gap=1)
    time.sleep(2)
    assert not got
    card.pcm, paused[0] = b"", False
    until(lambda: len(card.opened) == 2, 3, card.opened)
    card.say("Hey Zehen, open the calculator.", gap=2)
    until(lambda: got, 15, "deaf after the pause")


def test_the_talk_key_held_down():
    """What you say while holding it, pauses and all, is handed over once you let go; her name needn't be said."""
    card, got, held = SoundCard(mic("Laptop mic")), [], []
    v = ears(card, lambda t: got.append(t) or "")
    v.on_hold = held.append
    until(lambda: v.state == "idle")
    v.hold = "on"
    v.go.set()
    until(lambda: v.state == "listening", 3)
    card.say("Please move the meeting to Friday.", gap=1.2)
    card.say("I will bring the report.", gap=0.3)
    until(lambda: not card.pcm, 15)
    assert not held
    v.hold = "off"
    until(lambda: held, 8, "nothing was handed over")
    assert "meeting to Friday" in held[0] and "bring the report" in held[0] and not got, (held, got)
    real, tries = z.hear_local, []
    z.hear_local = lambda *x, **k: "" if tries.append(1) or len(tries) == 1 else real(*x, **k)  # an ear that fails you once
    try:
        v.hold = "on"
        v.go.set()
        until(lambda: v.state == "listening", 3)
        card.say("Please move the meeting to Friday.", gap=1.2)
        until(lambda: tries, 15)
        v.hold = "off"
        until(lambda: len(held) == 2, 8)
        assert "meeting to Friday" in held[1], held
    finally:
        z.hear_local = real
    v.hold = "on"
    v.go.set()
    until(lambda: v.state == "listening", 3)
    v.hold = ""  # it was Ctrl+C after all
    until(lambda: v.state == "idle", 5)
    assert len(held) == 2


def test_first_words_survive():
    z.set_wake("Hey Zehen")
    for heard, rest in (("Hey Zehen, when is my next meeting?", "when is my next meeting?"), ("Hey Zehen, seven times eight?", "seven times eight?"),
                        ("Zehen, then press enter", "then press enter"), ("Hey Zehen, screen brightness up", "screen brightness up"),
                        ("Hey Zehen. Even numbers please", "Even numbers please"), ("Hey Zehan, open Notepad", "open Notepad"),
                        ("Hey Shane, open Notepad", "open Notepad"), ("Hey Zehen, Zen browser", "Zen browser")):
        assert z.name_heard(heard) == (rest, True), (heard, z.name_heard(heard))
    for heard in ("When is my next meeting?", "Seven people are coming.", "Then press enter.", "Even better"):
        assert z.name_heard(heard) == (heard, False), heard


def test_she_waits_for_you_and_stop_means_stop():
    v = z.Voice({}, lambda t: "", lambda: False)
    played = []

    class Spare:  # Windows' own voice: 0.6 s a line
        def __init__(self, *a, **k):
            played.append(time.monotonic())
            self.end = time.monotonic() + 0.6

        def poll(self):
            return None if time.monotonic() < self.end else 0

        def kill(self):
            self.end = 0
    v.tts_retry = time.monotonic() + 999
    run, z.subprocess = z.subprocess, types.SimpleNamespace(DEVNULL=-3, Popen=Spare)
    try:
        v.state, v.partial = "listening", "open the calculator and"
        th = threading.Thread(target=z.Voice.speak, args=(v, "Reminder: call mum."), daemon=True)
        th.start()
        time.sleep(0.6)
        assert not played  # you're in the middle of a sentence
        v.state, v.partial = "idle", ""
        until(lambda: played, 3)
        for line in ("Second.", "Third."):
            threading.Thread(target=z.Voice.speak, args=(v, line), daemon=True).start()
        time.sleep(0.1)
        v.shush(drop=True)
        time.sleep(2.0)
        assert len(played) == 1, "a line you never wanted was still said"
    finally:
        z.subprocess = run


def test_a_user_name_in_any_language():
    home = TMP / "Jos\u00e9 \u092a\u094d\u0930\u093f\u092f\u093e"
    shutil.copytree(z.VOSK_DIR, home / z.VOSK_DIR.name)
    keep, z.VOSK_DIR = z.VOSK_DIR, home / z.VOSK_DIR.name
    here = os.getcwd()
    try:
        import vosk
        assert vosk.KaldiRecognizer(z.vosk_model(), 16000) and os.getcwd() == here
    finally:
        z.VOSK_DIR = keep
    import espeakng_loader
    real = espeakng_loader.get_data_path
    shutil.copytree(real(), home / "espeak-ng-data")
    env, os.environ["ProgramData"] = os.environ.get("ProgramData"), str(TMP / "pd")
    espeakng_loader.get_data_path = lambda: str(home / "espeak-ng-data")
    try:
        at = z.espeak_data()
        assert at.isascii() and (pathlib.Path(at) / "phontab").exists() and z.espeak_data() == at
        from kokoro_onnx.config import EspeakConfig
        from kokoro_onnx.tokenizer import Tokenizer
        assert Tokenizer(EspeakConfig(data_path=at)).phonemize("Hello there", "en-us")
    finally:
        espeakng_loader.get_data_path = real
        os.environ["ProgramData"] = env or ""


if __name__ == "__main__":
    only = [a for a in os.environ.get("ONLY", "").split(",") if a]
    for name, f in list(globals().items()):
        if name.startswith("test_") and (not only or any(o in name for o in only)):
            print("ok  ", name[5:].replace("_", " "), "|", f() or "", flush=True)
    os._exit(0)  # the loops never end by themselves

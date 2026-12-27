"""Learning and waking, end to end, on a clock that runs with the sound (an earlier one ran sound faster than its clock, so a
wake with nothing after it swallowed the next clips). The real Voice._loop, _command, VAD, Vosk, spotter and local ear;
only the mic, her voice, the config and the cloud are stand-ins. Every scene is one short stream of its own.

  python tests/wake/bench.py learn|junk|wake|hour  [VOICES=a,b PHRASES=jarvis,zehen CONDS=clean,room OUT=file.json]"""
import collections, json, os, pathlib, queue, sys, tempfile, threading, time as _time, types
import numpy as np
MODE = sys.argv[1] if len(sys.argv) > 1 else "wake"
sys.argv = ["x"]
sys.stdout.reconfigure(encoding="utf-8")
os.environ.pop("ZEHEN_API_KEY", None)
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
import zehen as z
D = pathlib.Path("build/wakebench/v3")
META = json.load(open(D / "meta.json", encoding="utf-8"))
PH = {"zehen": "Hey Zehen", "jarvis": "Hey Jarvis", "hello": "Hello", "nova": "Hey Nova", "computer": "Computer",
      "friday": "Okay Friday", "raju": "Hey Raju", "kavya": "Hey Kavya", "zorblax": "Hey Zorblax"}
ALLV = list(dict.fromkeys(m[1] for m in META))
env = lambda k, d: os.environ[k].split(",") if os.environ.get(k) else d
VOICES, PHRASES = env("VOICES", ALLV), env("PHRASES", list(PH))
CONDS = env("CONDS", ["clean", "room", "far", "tv"])

# --- sandbox: nothing of the user's is read or written, and no key exists -----------------------------------------
TMP = pathlib.Path(tempfile.mkdtemp())
z.keep_out(TMP)  # never your own settings, memory or voice samples
z.CONFIG = TMP / "cfg.json"
REAL_DATA = z.DATA
import shutil
if (z.KWS_DIR).exists():
    shutil.copytree(z.KWS_DIR, TMP / "kws"); z.KWS_DIR = TMP / "kws"
z.save_config = lambda cfg: None
z.whisper = lambda cfg, pcm: ""  # no cloud ear: a new user has no key
z.net_warm = lambda *a: None
z.EchoCanceller = lambda: (_ for _ in ()).throw(RuntimeError("not here"))
_KW, _kw = {}, z.KeywordWake
OWN, MADE = [], {}  # what the spotter heard in this speaker's own samples; what made-up speakers taught it (never the test's voices)
def spellings(core):
    name = " ".join(core)
    if name not in MADE:
        f = D / f"made_{name}.json"  # tests/wake/made.py
        MADE[name] = json.load(open(f, encoding="utf-8")) if f.exists() and os.environ.get("MADE", "1") == "1" else []
    return list(OWN), [m for m in MADE[name] if m not in OWN]
z.wake_spellings, z.Voice._learn_name, z.Voice._learn_voice = spellings, lambda self, core: None, lambda self, core, clips: None
def kw_once(core, **k):
    key = tuple(core), tuple(k.get("own", ())), tuple(k.get("made", ()))
    if key not in _KW: _KW[key] = _kw(core, **k)
    _KW[key].reset(); return _KW[key]
if os.environ.get("KWCACHE", "1") == "1": z.KeywordWake = kw_once
SH, NSH = map(int, os.environ.get("SHARD", "0/1").split("/"))
FULL = os.environ.get("FULL") == "1"
def mine(ph, vo, cond):  # a balanced third of voice x phrase x room, split over the shards
    a, b, c = list(PH).index(ph), ALLV.index(vo), ["clean", "room", "far", "tv", "quiet"].index(cond)
    return (FULL or (a + b + c) % 3 == 0) and (a * 7 + b * 3 + c) % NSH == SH
z.Voice._warm_voice = z.Voice._warm_ears = z.Voice._prewarm = lambda self: None


class Clock:
    """The module's time: monotonic() is how much sound has gone by."""
    def __init__(self): self.t = 1000.0
    def monotonic(self): return self.t
    def sleep(self, s): self.t += s
    def __getattr__(self, k): return getattr(_time, k)


class MicQ:
    """Frames are there when their time has come; waiting for one moves the clock to it."""
    def __init__(self, clock, frames):
        self.c, self.fr, self.i, self.t0 = clock, frames, 0, clock.t
    def due(self): return self.t0 + (self.i + 1) * 0.032
    def get(self, timeout=None):
        if self.i >= len(self.fr): raise Done
        self.c.t = max(self.c.t, self.due())
        self.i += 1
        return self.fr[self.i - 1]
    def get_nowait(self):
        if self.i >= len(self.fr) or self.due() > self.c.t: raise queue.Empty
        self.i += 1
        return self.fr[self.i - 1]
    def full(self): return False
    def at(self): return self.i * 0.032


class Done(BaseException):
    pass


class V(z.Voice):
    @property
    def muted(self): return CLOCK.t < self.__dict__.get("until", 0.0)
    @muted.setter
    def muted(self, v): pass
    def say(self, text):
        self.lines.append(text); self.until = CLOCK.t + 0.4 + len(text) / 15.0  # she talks this long
    speak = say
    def shush(self): self.until = 0.0
    def _take_sample_pcm(self, *a, **k):
        super()._take_sample_pcm(*a, **k)
        if self.__dict__.get("stop_when_learned") and not self.enroll_left: raise Done


# --- rooms ---------------------------------------------------------------------------------------------------------
rng = np.random.default_rng(3)
N = 16000 * 120
white = rng.normal(size=N)
F = np.fft.rfftfreq(N, 1 / 16000)
shape = lambda x, h: (lambda y: (y / np.std(y)).astype(np.float32))(np.fft.irfft(np.fft.rfft(x) * h, N))
FAN = shape(white, 1 / np.maximum(F, 60) ** 0.9 * (1 + 6 * np.exp(-((F - 220) / 25) ** 2)))
TV = np.concatenate([np.load(D / f"{v}_neg{j}.npy") for j in range(20) for v in ("af_sky", "bm_george", "am_puck")
                     if (D / f"{v}_neg{j}.npy").exists()] or [np.load(f) for f in sorted(D.glob("*_neg*.npy"))[:20]])
TV = np.resize(TV + 0.6 * np.roll(TV, 31337), N); TV /= np.std(TV)


def rir(rt60, direct, seed):
    r = np.random.default_rng(seed); n = int(rt60 * 16000)
    h = r.normal(size=n) * 10 ** (-3 * np.arange(n) / n); h[:int(0.004 * 16000)] = 0
    h = h / np.sqrt((h ** 2).sum()); h[0] = direct
    return (h / np.sqrt((h ** 2).sum())).astype(np.float32)


def conv(x, h):
    n = len(x) + len(h) - 1; m = 1 << (n - 1).bit_length()
    return np.fft.irfft(np.fft.rfft(x, m) * np.fft.rfft(h, m), m)[:n].astype(np.float32)


def laptop(x):  # a laptop's mic array: thin below 150 Hz, dull above 6.5 kHz
    f = np.fft.rfftfreq(len(x), 1 / 16000)
    return np.fft.irfft(np.fft.rfft(x) / (1 + (120 / np.maximum(f, 1)) ** 4) / (1 + (f / 6500) ** 6), len(x)).astype(np.float32)


# level of speech (rms), echo time, direct/echo, noise, SNR dB
ROOM = {"clean": (0.09, 0, 0, FAN, 45), "room": (0.035, 0.35, 1.3, FAN, 20), "far": (0.010, 0.5, 0.7, FAN, 12),
        "tv": (0.04, 0.35, 1.3, TV, 8), "quiet": (0.004, 0.3, 1.3, FAN, 14)}


def scene(parts, cond, seed):
    """parts: seconds of quiet, or a clip's name -> one stream of int16 frames in that room, and where each clip ends."""
    lvl, rt, dr, noise, snr = ROOM[cond]
    out, marks = [], []
    for p in parts:
        if isinstance(p, (int, float)):
            out.append(np.zeros(int(16000 * p), np.float32)); continue
        x = p if isinstance(p, np.ndarray) else np.load(D / f"{p}.npy"); on = np.abs(x) > 0.03
        out.append(x / np.sqrt(np.mean(x[on] ** 2)) * lvl)
        marks.append((p, sum(map(len, out)) / 16000))
    x = np.concatenate(out)
    if rt: x = laptop(conv(x, rir(rt, dr, seed)))
    k = np.random.default_rng(seed).integers(0, N - 1); n = np.take(noise, np.arange(k, k + len(x)), mode="wrap")
    x = x + n * lvl / 10 ** (snr / 20)
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    pcm = pcm[:len(pcm) // 512 * 512].reshape(-1, 512)
    return [r.tobytes() for r in pcm], marks


CLOCK = Clock(); z.time = CLOCK
_model = None
import vosk
_Model = vosk.Model
def model_once(path):
    global _model
    _model = _model or _Model(path)
    return _model
vosk.Model = model_once


def play(cfg, frames, tpl=None, phrase=None, timeout=0.0, enroll=False, on_text=None, taps=()):
    """One stream through a fresh Voice. Returns it, with .woke [(second, how)], .texts and .log."""
    texts, v = [], None
    v = V(cfg, on_text=lambda t: texts.append((round(q.at(), 2), t)) or "", paused=lambda: False)
    v.lines, v.until, v.woke, v.texts, v.log = [], 0.0, [], texts, []
    v._load_templates = lambda: (None, 0.0)
    v.tpl, v.thr = tpl or (None, 0.0)
    q = MicQ(CLOCK, frames)
    taps, get = list(taps), q.get
    def tapped(timeout=None):  # you tap her pill just before you say it
        if taps and q.at() >= taps[0]: taps.pop(0); v.go.set()
        return get(timeout)
    q.get = tapped
    v._open_input_stream = lambda _q: (types.SimpleNamespace(close=lambda: None), 16000)
    z.trace = lambda *a: v.log.append((round(q.at(), 2), " ".join(map(str, a))))
    real = v._command
    def cmd(*a, **k):
        v.woke.append(round(q.at(), 2)); real(*a, **k)
    v._command = cmd
    fake = types.SimpleNamespace(Queue=lambda maxsize=0: q, Empty=queue.Empty, Full=queue.Full)
    saved = sys.modules["queue"]; sys.modules["queue"] = fake
    try:
        if enroll: v.enroll(phrase, timeout=timeout); v.stop_when_learned = True
        v._loop()
    except Done: pass
    finally: sys.modules["queue"] = saved
    return v


def base_cfg(ph):
    return {} if ph == "zehen" else {"wake_phrase": PH[ph]}


def learn(voice, ph, cond, junk=False):
    """The person says it up to six times, 4.5 s apart (she talks in between). -> (voice, tries it took or 0)"""
    parts = [1.0]
    k = ALLV.index(voice)  # MIX=1: every try in another voice: further apart than any one person's
    for i in range(int(os.environ.get("TRIES", "6"))): parts += [f"{ALLV[(k + i * 3) % len(ALLV)] if os.environ.get('MIX') == '1' else voice}_{ph}_enroll{i}", 4.5]
    fr, marks = scene(parts, cond, hash((ph, cond)) % 9999)
    taps = [e - len(np.load(D / f"{n}.npy")) / 16000 - 0.4 for n, e in marks] if os.environ.get("TAP") == "1" else ()
    v = play({"wake_phrase": "Hello"} if ph != "hello" else {}, fr, phrase=PH[ph], enroll=True, timeout=90, taps=taps)
    done = [t for t, l in v.log if l.startswith("wake sample") and l.endswith("done")]
    n = sum(1 for _, e in marks if e <= done[0] + 0.2) if done else 0
    return v, n


def main():
    t0 = _time.time(); out = os.environ.get("OUT", f"build/wakebench/v3/{MODE}_{SH}.jsonl")
    f = open(out, "w", encoding="utf-8")
    put = lambda **k: (f.write(json.dumps(k) + "\n"), f.flush())
    if MODE == "hour":  # ordinary talk, minutes and minutes of it: how often does she start listening, or act?
        import wave
        files = sorted((D / "talk").glob("*.wav"))[SH::NSH]
        for ph in PHRASES:
            secs, woke, acts, tpl = 0.0, [], [], None
            if os.environ.get("TPL") == "1":  # she knows this voice, and it is one of those talking
                v, n = learn(VOICES[0], ph, "room")
                tpl, OWN[:] = (v.tpl, v.thr), [" ".join(s) for s in z.own_spellings(ph, v.samples)]
            for k in range(0, len(files), 12):  # a minute or so at a time
                parts = [0.8]
                for name in files[k:k + 12]:
                    with wave.open(str(name)) as w:
                        a = np.frombuffer(w.readframes(w.getnframes()), np.int16)[::w.getnchannels()].astype(np.float32) / 32768
                        parts += [np.interp(np.arange(0, len(a), w.getframerate() / 16000), np.arange(len(a)), a).astype(np.float32), 0.5]
                fr, _ = scene(parts, ["clean", "room", "far", "tv"][k // 12 % 4], k)
                v = play(base_cfg(ph), fr, tpl=tpl)
                secs += len(fr) * 0.032
                woke += [l for _, l in v.log if l.startswith("woke")]
                acts += v.texts
            put(kind="hour", ph=ph, secs=secs, woke=woke, acts=acts)
            print(ph, f"{secs / 60:.0f} min: started listening {len(woke)}, acted {len(acts)}", acts[:4], flush=True)
        return
    todo = [(p, v, c) for p in PHRASES for v in VOICES for c in CONDS if mine(p, v, c)]
    for k, (ph, vo, cond) in enumerate(todo):
        if MODE == "learn":
            v, n = learn(vo, ph, cond)
            put(kind="learn", ph=ph, vo=vo, cond=cond, n=n, log=v.log)
        if MODE == "junk":
            parts = [1.0]
            for j in range(6): parts += [f"{vo}_neg{(k * 6 + j) % 20}", 3.5]
            v = play({}, scene(parts, cond, k)[0], phrase=PH[ph], enroll=True, timeout=90)
            put(kind="junk", ph=ph, vo=vo, cond=cond, n=6, bad=[l for _, l in v.log if l.startswith("wake sample") and l.endswith("done")])
        if MODE == "wake":
            tpl, cfg = None, base_cfg(ph)
            OWN[:] = []
            if os.environ.get("TPL", "1") == "1":
                v, n = learn(vo, ph, "room"); tpl = (v.tpl, v.thr) if n else None
                OWN[:] = [" ".join(s) for s in z.own_spellings(ph, v.samples)] if n else []
            for i, kind in ((0, "alone"), (1, "alone"), (2, "name"), (3, "request"), (4, "request")):
                fr, _ = scene([1.6, f"{vo}_{ph}_pos{i}", 3.0], cond, i * 7 + k)
                v = play(cfg, fr, tpl=tpl); dropped = [l for _, l in v.log if l.startswith("dropped")]
                put(kind="pos", what=kind, ph=ph, vo=vo, cond=cond, learned=bool(tpl), ok=bool(v.woke) and not dropped,
                    woke=v.woke, text=v.texts[0][1] if v.texts else "", log=v.log)
            fr, _ = scene([1.6] + [q for j in range(7) for q in (f"{vo}_neg{(k * 7 + j) % 20}", 2.6)], cond, k)
            v = play(cfg, fr, tpl=tpl)
            put(kind="neg", ph=ph, vo=vo, cond=cond, n=7, acts=v.texts, woke=v.woke, log=v.log)
    print(MODE, SH, len(todo), "scenes", f"{_time.time() - t0:.0f}s")
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()

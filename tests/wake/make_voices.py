"""The wake test set, v3: many voices and accents x wake phrases, each phrase learned (enroll) and used (pos), and a
pool of ordinary sentences per voice (neg). Clean 16 kHz float32 .npy, trimmed; rooms and noise are added by bench3."""
import sys, json, io, wave, subprocess, pathlib, numpy as np
sys.argv = ["x"]; sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
import zehen as z
OUT = pathlib.Path("build/wakebench/v3"); OUT.mkdir(parents=True, exist_ok=True)
PH = {"zehen": ("Hey Zehen", "हे ज़ेहेन", "Zehen", "ज़ेहेन"), "jarvis": ("Hey Jarvis", "हे जार्विस", "Jarvis", "जार्विस"),
      "hello": ("Hello", "हेलो", "Hello", "हेलो"), "nova": ("Hey Nova", "हे नोवा", "Nova", "नोवा"),
      "computer": ("Computer", "कंप्यूटर", "Computer", "कंप्यूटर"), "friday": ("Okay Friday", "ओके फ्राइडे", "Friday", "फ्राइडे"),
      "raju": ("Hey Raju", "हे राजू", "Raju", "राजू"), "kavya": ("Hey Kavya", "हे काव्या", "Kavya", "काव्या"),
      "zorblax": ("Hey Zorblax", "हे ज़ोर्ब्लैक्स", "Zorblax", "ज़ोर्ब्लैक्स")}  # a made-up name, in no dictionary
CMD = [("open WhatsApp", "ओपन व्हाट्सऐप"), ("what's the time?", "व्हाट्स द टाइम?")]
NEG = ["I said hello to my neighbour yesterday.", "The harvest was good this year.", "The service was really nice.",
       "Hey, can you pass the salt?", "Let's watch a movie tonight.", "My computer is slow today.", "See you on Friday then.",
       "No, I have not seen it.", "Hey there, what's up?", "He's going home early.", "Then he said nothing at all.",
       "Do you have the address?", "A jar of jam is on the shelf.", "Open the door please.", "The nurse was very kind.",
       "I am working on a database.", "Yellow is my favourite colour.", "Cover the food before you leave.",
       "Roger that, moving on.", "What time does the train leave?"]
KOK = [("af_heart", "en-us"), ("am_adam", "en-us"), ("am_puck", "en-us"), ("af_sky", "en-us"), ("bf_emma", "en-gb"),
       ("bm_george", "en-gb"), ("hf_alpha", "hi"), ("hf_beta", "hi"), ("hm_omega", "hi"), ("hm_psi", "hi"),
       ("zf_xiaobei", "en-us"), ("zm_yunxi", "en-us"), ("if_sara", "en-us"), ("jm_kumo", "en-us")]
def trim(a):
    on = np.flatnonzero(np.abs(a) > 0.02 * np.abs(a).max()); a = a[max(0, on[0] - 160):on[-1] + 800]
    return (a / max(1e-3, np.abs(a).max()) * 0.5).astype(np.float32)
def jobs(voice, hi):
    for k, (full, fh, name, nh) in PH.items():
        for i, sp in enumerate((1.0, 0.92, 1.08, 1.0, 0.95, 1.1)):
            yield f"{voice}_{k}_enroll{i}", fh if hi else full, sp * (1 if i < 3 else 0.97), k, "enroll"
        yield f"{voice}_{k}_pos0", fh if hi else full, 0.87, k, "alone"
        yield f"{voice}_{k}_pos1", fh if hi else full, 1.18, k, "alone"
        yield f"{voice}_{k}_pos2", nh if hi else name, 1.0, k, "name"
        yield f"{voice}_{k}_pos3", (f"{fh}, {CMD[0][1]}" if hi else f"{full}, {CMD[0][0]}"), 1.0, k, "request"
        yield f"{voice}_{k}_pos4", (f"{fh} {CMD[1][1]}" if hi else f"{full} {CMD[1][0]}"), 1.05, k, "request"
    for j, t in enumerate(NEG):
        yield f"{voice}_neg{j}", t, 1.0, "", "neg"
meta = []
tts = z.tts_engine()
for v, lang in KOK:
    for name, text, sp, k, kind in jobs(v, lang == "hi"):
        meta.append((name, v, k, kind, text)); f = OUT / f"{name}.npy"
        if f.exists(): continue
        a, sr = tts.create(text, voice=v, speed=sp, lang=lang if kind != "neg" or lang != "hi" else "en-us")
        np.save(f, trim(np.interp(np.arange(0, len(a), sr / 16000), np.arange(len(a)), a)))
    print(v, flush=True)
lines, todo = [], []
for v in ("Heera", "Ravi"):
    for name, text, sp, k, kind in jobs(v, False):
        meta.append((name, v, k, kind, text))
        if not (OUT / f"{name}.npy").exists():
            w = (OUT / f"{name}.wav").resolve(); lines.append(f"{v}|{sp:.2f}|{w}|{text}"); todo.append((name, w))
if lines:
    jf = OUT / "jobs.txt"; jf.write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "tests/wake/onecore.ps1", str(jf.resolve())], check=True)
    for name, w in todo:
        with wave.open(str(w)) as r:
            sr, ch = r.getframerate(), r.getnchannels(); a = np.frombuffer(r.readframes(r.getnframes()), np.int16)[::ch].astype(np.float32) / 32768
        np.save(OUT / f"{name}.npy", trim(np.interp(np.arange(0, len(a), sr / 16000), np.arange(len(a)), a))); w.unlink()
    print("Heera, Ravi")
json.dump(meta, open(OUT / "meta.json", "w", encoding="utf-8")); print(len(meta), "clips")

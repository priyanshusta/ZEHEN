"""What made-up speakers teach the name spotter for each test phrase, for bench.py: the app's own made_spellings, but never
with a voice the bench tests with, so its numbers are for voices she has never heard.   python tests/wake/made.py [name ...]"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
NAMES = sys.argv[1:] or ["zehen", "jarvis", "hello", "nova", "computer", "friday", "raju", "kavya", "zorblax"]
sys.argv = sys.argv[:1]
import zehen as z  # noqa: E402

TESTED = {"af_heart", "am_adam", "am_puck", "af_sky", "bf_emma", "bm_george", "hf_alpha", "hf_beta", "hm_omega", "hm_psi",
          "zf_xiaobei", "zm_yunxi", "if_sara", "jm_kumo"}  # make_voices.py's (Heera and Ravi are Windows' own)

if __name__ == "__main__":
    tts, z.time.sleep = z.tts_engine(), lambda s: None
    every, tts.get_voices = tts.get_voices(), lambda: [v for v in every if v not in TESTED]
    for name in NAMES:
        got = [" ".join(t) for t in z.made_spellings(name.split(), tts)]
        (ROOT / "build/wakebench/v3" / f"made_{name}.json").write_text(json.dumps(got), encoding="utf-8")
        print(name, len(got), [z._pieces_text(g.split()) for g in got[:8]], flush=True)

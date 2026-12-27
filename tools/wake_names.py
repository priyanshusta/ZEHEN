"""Fills WAKE_HEARD in zehen.py: how her name spotter writes the most picked wake names when made-up speakers say them.
Any other name is learned on the user's own PC (made_spellings). Run it after changing the voices or the spotter:

    python tools/wake_names.py [name ...]"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
NAMES = sys.argv[1:] or ["zehen", "jarvis", "friday", "nova", "computer", "buddy", "luna", "ultron", "alexa", "aria", "sky", "max"]
sys.argv = sys.argv[:1]
import zehen as z  # noqa: E402

if __name__ == "__main__":
    f = ROOT / "zehen.py"
    z.time.sleep = lambda s: None  # nobody waits for her here
    for name in NAMES:
        got = "|".join(" ".join(t) for t in z.made_spellings(name.split()))
        s = f.read_bytes().decode("utf-8")
        nl = "\r\n" if "\r\n" in s else "\n"
        i = s.index("WAKE_HEARD = {")
        end = s.index("}  # name -> ", i)
        body = re.sub(rf'    "{name}": \(?(?:[^"\n]*"[^"\n]*"\s*)+\)?,\r?\n', "", s[i:end])
        words, lines = got.split("|"), [""]
        for w in words:  # wrapped like the rest of the file
            if len(lines[-1]) + len(w) > 100:
                lines.append("")
            lines[-1] += w + "|"
        lines[-1] = lines[-1].rstrip("|")
        body += f'    "{name}": ' + f"{nl}        ".join(f'"{x}"' for x in lines) + f",{nl}"
        f.write_bytes((s[:i] + body + s[end:]).encode("utf-8"))
        print(name, len(words), "|", got.replace("▁", " ")[:200], flush=True)

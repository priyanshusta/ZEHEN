"""ZEHEN's test board: everything a computer can test alone, in one command.

    python tests/board.py            about three minutes: every tests/test_*.py, the self-test and the lint
    python tests/board.py --full     also the wake word on many voices and the offline brain's exam (about half an hour)

It fails when anything fails, and with --full also when a number got worse than the best one so far (build/board.json).
What it can't test is done by hand before a big release: real accounts, real voices, real laptops (see tests/README.md)."""
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BEST = ROOT / "build/board.json"
ENV = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(ROOT)}
KNOWN_LINT = 6  # old remarks pyflakes has had about zehen.py for long: no new ones


def run(cmd, timeout, env=None):
    t = time.monotonic()
    try:
        p = subprocess.run(cmd, cwd=ROOT, env={**ENV, **(env or {})}, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)
        return p.returncode, p.stdout + p.stderr, time.monotonic() - t
    except subprocess.TimeoutExpired as e:
        return -1, f"{e.stdout or ''}\ntook longer than {timeout} s", time.monotonic() - t


def script(path, **env):
    code, out, s = run([sys.executable, str(path)], 420, env)
    oks = [x[5:].strip(" |") for x in out.splitlines() if x.startswith("ok  ")]
    return code == 0 and bool(oks), oks, out, s


def show(ok, name, s, more=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name:34} {s:5.0f} s  {more}", flush=True)
    return ok


def yours():
    """Your own settings, memory and voice files, as they are now: no test may ever change one."""
    home = Path.home()
    files = [*home.glob(".zehen.*"), *(f for f in (home / ".zehen").glob("*") if f.suffix in (".json", ".npz", ".txt", ".html", ".key"))]
    return {f.name: (f.stat().st_mtime_ns, f.stat().st_size) for f in files if f.is_file()}


def quick():
    before = yours()
    fine = True
    code, out, s = run([sys.executable, "-m", "pyflakes", "zehen.py"], 120)
    n = len([x for x in out.splitlines() if x.strip()])
    fine &= show(n <= KNOWN_LINT, "lint", s, "" if n <= KNOWN_LINT else out[-600:])
    code, out, s = run([sys.executable, "zehen.py", "--test"], 240)
    fine &= show("selftest ok" in out, "self-test", s, "" if "selftest ok" in out else out[-800:])
    tests = sorted((ROOT / "tests").glob("test_*.py"))
    with cf.ThreadPoolExecutor(3) as ex:  # a few at a time: they are timed like a user's PC
        for f, (ok, oks, out, s) in zip(tests, ex.map(script, tests)):
            fine &= show(ok, f.stem[5:].replace("_", " "), s, f"{len(oks)} checks" if ok else "\n" + out[-1500:])
    after = yours()
    touched = sorted(k for k in {*before, *after} if before.get(k) != after.get(k))
    fine &= show(not touched, "your own files untouched", 0, f"{len(before)} files" if not touched else "CHANGED: " + ", ".join(touched))
    return fine


def full():
    """The slow ones, with numbers: {name: percent}."""
    got = {}
    code, out, s = run([sys.executable, "tests/exam_offline.py"], 900)
    if m := re.search(r"(\d+) of (\d+) right, (\d+) claimed", out):
        got["offline brain, requests right"] = round(100 * int(m[1]) / int(m[2]))
        got["offline brain, honest"] = 100 - round(100 * int(m[3]) / int(m[2]))
    clips = ROOT / "build/wakebench/v3"
    if not (clips / "meta.json").exists():
        run([sys.executable, "tests/wake/make_voices.py"], 3600)
        run([sys.executable, "tests/wake/made.py"], 1800)
    for mode, shards in (("learn", 6), ("wake", 12)):
        env = lambda i: {"SHARD": f"{i}/{shards}", "OUT": str(clips / f"board_{mode}_{i}.jsonl"), "OMP_NUM_THREADS": "2"}
        with cf.ThreadPoolExecutor(2) as ex:
            list(ex.map(lambda i: run([sys.executable, "tests/wake/bench.py", mode], 1800, env(i)), range(2)))
        _, out, _ = run([sys.executable, "tests/wake/summary.py", str(clips / f"board_{mode}_*.jsonl")], 60)
        print(out)
        for line in out.splitlines():
            if m := re.match(r"(LEARN|POS) \S+ (\d+)%", line):
                got["wake training finishes" if m[1] == "LEARN" else "wakes when called"] = int(m[2])
            for k, v in re.findall(r"(indian|tv|far|zehen): \d+/\d+ (\d+)%", line):
                got[f"{'training' if mode == 'learn' else 'waking'}, {k}"] = int(v)
    return got


def main():
    fine = quick()
    if "--full" in sys.argv:
        got, best = full(), json.loads(BEST.read_text(encoding="utf-8")) if BEST.exists() else {}
        for k, v in got.items():
            worse = v < best.get(k, 0) - 4  # (a few points are chance)
            fine &= show(not worse, k, 0, f"{v}%" + (f", best was {best[k]}%" if k in best else ""))
        if fine:
            BEST.parent.mkdir(exist_ok=True)
            BEST.write_text(json.dumps({k: max(v, best.get(k, 0)) for k, v in {**best, **got}.items()}, indent=1), encoding="utf-8")
    print("\nEverything passes." if fine else "\nNOT ready: fix what failed above.")
    sys.exit(not fine)


if __name__ == "__main__":
    main()

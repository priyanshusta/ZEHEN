"""An update that can't start goes back by itself; one that starts stays."""
import json
import os
import subprocess
import sys
import time

from fake_desktop import ROOT, TMP, z

HEAD = (ROOT / "zehen.py").read_text(encoding="utf-8").split("_MCP_LEFT = mcp_bridge()")[0]  # what runs first


def install(name, code):
    base = TMP / name
    base.mkdir()
    (base / "installed.json").write_text(json.dumps({"version": "v9.0.0", "python": sys.executable}))
    (base / "zehen.py").write_text(code, encoding="utf-8")
    return base


def start(base):
    return subprocess.run([sys.executable, "-m", "zehen"], cwd=base, capture_output=True, text=True, timeout=60,
                          env={**os.environ, "PYTHONPATH": "", "PYTHONIOENCODING": "utf-8"})


def test_a_bad_update_goes_back():
    base = install("bad", HEAD + "\nraise RuntimeError('this release is broken')\n")
    (base / "previous").mkdir()
    (base / "previous/zehen.py").write_text("open('old ran', 'w').write('x')")
    (base / "unproven.json").write_text(json.dumps({"version": "v9.0.0", "from": "v8.0.0", "tries": 0}))
    for _ in range(2):
        assert "this release is broken" in start(base).stderr
    r = start(base)
    assert "back to v8.0.0" in r.stderr, r.stderr[-500:]
    for _ in range(100):
        if (base / "old ran").exists():
            break
        time.sleep(0.1)
    assert (base / "old ran").exists() and not (base / "unproven.json").exists()
    inst = json.loads((base / "installed.json").read_text())
    assert inst["version"] == "v8.0.0" and inst["skip"] == "v9.0.0"


def test_a_good_update_stays():
    keep = z.BASE, z.INSTALLED, z.load_config
    base = install("good", "old")
    (base / "requirements.txt").write_bytes(b"same")
    web = {f"https://raw.githubusercontent.com/{z.REPO}/v9.1.0/{f}": b"VERSION = '9.1.0'" if f == "zehen.py" else b"same" for f in z.APP_FILES}
    web[f"https://api.github.com/repos/{z.REPO}/releases/latest"] = b'{"tag_name": "v9.1.0"}'
    try:
        z.BASE, z.INSTALLED, z.load_config = base, base / "installed.json", lambda: {}
        assert z.self_update(web.__getitem__, pip=lambda r: True) == "v9.1.0"
        assert (base / "previous/zehen.py").read_text() == "old" and (base / "unproven.json").exists()
        assert not z.start_guard(base) and not z.start_guard(base)
        z.update_proved()
        assert not z.start_guard(base) and (base / "zehen.py").read_bytes() == web[f"https://raw.githubusercontent.com/{z.REPO}/v9.1.0/zehen.py"]
        (base / "installed.json").write_text(json.dumps({"version": "v8.0.0", "skip": "v9.1.0"}))
        assert z.self_update(web.__getitem__, pip=lambda r: True) is None  # the one that failed here isn't tried again
    finally:
        z.BASE, z.INSTALLED, z.load_config = keep


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            print("ok  ", name[5:].replace("_", " "), "|", f() or "")

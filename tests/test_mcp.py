"""An AI app using ZEHEN over MCP: the real app side on a throwaway pipe, and both bridges (zehen-mcp.exe and the Python
one) driven as Claude drives them. Nothing is clicked or typed; the commands run are harmless ones."""
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from fake_desktop import ROOT, TMP, z

EXE = ROOT / "native/target/release/zehen-mcp.exe"
USER = "t" + uuid.uuid4().hex[:8]
HOME = TMP / "home"
(HOME / ".zehen").mkdir(parents=True)
(HOME / "app").mkdir()
(HOME / "app/zehen.py").write_text(f'VERSION = "{z.VERSION}"\n')
z.MCP_PIPE, z.MCP_KEY, z.MCP_HOLD_S = "\\\\.\\pipe\\zehen-mcp-" + USER, HOME / ".zehen/mcp.key", 3.0
app = z.Tracker(None, {}, start=False)
app.running = True
threading.Thread(target=app._mcp_serve, daemon=True).start()
PYTHON = "import sys; sys.argv = ['x']; import zehen as z; z.zehen_start = lambda: False; z.zehen_running = lambda: False\nz.mcp_bridge()"


class Bridge:
    """A bridge as an AI app runs it."""

    def __init__(self, native=True, name="claude-ai"):
        env = {**os.environ, "USERPROFILE": str(HOME), "USERNAME": USER, "PYTHONPATH": str(ROOT)}
        cmd = ([str(EXE), "--dir", str(HOME / "app"), "--python", str(HOME / "no-python.exe"), "--pipe", z.MCP_PIPE] if native
               else [sys.executable, "-c", PYTHON])
        self.p = subprocess.Popen(cmd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.got, self.n, self.cv = {}, 0, threading.Condition()
        threading.Thread(target=self._read, daemon=True).start()
        self.wait(self.ask("initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name": name}, "capabilities": {}}))
        self.post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _read(self):
        for line in self.p.stdout:
            m = json.loads(line)
            with self.cv:
                self.got.setdefault(m.get("id"), (time.monotonic(), m))
                self.cv.notify_all()

    def post(self, m):
        self.p.stdin.write(json.dumps(m).encode() + b"\n")
        self.p.stdin.flush()

    def ask(self, method, params=None):
        self.n += 1
        self.post({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}})
        return self.n

    def wait(self, i, t=30):
        with self.cv:
            assert self.cv.wait_for(lambda: i in self.got, t), f"no reply to {i}"
            return self.got[i][1]

    def start(self, tool, **args):
        return self.ask("tools/call", {"name": tool, "arguments": args})

    def call(self, tool, t=30, **args):
        r = self.wait(self.start(tool, **args), t)["result"]
        return r["content"][0].get("text", ""), r["isError"]

    def cancel(self, i):
        self.post({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": i}})


def each_bridge(f):
    def both():
        out = []
        for native in (True, False):
            b = Bridge(native)
            try:
                out.append(f"{'exe' if native else 'python'}: {f(b) or 'ok'}")
            finally:
                b.p.kill()
                app.stop_now.clear()
                app.mcp_stop_at, app.mcp_untold = -99.0, False
                time.sleep(0.3)
        return ", ".join(out)
    both.__name__ = f.__name__
    return both


@each_bridge
def test_tools_and_results(b):
    assert {t["name"] for t in b.wait(b.ask("tools/list"))["result"]["tools"]} >= {"do_steps", "job", "ask_user", "build_3d"}
    t = time.monotonic()
    out, bad = b.call("run_powershell", command="1..400 | % { \"line $_\" }; Write-Error 'REAL ERROR HERE'; exit 3")
    assert not bad and "line 1\n" in out and "REAL ERROR HERE" in out and "exit code 3" in out, out[-300:]
    out, _ = b.call("run_powershell", command="1..4000 | % { \"line number $_\" }; 'THE END'")
    assert "characters left out" in out and out.startswith("line number 1\n") and out.endswith("THE END") and len(out) < 12200
    z.clipboard_text = lambda: "a\tb\n" * 300
    out, _ = b.call("clipboard", action="read")
    assert out.count("\n") > 290  # all of it, its lines kept, not 97 characters
    return f"{time.monotonic() - t:.1f} s"


@each_bridge
def test_a_command_that_starts_a_server_cannot_hold_her(b):
    py = sys.executable.replace("\\", "/")
    t = time.monotonic()
    out, bad = b.call("run_powershell", command=f'"before"; & "{py}" -c "import time; time.sleep(40)"', timeout=5, t=20)
    while "job" in out and "Still working" in out:  # it outlived one call: waited for by its number
        out, bad = b.call("job", id=out.split("job ")[1].split(" ")[0])
    s = time.monotonic() - t
    assert bad and "timed out after 5s" in out and "before" in out and s < 9, (out, s)
    left = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
                           "Where-Object { $_.CommandLine -match 'time.sleep\\(40\\)' -and $_.CommandLine -notmatch 'Get-Cim' }).Count"],
                          capture_output=True, text=True).stdout.strip()
    assert left in ("", "0"), f"{left} left running"
    return f"{s:.1f} s"


@each_bridge
def test_long_calls_become_jobs(b):
    out, bad = b.call("run_powershell", command="Start-Sleep 7; 'finished'", timeout=60)
    assert not bad and "Still working" in out, out
    n = out.split("job ")[1].split(" ")[0]
    other = Bridge(name="cursor")  # a second AI app meanwhile: told at once, not left hanging
    try:
        said, no = other.call("open_url", url="https://example.com", t=8)
        assert no and "busy" in said and n in said, said
    finally:
        other.p.kill()
    for _ in range(5):
        out, bad = b.call("job", id=n)
        if "Still working" not in out:
            break
    assert out == "finished" and not bad, out
    assert b.call("job", id=n)[1]  # collected: gone
    out, _ = b.call("run_powershell", command="Start-Sleep 60; 'never'", timeout=60)
    out, bad = b.call("job", id=out.split("job ")[1].split(" ")[0], stop=True)
    assert bad and "(stopped)" in out, out


@each_bridge
def test_stop_in_the_ai_app_stops_her(b):
    mark = TMP / f"ran-{uuid.uuid4().hex[:6]}"
    first = b.start("run_powershell", command=f"Start-Sleep 2; Set-Content '{mark}' x", timeout=30)
    queued = b.start("run_powershell", command=f"Set-Content '{mark}2' x")
    time.sleep(0.7)
    t = time.monotonic()
    b.wait(b.ask("ping"), 2)  # answered while a call runs, so it isn't taken for dead
    ping = time.monotonic() - t
    b.cancel(first)
    b.cancel(queued)
    time.sleep(3)
    assert not mark.exists() and not Path(str(mark) + "2").exists() and first not in b.got and queued not in b.got
    assert b.call("run_powershell", command="'still here'") == ("still here", False)
    return f"ping {ping * 1000:.0f} ms"


@each_bridge
def test_esc_reaches_the_ai(b):
    i = b.start("run_powershell", command="'so far'; Start-Sleep 30", timeout=60)
    time.sleep(1.8)
    t = time.monotonic()
    app.escape()
    r = b.wait(i, 6)["result"]
    s = time.monotonic() - t
    assert r["isError"] and "user stopped ZEHEN" in r["content"][0]["text"] and "so far" in r["content"][0]["text"] and s < 2, r
    app.mcp_stop_at = -99.0
    # and when nothing was running: the next call hears it, however late it comes
    app.mcp = {"client": "Claude", "busy": False, "last": z.time.monotonic(), "t0": 0, "phase": "", "plan": False}
    app.escape()
    app.mcp_stop_at = -99.0  # long ago
    out, bad = b.call("run_powershell", command="'x'")
    assert bad and "user stopped ZEHEN" in out
    assert b.call("run_powershell", command="'x'") == ("x", False)
    return f"{s:.1f} s"


@each_bridge
def test_several_steps_in_one_call(b):
    did, real = [], app._do
    app._do = lambda kind, v, **k: (did.append((kind, v)), "no window like 'x'" if v == "x" else "opened Notepad" if kind == "open_app" else None)[1]
    try:
        out, bad = b.call("do_steps", steps=[{"tool": "open_app", "name": "Notepad"}, {"tool": "type_text", "text": "hi"}, {"tool": "wait", "seconds": "1"}])
        assert not bad and "1. open_app: opened Notepad" in out and "In front now:" in out and len(did) == 3, out
        out, bad = b.call("do_steps", steps=[{"tool": "focus_window", "title": "x"}, {"tool": "type_text", "text": "secret"}])
        assert bad and "(1 more not done)" in out and did[-1][1] == "x", out  # nothing is typed after a step that failed
        out, bad = b.call("do_steps", steps=[{"tool": "run_powershell", "command": "Remove-Item C:\\Windows -Recurse"}])
        assert bad and len(did) == 4, out  # the same safety rules, one by one
        assert b.call("do_steps", steps=[{"tool": "ask_user", "question": "?"}])[1] and b.call("do_steps", steps=[{"tool": "open_app"}])[1]
    finally:
        app._do = real


def test_the_python_bridge_opens_her_again():
    """You close ZEHEN in the middle of a session: the next call opens her again, never a second one you can't see."""
    code = ("import sys; sys.argv = ['x']; import zehen as z, time\nt = [0.0]\nz.time = type('T', (), {'monotonic': lambda: t[0], 'sleep': time.sleep})\n"
            "n = []\nz.zehen_start = lambda: n.append(1) or True\nz.zehen_running = lambda: True\n"
            "def via(name, args, client, wait=0.0, tick=None, stopped=None):\n    t[0] += 61\n    return None if len(n) < 2 or wait == 0 else {'content': [{'type': 'text', 'text': f'opened {len(n)}'}], 'isError': False}\n"
            "z.mcp_via_app = via\nz.mcp_bridge()")
    p = subprocess.run([sys.executable, "-c", code], input=b"\n".join(json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {
        "name": "app_guide", "arguments": {}}}).encode() for i in (1, 2)) + b"\n", capture_output=True, env={**os.environ, "PYTHONPATH": str(ROOT)}, timeout=60)
    a, b = (json.loads(x)["result"] for x in p.stdout.splitlines())
    assert a["isError"] and "isn't answering" in a["content"][0]["text"] and b["content"][0]["text"] == "opened 2", p.stdout


def test_connect():
    home = TMP / "connect"
    for d in (".gemini/config", ".gemini/antigravity", "app/Claude", "app/Code/User"):
        (home / d).mkdir(parents=True)
    (home / "app/Code/User/mcp.json").write_text('{\n  // mine\n  "servers": {}\n}')
    (home / ".gemini/antigravity/mcp_config.json").write_text(json.dumps({"mcpServers": {"zehen": {"command": "x"}, "other": {}}}))
    env = {k: os.environ.get(k) for k in ("USERPROFILE", "APPDATA", "LOCALAPPDATA")}
    os.environ.update(USERPROFILE=str(home), APPDATA=str(home / "app"), LOCALAPPDATA=str(home / "local"))
    which, z.shutil.which = z.shutil.which, lambda n: None
    try:
        assert "Antigravity" not in z.mcp_linked()  # linked only where the new one doesn't look: not linked
        apps, notes = z.mcp_connect()
        assert apps == ["Claude", "Antigravity"] and any(n.startswith("VS Code: left as it was") for n in notes), (apps, notes)
        assert "zehen" in json.loads((home / ".gemini/config/mcp_config.json").read_text())["mcpServers"]
        assert "Antigravity" in z.mcp_linked() and "// mine" in (home / "app/Code/User/mcp.json").read_text()
    finally:
        z.shutil.which = which
        os.environ.update({k: v for k, v in env.items() if v})
    env = {"USERPROFILE": str(HOME), "USERNAME": USER}
    good = {"command": str(EXE), "args": ["--dir", str(HOME / "app"), "--python", "none.exe", "--pipe", z.MCP_PIPE], "env": env}
    assert z.mcp_prove(good) == ""
    assert "won't start" in z.mcp_prove({"command": str(TMP / "gone.exe")}) and z.mcp_prove({"command": sys.executable, "args": ["-c", "pass"]}, 5)


if __name__ == "__main__":
    only = [a for a in os.environ.get("ONLY", "").split(",") if a]
    for name, f in list(globals().items()):
        if name.startswith("test_") and (not only or any(o in name for o in only)):
            print("ok  ", name[5:].replace("_", " "), "|", f() or "", flush=True)
    os._exit(0)

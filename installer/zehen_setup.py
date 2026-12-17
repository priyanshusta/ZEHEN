"""ZEHEN-Setup.exe: one double-click installs ZEHEN for this Windows user (no admin).

It finds Python 3.10-3.13 (or installs Python 3.13 just for you), downloads the latest ZEHEN release, installs
its libraries, adds Start menu and desktop shortcuts with ZEHEN's icon, registers an uninstaller in Windows
Settings > Apps, and opens ZEHEN. Each step checks first and skips what is already right, so running it again
is quick. ZEHEN updates itself after that.

Build: python -m PyInstaller --onefile --windowed --name ZEHEN-Setup --icon zehen.ico
       --add-data "installer/buddy.png;." --add-data "zehen.ico;." installer/zehen_setup.py
"""
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
import winreg
from pathlib import Path
from tkinter import ttk

REPO = "priyanshusta/ZEHEN"
APP_FILES = ("zehen.py", "requirements.txt", "hand_landmarker.task", "zehen.ico", "ZEHEN.bat")  # same as zehen.py
PY_VER = "3.13.17"  # the newest 3.13 with a Windows installer on python.org (checked December 2026)
HOME = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ZEHEN"
START_MENU = Path(os.environ.get("APPDATA", Path.home())) / "Microsoft/Windows/Start Menu/Programs"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ZEHEN"
NO_WINDOW = 0x08000000
STEPS = ("Python", "ZEHEN files", "Libraries", "Shortcuts", "Settings › Apps entry")
BG, PANEL, TEXT, SUB, CYAN, GREEN, RED = "#03070a", "#08121a", "#cfeff4", "#6f9aa3", "#00e5ff", "#3dff9a", "#ff6b6b"


def bundled(name):
    return Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / name


def get(url, on_bytes=None):
    """The file at url; on_bytes(done, total) is told as it arrives, so big downloads show their progress."""
    req = urllib.request.Request(url, headers={"User-Agent": "ZEHEN-Setup"})
    with urllib.request.urlopen(req, timeout=120) as r:
        if not on_bytes:
            return r.read()
        total, buf, told = int(r.headers.get("Content-Length") or 0), bytearray(), 0.0
        while chunk := r.read(1 << 18):
            buf += chunk
            if time.monotonic() - told >= 0.04:  # the window redraws ~25x a second, not once per chunk
                told = time.monotonic()
                on_bytes(len(buf), total)
        on_bytes(len(buf), total)
        return bytes(buf)


def mb(done, total):
    return f"{done / 1e6:.1f} of {total / 1e6:.1f} MB" if total else f"{done / 1e6:.1f} MB"


def latest_tag():
    """The newest release's tag; 'main' while the project has no releases yet."""
    try:
        return json.loads(get(f"https://api.github.com/repos/{REPO}/releases/latest"))["tag_name"]
    except Exception:
        return "main"


def python_ok(exe):
    """Its version ('3.13.7') when exe is a Python 3.10-3.13 with tkinter (what ZEHEN's libraries support), else ''."""
    try:
        out = subprocess.run([str(exe), "-c", "import sys, tkinter; print(*sys.version_info[:3], sep='.')"],
                             capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW).stdout.strip()
        return out if out.startswith(("3.10.", "3.11.", "3.12.", "3.13.")) else ""
    except OSError:
        return ""


def blob_sha(data):
    """The id git gives a file's contents: equal ids, identical files."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def release_shas(tag):
    """{file: git id} for every file in the release, or {} if GitHub won't say (then everything is downloaded)."""
    try:
        tree = json.loads(get(f"https://api.github.com/repos/{REPO}/git/trees/{tag}"))["tree"]
        return {t["path"]: t["sha"] for t in tree if t["type"] == "blob"}
    except Exception:
        return {}


def local_match(name, want_sha):
    """A copy of this exact file already on this PC (bundled in the exe, next to it, or in ~/.zehen): no download."""
    if not want_sha:
        return None
    for p in (bundled(name), Path(sys.executable).resolve().parent / name, Path.cwd() / name,
              Path.home() / ".zehen" / name):
        try:
            if p.is_file() and blob_sha(data := p.read_bytes()) == want_sha:
                return data
        except OSError:
            continue
    return None


def stale_files(shas):
    """The app files that are missing here or differ from the release."""
    return [f for f in APP_FILES
            if not (HOME / f).exists() or not shas.get(f) or blob_sha((HOME / f).read_bytes()) != shas[f]]


CHECK_LIBS = """import re, sys, importlib.metadata as m
def ver(s):
    return tuple(int(x) for x in re.findall(r"\\d+", s)[:4])
for ln in sys.stdin.read().splitlines():
    name, _, want = ln.split("#")[0].strip().partition("==")
    name = name.strip()
    if name:
        try:
            ok = not want or ver(m.version(name)) >= ver(want)  # a newer one already here is fine
        except m.PackageNotFoundError:
            ok = False
        ok or print(name)
"""


def missing_libs(py, requirements):
    """The requirements this Python doesn't have at the pinned version or newer ('?' if it can't tell)."""
    try:
        r = subprocess.run([str(py), "-c", CHECK_LIBS], input=requirements, capture_output=True, text=True,
                           timeout=60, creationflags=NO_WINDOW)
        return r.stdout.split() if r.returncode == 0 else ["?"]
    except (OSError, subprocess.TimeoutExpired):
        return ["?"]


def find_python():
    roots = [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Python", Path(os.environ.get("ProgramFiles", "")),
             Path(os.environ.get("ProgramFiles(x86)", ""))]
    found = sorted((p / "python.exe" for r in roots if r.is_dir() for p in r.glob("Python3*")), reverse=True)
    on_path = shutil.which("python")
    if on_path and "WindowsApps" not in on_path:  # not the stub that only opens the Microsoft Store
        found.append(Path(on_path))
    return next(((p, v) for p in found if p.exists() and (v := python_ok(p))), (None, ""))


def install_python(note, progress=lambda v: None):
    exe = Path(tempfile.gettempdir()) / f"python-{PY_VER}-amd64.exe"
    exe.write_bytes(get(f"https://www.python.org/ftp/python/{PY_VER}/python-{PY_VER}-amd64.exe",
                        lambda d, t: (note(f"Downloading Python {PY_VER} · {mb(d, t)}"), t and progress(0.08 * d / t))))
    note(f"Installing Python {PY_VER} just for you…")
    subprocess.run([str(exe), "/quiet", "InstallAllUsers=0", "PrependPath=0", "Include_launcher=0", "Include_test=0",
                    "Include_doc=0", "Shortcuts=0"], check=True)
    exe.unlink(missing_ok=True)
    py = Path(os.environ["LOCALAPPDATA"]) / f"Programs/Python/Python{''.join(PY_VER.split('.')[:2])}/python.exe"
    if not python_ok(py):
        raise RuntimeError("Python didn't install. Install it from python.org, then run this setup again.")
    return py


def stop_running_zehen():
    """An open ZEHEN holds its libraries; close it so they can be updated."""
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' or Name='python.exe'\" | "
                    "Where-Object { $_.CommandLine -like ('*' + $env:ZHOME + '*') } | "  # only the installed copy
                    "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
                   env={**os.environ, "ZHOME": str(HOME / "zehen.py")}, creationflags=NO_WINDOW)


def shortcut(lnk, target, args, icon):
    ps = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK); $s.TargetPath = $env:TGT; "
          "$s.Arguments = $env:ARGS; $s.WorkingDirectory = $env:WD; $s.IconLocation = $env:ICO; "
          "$s.Description = 'ZEHEN: voice and hand-gesture assistant'; $s.Save()")
    env = {**os.environ, "LNK": str(lnk), "TGT": str(target), "ARGS": args, "WD": str(HOME), "ICO": str(icon)}
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env, check=True, creationflags=NO_WINDOW)


def desktop():
    try:  # the real Desktop folder, also when OneDrive moved it
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            return Path(os.path.expandvars(winreg.QueryValueEx(k, "Desktop")[0]))
    except OSError:
        return Path.home() / "Desktop"


def install(note, progress, want_desktop=True, step=lambda i, state, text: None):
    """Everything, in order, each step checking first and skipping what is already right.
    note(text) shows a line; progress(0..1) moves the bar; step(i, state, text) ticks the checklist
    (state: 'work', 'done' or 'skip')."""
    HOME.mkdir(parents=True, exist_ok=True)
    step(0, "work", "looking…")
    py, ver = find_python()
    if py:
        step(0, "skip", f"{ver} already here · skipped")
    else:
        py = install_python(note, progress)
        step(0, "done", f"{PY_VER} installed")
    progress(0.12)

    step(1, "work", "checking…")
    note("Checking for the newest ZEHEN…")
    tag = latest_tag()
    shas = release_shas(tag)
    stale = stale_files(shas)
    new = {f: d for f in stale if (d := local_match(f, shas.get(f, ""))) is not None}  # already on this PC
    remote = [f for f in stale if f not in new]
    if remote:  # all at once, not one after another
        from concurrent.futures import ThreadPoolExecutor
        lock, got = threading.Lock(), {f: (0, 0) for f in remote}

        def on_bytes(f, d, t):
            with lock:
                got[f] = (d, t)
                done = sum(v[0] for v in got.values())
                total = sum(v[1] for v in got.values())
            note(f"Downloading {len(remote)} file{'s' * (len(remote) > 1)} · {mb(done, total)}")
            progress(0.12 + 0.13 * (done / total if total else 0))

        with ThreadPoolExecutor(max_workers=5) as ex:
            futs = {f: ex.submit(get, f"https://raw.githubusercontent.com/{REPO}/{tag}/{f}",
                                 lambda d, t, f=f: on_bytes(f, d, t)) for f in remote}
            for f, fut in futs.items():
                new[f] = fut.result()
    progress(0.25)

    step(2, "work", "checking…")
    note("Checking ZEHEN's libraries…")
    req = new.get("requirements.txt") or (HOME / "requirements.txt").read_bytes()
    missing = missing_libs(py, req.decode())
    if new or missing:  # an open ZEHEN holds its files and libraries
        stop_running_zehen()
    for f, data in new.items():
        (HOME / f).write_bytes(data)
    step(1, "done" if new else "skip", f"{len(new)} of {len(APP_FILES)} updated to {tag}" if new
         else f"{tag} already here · skipped")
    if missing:
        step(2, "work", f"installing {len(missing)}…" if missing != ["?"] else "installing…")
        note("Installing ZEHEN's libraries (a few minutes the first time)…")
        want = {m_.lower().replace("_", "-") for m_ in missing}
        specs = [ln.split("#")[0].strip() for ln in req.decode().splitlines()
                 if ln.split("#")[0].strip() and re.split(r"[=<>!~\[; ]", ln.split("#")[0].strip())[0].lower()
                 .replace("_", "-") in want]
        args = specs if (missing != ["?"] and specs) else ["-r", str(HOME / "requirements.txt")]  # only what's missing
        uv = shutil.which("uv")
        if not (uv and subprocess.run([uv, "pip", "install", "--python", str(py), *args], capture_output=True,
                                      creationflags=NO_WINDOW).returncode == 0):  # uv: seconds; else pip
            pip = subprocess.Popen([str(py), "-m", "pip", "install", "--disable-pip-version-check", "--prefer-binary",
                                    "--no-compile", *args],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=NO_WINDOW)
            done, total = 0, max(1, len(missing) if missing != ["?"] else 16)
            for line in pip.stdout:
                if m := re.match(r"(Collecting|Requirement already satisfied:|Downloading|Installing collected packages)\s*(\S*)", line):
                    done += m.group(1) in ("Collecting", "Requirement already satisfied:")
                    progress(0.25 + 0.6 * min(1.0, done / (total * 3)))  # dependencies pull in about three times as many
                    note(f"{m.group(1).rstrip(':')} {m.group(2)}"[:70])
            if pip.wait():
                raise RuntimeError("Some libraries didn't install. Check your internet connection and run this setup again.")
        step(2, "done", f"{len(missing)} installed" if missing != ["?"] else "installed")
    else:
        count = sum(1 for ln in req.decode().splitlines() if ln.split("#")[0].strip())
        step(2, "skip", f"all {count} already here · skipped")
    progress(0.88)

    step(3, "work", "adding…")
    note("Adding shortcuts…")
    pyw, icon = Path(py).with_name("pythonw.exe"), HOME / "zehen.ico"
    shortcut(START_MENU / "ZEHEN.lnk", pyw, f'"{HOME / "zehen.py"}"', icon)
    blocked = False
    if want_desktop:
        try:
            shortcut(desktop() / "ZEHEN.lnk", pyw, f'"{HOME / "zehen.py"}"', icon)
        except subprocess.CalledProcessError:  # e.g. Windows' ransomware protection guards a OneDrive Desktop
            blocked = True
    step(3, "done", "Start menu" + (" and desktop" if want_desktop and not blocked else
                                    " (Windows blocked the desktop one)" if blocked else ""))
    step(4, "work", "adding…")
    me = HOME / "ZEHEN-Setup.exe"
    if getattr(sys, "frozen", False) and Path(sys.executable).resolve() != me.resolve():
        shutil.copy2(sys.executable, me)  # kept for Uninstall and Repair
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        for name, value in (("DisplayName", "ZEHEN"), ("DisplayVersion", tag.lstrip("v")), ("Publisher", "ZEHEN (open source)"),
                            ("DisplayIcon", str(icon)), ("InstallLocation", str(HOME)), ("URLInfoAbout", f"https://github.com/{REPO}"),
                            ("UninstallString", f'"{me}" --uninstall')):
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
    (HOME / "installed.json").write_text(json.dumps({"version": tag, "python": str(py)}))
    step(4, "done", f"ZEHEN {tag.lstrip('v')}, with an uninstaller")
    progress(1.0)
    return pyw, blocked


def uninstall(remove_data):
    stop_running_zehen()
    for lnk in (START_MENU / "ZEHEN.lnk", desktop() / "ZEHEN.lnk"):
        lnk.unlink(missing_ok=True)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except OSError:
        pass
    if remove_data:  # downloaded voices, models and settings
        shutil.rmtree(Path.home() / ".zehen", ignore_errors=True)
        (Path.home() / ".zehen.json").unlink(missing_ok=True)
    # this exe lives in HOME and is running: a short-lived cmd removes the folder once we've exited
    subprocess.Popen(f'cmd /c timeout /t 2 /nobreak >nul & rmdir /s /q "{HOME}"', creationflags=NO_WINDOW)


# what plays in the window while it installs: real things ZEHEN does, said the way you'd say them
SHOWCASE = (
    ("Hey Zehen, add these invoices to the tracker", "Fills the sheet in Excel, row by row"),
    ("Hey Zehen, play lo-fi beats on YouTube", "Finds it, skips the ad, plays it"),
    ("Hey Zehen, summarise this page", "Reads your screen and answers out loud"),
    ("Hey Zehen, ask Claude to draw a rocket", "Your Claude plan thinks, ZEHEN draws it"),
    ("Zehen, kal ka weather batao", "English, Hindi and Hinglish"),
    ("Scroll down. Zoom in. Go back.", "Instant, offline, no AI needed"),
    ("Pinch your fingers in the air", "Webcam mouse: the camera never leaves your PC"),
)
W, H = 470, 150


def round_rect(c, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r,
           x0, y0 + r, x0, y0]
    return c.create_polygon(pts, smooth=True, **kw)


class App:
    def __init__(self, uninstalling):
        self.root = r = tk.Tk()
        r.title("Uninstall ZEHEN" if uninstalling else "Install ZEHEN")
        r.configure(bg=BG, padx=28, pady=24)
        r.resizable(False, False)
        try:
            r.iconbitmap(default=str(bundled("zehen.ico")))
        except tk.TclError:
            pass
        top = tk.Frame(r, bg=BG)
        top.pack(fill="x")
        try:
            self.logo = tk.PhotoImage(file=str(bundled("buddy.png")))
            tk.Label(top, image=self.logo, bg=BG).pack(side="left", padx=(0, 14))
        except tk.TclError:
            pass
        words = tk.Frame(top, bg=BG)
        words.pack(side="left")
        tk.Label(words, text="ZEHEN", bg=BG, fg=CYAN, font=("Segoe UI", 22, "bold")).pack(anchor="w")
        tk.Label(words, text="Your voice and hand-gesture assistant for Windows. Free and open source.",
                 bg=BG, fg=SUB, font=("Segoe UI", 10)).pack(anchor="w")
        self.stage = None
        if not uninstalling:
            self.stage = tk.Canvas(r, width=W, height=H, bg=BG, highlightthickness=0)
            self.stage.pack(fill="x", pady=(20, 4))
        line = tk.Frame(r, bg=BG)
        line.pack(fill="x", pady=(14, 6))
        self.spin = tk.Canvas(line, width=16, height=16, bg=BG, highlightthickness=0)
        self.arc = self.spin.create_arc(2, 2, 14, 14, start=90, extent=0, style="arc", outline=CYAN, width=2)
        self.spin.pack(side="left", padx=(0, 8))
        self.status = tk.Label(line, bg=BG, fg=TEXT, font=("Segoe UI", 10), anchor="w", justify="left",
                               text=("Removes ZEHEN, its shortcuts and its entry in Settings > Apps." if uninstalling else
                                     "No admin needed. Takes a few minutes the first time."))
        self.status.pack(side="left", fill="x", expand=True)
        self.pct = tk.Label(line, text="", bg=BG, fg=CYAN, font=("Segoe UI", 11, "bold"))
        self.pct.pack(side="right")
        style = ttk.Style(r)
        style.theme_use("clam")
        style.configure("Z.Horizontal.TProgressbar", troughcolor=PANEL, background=CYAN, bordercolor=PANEL,
                        lightcolor=CYAN, darkcolor=CYAN, thickness=6)
        self.bar = ttk.Progressbar(r, style="Z.Horizontal.TProgressbar", length=W, maximum=1.0)
        self.bar.pack(fill="x")
        self.sub = tk.Label(r, text=f"Installs to {HOME}" if not uninstalling else "", bg=BG, fg=SUB,
                            font=("Segoe UI", 9), anchor="w")
        self.sub.pack(fill="x", pady=(6, 0))
        self.opt = tk.IntVar(value=0 if uninstalling else 1)
        tk.Checkbutton(r, text="Also delete downloaded voices, models and settings" if uninstalling else
                       "Add a desktop shortcut", variable=self.opt, bg=BG, fg=SUB, selectcolor=BG, activebackground=BG,
                       activeforeground=TEXT, font=("Segoe UI", 10)).pack(anchor="w", pady=(10, 0))
        row = tk.Frame(r, bg=BG)
        row.pack(fill="x", pady=(16, 0))
        self.go = tk.Button(row, text="Uninstall" if uninstalling else "Install", bg=CYAN, fg=BG, relief="flat",
                            activebackground=GREEN, font=("Segoe UI", 11, "bold"), padx=26, pady=6, cursor="hand2",
                            command=self.run_uninstall if uninstalling else self.run_install)
        self.go.pack(side="right")
        tk.Button(row, text="Close", bg=PANEL, fg=SUB, relief="flat", font=("Segoe UI", 10), padx=16, pady=6,
                  command=r.destroy).pack(side="right", padx=8)
        self.target = self.shown = 0.0
        self.busy, self.started, self.t, self.step_text = False, 0.0, 0, ""
        r.update_idletasks()
        r.geometry(f"+{(r.winfo_screenwidth() - r.winfo_width()) // 2}+{(r.winfo_screenheight() - r.winfo_height()) // 3}")
        self.tick()

    # ---- the live parts, redrawn 30 times a second ----
    def tick(self):
        self.t += 1
        if self.busy:  # the ring spins and the bar glides; within a long step it keeps creeping, so it never sits still
            self.spin.itemconfig(self.arc, start=90 - self.t * 12 % 360, extent=-100)
            nxt = next((c for c in (0.12, 0.25, 0.88, 1.0) if c > self.target + 1e-6), 1.0)
            self.target += (nxt - 0.015 - self.target) * 0.0025 if self.target < nxt - 0.015 else 0
            self.shown += (self.target - self.shown) * 0.12
            self.bar.config(value=self.shown)
            self.pct.config(text=f"{int(self.shown * 100)}%")
            secs = int(time.time() - self.started)
            self.sub.config(text=f"{self.step_text}  ·  {secs // 60}:{secs % 60:02d}")
        if self.stage:
            self.draw_stage()
        self.root.after(33, self.tick)

    def draw_stage(self):
        c, t, w = self.stage, self.t, max(W, self.stage.winfo_width())
        c.delete("all")
        say, does = SHOWCASE[(t // 150) % len(SHOWCASE)]
        k = t % 150  # 5 s per example: type it, show what happens, hold, fade
        round_rect(c, 2, 2, w - 2, H - 2, 18, fill=PANEL, outline="#123040")
        round_rect(c, 20, 18, 190, 52, 16, fill="#050b10", outline="#1d4a57")  # ZEHEN's pill
        heard = k < 92
        for b in range(6):
            amp = (0.35 + 0.65 * abs(math.sin(t * 0.21 + b * 1.3))) if heard else 0.25
            h = 4 + 18 * amp
            c.create_line(38 + b * 7, 35 - h / 2, 38 + b * 7, 35 + h / 2, fill=GREEN if heard else SUB, width=3,
                          capstyle="round")
        c.create_text(92, 35, text="HEARING" if heard else "DONE", anchor="w", fill=GREEN if heard else CYAN,
                      font=("Consolas", 11, "bold"))
        n = min(len(say), max(0, (k - 6) * len(say) // 60))
        caret = "|" if k < 70 and (t // 8) % 2 == 0 else ""
        c.create_text(22, 82, text=f"“{say[:n]}{caret}”", anchor="w", fill=TEXT, font=("Segoe UI", 13), width=w - 44)
        if k >= 78:
            fade = min(1.0, (k - 78) / 10) * (1.0 if k < 140 else max(0.0, (150 - k) / 10))
            col = "#%02x%02x%02x" % tuple(int(int(a, 16) * fade + int(b, 16) * (1 - fade)) for a, b in
                                          zip(("3d", "ff", "9a"), ("08", "12", "1a")))
            c.create_text(22, 122, text=f"✓  {does}", anchor="w", fill=col, font=("Segoe UI", 11, "bold"))

    # ---- what install() reports, shown on the UI thread ----
    def note(self, text, col=TEXT):
        self.root.after(0, lambda: self.status.config(text=text, fg=col))

    def step(self, i, state, text):
        if state == "work":
            self.step_text = f"Step {i + 1} of {len(STEPS)} · {STEPS[i]}"

    def progress(self, v):
        self.target = max(self.target, v)

    def run_install(self):
        self.go.config(state="disabled", text="Installing…")
        self.busy, self.started = True, time.time()

        def work():
            try:
                pyw, blocked = install(self.note, self.progress, bool(self.opt.get()), self.step)
            except Exception as e:
                self.busy = False
                self.note(f"Install stopped: {e}", RED)
                self.root.after(0, lambda: self.go.config(state="normal", text="Try again"))
                return
            self.root.after(600, self.finish)
            self.note("ZEHEN is installed. Say \"Hey Zehen\" and tell her what to do." +
                      ("\nWindows' ransomware protection keeps apps off your Desktop folder, so ZEHEN is in your Start"
                       " menu. That folder is open now: drag ZEHEN onto your desktop if you want an icon there."
                       if blocked else ""), GREEN)
            if blocked:  # Explorer is trusted by that protection: your own drag works where ours was refused
                subprocess.Popen(f'explorer /select,"{START_MENU / "ZEHEN.lnk"}"')

            def open_it():
                subprocess.Popen([str(pyw), str(HOME / "zehen.py")], cwd=str(HOME))
                self.root.destroy()
            self.root.after(0, lambda: self.go.config(state="normal", text="Open ZEHEN", command=open_it))
        threading.Thread(target=work, daemon=True).start()

    def finish(self):
        self.busy = False
        self.bar.config(value=1.0)
        self.pct.config(text="100%", fg=GREEN)
        self.spin.delete("all")
        self.spin.create_line(3, 8, 7, 12, 14, 4, fill=GREEN, width=2, capstyle="round", joinstyle="round")
        self.status.config(wraplength=self.bar.winfo_width() - 80)
        secs = int(time.time() - self.started)
        self.sub.config(text=f"Done in {secs // 60}:{secs % 60:02d}")

    def run_uninstall(self):
        uninstall(bool(self.opt.get()))
        self.note("ZEHEN is removed. Thanks for trying her.", GREEN)
        self.go.config(state="disabled")
        self.root.after(2500, self.root.destroy)


if __name__ == "__main__":
    App("--uninstall" in sys.argv).root.mainloop()

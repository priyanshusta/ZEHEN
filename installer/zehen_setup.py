"""ZEHEN-Setup.exe: one double-click installs ZEHEN for this Windows user (no admin).

It finds Python 3.10-3.13 (or installs Python 3.13 just for you), downloads the latest ZEHEN release, installs
its libraries, adds Start menu and desktop shortcuts with ZEHEN's icon, registers an uninstaller in Windows
Settings > Apps, and opens ZEHEN. Each step checks first and skips what is already right, so running it again
is quick. ZEHEN updates itself after that.

Build: python -m PyInstaller --onefile --windowed --name ZEHEN-Setup --icon zehen.ico
       --add-data "installer/buddy.png;." --add-data "installer/mascot.png;." --add-data "installer/mascot_click.png;."
       --add-data "installer/mascot_blink.png;." --add-data "zehen.ico;." installer/zehen_setup.py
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

REPO = "priyanshusta/ZEHEN"
APP_FILES = ("zehen.py", "requirements.txt", "hand_landmarker.task", "zehen.ico", "ZEHEN.bat")  # same as zehen.py
PY_VER = "3.13.17"  # the newest 3.13 with a Windows installer on python.org (checked December 2026)
HOME = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ZEHEN"
START_MENU = Path(os.environ.get("APPDATA", Path.home())) / "Microsoft/Windows/Start Menu/Programs"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ZEHEN"
NO_WINDOW = 0x08000000
STEPS = ("Python", "ZEHEN files", "Libraries", "Shortcuts", "Settings › Apps entry")
# light, like the site's film: warm paper, white cards, ink text, and ZEHEN's cyan-to-violet
BG, CARD, LINE, TEXT, SUB = "#f7f5f1", "#ffffff", "#e8e3da", "#0d0e12", "#6b6f78"
CYAN, VIOLET, PINK, GREEN, RED = "#06b6d4", "#7c3aed", "#ec4899", "#16a34a", "#dc2626"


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


# what plays in the window while it installs: ZEHEN's buddy doing real things ZEHEN does, said the way you'd say them
SHOWCASE = (
    ("sheet", "Invoices.xlsx", "Hey Zehen, add these invoices to the tracker", "Fills the sheet in Excel, row by row"),
    ("music", "YouTube", "Hey Zehen, play lo-fi beats on YouTube", "Finds it, skips the ad, plays it"),
    ("read", "Article", "Hey Zehen, summarise this page", "Reads your screen, answers out loud"),
    ("draw", "Paint", "Hey Zehen, ask Claude to draw a rocket", "Claude plans it, ZEHEN draws it"),
    ("weather", "Weather", "Zehen, kal ka weather batao", "English, Hindi and Hinglish"),
    ("scroll", "Browser", "Scroll down. Zoom in. Go back.", "Instant and offline, no AI needed"),
    ("pinch", "Camera", "Pinch your fingers in the air", "Webcam mouse; video stays on this PC"),
)
W, H = 470, 200
LOOP = 165  # frames per example (5.5 s at 30 fps)


def ease(x):
    x = max(0.0, min(1.0, x))
    return 4 * x * x * x if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def round_rect(c, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r,
           x0, y0 + r, x0, y0]
    return c.create_polygon(pts, smooth=True, **kw)


def mix(a, b, t):
    """The colour t of the way from a to b ('#rrggbb')."""
    t = max(0.0, min(1.0, t))
    return "#%02x%02x%02x" % tuple(round(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t) for i in (1, 3, 5))


def accent(t):
    """ZEHEN's gradient: cyan, through violet, to a touch of pink."""
    return mix(CYAN, VIOLET, t / 0.75) if t < 0.75 else mix(VIOLET, PINK, (t - 0.75) / 0.25 * 0.6)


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
        title = tk.Canvas(words, width=150, height=40, bg=BG, highlightthickness=0)  # the name, cyan into violet
        x = 0
        for n, ch in enumerate("ZEHEN"):
            item = title.create_text(x, 20, text=ch, anchor="w", fill=accent(n / 4 * 0.75), font=("Segoe UI", 22, "bold"))
            x = title.bbox(item)[2] + 1
        title.pack(anchor="w")
        tk.Label(words, text="Your voice and hand-gesture assistant for Windows. Free and open source.",
                 bg=BG, fg=SUB, font=("Segoe UI", 10)).pack(anchor="w")
        self.sprites = {}
        for name in ("mascot", "mascot_click", "mascot_blink"):  # the real buddy art, smooth at this size
            try:
                self.sprites[name] = tk.PhotoImage(file=str(bundled(name + ".png")))
            except tk.TclError:
                self.sprites = {}
                break
        self.stage = None
        if not uninstalling:
            self.stage = tk.Canvas(r, width=W, height=H, bg=BG, highlightthickness=0)
            self.stage.pack(fill="x", pady=(18, 4))
        line = tk.Frame(r, bg=BG)
        line.pack(fill="x", pady=(14, 8))
        self.spin = tk.Canvas(line, width=16, height=16, bg=BG, highlightthickness=0)
        self.arc = self.spin.create_arc(2, 2, 14, 14, start=90, extent=0, style="arc", outline=VIOLET, width=2)
        self.spin.pack(side="left", padx=(0, 8))
        self.status = tk.Label(line, bg=BG, fg=TEXT, font=("Segoe UI", 10), anchor="w", justify="left",
                               text=("Removes ZEHEN, its shortcuts and its entry in Settings > Apps." if uninstalling else
                                     "No admin needed. Takes a few minutes the first time."))
        self.status.pack(side="left", fill="x", expand=True)
        self.pct = tk.Label(line, text="", bg=BG, fg=VIOLET, font=("Segoe UI", 11, "bold"))
        self.pct.pack(side="right")
        self.bar = tk.Canvas(r, width=W, height=8, bg=BG, highlightthickness=0)  # drawn: a gradient fill
        self.bar.pack(fill="x")
        self.bar.bind("<Configure>", lambda e: self.draw_bar(1.0 if self.pct.cget("text") == "100%" else self.shown))
        self.sub = tk.Label(r, text=f"Installs to {HOME}" if not uninstalling else "", bg=BG, fg=SUB,
                            font=("Segoe UI", 9), anchor="w")
        self.sub.pack(fill="x", pady=(6, 0))
        self.opt = tk.IntVar(value=0 if uninstalling else 1)
        tk.Checkbutton(r, text="Also delete downloaded voices, models and settings" if uninstalling else
                       "Add a desktop shortcut", variable=self.opt, bg=BG, fg=SUB, selectcolor=CARD, activebackground=BG,
                       activeforeground=TEXT, font=("Segoe UI", 10)).pack(anchor="w", pady=(10, 0))
        row = tk.Frame(r, bg=BG)
        row.pack(fill="x", pady=(16, 0))
        self.go = tk.Button(row, text="Uninstall" if uninstalling else "Install", bg=VIOLET, fg="#ffffff", relief="flat",
                            activebackground="#6d28d9", activeforeground="#ffffff", disabledforeground="#e9ddff",
                            font=("Segoe UI", 11, "bold"), padx=26, pady=6, cursor="hand2",
                            command=self.run_uninstall if uninstalling else self.run_install)
        self.go.pack(side="right")
        tk.Button(row, text="Close", bg=CARD, fg=SUB, relief="flat", font=("Segoe UI", 10), padx=16, pady=6,
                  highlightthickness=1, highlightbackground=LINE, activebackground=BG,
                  command=r.destroy).pack(side="right", padx=8)
        for n, (rx, ry, anchor) in enumerate(((0, 0, "nw"), (1, 0, "ne"), (0, 1, "sw"), (1, 1, "se"))):
            corner = tk.Canvas(r, width=22, height=22, bg=BG, highlightthickness=0)  # ZEHEN's colours, corners only
            x, y = (19 if rx else 3), (19 if ry else 3)
            col = accent((0.0, 0.5, 0.75, 1.0)[n])
            corner.create_line(x, 3 if ry == 0 else 19, x, 11 if ry == 0 else 11, fill=col, width=3, capstyle="round")
            corner.create_line(3 if rx == 0 else 19, y, 11, y, fill=col, width=3, capstyle="round")
            corner.place(relx=rx, rely=ry, x=(18 if rx else -18), y=(14 if ry else -14), anchor=anchor)
        self.target = self.shown = 0.0
        self.busy, self.started, self.t, self.step_text = False, 0.0, 0, ""
        self.told, self.result, self.result_at = None, None, 0.0  # set by the install thread, shown by tick()
        r.update_idletasks()
        r.geometry(f"+{(r.winfo_screenwidth() - r.winfo_width()) // 2}+{(r.winfo_screenheight() - r.winfo_height()) // 3}")
        self.draw_bar(0.0)
        self.tick()

    # ---- the live parts, redrawn 30 times a second, all on the window's own thread ----
    def tick(self):
        self.t += 1
        if self.told:
            text, col = self.told
            self.told = None
            self.status.config(text=text, fg=col)
        if self.busy:  # the ring spins and the bar glides; within a long step it keeps creeping, so it never sits still
            self.spin.itemconfig(self.arc, start=90 - self.t * 12 % 360, extent=-100)
            nxt = next((c for c in (0.12, 0.25, 0.88, 1.0) if c > self.target + 1e-6), 1.0)
            self.target += (nxt - 0.015 - self.target) * 0.0025 if self.target < nxt - 0.015 else 0
            self.shown += (self.target - self.shown) * 0.12
            self.draw_bar(self.shown)
            self.pct.config(text=f"{int(self.shown * 100)}%")
            secs = int(time.time() - self.started)
            self.sub.config(text=f"{self.step_text}  ·  {secs // 60}:{secs % 60:02d}")
            if self.result and time.monotonic() - self.result_at > 0.5:  # let the bar reach the end first
                self.finish(*self.result)
        if self.stage:
            self.draw_stage()
        self.root.after(33, self.tick)

    def draw_bar(self, v):
        c = self.bar
        c.delete("all")
        w = max(W, c.winfo_width())
        round_rect(c, 0, 0, w, 8, 4, fill="#ece8e1", outline="")
        end = int(w * max(0.0, min(1.0, v)))
        if end > 4:
            for x in range(0, end, 6):  # cyan into violet into a little pink, along the whole width
                c.create_rectangle(x, 0, min(x + 6, end), 8, fill=accent(x / w), outline="")
            c.create_oval(end - 8, 0, end, 8, fill=accent(end / w), outline="")

    def draw_stage(self):
        c, t, w = self.stage, self.t, max(W, self.stage.winfo_width())
        c.delete("all")
        kind, app, say, does = SHOWCASE[(t // LOOP) % len(SHOWCASE)]
        k = t % LOOP  # listen, type it out, fly over, click, the app does it, result, rest
        round_rect(c, 2, 2, w - 2, H - 2, 18, fill=CARD, outline=LINE)
        for g in range(3):  # a soft colour wash drifting along the card's foot
            gx = w * (0.2 + 0.3 * g) + math.sin(t * 0.02 + g * 2) * 60
            c.create_oval(gx - 130, H - 30, gx + 130, H + 70, fill=mix(CARD, accent(g / 2), 0.07), outline="")
        round_rect(c, 2, 2, w - 2, H - 2, 18, fill="", outline=LINE)

        # the little app on the left
        x0, y0, x1, y1 = 18, 16, 300, H - 16
        round_rect(c, x0 + 3, y0 + 4, x1 + 3, y1 + 4, 12, fill=mix(CARD, TEXT, 0.05), outline="")  # its shadow
        round_rect(c, x0, y0, x1, y1, 12, fill="#fcfcfd", outline=LINE)
        c.create_line(x0 + 1, y0 + 24, x1 - 1, y0 + 24, fill=LINE)
        for n, col in enumerate(("#ff5f57", "#febc2e", "#28c840")):
            c.create_oval(x0 + 12 + n * 13, y0 + 8, x0 + 21 + n * 13, y0 + 17, fill=col, outline="")
        c.create_text((x0 + x1) / 2, y0 + 12, text=app, fill=SUB, font=("Segoe UI", 8, "bold"))
        work = ease((k - 78) / 60)  # 0 until the click, then the job runs
        tx, ty = getattr(self, "scene_" + kind)(c, x0 + 12, y0 + 34, x1 - 12, y1 - 10, work, t)

        # the buddy, like the site's cursor: its pointed tip (bx, by) is exactly where it clicks.
        # It listens beside the window, flies to the spot, clicks, then floats back.
        rx, ry = x1 - 4, y1 - 40
        go = ease((k - 40) / 30) - ease((k - 100) / 30)
        bx, by = rx + (tx - rx) * go, ry + (ty - ry) * go - math.sin(go * math.pi) * 18
        squish = 1 - 0.18 * max(0.0, 1 - abs(k - 74) / 5)
        if 72 <= k < 92:  # the click: a ring opening out from the tip
            r = (k - 72) * 2.2
            c.create_oval(tx - r, ty - r, tx + r, ty + r, outline=mix(CARD, VIOLET, 1 - (k - 72) / 20), width=2)
        by += math.sin(t * 0.16) * 2 * (1 - go)  # a gentle float while it waits
        cx, cy = bx + 21, by + 21  # the middle of its round body
        if k < 40:  # hearing you: little sound arcs beside it
            for a in range(3):
                rr = 14 + a * 6 + (t % 12) * 0.6
                c.create_arc(cx - rr, cy - rr, cx + rr, cy + rr, start=-35, extent=70, style="arc",
                             outline=mix(CARD, CYAN, 0.9 - a * 0.28), width=2)
        c.create_oval(cx - 15, cy + 19, cx + 17, cy + 25, fill=mix(CARD, TEXT, 0.07), outline="")  # its shadow
        if self.sprites:
            if squish < 0.95:
                c.create_image(bx - 6, by - 4, image=self.sprites["mascot_click"], anchor="nw")
            else:
                c.create_image(bx - 5, by - 5, anchor="nw", image=self.sprites["mascot_blink" if (t % 96) < 4 else "mascot"])
        else:
            look = (tx - bx, ty - by) if 30 <= k < 80 else (-1, -0.4)
            self.buddy(c, bx + 15, by + 15, 0.55, squish, look, blink=(t % 96) < 4)

        # what you said, and what she did
        right = 322
        heard = k < 78
        round_rect(c, right, 18, right + 150, 50, 15, fill=mix(CARD, CYAN if heard else VIOLET, 0.08),
                   outline=mix(CARD, CYAN if heard else VIOLET, 0.45))
        for b in range(6):
            amp = (0.35 + 0.65 * abs(math.sin(t * 0.21 + b * 1.3))) if heard else 0.22
            h = 4 + 16 * amp
            c.create_line(right + 16 + b * 7, 34 - h / 2, right + 16 + b * 7, 34 + h / 2, width=3, capstyle="round",
                          fill=accent(b / 5 * 0.75) if heard else mix(CARD, VIOLET, 0.45))
        c.create_text(right + 66, 34, text="HEARING" if heard else "WORKING" if k < 120 else "DONE", anchor="w",
                      fill="#0e7490" if heard else VIOLET, font=("Consolas", 10, "bold"))
        n = min(len(say), max(0, (k - 4) * len(say) // 34))
        caret = "|" if k < 40 and (t // 8) % 2 == 0 else ""
        said = c.create_text(right, 64, text=f"“{say[:n]}{caret}”", anchor="nw", fill=TEXT, font=("Segoe UI", 12),
                             width=w - right - 20)
        if k >= 118:
            fade = min(1.0, (k - 118) / 10) * (1.0 if k < LOOP - 10 else max(0.0, (LOOP - k) / 10))
            c.create_text(right, c.bbox(said)[3] + 10, text=f"✓  {does}", anchor="nw", fill=mix(CARD, GREEN, fade),
                          font=("Segoe UI", 10, "bold"), width=w - right - 20)

    def buddy(self, c, x, y, s, squish, look, blink):
        """ZEHEN's glass drop (the site's cursor), drawn at (x, y): centre of its round body, s = size."""
        def P(px, py):  # the drop's own 0-100 box, squashed when it clicks
            return x + (px - 40) * s, y + (py - 40) * s * squish
        tip = [*P(13, 13), *P(60.3, 21.8), *P(21.8, 60.3)]
        c.create_oval(*P(7, 47), *P(73, 79), fill=mix(CARD, TEXT, 0.06), outline="")  # its soft shadow below
        c.create_polygon(tip, fill="#2fd6ee", outline="#0ea5c6", width=1)
        c.create_oval(*P(7, 7), *P(73, 73), fill="#2fd6ee", outline="#0ea5c6", width=1)
        c.create_polygon([*P(15, 15), *P(58, 24), *P(24, 58)], fill="#2fd6ee", outline="")
        c.create_oval(*P(18, 14), *P(52, 40), fill="#7ef0ff", outline="")  # glassy light
        c.create_oval(*P(32, 33), *P(45, 41), fill="#effeff", outline="")
        d = math.hypot(*look) or 1
        lx, ly = look[0] / d * 1.6, look[1] / d * 1.6
        for ex in (43, 64.2):
            if blink:
                c.create_line(*P(ex - 5, 55.6), *P(ex + 5, 55.6), fill="#06222b", width=2, capstyle="round")
            else:
                c.create_oval(*P(ex - 5.6, 48), *P(ex + 5.6, 63.2), fill="#ffffff", outline="")
                px, py = P(ex, 55.6)
                c.create_oval(px + lx - 3.3 * s, py + ly - 3.3 * s, px + lx + 3.3 * s, py + ly + 3.3 * s,
                              fill="#06222b", outline="")
        for cx in (42.3, 63.5):
            c.create_oval(*P(cx - 3.6, 65.5), *P(cx + 3.6, 68.7), fill="#ff9ec0", outline="")

    # ---- the little apps: each draws itself at progress p (0 before the click, 1 done) and says where to click ----
    def scene_sheet(self, c, x0, y0, x1, y1, p, t):
        rows = (("Northwind Supplies", "INV-1041", "$1,240"), ("Acme Logistics", "INV-1042", "$2,860"),
                ("Brightline Print", "INV-1043", "$640"), ("Cloudway Hosting", "INV-1044", "$1,980"),
                ("Delta Freight", "INV-1045", "$3,450"))
        cols = (0.0, 0.5, 0.76)
        rh = (y1 - y0 - 14) / (len(rows) + 1)  # room for the total under the table
        c.create_rectangle(x0, y0, x1, y0 + rh, fill=mix(CARD, GREEN, 0.12), outline="")
        for n, h in enumerate(("Client", "Invoice", "Amount")):
            c.create_text(x0 + (x1 - x0) * cols[n] + 5, y0 + rh / 2, text=h, anchor="w", fill=GREEN,
                          font=("Segoe UI", 7, "bold"))
        for r in range(len(rows) + 1):
            c.create_line(x0, y0 + (r + 1) * rh, x1, y0 + (r + 1) * rh, fill=LINE)
        for n in (1, 2):
            c.create_line(x0 + (x1 - x0) * cols[n], y0, x0 + (x1 - x0) * cols[n], y0 + (len(rows) + 1) * rh, fill=LINE)
        filled = p * len(rows) * 1.15
        for r, row in enumerate(rows):
            f = max(0.0, min(1.0, filled - r))
            if f > 0:
                if f < 1:
                    c.create_rectangle(x0, y0 + (r + 1) * rh + 1, x1, y0 + (r + 2) * rh - 1,
                                       fill=mix(CARD, CYAN, 0.08), outline="")
                for n, cell in enumerate(row):
                    c.create_text(x0 + (x1 - x0) * cols[n] + 5, y0 + (r + 1.5) * rh, text=cell[:round(len(cell) * f)],
                                  anchor="w", fill=GREEN if n == 2 else TEXT, font=("Segoe UI", 7))
        if p >= 1:
            c.create_text(x1 - 4, y1 + 2, text="Total  $10,170", anchor="se", fill=GREEN, font=("Segoe UI", 8, "bold"))
        return x0 + (x1 - x0) * 0.25, y0 + rh * 1.5

    def scene_music(self, c, x0, y0, x1, y1, p, t):
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2 - 12
        round_rect(c, x0, y0, x1, y1 - 30, 8, fill=mix(CARD, PINK, 0.12 + 0.1 * p), outline="")
        c.create_text(x0, y1 - 20, text="lofi hip hop radio · beats to relax / study", anchor="w", fill=TEXT,
                      font=("Segoe UI", 8, "bold"))
        if 0.05 < p < 0.35:  # the ad, skipped
            round_rect(c, x1 - 62, y1 - 56, x1 - 6, y1 - 38, 6, fill=mix(CARD, TEXT, 0.75), outline="")
            c.create_text(x1 - 34, y1 - 47, text="Skip ad ›", fill="#ffffff", font=("Segoe UI", 7, "bold"))
        if p < 0.3:
            round_rect(c, cx - 22, cy - 14, cx + 22, cy + 14, 8, fill="#ef4444", outline="")
            c.create_polygon(cx - 6, cy - 8, cx - 6, cy + 8, cx + 9, cy, fill="#ffffff")
        else:
            for b in range(9):  # it plays: an equaliser, and notes drifting up
                h = 5 + 22 * abs(math.sin(t * 0.25 + b * 0.9)) * p
                c.create_line(cx - 40 + b * 10, cy + 14, cx - 40 + b * 10, cy + 14 - h, width=5, capstyle="round",
                              fill=accent(b / 8 * 0.9))
            for m in range(3):
                ph = (t * 0.02 + m / 3) % 1
                c.create_text(cx - 50 + m * 50, cy + 6 - ph * 30, text="♪", fill=mix(CARD, VIOLET, 1 - ph),
                              font=("Segoe UI", 12, "bold"))
        c.create_line(x0, y1 - 4, x1, y1 - 4, fill=LINE, width=4, capstyle="round")
        c.create_line(x0, y1 - 4, x0 + (x1 - x0) * 0.6 * p, y1 - 4, fill="#ef4444", width=4, capstyle="round")
        return cx, cy

    def scene_read(self, c, x0, y0, x1, y1, p, t):
        c.create_text(x0, y0 + 4, text="How voice agents run your PC", anchor="w", fill=TEXT, font=("Segoe UI", 9, "bold"))
        lines = 5
        for n in range(lines):
            yy = y0 + 22 + n * 13
            ww = (x1 - x0) * (0.95 if n % 3 != 2 else 0.6)
            hl = max(0.0, min(1.0, p * lines - n))
            if hl > 0:
                c.create_line(x0, yy, x0 + ww * hl, yy, fill="#fde68a", width=10)
            c.create_line(x0, yy, x0 + ww, yy, fill=mix(CARD, TEXT, 0.25), width=3, capstyle="round")
        if p >= 1:
            round_rect(c, x1 - 92, y1 - 26, x1, y1, 10, fill=mix(CARD, VIOLET, 0.12), outline=mix(CARD, VIOLET, 0.4))
            c.create_text(x1 - 46, y1 - 13, text="In short: …", fill=VIOLET, font=("Segoe UI", 8, "bold"))
        return x0 + 30, y0 + 22

    def scene_draw(self, c, x0, y0, x1, y1, p, t):
        cx, base = (x0 + x1) / 2, y1 - 4
        lift = max(0.0, p - 0.8) / 0.2 * 16
        pts = [(0, -62), (14, -36), (14, -6), (24, 8), (10, 4), (0, 10), (-10, 4), (-24, 8), (-14, -6), (-14, -36), (0, -62)]
        seg = p * 1.25 * (len(pts) - 1)
        done = [pt for n, pt in enumerate(pts) if n <= seg]
        if len(done) >= 2:
            c.create_line(*[v for x, y in done for v in (cx + x, base - 10 + y - lift)], fill=VIOLET, width=3,
                          capstyle="round", joinstyle="round")
        if p > 0.6:
            c.create_oval(cx - 5, base - 50 - lift, cx + 5, base - 40 - lift, outline=CYAN, width=2)
        if p > 0.8:
            fl = 8 + 6 * abs(math.sin(t * 0.6))
            c.create_polygon(cx - 7, base - lift, cx + 7, base - lift, cx, base + fl - lift, fill="#fb923c", outline="")
        return cx + 40, base - 20

    def scene_weather(self, c, x0, y0, x1, y1, p, t):
        cx, cy = x0 + 60, (y0 + y1) / 2
        r = 16 + 2 * p
        for a in range(8):
            ang = a * math.pi / 4 + t * 0.03
            c.create_line(cx + math.cos(ang) * (r + 5), cy + math.sin(ang) * (r + 5), cx + math.cos(ang) * (r + 12),
                          cy + math.sin(ang) * (r + 12), fill="#f59e0b", width=3, capstyle="round")
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#fbbf24", outline="")
        drift = math.sin(t * 0.04) * 8
        for ox, oy, rr in ((0, 0, 14), (14, -6, 16), (28, 0, 13)):
            c.create_oval(cx + 18 + ox + drift - rr, cy + 12 + oy - rr, cx + 18 + ox + drift + rr, cy + 12 + oy + rr,
                          fill="#ffffff", outline="")
        if p > 0:
            c.create_text(x1 - 4, cy - 8, text=f"{round(24 * p)}°", anchor="e", fill=mix(CARD, TEXT, p),
                          font=("Segoe UI", 20, "bold"))
            c.create_text(x1 - 4, cy + 16, text="Kal: dhoop", anchor="e", fill=mix(CARD, SUB, p), font=("Segoe UI", 9))
        return cx, cy

    def scene_scroll(self, c, x0, y0, x1, y1, p, t):
        off = (t * 1.4 * p) % 18
        for n in range(8):
            yy = y0 + n * 18 - off
            if y0 <= yy <= y1 - 6:
                c.create_rectangle(x0, yy, x0 + 22, yy + 10, fill=mix(CARD, accent(n / 7), 0.35), outline="")
                c.create_line(x0 + 30, yy + 5, x1 - 20 - (n % 3) * 30, yy + 5, fill=mix(CARD, TEXT, 0.2), width=3,
                              capstyle="round")
        c.create_line(x1 - 4, y0, x1 - 4, y1, fill=LINE, width=4, capstyle="round")
        th = y0 + (y1 - y0 - 30) * ((t * 0.01 * p) % 1)
        c.create_line(x1 - 4, th, x1 - 4, th + 30, fill=VIOLET, width=4, capstyle="round")
        return x1 - 40, (y0 + y1) / 2

    def scene_pinch(self, c, x0, y0, x1, y1, p, t):
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        c.create_oval(x0 + 6, y0 + 4, x0 + 26, y0 + 24, outline=CYAN, width=2)  # the webcam
        c.create_oval(x0 + 12, y0 + 10, x0 + 20, y0 + 18, fill=CYAN, outline="")
        gap = 26 * (1 - p) + 4 * abs(math.sin(t * 0.2)) * (1 - p)
        for sgn, col in ((-1, CYAN), (1, VIOLET)):  # thumb and finger tips, drawing together
            fx, fy = cx + sgn * gap, cy
            c.create_line(fx + sgn * 40, fy + 34, fx, fy, fill=mix(CARD, col, 0.5), width=10, capstyle="round")
            c.create_oval(fx - 7, fy - 7, fx + 7, fy + 7, fill=col, outline="")
        if p >= 1:
            for a in range(6):
                ang = a * math.pi / 3 + t * 0.05
                c.create_line(cx + math.cos(ang) * 14, cy + math.sin(ang) * 14, cx + math.cos(ang) * 22,
                              cy + math.sin(ang) * 22, fill=PINK, width=2, capstyle="round")
        return cx, cy - 26

    # ---- what install() reports from its thread: only stored here, tick() shows it ----
    def note(self, text, col=TEXT):
        self.told = (text, col)

    def step(self, i, state, text):
        if state == "work":
            self.step_text = f"Step {i + 1} of {len(STEPS)} · {STEPS[i]}"

    def progress(self, v):
        self.target = max(self.target, v)

    def run_install(self):
        self.go.config(state="disabled", text="Installing…")
        self.busy, self.started, self.result = True, time.time(), None

        def work():
            try:
                pyw, blocked = install(self.note, self.progress, bool(self.opt.get()), self.step)
                self.target = 1.0
                self.result = ("ok", pyw, blocked)
            except Exception as e:
                self.result = ("failed", str(e), False)
            self.result_at = time.monotonic()
        threading.Thread(target=work, daemon=True).start()

    def finish(self, how, what, blocked):
        self.busy, self.result = False, None
        secs = int(time.time() - self.started)
        self.status.config(wraplength=self.bar.winfo_width() - 80)
        self.spin.delete("all")
        if how != "ok":
            self.status.config(text=f"Install stopped: {what}", fg=RED)
            self.pct.config(text="", fg=VIOLET)
            self.sub.config(text="Nothing was lost: check your internet connection, then try again.")
            self.arc = self.spin.create_arc(2, 2, 14, 14, start=90, extent=0, style="arc", outline=VIOLET, width=2)
            self.go.config(state="normal", text="Try again")
            return
        self.draw_bar(1.0)
        self.pct.config(text="100%", fg=GREEN)
        self.spin.create_line(3, 8, 7, 12, 14, 4, fill=GREEN, width=2, capstyle="round", joinstyle="round")
        self.sub.config(text=f"Done in {secs // 60}:{secs % 60:02d}")
        self.status.config(fg=GREEN, text="ZEHEN is installed. Say \"Hey Zehen\" and tell her what to do." +
                           ("\nWindows' ransomware protection keeps apps off your Desktop folder, so ZEHEN is in your"
                            " Start menu. That folder is open now: drag ZEHEN onto your desktop if you want an icon."
                            if blocked else ""))
        if blocked:  # Explorer is trusted by that protection: your own drag works where ours was refused
            subprocess.Popen(f'explorer /select,"{START_MENU / "ZEHEN.lnk"}"')

        def open_it():
            subprocess.Popen([str(what), str(HOME / "zehen.py")], cwd=str(HOME))
            self.root.destroy()
        self.go.config(state="normal", text="Open ZEHEN", command=open_it)

    def run_uninstall(self):
        uninstall(bool(self.opt.get()))
        self.status.config(text="ZEHEN is removed. Thanks for trying her.", fg=GREEN)
        self.go.config(state="disabled")
        self.root.after(2500, self.root.destroy)


if __name__ == "__main__":
    App("--uninstall" in sys.argv).root.mainloop()

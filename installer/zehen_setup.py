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
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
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


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "ZEHEN-Setup"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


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


def stale_files(shas):
    """The app files that are missing here or differ from the release."""
    return [f for f in APP_FILES
            if not (HOME / f).exists() or not shas.get(f) or blob_sha((HOME / f).read_bytes()) != shas[f]]


CHECK_LIBS = """import sys, importlib.metadata as m
for ln in sys.stdin.read().splitlines():
    name, _, want = ln.split("#")[0].strip().partition("==")
    if name:
        try:
            ok = not want or m.version(name) == want
        except m.PackageNotFoundError:
            ok = False
        ok or print(name)
"""


def missing_libs(py, requirements):
    """The requirements this Python doesn't have at exactly the pinned version ('?' if it can't tell)."""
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


def install_python(note):
    note(f"Installing Python {PY_VER} just for you (about 30 MB)…")
    exe = Path(tempfile.gettempdir()) / f"python-{PY_VER}-amd64.exe"
    exe.write_bytes(get(f"https://www.python.org/ftp/python/{PY_VER}/python-{PY_VER}-amd64.exe"))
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
        py = install_python(note)
        step(0, "done", f"{PY_VER} installed")
    progress(0.12)

    step(1, "work", "checking…")
    tag = latest_tag()
    stale = stale_files(release_shas(tag))
    new = {}
    for i, f in enumerate(stale):
        note(f"Downloading {f}…")
        new[f] = get(f"https://raw.githubusercontent.com/{REPO}/{tag}/{f}")
        progress(0.12 + 0.13 * (i + 1) / len(stale))
    progress(0.25)

    step(2, "work", "checking…")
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
        pip = subprocess.Popen([str(py), "-m", "pip", "install", "--disable-pip-version-check", "-r",
                                str(HOME / "requirements.txt")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, creationflags=NO_WINDOW)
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
        self.status = tk.Label(r, bg=BG, fg=TEXT, font=("Segoe UI", 10), anchor="w", justify="left", wraplength=470,
                               text=("Removes ZEHEN, its shortcuts and its entry in Settings > Apps." if uninstalling else
                                     f"Installs to {HOME}\nNo admin needed. Takes a few minutes the first time."))
        self.status.pack(fill="x", pady=(22, 10))
        self.rows = []
        if not uninstalling:
            box = tk.Frame(r, bg=PANEL, padx=14, pady=10)
            box.pack(fill="x", pady=(0, 12))
            for name in STEPS:
                line = tk.Frame(box, bg=PANEL)
                line.pack(fill="x", pady=2)
                mark = tk.Label(line, text="•", width=2, bg=PANEL, fg=SUB, font=("Segoe UI", 10, "bold"))
                mark.pack(side="left")
                tk.Label(line, text=name, bg=PANEL, fg=TEXT, font=("Segoe UI", 10), width=20, anchor="w").pack(side="left")
                info = tk.Label(line, text="", bg=PANEL, fg=SUB, font=("Segoe UI", 9), anchor="w")
                info.pack(side="left", fill="x")
                self.rows.append((mark, info))
        style = ttk.Style(r)
        style.theme_use("clam")
        style.configure("Z.Horizontal.TProgressbar", troughcolor=PANEL, background=CYAN, bordercolor=PANEL,
                        lightcolor=CYAN, darkcolor=CYAN, thickness=8)
        self.bar = ttk.Progressbar(r, style="Z.Horizontal.TProgressbar", length=470, maximum=1.0)
        self.bar.pack(fill="x")
        self.opt = tk.IntVar(value=0 if uninstalling else 1)
        tk.Checkbutton(r, text="Also delete downloaded voices, models and settings" if uninstalling else
                       "Add a desktop shortcut", variable=self.opt, bg=BG, fg=SUB, selectcolor=BG, activebackground=BG,
                       activeforeground=TEXT, font=("Segoe UI", 10)).pack(anchor="w", pady=(12, 0))
        row = tk.Frame(r, bg=BG)
        row.pack(fill="x", pady=(18, 0))
        self.go = tk.Button(row, text="Uninstall" if uninstalling else "Install", bg=CYAN, fg=BG, relief="flat",
                            activebackground=GREEN, font=("Segoe UI", 11, "bold"), padx=26, pady=6, cursor="hand2",
                            command=self.run_uninstall if uninstalling else self.run_install)
        self.go.pack(side="right")
        tk.Button(row, text="Close", bg=PANEL, fg=SUB, relief="flat", font=("Segoe UI", 10), padx=16, pady=6,
                  command=r.destroy).pack(side="right", padx=8)
        r.update_idletasks()
        r.geometry(f"+{(r.winfo_screenwidth() - r.winfo_width()) // 2}+{(r.winfo_screenheight() - r.winfo_height()) // 3}")

    def note(self, text, col=TEXT):
        self.root.after(0, lambda: self.status.config(text=text, fg=col))

    def step(self, i, state, text):
        mark, info = self.rows[i]
        glyph, col = {"work": ("›", CYAN), "done": ("✓", GREEN), "skip": ("✓", CYAN)}[state]
        self.root.after(0, lambda: (mark.config(text=glyph, fg=col), info.config(text=text, fg=col if state != "work" else SUB)))

    def progress(self, v):
        self.root.after(0, lambda: self.bar.config(value=v))

    def run_install(self):
        self.go.config(state="disabled", text="Installing…")

        def work():
            try:
                pyw, blocked = install(self.note, self.progress, bool(self.opt.get()), self.step)
            except Exception as e:
                self.note(f"Install stopped: {e}", RED)
                self.root.after(0, lambda: self.go.config(state="normal", text="Try again"))
                return
            self.note("ZEHEN is installed. Say \"Zehen\" and tell her what to do." +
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

    def run_uninstall(self):
        uninstall(bool(self.opt.get()))
        self.note("ZEHEN is removed. Thanks for trying her.", GREEN)
        self.go.config(state="disabled")
        self.root.after(2500, self.root.destroy)


if __name__ == "__main__":
    App("--uninstall" in sys.argv).root.mainloop()

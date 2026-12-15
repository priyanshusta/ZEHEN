"""ZEHEN-Setup.exe: one double-click installs ZEHEN for this Windows user (no admin).

It finds Python 3.10-3.13 (or installs Python 3.13 just for you), downloads the latest ZEHEN release, installs
its libraries, adds Start menu and desktop shortcuts with ZEHEN's icon, registers an uninstaller in Windows
Settings > Apps, and opens ZEHEN. Run it again to repair. ZEHEN updates itself after that.

Build: python -m PyInstaller --onefile --windowed --name ZEHEN-Setup --icon zehen.ico
       --add-data "installer/buddy.png;." --add-data "zehen.ico;." installer/zehen_setup.py
"""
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
    """True when exe is a Python 3.10-3.13 with tkinter (what ZEHEN's libraries support)."""
    try:
        out = subprocess.run([str(exe), "-c", "import sys, tkinter; print(sys.version_info[:2])"],
                             capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW).stdout
        return out.strip() in {f"(3, {m})" for m in (10, 11, 12, 13)}
    except OSError:
        return False


def find_python():
    roots = [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Python", Path(os.environ.get("ProgramFiles", "")),
             Path(os.environ.get("ProgramFiles(x86)", ""))]
    found = sorted((p / "python.exe" for r in roots if r.is_dir() for p in r.glob("Python3*")), reverse=True)
    on_path = shutil.which("python")
    if on_path and "WindowsApps" not in on_path:  # not the stub that only opens the Microsoft Store
        found.append(Path(on_path))
    return next((p for p in found if p.exists() and python_ok(p)), None)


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


def install(note, progress, want_desktop=True):
    """Everything, in order. note(text) shows a line; progress(0..1) moves the bar."""
    HOME.mkdir(parents=True, exist_ok=True)
    progress(0.03)
    note("Looking for Python…")
    py = find_python() or install_python(note)
    progress(0.15)
    tag = latest_tag()
    note(f"Downloading ZEHEN {tag.lstrip('v')}…")
    stop_running_zehen()
    files = {f: get(f"https://raw.githubusercontent.com/{REPO}/{tag}/{f}") for f in APP_FILES}
    for f, data in files.items():
        (HOME / f).write_bytes(data)
    progress(0.25)
    note("Installing ZEHEN's libraries (a few minutes the first time)…")
    pip = subprocess.Popen([str(py), "-m", "pip", "install", "--disable-pip-version-check", "-r",
                            str(HOME / "requirements.txt")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, creationflags=NO_WINDOW)
    done, total = 0, 1 + sum(1 for ln in files["requirements.txt"].decode().splitlines() if ln.strip() and ln[0] != "#")
    for line in pip.stdout:
        if m := re.match(r"(Collecting|Requirement already satisfied:|Downloading|Installing collected packages)\s*(\S*)", line):
            done += m.group(1) in ("Collecting", "Requirement already satisfied:")
            progress(0.25 + 0.6 * min(1.0, done / (total * 3)))  # dependencies pull in about three times as many
            note(f"{m.group(1).rstrip(':')} {m.group(2)}"[:70])
    if pip.wait():
        raise RuntimeError("Some libraries didn't install. Check your internet connection and run this setup again.")
    progress(0.88)
    note("Adding shortcuts…")
    pyw, icon = Path(py).with_name("pythonw.exe"), HOME / "zehen.ico"
    shortcut(START_MENU / "ZEHEN.lnk", pyw, f'"{HOME / "zehen.py"}"', icon)
    blocked = False
    if want_desktop:
        try:
            shortcut(desktop() / "ZEHEN.lnk", pyw, f'"{HOME / "zehen.py"}"', icon)
        except subprocess.CalledProcessError:  # e.g. Windows' ransomware protection guards a OneDrive Desktop
            blocked = True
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

    def progress(self, v):
        self.root.after(0, lambda: self.bar.config(value=v))

    def run_install(self):
        self.go.config(state="disabled", text="Installing…")

        def work():
            try:
                pyw, blocked = install(self.note, self.progress, bool(self.opt.get()))
            except Exception as e:
                self.note(f"Install stopped: {e}", RED)
                self.root.after(0, lambda: self.go.config(state="normal", text="Try again"))
                return
            self.note("ZEHEN is installed. Say \"Zehen\" and tell her what to do." +
                      ("\nWindows didn't allow a desktop shortcut; ZEHEN is in your Start menu." if blocked else ""), GREEN)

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

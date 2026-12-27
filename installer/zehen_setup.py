"""ZEHEN-Setup.exe: one double-click installs ZEHEN for this Windows user (no admin).

It finds Python 3.10-3.13 (or installs Python 3.13 just for you), downloads the latest ZEHEN release, installs
its libraries, adds Start menu and desktop shortcuts with ZEHEN's icon, registers an uninstaller in Windows
Settings > Apps, and opens ZEHEN. Each step checks first and skips what is already right, so running it again
is quick. ZEHEN updates itself after that. While it works, a short silent film plays: the buddy's first day.

Build: python installer/version_info.py version_info.txt
       python -m PyInstaller --onefile --windowed --noupx --name ZEHEN-Setup --icon zehen.ico --version-file version_info.txt
       --add-data "installer/buddy.png;." --add-data "installer/film.mp4;." --add-data "installer/film.png;."
       --add-data "zehen.ico;." installer/zehen_setup.py
"""
import ctypes
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
import uuid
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
        if total and len(buf) != total:  # a connection closed early gives no error of its own
            raise OSError("the download stopped early")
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
    want = PY_VER.rsplit(".", 1)[0] + "."  # 3.13: every pinned library is built and tested for it; another
    return next(((p, v) for p in found if p.exists() and (v := python_ok(p)).startswith(want)), (None, ""))  # one gets 3.13 beside it


def dll_version(path):
    """A DLL's file version, (major, minor, build, revision), or None when it isn't there."""
    try:
        v, n = ctypes.windll.version, ctypes.windll.version.GetFileVersionInfoSizeW(str(path), None)
        buf, p, size = ctypes.create_string_buffer(max(n, 1)), ctypes.c_void_p(), ctypes.c_uint()
        if n and v.GetFileVersionInfoW(str(path), 0, n, buf) and v.VerQueryValueW(buf, "\\", ctypes.byref(p),
                                                                               ctypes.byref(size)):
            ms, ls = (int.from_bytes(ctypes.string_at(p.value + o, 4), "little") for o in (8, 12))
            return ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF
    except (OSError, AttributeError):
        pass
    return None


MSVCP = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "msvcp140.dll"  # Windows' C++ runtime
VC_URL = "https://aka.ms/vs/17/release/vc_redist.x64.exe"  # Microsoft's own link to the newest one


def runtime_ok():
    """Windows' C++ runtime is new enough for ZEHEN's voice (onnxruntime needs 14.40 or newer)."""
    return (dll_version(MSVCP) or (0,)) >= (14, 40)


def install_runtime(note):
    """Microsoft's Visual C++ runtime, from Microsoft. Windows asks you to allow it (it's for the whole PC)."""
    exe = Path(tempfile.gettempdir()) / "vc_redist.x64.exe"
    exe.write_bytes(get(VC_URL, lambda d, t: note(f"Downloading the Microsoft C++ runtime · {mb(d, t)}")))
    note("Installing the Microsoft C++ runtime: allow it when Windows asks…")
    subprocess.run([str(exe), "/install", "/quiet", "/norestart"])
    exe.unlink(missing_ok=True)
    return runtime_ok()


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
                    "Where-Object { $_.CommandLine -like ('*' + $env:ZHOME + '*') -or "  # the installed copy, old style
                    r"$_.CommandLine -match '\s-m\s+zehen(\s+\d+)?\s*$' } | "  # pythonw -m zehen: her app, no --mcp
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
    if not runtime_ok():  # her voice needs a newer Microsoft C++ runtime than this PC has
        step(0, "work", "adding the C++ runtime…")
        try:
            got = install_runtime(note)
        except Exception:
            got = False
        step(0, "done" if got else "skip", "Python and C++ runtime ready" if got else
             "C++ runtime not added: her voice may not start (run Setup again)")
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
    shortcut(START_MENU / "ZEHEN.lnk", pyw, "-m zehen", icon)  # run from HOME as a module: no compiling on every start
    blocked = False
    if want_desktop:
        try:
            shortcut(desktop() / "ZEHEN.lnk", pyw, "-m zehen", icon)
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
                            ("UninstallString", f'"{me}" --uninstall'), ("QuietUninstallString", f'"{me}" --uninstall --silent')):
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
    (HOME / "installed.json").write_text(json.dumps({"version": tag, "python": str(py)}))
    step(4, "done", f"ZEHEN {tag.lstrip('v')}, with an uninstaller")
    progress(1.0)
    return pyw, blocked


def uninstall(remove_data):
    stop_running_zehen()
    subprocess.run(["taskkill", "/f", "/im", "zehen-mcp.exe"], capture_output=True,  # an AI app's ZEHEN
                   creationflags=NO_WINDOW)  # bridge holds the folder: it goes with her
    for lnk in (START_MENU / "ZEHEN.lnk", desktop() / "ZEHEN.lnk"):
        lnk.unlink(missing_ok=True)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except OSError:
        pass
    if remove_data:  # downloaded voices, models and settings
        shutil.rmtree(Path.home() / ".zehen", ignore_errors=True)
        for f in (".zehen.json", ".zehen.bak", ".zehen.broken"):  # her settings, with your keys, and their copies
            (Path.home() / f).unlink(missing_ok=True)
    # this exe lives in HOME and is running: a short-lived cmd removes the folder once we've exited
    subprocess.Popen(f'cmd /c timeout /t 2 /nobreak >nul & rmdir /s /q "{HOME}"', creationflags=NO_WINDOW)


# ---- the film that plays while it installs: the buddy's first day, without words (installer/film.mp4) ----
W, H, FPS = 480, 240, 30
# (scene, seconds, the moment of the install its story beat waits for). A scene without a moment is a loop that plays
# again until the next beat's moment has come. Scenes are whole 4 s bars, each a keyframe in the file, and all start
# and end in the same resting pose, so any scene can follow any other without a jump.
SCENES = (("waiting", 4, None), ("spark", 12, "start"), ("wonder", 8, None), ("hops", 16, 0.12), ("bounce", 8, None),
          ("ball", 16, 0.25), ("keepy", 8, None), ("music", 16, 0.45), ("dance", 8, None), ("two", 16, 0.65),
          ("catch", 8, None), ("build", 16, 0.85), ("ontop", 8, None), ("hello", 16, "done"))
STARTS = [sum(sc[1] for sc in SCENES[:i]) for i in range(len(SCENES))]
PPM = b"P6\n%d %d\n255\n" % (W, H)
FADE = bytes(round(v * 0.45 + 250 * 0.55) for v in range(256))  # a paused frame, washed out under its play button
P = ctypes.c_void_p


class GUID(ctypes.Structure):
    _fields_ = [("b", ctypes.c_ubyte * 16)]


def guid(text):
    return GUID.from_buffer_copy(uuid.UUID(text).bytes_le)


class TIME(ctypes.Structure):  # a PROPVARIANT holding a time (VT_I8, in 100 ns units)
    _fields_ = [("vt", ctypes.c_uint16), ("pad", ctypes.c_uint16 * 3), ("v", ctypes.c_int64), ("rest", ctypes.c_int64)]


def com(obj, idx, argtypes, *args, res=ctypes.HRESULT):
    """Method idx of a COM object; a failure raises OSError."""
    return ctypes.WINFUNCTYPE(res, P, *argtypes)(ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(P)))[0][idx])(obj, *args)


def release(obj):
    if obj:
        com(obj, 2, (), res=ctypes.c_ulong)


class Reader:
    """film.mp4's frames through Windows' own Media Foundation, so there is no codec to bundle: seek(n), then read()
    gives frames n, n + 1, … as BGRA bytes."""
    STREAM = 0xFFFFFFFC  # the first video stream

    def __init__(self, path):
        ctypes.WinDLL("ole32").CoInitializeEx(None, 0)
        plat, rw = ctypes.WinDLL("mfplat"), ctypes.WinDLL("mfreadwrite")
        for f in (plat.MFStartup, plat.MFCreateAttributes, plat.MFCreateMediaType, rw.MFCreateSourceReaderFromURL):
            f.restype = ctypes.HRESULT
        plat.MFStartup(0x00020070, 1)
        attr, self.r, mt, cur = P(), P(), P(), P()
        plat.MFCreateAttributes(ctypes.byref(attr), 1)
        com(attr, 21, (ctypes.POINTER(GUID), ctypes.c_uint32), guid("fb394f3d-ccf1-42ee-bbb3-f9b845d5681d"), 1)  # to RGB
        rw.MFCreateSourceReaderFromURL(ctypes.c_wchar_p(path), attr, ctypes.byref(self.r))
        release(attr)
        plat.MFCreateMediaType(ctypes.byref(mt))
        for key, value in (("48eba18e-f8c9-4687-bf11-0a74c9f96a8f", "73646976-0000-0010-8000-00aa00389b71"),  # video
                           ("f7e34c9a-42e8-4714-b74b-cb29d72c35e5", "00000016-0000-0010-8000-00aa00389b71")):  # RGB32
            com(mt, 24, (ctypes.POINTER(GUID), ctypes.POINTER(GUID)), guid(key), guid(value))
        com(self.r, 7, (ctypes.c_uint32, P, P), self.STREAM, None, mt)
        release(mt)
        size, stride = ctypes.c_uint64(), ctypes.c_uint32()
        com(self.r, 6, (ctypes.c_uint32, ctypes.POINTER(P)), self.STREAM, ctypes.byref(cur))
        com(cur, 8, (ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_uint64)),
            guid("1652c33d-d6b2-4012-b834-72030849a37d"), ctypes.byref(size))  # its width and height
        try:
            com(cur, 7, (ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_uint32)),
                guid("644b4e48-1e02-4516-b0eb-c01ca9d49ac6"), ctypes.byref(stride))  # which way up its rows go
        except OSError:  # not said: top-down
            pass
        release(cur)
        if size.value != W << 32 | H:
            raise OSError("the film isn't the size this window shows")
        self.flip = ctypes.c_int32(stride.value).value < 0  # bottom-up rows
        self.t0 = 0
        self.read()
        self.t0 = self.ts  # the first frame's time: 0, unless the encoder put it later

    def read(self):
        """(frame number, BGRA bytes) of the next frame, or None at the end."""
        flags, ts, smp = ctypes.c_uint32(), ctypes.c_int64(), P()
        while not smp:
            com(self.r, 9, (ctypes.c_uint32, ctypes.c_uint32, P, P, P, P), self.STREAM, 0, None, ctypes.byref(flags),
                ctypes.byref(ts), ctypes.byref(smp))
            if flags.value & 2:  # the end of the file
                release(smp)
                return None
        buf, ptr, n = P(), ctypes.POINTER(ctypes.c_ubyte)(), ctypes.c_uint32()
        com(smp, 41, (ctypes.POINTER(P),), ctypes.byref(buf))  # one buffer
        com(buf, 3, (P, P, P), ctypes.byref(ptr), None, ctypes.byref(n))  # lock it
        data = ctypes.string_at(ptr, n.value)
        com(buf, 4, ())
        release(buf)
        release(smp)
        if self.flip:
            data = b"".join(data[y * W * 4:(y + 1) * W * 4] for y in range(H - 1, -1, -1))
        self.ts = ts.value
        return round((ts.value - self.t0) * FPS / 1e7), data

    def seek(self, n):
        """To frame n, a keyframe: every scene starts on one."""
        com(self.r, 8, (ctypes.POINTER(GUID), ctypes.POINTER(TIME)), GUID(),
            TIME(vt=20, v=self.t0 + round((n + 0.5) * 1e7 / FPS)))


def rgb(bgra):
    out = bytearray(W * H * 3)
    out[0::3], out[1::3], out[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    return bytes(out)


class Film:
    """The film on the stage: a worker thread decodes it scene by scene, as app.next_scene() picks them, and the
    window's own thread puts up 30 frames a second."""

    def __init__(self, app, canvas):
        self.app, self.c = app, canvas
        self.img = tk.PhotoImage(width=W, height=H)
        canvas.create_image(0, 0, image=self.img, anchor="nw")
        self.q, self.go = queue.Queue(maxsize=8), threading.Event()
        self.frame, self.due, self.held = b"", 0.0, False
        canvas.bind("<Button-1>", self.play_on)
        ctypes.WinDLL("winmm").timeBeginPeriod(1)  # tk's timers to the millisecond: an even 30 a second
        threading.Thread(target=self.decode, daemon=True).start()
        self.show()

    def decode(self):  # the worker thread
        try:
            r, i = Reader(str(bundled("film.mp4"))), 0
            while i is not None:
                first, end = STARTS[i] * FPS, (STARTS[i] + SCENES[i][1]) * FPS
                r.seek(first)
                while (f := r.read()) and f[0] < end:
                    if f[0] >= first:
                        self.q.put(rgb(f[1]))
                i = self.app.next_scene(i)
                if i is not None and self.app.wait_before(i):
                    self.q.put(i)
                    self.go.wait()
            self.q.put("end")
        except Exception:  # no Media Foundation (Windows N without its Media Feature Pack): a still instead
            self.q.put("still")

    def show(self):
        """The next frame, when it is due."""
        if self.held:
            return  # play_on() goes on
        try:
            item = self.q.get_nowait()
        except queue.Empty:  # the worker is between scenes: a moment
            self.c.after(4, self.show)
            return
        if isinstance(item, bytes):
            self.frame = item
            self.img.put(PPM + item)
            now = time.perf_counter()
            self.due = self.due + 1 / FPS if self.due + 1 / FPS > now - 2 / FPS else now + 1 / FPS  # held up: start over
            self.c.after(max(1, int((self.due - now) * 1000)), self.show)
        elif isinstance(item, int):
            self.hold(item)
        elif item == "end":
            self.app.film_over()
        else:
            try:
                self.still = tk.PhotoImage(file=str(bundled("film.png")))
                self.c.create_image(0, 0, image=self.still, anchor="nw")
            except tk.TclError:
                pass

    def hold(self, i):
        """ZEHEN is installed before the story is told: the film waits, washed out, under a play button."""
        self.held = True
        self.img.put(PPM + self.frame.translate(FADE))
        secs = sum(sc[1] for sc in SCENES[i:] if sc[2])
        c, y, what = self.c, H / 2, "the story" if i == 1 else "the rest"
        label = c.create_text(W / 2 + 12, y, text=f"Watch {what}  ·  {secs // 60}:{secs % 60:02d}", fill="#ffffff",
                              font=("Segoe UI", 11, "bold"), tags="play")
        x0, _, x1, _ = c.bbox(label)
        round_rect(c, x0 - 38, y - 21, x1 + 20, y + 21, 21, fill=VIOLET, outline="", tags="play")
        c.create_polygon(x0 - 22, y - 8, x0 - 22, y + 8, x0 - 8, y, fill="#ffffff", tags="play")
        c.tag_raise(label)
        c.config(cursor="hand2")

    def play_on(self, _=None):
        if self.held:
            self.held = False
            self.c.delete("play")
            self.c.config(cursor="")
            self.app.watching = True
            self.go.set()
            self.show()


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
        if not uninstalling:
            self.stage = tk.Canvas(r, width=W, height=H, bg=BG, highlightthickness=0)
            self.stage.pack(pady=(18, 4))
        line = tk.Frame(r, bg=BG)
        line.pack(fill="x", pady=(14, 8))
        self.spin = tk.Canvas(line, width=16, height=16, bg=BG, highlightthickness=0)
        self.arc = self.spin.create_arc(2, 2, 14, 14, start=90, extent=0, style="arc", outline=VIOLET, width=2)
        self.spin.pack(side="left", padx=(0, 8))
        self.status = tk.Label(line, bg=BG, fg=TEXT, font=("Segoe UI", 10), anchor="w", justify="left",
                               text=("Removes ZEHEN, its shortcuts and its entry in Settings > Apps." if uninstalling else
                                     "No admin needed. Downloads about 0.5 GB the first time, a few minutes."))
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
        self.installed = self.watching = False  # for the film: done yet, and playing on after that
        self.open_app = None
        if not uninstalling:
            self.film = Film(self, self.stage)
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

    # ---- the film's story keeps pace with the install (asked from the film's worker thread) ----
    def next_scene(self, i):
        """After scene i: the next story beat once the install has reached its moment, else scene i's loop again.
        None after the last."""
        if i == len(SCENES) - 1:
            return None
        beat = i + 1 if SCENES[i + 1][2] else i + 2
        gate = SCENES[beat][2]
        if self.installed or (gate == "start" and self.busy) or (isinstance(gate, float) and self.shown >= gate):
            return beat
        return i if not SCENES[i][2] else i + 1

    def wait_before(self, i):
        """Installed, with more of the story left than its finale: the film waits for a click (Open ZEHEN is ready)."""
        return self.installed and not self.watching and SCENES[i][2] and i < len(SCENES) - 1

    def film_over(self):
        """The story is told: ZEHEN opens."""
        if self.open_app:
            self.root.after(700, self.open_app)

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
            subprocess.Popen([str(what), "-m", "zehen"], cwd=str(HOME))
            self.root.destroy()
        self.go.config(state="normal", text="Open ZEHEN", command=open_it)
        self.open_app, self.installed = open_it, True

    def run_uninstall(self):
        uninstall(bool(self.opt.get()))
        self.status.config(text="ZEHEN is removed. Thanks for trying her.", fg=GREEN)
        self.go.config(state="disabled")
        self.root.after(2500, self.root.destroy)


SILENT = ("--silent", "/silent", "/S", "/quiet")  # winget, Scoop and scripted installs: no window, exit code says how it went

if __name__ == "__main__":
    if any(a in SILENT for a in sys.argv[1:]):
        try:
            uninstall(False) if "--uninstall" in sys.argv else install(lambda text: None, lambda v: None)
        except Exception:
            sys.exit(1)
    else:
        App("--uninstall" in sys.argv).root.mainloop()

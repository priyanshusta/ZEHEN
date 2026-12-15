r"""ZEHEN: control your PC with hand gestures. Camera runs hidden; a see-through HUD shows feedback.

Install:  python -m pip install -r requirements.txt
Run:      python zehen.py            (finds your real camera; python zehen.py 1 forces camera #1)
Test:     python zehen.py --test
Build:    double-click build.bat  ->  dist\ZEHEN.exe  (needs ~3 GB free disk space while building)
Quit:     the X on the guide panel. Touch the real mouse/touchpad and ZEHEN lets go of the cursor.
Settings: %USERPROFILE%\.zehen.json  ("main_hand": "Left" for left-handers, "apps": [names for the launcher])
Voice:    say "Zehen, open Spotify". Free cloud key (faster): panel > Get key > Paste key, or env ZEHEN_API_KEY.
          No key: a small offline model downloads on first use (needs ~1.6 GB free disk). "voice": false turns it off
"""
import ast
import collections
import csv
import ctypes
import difflib
import io
import json
import math
import operator
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
import webbrowser
import zipfile
from pathlib import Path
from tkinter import messagebox
from types import SimpleNamespace

os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")  # else camera open takes ~20 s on Windows
import cv2
import numpy as np
import mediapipe as mp
import pyautogui  # import before tk: it makes the process DPI-aware so tk and pyautogui agree on pixels
from mediapipe.tasks.python import BaseOptions, vision

# --- tuning knobs: every camera, hand and screen is different ---
MARGIN = 0.18                      # frame edge ignored when mapping to screen (smaller = more hand travel)
MIN_CUTOFF, BETA = 1.0, 0.007      # One Euro filter: lower MIN_CUTOFF = less jitter, higher BETA = less lag
PINCH_ON, PINCH_OFF = 0.33, 0.48   # thumb-finger gap / hand size; the gap between them stops flicker
FIST_GUARD = 0.5                   # index tip must be this far from its knuckle to start a pinch (fists don't click)
STABLE_FRAMES = 3                  # a gesture must hold this many frames before it counts (~100 ms)
CLICK_LOCK_S = 0.15                # cursor freezes this long when a pinch starts, so clicks land where aimed
HOLD_S = 0.8                       # seconds to hold palm / three fingers before they fire
TUTORIAL_SPEECH = [
    "Let's begin. Raise your index finger and keep the rest of your hand relaxed. Move slowly, and the cursor follows your knuckle.",
    "Now pinch your thumb and index finger together, quickly, as if picking up a grain of rice. That's a click.",
    "Pinch twice, fast. That's a double click. It opens apps, files and folders.",
    "Pinch, hold, and move your hand. Whatever you grabbed comes along. That's a drag.",
    "Two fingers up, like a peace sign. Raise your hand to scroll up, lower it to scroll down.",
    "Index finger up, then touch your thumb to your middle finger. That's a right click.",
    "Use both hands. Pinch with each, then spread them apart to zoom in, or bring them together to zoom out.",
    "With your other hand, wave sideways, open palm, quickly. That jumps to your last app.",
    "Open your palm and hold it still for a moment. The launcher appears.",
    "Show three fingers and hold. The writing pad opens. Pinch and write in the air, and I'll type it for you.",
    "Now let me learn your voice, so I wake only for you. Say Zehen, three times, with a short pause between each.",
    "Now the fun part. Say Zehen, then ask me something. Try: open Notepad.",
]
TUTORIAL_END = "That's everything. Point at the little pill to open this panel again. Say Zehen whenever you need me."
PRAISE = ["Nice.", "Perfect.", "Smooth.", "There you go.", "Well done."]
DWELL_S, CLOSE_S = 0.6, 5.0        # side panel: point at the pill this long to open it; folds after this long unused
SCROLL_SPEED = 400 if sys.platform == "win32" else 10  # Windows wheel units are 120 per notch
SCROLL_DEADZONE = 0.03
LIVE_MIN_CHANGE = 0.3              # avg frame-to-frame pixel change for a "live" camera (real ~2, placeholder 0)
ZOOM_STEP = 0.12                   # two-hand pinch: hands must spread/close this fraction for one zoom notch
SWIPE_DIST, SWIPE_S, SWIPE_COOLDOWN = 0.18, 0.3, 0.9  # other-hand swipe: frame fraction travelled within SWIPE_S
INK_PAUSE_S = 0.9                  # writing pad: pause this long after a stroke and the ink turns into text
INK_MIN_CUTOFF, INK_BETA = 0.5, 0.004  # pen smoothing on the pad: steadier than the cursor (lower = smoother)
INK_HOOK = 0.15                    # look this far into each end of a stroke for the hook a pinch leaves
INK_STRAIGHT = 0.08                # strays less than this x its length from a line -> drawn perfectly straight
INK_ROUND = 0.16                   # closed loop whose radius varies less than this -> drawn as a clean oval
TAP_S, DOUBLE_TAP_S = 0.4, 0.7      # pinch shorter than TAP_S is a click; 2nd pinch within DOUBLE_TAP_S = open
MOUSE_TAKEOVER_PX, MOUSE_TAKEOVER_S = 25, 1.5  # real mouse moved this far -> hands off the cursor this long

BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))  # PyInstaller unpacks bundled files here
MODEL = BASE / "hand_landmarker.task"
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/latest/hand_landmarker.task")
CONFIG = Path.home() / ".zehen.json"
VERSION = "0.3.2"  # bump this and push: GitHub builds ZEHEN-Setup.exe, and installed copies update themselves
REPO = "priyanshusta/ZEHEN"
APP_FILES = ("zehen.py", "requirements.txt", "hand_landmarker.task", "zehen.ico", "ZEHEN.bat")  # what an install holds
INSTALLED = BASE / "installed.json"  # written by ZEHEN-Setup.exe: only installed copies update themselves
CAMERA_HELP = ("Can't reach the camera.\n\n"
               "•  Close other apps using it (Zoom, Teams, Camera app).\n"
               "•  Windows Settings › Privacy & security › Camera: turn on 'Camera access' "
               "and 'Let desktop apps access your camera'.\n"
               "•  Some laptops have a camera shutter or an F-key that turns the camera off.\n"
               "•  Virtual cameras (PRISM, OBS) are skipped; ZEHEN needs a real one plugged in.")
CONSENT = ("ZEHEN uses your camera to see your hand, so you can control your computer with gestures.\n\n"
           "•  The video never appears on screen.\n"
           "•  The video is never recorded, saved or sent anywhere: it stays on this computer.\n"
           "•  It also listens for the word \"Zehen\" through the microphone, on this computer. Only after you say "
           "it, what you ask is sent to the free AI service you chose (or answered offline if you chose none).\n"
           "•  Pause or quit any time from the ZEHEN panel.")

POSES = {(1, 0, 0, 0): "point", (1, 1, 0, 0): "scroll", (1, 1, 1, 0): "three",
         (1, 1, 1, 1): "palm", (0, 0, 0, 0): "fist"}
GUIDE = [("point", "☝", "Index finger up", "Move cursor"),
         ("pinch", "🤏", "Pinch thumb + index", "Click · hold to drag · tap tiles"),
         ("double", "🤏", "Pinch twice quickly", "Open apps, files, folders"),
         ("rpinch", "👌", "Index up, thumb→middle", "Right-click"),
         ("scroll", "✌", "Two fingers up", "Scroll ↕"),
         ("palm", "🖐", "Open palm, hold", "Launcher: apps, windows · closes panels"),
         ("three", "✍", "Three fingers, hold", "Writing pad"),
         ("zoom", "🙌", "Both hands pinch, spread", "Zoom in / out"),
         ("swipe", "👋", "Swipe your other hand", "Switch app"),
         ("fist", "✊", "Fist", "Pause")]
LABELS = {"point": "MOVE", "pinch": "GRAB", "rpinch": "RIGHT CLICK", "scroll": "SCROLL", "three": "WRITING PAD",
          "palm": "LAUNCHER", "fist": "PAUSED", "zoom": "ZOOM", "swipe": "SWITCH", "double": "OPEN"}
# (active gesture, seconds held, instruction, hint)
TUTORIAL = [("point", 1.0, "Raise your index finger ☝", "Move your hand: the cursor follows your knuckle."),
            ("pinch", 0.05, "Pinch thumb + index 🤏", "A quick pinch is a click."),
            ("double", 0.0, "Pinch twice quickly 🤏🤏", "That's a double-click: opens apps, files and folders."),
            ("pinch", 0.8, "Pinch, hold and move", "That's drag: grab a file or window and carry it."),
            ("scroll", 1.0, "Two fingers up ✌", "Raise your hand to scroll up, lower it to scroll down."),
            ("rpinch", 0.05, "Index up, touch thumb to middle", "That's a right-click."),
            ("zoom", 0.5, "Both hands: pinch, then spread 🙌", "Spread to zoom in, bring together to zoom out."),
            ("swipe", 0.0, "Swipe your other hand sideways 👋", "Open palm, quick wave: switches to your last app."),
            ("palm", HOLD_S, "Open palm 🖐, hold", "The launcher: your apps, open windows and controls."),
            ("three", HOLD_S, "Three fingers up, hold ✍", "The writing pad: pinch and write, it types for you."),
            ("enroll", 0.0, "Teach me your voice 🎙", "Say “Zehen” three times, with a short pause between."),
            ("voice", 0.0, "Say “Zehen” 🎙", "Then ask: “open Notepad”. It does it, then answers out loud.")]
KEY_ROWS = ["1234567890", "QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM",
            ["ESC", "TAB", "CAPS", "SPACE", "BACK", "ENTER", "WIN", "✕"]]
SPECIAL = {"SPACE": "space", "BACK": "backspace", "ENTER": "enter", "ESC": "esc", "TAB": "tab",
           "CAPS": "capslock", "WIN": "win" if sys.platform == "win32" else "command"}
DEFAULT_APPS = ["Google Chrome", "Microsoft Edge", "File Explorer", "WhatsApp", "Spotify", "Settings",
                "Calculator", "Notepad", "Visual Studio Code", "Microsoft Store", "Paint", "Photos"]
HAND_LINKS = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11),
              (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17)]
KEY = "#000102"   # overlay colour that Windows makes see-through; near-black so text edges look like shadow
CYAN, DIM, DARK, GREEN, AMBER, BG, TILE, TEXT = ("#00e5ff", "#007a8a", "#003a44", "#3dff9a", "#ffb340",
                                                 "#08121a", "#0d1f2a", "#cfeff4")
CHIP, HAIR, SUB = "#0b222c", "#1d6674", "#7cc4cf"  # side panel: solid chips on the glass, hairlines, secondary text
COLORS = {"cyan": CYAN, "dim": DIM, "green": GREEN, "amber": AMBER, "white": TEXT}

pyautogui.PAUSE = 0  # default 0.1 s sleep per call would cap tracking at ~10 fps
pyautogui.FAILSAFE = False  # its corner stop fired whenever you used the touchpad near a corner;
                            # ZEHEN yields to the real mouse instead (see _mouse_taken)


def dist(a, b):
    return math.hypot(a.x - b.x, a.y - b.y, a.z - b.z)


def fingers_up(lm):
    # index, middle, ring, pinky. Tip further from the wrist than its middle joint = extended.
    # Works with a tilted hand, unlike comparing y. Thumb is too unreliable to count.
    return tuple(int(dist(lm[0], lm[t]) > dist(lm[0], lm[t - 2]) * 1.1) for t in (8, 12, 16, 20))


def classify(lm, was_pinched):
    """Gesture name for one frame. Distances are divided by hand size so it works near or far."""
    size = dist(lm[0], lm[9]) or 1e-6
    d = dist(lm[4], lm[8]) / size
    if d < PINCH_OFF if was_pinched else (d < PINCH_ON and dist(lm[8], lm[5]) / size > FIST_GUARD):
        return "pinch"
    up = fingers_up(lm)
    if up[0] and dist(lm[4], lm[12]) / size < PINCH_ON:
        return "rpinch"
    return POSES.get(up, "?")


class OneEuro:
    """One Euro filter (Casiez 2012): heavy smoothing when the hand is still, little lag when it moves fast."""

    def __init__(self, min_cutoff=MIN_CUTOFF, beta=BETA):
        self.t = self.x = None
        self.dx = 0.0
        self.min_cutoff, self.beta = min_cutoff, beta

    def __call__(self, x, t):
        if self.t is None:
            self.t, self.x = t, x
            return x
        dt, self.t = max(t - self.t, 1e-6), t
        alpha = lambda cutoff: 1 / (1 + 1 / (2 * math.pi * cutoff * dt))
        self.dx += alpha(1.0) * ((x - self.x) / dt - self.dx)
        self.x += alpha(self.min_cutoff + self.beta * abs(self.dx)) * (x - self.x)
        return self.x


def unhook(P, window=3):
    """Cut the hook off the start of a stroke: closing a pinch jerks the pen, leaving a short tail that
    meets the real stroke at a sharp angle. Finds the sharpest turn in the first INK_HOOK of the path
    and starts there; a stroke that starts smoothly is left alone."""
    total = sum(math.dist(a, b) for a, b in zip(P, P[1:]))
    best, best_turn, run = 0, math.radians(80), 0.0  # a pinch hook turns hard: sideways or back
    for k in range(1, len(P) - 1):  # from the very first point: a quick flick may be just 1-2 points long
        run += math.dist(P[k - 1], P[k])
        if run > INK_HOOK * total:
            break
        # direction in over the hook, direction out over the next few points (one point alone is noise)
        (ax, ay), (bx, by), (cx, cy) = P[max(0, k - window)], P[k], P[min(len(P) - 1, k + window)]
        u, v = (bx - ax, by - ay), (cx - bx, cy - by)
        if any(u) and any(v):
            turn = math.acos(max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / (math.hypot(*u) * math.hypot(*v)))))
            if turn > best_turn:
                best, best_turn = k, turn
    return P[best:]


def beautify(points, aspect=16 / 9):
    """Clean one air-written stroke: trim the hooks left by closing/opening the pinch, smooth out hand
    tremor, and snap near-straight lines perfectly straight and near-round loops into clean ovals.
    Points are screen fractions; aspect (width / height) keeps the geometry in true proportions."""
    if len(points) < 5:
        return points  # a tap: the dot on an i
    P = [(x * aspect, y) for x, y in points]
    seg = [math.dist(a, b) for a, b in zip(P, P[1:])]
    total = sum(seg)
    if not total:
        return points[:1]
    P = unhook(unhook(P)[::-1])[::-1]  # both ends
    if len(P) < 2:
        return back(P) if P else points[:1]
    mean = lambda pts: (sum(q[0] for q in pts) / len(pts), sum(q[1] for q in pts) / len(pts))
    P = [P[0]] + [mean(P[max(0, n - 2):n + 3]) for n in range(1, len(P) - 1)] + [P[-1]]  # tremor
    for _ in range(2):  # Chaikin corner cutting: rounds what's left of the jitter into a curve
        P = [P[0]] + [q for a, b in zip(P, P[1:]) for q in ((0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]),
                                                           (0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1]))] + [P[-1]]
    a, b = P[0], P[-1]
    chord, length = math.dist(a, b), sum(math.dist(p, q) for p, q in zip(P, P[1:]))
    back = lambda pts: [(x / aspect, y) for x, y in pts]
    if chord and max(abs((b[0] - a[0]) * (a[1] - p[1]) - (a[0] - p[0]) * (b[1] - a[1])) for p in P) / chord \
            < INK_STRAIGHT * chord:
        return back([(a[0] + (b[0] - a[0]) * t / 24, a[1] + (b[1] - a[1]) * t / 24) for t in range(25)])
    if chord < 0.2 * length:  # it closes on itself: is it an oval?
        xs, ys = [p[0] for p in P], [p[1] for p in P]
        cx, cy, rx, ry = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2, (max(xs) - min(xs)) / 2, (max(ys) - min(ys)) / 2
        if rx and ry:
            r = [math.hypot((p[0] - cx) / rx, (p[1] - cy) / ry) for p in P]
            avg = sum(r) / len(r)
            if (sum((v - avg) ** 2 for v in r) / len(r)) ** 0.5 / avg < INK_ROUND:
                start = math.atan2((P[0][1] - cy) / ry, (P[0][0] - cx) / rx)
                turn = 1 if sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(P, P[1:] + P[:1])) > 0 else -1
                return back([(cx + rx * math.cos(start + turn * math.tau * t / 48),
                              cy + ry * math.sin(start + turn * math.tau * t / 48)) for t in range(49)])
    return back(P)


def key_rects(x0=0.16, y0=0.56, x1=0.84, y1=0.94):
    """Keyboard layout in screen fractions: [(label, left, top, right, bottom)]."""
    rh, rects = (y1 - y0) / len(KEY_ROWS), []
    for r, row in enumerate(KEY_ROWS):
        kw = (x1 - x0) / len(row)
        rects += [(k, x0 + i * kw, y0 + r * rh, x0 + (i + 1) * kw, y0 + (r + 1) * rh) for i, k in enumerate(row)]
    return rects


KEYS = key_rects()


def inside(r, x, y):
    return r[0] <= x < r[2] and r[1] <= y < r[3]


def btn(id, label, x0, y0, x1, y1, action, size=14):
    return SimpleNamespace(id=id, label=label, r=(x0, y0, x1, y1), action=action, size=size)


def panel(boxes=(), texts=(), buttons=(), pad=None):
    """What the HUD draws for the open panel. All positions are screen fractions."""
    return SimpleNamespace(boxes=list(boxes), texts=list(texts), buttons=list(buttons), pad=pad)


def open_folder(path=Path.home()):
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


# --- Windows: apps, windows, handwriting ---

if sys.platform == "win32":
    from ctypes import wintypes
    u32, dwm, k32 = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi"), ctypes.WinDLL("kernel32")
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    for name, args in (("EnumWindows", [WNDENUMPROC, wintypes.LPARAM]), ("IsWindowVisible", [wintypes.HWND]),
                       ("GetWindow", [wintypes.HWND, wintypes.UINT]), ("GetWindowTextLengthW", [wintypes.HWND]),
                       ("GetWindowTextW", [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]),
                       ("GetClassNameW", [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]),
                       ("GetWindowLongW", [wintypes.HWND, ctypes.c_int]), ("IsIconic", [wintypes.HWND]),
                       ("ShowWindow", [wintypes.HWND, ctypes.c_int]),
                       ("SwitchToThisWindow", [wintypes.HWND, wintypes.BOOL]),
                       ("PostMessageW", [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]),
                       ("OpenClipboard", [wintypes.HWND]), ("CloseClipboard", []),
                       ("EmptyClipboard", []),
                       ("GetClipboardData", [wintypes.UINT]),
                       ("SetClipboardData", [wintypes.UINT, wintypes.HANDLE])):
        getattr(u32, name).argtypes = args
    u32.GetWindow.restype = u32.GetForegroundWindow.restype = wintypes.HWND
    u32.GetClipboardData.restype = u32.SetClipboardData.restype = wintypes.HANDLE
    u32.EmptyClipboard.restype = wintypes.BOOL
    k32.GlobalAlloc.argtypes, k32.GlobalAlloc.restype = [wintypes.UINT, ctypes.c_size_t], wintypes.HGLOBAL
    k32.GlobalLock.argtypes, k32.GlobalLock.restype = [wintypes.HGLOBAL], ctypes.c_void_p
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t), ("_pad", ctypes.c_ubyte * 8)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("ki", _KEYBDINPUT)]

    u32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]

    class SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                    ("BatteryLifePercent", ctypes.c_byte), ("SystemStatusFlag", ctypes.c_byte),
                    ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                    ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                    ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                    ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
                    ("ullAvailExtendedVirtual", ctypes.c_uint64)]

    k32.GetSystemPowerStatus.argtypes = [ctypes.POINTER(SYSTEM_POWER_STATUS)]
    k32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MEMORYSTATUSEX)]


def unicode_events(text):
    """UTF-16LE (scan, flags) pairs for Win32 SendInput(KEYEVENTF_UNICODE): zero clipboard clobbering."""
    raw = text.encode("utf-16-le")
    units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
    return [(u, f) for u in units for f in (0x0004, 0x0006)]  # KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP


def type_text(text):
    """Type text into the active window. Win32 SendInput avoids clipboard overwrites and process lag."""
    if sys.platform == "win32":
        events = unicode_events(text)
        if not events:
            return
        inputs = (_INPUT * len(events))()
        for i, (u, flags) in enumerate(events):
            inputs[i].type = 1  # INPUT_KEYBOARD
            inputs[i].ki.wScan = u
            inputs[i].ki.dwFlags = flags
        u32.SendInput(len(inputs), inputs, ctypes.sizeof(_INPUT))
    else:
        pyautogui.write(text, interval=0.015)


def system_battery():
    """Polite status of the battery (percentage, charging state) via Win32 GetSystemPowerStatus."""
    if sys.platform == "win32":
        try:
            sps = SYSTEM_POWER_STATUS()
            if k32.GetSystemPowerStatus(ctypes.byref(sps)):
                pct = sps.BatteryLifePercent
                if pct != 255:
                    state = "plugged in and charging" if sps.ACLineStatus == 1 else "discharging"
                    return f"Battery is at {pct}%, {state}."
        except Exception:
            pass
    return "No battery status available."


def system_memory():
    """Instant Win32 RAM usage report via GlobalMemoryStatusEx."""
    if sys.platform == "win32":
        try:
            mem = MEMORYSTATUSEX()
            mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if k32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                total_gb = mem.ullTotalPhys / (1024 ** 3)
                avail_gb = mem.ullAvailPhys / (1024 ** 3)
                return f"Memory usage is at {mem.dwMemoryLoad}%. {avail_gb:.1f} GB of {total_gb:.1f} GB available."
        except Exception:
            pass
    return "Memory information is not available."


def active_window_title():
    """Title of the window currently in front."""
    if sys.platform == "win32":
        h = u32.GetForegroundWindow()
        if h and (t := window_text(h)):
            return f"You are looking at {t[:50]}."
    return "No front window detected."


def clipboard_preview():
    """Spoken preview of the clipboard text."""
    txt = clipboard_text()
    if not txt or not txt.strip():
        return "Your clipboard is empty."
    clean = " ".join(txt.strip().split())
    if len(clean) > 100:
        clean = clean[:97] + "..."
    return f"Your clipboard says: {clean}"


def empty_recycle_bin():
    """Silently empty Windows Recycle Bin."""
    if sys.platform == "win32":
        try:
            ctypes.WinDLL("shell32").SHEmptyRecycleBinW(None, None, 7)
            return "Recycle bin emptied."
        except Exception:
            pass
    return "Could not empty recycle bin."


class VoiceTimer:
    """Non-blocking background voice timer with thread-safe controls and system alert."""

    def __init__(self, on_alarm=None):
        self._lock = threading.RLock()
        self._timer = None
        self._target_time = 0.0
        self._duration_s = 0
        self._label = ""
        self.on_alarm = on_alarm

    def start(self, seconds, label=None):
        with self._lock:
            self.cancel()
            self._duration_s = seconds
            self._target_time = time.monotonic() + seconds
            if not label:
                if seconds % 3600 == 0:
                    h = seconds // 3600
                    self._label = f"{h} hour" if h == 1 else f"{h} hours"
                elif seconds % 60 == 0:
                    m = seconds // 60
                    self._label = f"{m} minute" if m == 1 else f"{m} minutes"
                else:
                    self._label = f"{seconds} second" if seconds == 1 else f"{seconds} seconds"
            else:
                self._label = label
            self._timer = threading.Timer(seconds, self._fire)
            self._timer.daemon = True
            self._timer.start()
        return f"Timer set for {self._label}."

    def _fire(self):
        with self._lock:
            lbl = self._label
            self._timer = None
            self._target_time = 0.0
        if sys.platform == "win32":
            try:
                import winsound
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except Exception:
                pass
        if self.on_alarm:
            self.on_alarm(lbl)

    def status(self):
        with self._lock:
            if not self._timer or self._target_time <= 0:
                return "No active timer."
            left = max(0, int(self._target_time - time.monotonic()))
        mins, secs = divmod(left, 60)
        hours, mins = divmod(mins, 60)
        parts = []
        if hours > 0:
            parts.append(f"{hours} hour" if hours == 1 else f"{hours} hours")
        if mins > 0:
            parts.append(f"{mins} minute" if mins == 1 else f"{mins} minutes")
        if secs > 0 or not parts:
            parts.append(f"{secs} second" if secs == 1 else f"{secs} seconds")
        return f"You have {' and '.join(parts)} left on your timer."

    def cancel(self):
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None
                self._target_time = 0.0
                return "Timer cancelled."
            return "No active timer to cancel."


_voice_timer = VoiceTimer()


def system_network():
    """Quick local IP discovery and connectivity status."""
    ip = "unavailable"
    connected = False
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(2.0)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        connected = True
    except Exception:
        pass
    if connected:
        return f"Connected to the network. Your local IP address is {ip}."
    return "No active internet connection detected."


def open_latest_download():
    """Open the most recently modified non-temporary file in the user's Downloads folder."""
    dl = Path.home() / "Downloads"
    if not dl.exists() or not dl.is_dir():
        return "Downloads folder not found."
    try:
        files = [f for f in dl.iterdir() if f.is_file() and not f.name.endswith((".tmp", ".crdownload", ".part", ".download"))]
        if not files:
            return "No downloaded files found."
        newest = max(files, key=lambda f: f.stat().st_mtime)
        if sys.platform == "win32":
            os.startfile(str(newest))
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(newest)])
        return f"Opened latest download: {newest.name}"
    except Exception as e:
        return f"Couldn't open latest download: {e}"


_MATH_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
    ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos,
}


def _safe_eval(node):
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)
    elif isinstance(node, ast.Constant):
        return node.value
    elif isinstance(node, ast.BinOp):
        left = _safe_eval(node.left)
        right = _safe_eval(node.right)
        op_type = type(node.op)
        if op_type in _MATH_OPS:
            if op_type in (ast.Div, ast.FloorDiv, ast.Mod) and right == 0:
                raise ZeroDivisionError
            if op_type == ast.Pow and (abs(left) > 1000 or abs(right) > 100):
                raise ValueError
            return _MATH_OPS[op_type](left, right)
        raise ValueError
    elif isinstance(node, ast.UnaryOp):
        operand = _safe_eval(node.operand)
        op_type = type(node.op)
        if op_type in _MATH_OPS:
            return _MATH_OPS[op_type](operand)
        raise ValueError
    raise ValueError


def quick_math(text):
    """Safe zero-latency offline arithmetic evaluator."""
    t = text.strip().lower()
    t = re.sub(r"^(?:calculate|what is|what's|whats|solve|compute)\s+", "", t).strip()
    t = re.sub(r"\s*\?+$", "", t).strip()
    if m := re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:percent|%)\s+of\s+(\d+(?:\.\d+)?)", t):
        val = float(m[1]) * float(m[2]) / 100.0
        return f"{m[1]}% of {m[2]} is {int(val) if val.is_integer() else round(val, 4)}."
    expr = t
    for pat, rep in [(r"\bmultiplied by\b", "*"), (r"\btimes\b", "*"), (r"\bdivided by\b", "/"),
                     (r"\bover\b", "/"), (r"\bplus\b", "+"), (r"\bminus\b", "-"),
                     (r"\bto the power of\b", "**"), (r"\bx\b", "*")]:
        expr = re.sub(pat, rep, expr)
    expr = expr.strip()
    if not re.fullmatch(r"[\d\s\+\-\*/\(\)\.\%]+", expr) or not re.search(r"[\+\-\*/]", expr):
        return None
    try:
        tree = ast.parse(expr, mode="eval")
        res = _safe_eval(tree)
        if isinstance(res, (int, float)):
            formatted = int(res) if isinstance(res, float) and res.is_integer() else (round(res, 4) if isinstance(res, float) else res)
            return f"It's {formatted}."
    except Exception:
        return None
    return None


def window_text(h, fn="GetWindowTextW"):
    buf = ctypes.create_unicode_buffer(256)
    getattr(u32, fn)(h, buf, 256)
    return buf.value


def list_windows():
    """App windows the taskbar would show: [(hwnd, title)], most recently used first."""
    if sys.platform != "win32":
        return []
    out = []

    def check(h, _):
        if (u32.IsWindowVisible(h) and not u32.GetWindow(h, 4) and u32.GetWindowTextLengthW(h)  # 4 = GW_OWNER
                and not u32.GetWindowLongW(h, -20) & 0x80):                                     # TOOLWINDOW
            cloaked = ctypes.c_int()  # hidden UWP / other-desktop windows are "cloaked"
            dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)
            title = window_text(h)
            if not cloaked.value and title not in ("Program Manager", "ZEHEN"):
                out.append((h, title))
        return True

    u32.EnumWindows(WNDENUMPROC(check), 0)
    return out


def window_label(title):
    for sep in (" - ", " — ", " – "):  # Chrome/Edge use " - "; Firefox/Notion use " — "
        if sep in title:
            doc, _, app = title.rpartition(sep)
            return f"{app[:22]}\n{doc[:26]}".strip()
    return title[:22].strip()


def focus_window(h):
    if u32.IsIconic(h):
        u32.ShowWindow(h, 9)  # SW_RESTORE
    u32.SwitchToThisWindow(h, True)  # unlike SetForegroundWindow, works from a background app


def window_cmd(cmd):
    """Maximize / minimize / close the window you were using (the HUD never takes focus, so it's foreground)."""
    h = u32.GetForegroundWindow()
    if not h or window_text(h, "GetClassNameW") in ("Progman", "WorkerW", "Shell_TrayWnd"):
        return  # desktop or taskbar: closing it would open the shutdown dialog
    if cmd == "close":
        u32.PostMessageW(h, 0x0010, 0, 0)  # WM_CLOSE: the app can still ask to save
    else:
        u32.ShowWindow(h, 3 if cmd == "max" else 6)


def installed_apps():
    """Everything in the Start menu (desktop + Store apps): [(name, app_id)]."""
    if sys.platform != "win32":
        return []
    ps = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, encoding="utf-8",
                         timeout=60, creationflags=0x08000000).stdout  # CREATE_NO_WINDOW: no console flash
    apps = json.loads(out or "[]")
    apps = [apps] if isinstance(apps, dict) else apps
    return [(a["Name"].strip(), a["AppID"]) for a in apps
            if isinstance(a, dict) and a.get("Name") and a.get("AppID") and not a["AppID"].startswith("http")]


def launch(app_id):
    os.startfile("shell:AppsFolder\\" + app_id)


def fold(s):
    """Lowercase with accents stripped ('Paramètres' -> 'parametres', 'Caméra' -> 'camera')."""
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower().strip()) if not unicodedata.combining(c))


def search_apps(apps, query, n=5):
    """Best app matches for handwritten text. Fuzzy and accent-insensitive: 'spotlfy' -> Spotify,
    'parametres' -> Paramètres."""
    q = fold(query)
    if not q:
        return []
    score = lambda name: (2 if (f := fold(name)).startswith(q) else 1.5 if q in f
                          else difflib.SequenceMatcher(None, q, f[:len(q) + 2]).ratio())
    ranked = sorted(apps, key=lambda a: -score(a[0]))
    return [a for a in ranked if score(a[0]) >= 0.75][:n]


def recognize(strokes, w, h, timeout=5.0):
    """Windows' built-in handwriting recognition (offline). strokes: lists of (x, y) screen fractions.
    Returns candidates, best first: the whole text, then alternatives when it's a single word.
    Polls the result instead of `await`ing it: asyncio's WinRT callback randomly never fired (about half
    the time), which froze the pad. Call it on a worker thread; it sleeps while Windows works."""
    from winrt.windows.foundation import AsyncStatus, Point
    from winrt.windows.ui.input.inking import (InkRecognitionTarget, InkRecognizerContainer,
                                               InkStrokeBuilder, InkStrokeContainer)
    builder, box = InkStrokeBuilder(), InkStrokeContainer()
    for s in strokes:
        s = s if len(s) > 1 else s + [(s[0][0] + 0.002, s[0][1])]  # a tap is a dot (the i in "hi")
        box.add_stroke(builder.create_stroke([Point(x * w, y * h) for x, y in s]))
    recognizer = InkRecognizerContainer()  # keep a reference until the result is in
    op = recognizer.recognize_async(box, InkRecognitionTarget.ALL)
    give_up = time.monotonic() + timeout
    while op.status == AsyncStatus.STARTED:
        if time.monotonic() > give_up:
            op.cancel()
            raise RuntimeError("handwriting took too long; try again")
        time.sleep(0.01)
    words = [c for c in (list(r.get_text_candidates()) for r in op.get_results()) if c]
    if not words:
        return []
    return [" ".join(c[0] for c in words)] + (words[0][1:4] if len(words) == 1 else [])


# --- Voice: say "Zehen, ...", a free LLM turns it into actions on your PC ---

DATA = Path.home() / ".zehen"  # models downloaded on first use live here
VOSK_URL = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"  # 40 MB, Apache-2.0
VOSK_DIR = DATA / "vosk-model-small-en-us-0.15"
LOCAL_URL = "https://huggingface.co/unsloth/Qwen3-1.7B-GGUF/resolve/main/Qwen3-1.7B-Q4_K_M.gguf"  # 1.1 GB, Apache-2.0
LOCAL_FILE = DATA / "Qwen3-1.7B-Q4_K_M.gguf"
LLAMA_WHEELS = "https://abetlen.github.io/llama-cpp-python/whl/cpu"  # prebuilt, so no compiler is needed
# her voice: Kokoro-82M (Apache-2.0), a natural neural voice that runs offline; 120 MB, downloaded on first use
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KOKORO_FILES = ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin")
VOICE_NAME = "af_heart"  # other female voices in the pack: af_bella, af_nicole, af_sarah, af_sky, bf_emma, bf_isabella
VOICE_PRESETS = [("Heart", "af_heart"), ("Heart+Bella", "af_heart:0.7+af_bella:0.3"),
                 ("Bella", "af_bella"), ("Sky", "af_sky"), ("Emma", "bf_emma")]
SPEED_PRESETS = [0.95, 1.02, 1.10]


def list_input_devices():
    """Return [(None, 'System Default'), (idx, name), ...] for available Windows audio input devices."""
    devs, seen = [(None, "System Default")], set()
    try:
        import sounddevice as sd
        for i, d in enumerate(sd.query_devices()):
            if d.get("max_input_channels", 0) > 0:
                name = str(d.get("name", f"Mic {i}")).strip()
                if name not in seen and "Sound Mapper" not in name:
                    seen.add(name)
                    devs.append((i, name[:26]))
                if len(devs) >= 7:
                    break
    except Exception:
        pass
    return devs
# Vosk's small model has no word "zehen" (it hears "the him"), but it hears "Zehen" as "zane" every time and almost
# nothing else as "zane", so that is the wake grammar. Say it differently? Set "wake": ["your", "spellings"] in the config
WAKE_WORDS = ["zane", "zain", "zayn", "zen", "hey zane", "hey zain", "hey zayn", "hey zen",
              "ok zane", "ok zen", "okay zane", "okay zen"]
GREETINGS = ["Good {part}. Noor online, running on electricity and mild sarcasm. Say Zehen, and I'll handle the rest.",
             "Good {part}. Systems nominal, ego slightly inflated. Say Zehen whenever you need me.",
             "Good {part}. I'm Noor. I do the clicking, you take the credit. Just say Zehen.",
             "Good {part}. Noor reporting for duty. No coffee break required. Say Zehen.",
             "Online and unreasonably cheerful. I'm Noor. Say Zehen, and I'll make your computer behave.",
             "Good {part}. Noor here. Fully charged, vaguely overqualified. Say Zehen."]
WAKE_SPELLINGS = ["zehen", "zen", "zane", "zayn", "zain", "zahen", "zahan", "sehen", "sehan",
                  "zayan", "sen", "zayed", "zhen", "zeen", "jehan", "jayen", "zehn"]
WAKE_STABLE = 2  # Silero VAD gates non-speech, so 2 frames (~0.2 s) is crisp without dropping short wakes
WAKE_LIKE = {"hey", "ok", "okay", "zain", "zayn", "zane", "zen", "the", "then", "this", "he", "hes", "him",
             "head", "hen", "sane", "said", "saint", "zayed", "a", "is", "seen", "jane", "shane"}
DANGLING_WORDS = {"open", "close", "play", "search", "for", "type", "click", "on", "to", "in", "at", "from",
                  "with", "and", "or", "the", "a", "my", "go", "switch", "find", "set", "start", "show",
                  "read", "tell", "me", "about", "what", "how", "who", "when", "where", "why", "can", "you"}
HALLUCINATIONS = {"thank you for watching", "thanks for watching", "please subscribe",
                  "subscribe to my channel", "like and subscribe", "subtitles by", "amara.org",
                  "translated by", "mbc news", "bye bye"}
# a key's prefix says which free service it's from; any OpenAI-compatible endpoint also works via "llm" in the config.
# Free tiers change (Groq dropped Llama 3.3 from its free plan in 2026): override "model" in the config if one goes
PROVIDER_DEFAULTS = {"Groq": ("https://api.groq.com/openai/v1", "openai/gpt-oss-120b"),
                     "Gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-flash-latest"),
                     "OpenRouter": ("https://openrouter.ai/api/v1", "openrouter/free"),
                     "NVIDIA": ("https://integrate.api.nvidia.com/v1", "nvidia/nemotron-3.5-lightning-30b-a3b"),
                     "Ollama": ("http://localhost:11434/v1", ""),  # on this PC: the model is whichever you pulled
                     "OpenAI": ("https://api.openai.com/v1", "gpt-4o-mini")}
KEY_PREFIXES = [("gsk_", "Groq"), ("AIza", "Gemini"), ("sk-or-", "OpenRouter"), ("nvapi-", "NVIDIA"),
                ("sk-", "OpenAI")]  # longest first
PROVIDER_NAMES = ["Auto-detect", *PROVIDER_DEFAULTS, "Custom"]  # Custom: any OpenAI-compatible service
# where to get each brain, and the honest catch (checked against each service's own pages, December 2026)
PROVIDER_INFO = {
    "Groq": ("https://console.groq.com/keys", "Free, no card, very fast. Also gives ZEHEN its sharpest hearing."),
    "Gemini": ("https://aistudio.google.com/apikey",
               "Free tier, no card, and it can see your screen. Google may use free-tier chats to improve its products."),
    "OpenRouter": ("https://openrouter.ai/settings/keys", "Free models, a limited number of requests a day."),
    "NVIDIA": ("https://build.nvidia.com/settings/api-keys",
               "Free to try, about 40 requests a minute. Needs a phone number. Meant for trying, not business use."),
    "Ollama": ("https://ollama.com/download",
               "Open source, runs on this PC: free forever, private, no key. Install it, then run: ollama pull qwen3:4b"),
    "OpenAI": ("https://platform.openai.com/api-keys", "Paid by use. Can see your screen."),
    "Custom": ("", "Any OpenAI-compatible service: enter its address and model below."),
    "Auto-detect": ("", "ZEHEN tells the service from the key. Pick one above to see where to get a free key.")}
KEY_PAGE = PROVIDER_INFO["Groq"][0]
ASK_SYSTEM = """You are NOOR, the voice assistant that runs this Windows PC for its owner, and you also just talk with them.
Speak the way a warm, quick, dry-witted person does: natural sentences, contractions, no lists, no markdown, no emoji.
Do the job first, then (only sometimes, and only if it is natural) add a short light remark. Never use "sir" or "madam".
Always reply in English, even when a word in the request looks like another language.
The request was transcribed from speech and may contain mishearings, wrong spellings or missing words: work out what
the user most likely meant, using the installed apps and open windows. If it is truly unclear, ask one short question.
Before acting, work out what the user really wants (what "this", "it", "the first one" refer to, what a mishearing
probably was) and write it in "think", in a few words.
Reply with ONE JSON object and nothing else:
{"think": "<what the user really wants, in a few words>", "say": "<what you say out loud: a 2 to 6 word confirmation, or a real answer of 1 or 2 sentences when asked a question>", "do": [ACTION, ...], "done": true}
Never reply with just "Done": say what you did ("Opened Spotify."). Never add filler like "let me know if you need anything else". Ask a question back only when you truly need the answer.
ACTION is an object with exactly one key:
{"open_app": "<app name>"}  {"focus_window": "<part of an open window's title>"}  {"open_url": "https://..."}
{"search_web": "<query>"}  {"type": "<text to type>"}  {"press": "<key or combo like ctrl+t or win+d>"}
{"window": "max"|"min"|"close"}  {"volume": "up"|"down"}  {"media": "playpause"|"nexttrack"|"prevtrack"}
{"open_folder": "desktop"|"downloads"|"documents"|"pictures"|"music"|"videos"}
{"play": "first"|"2"|"<words from a video's title>"} plays a video on the page, or finds it on YouTube
{"focus_input": "search"|"message"|"address"} puts the cursor in that box; {"dictate": "on"} then types what the user says
{"tab": "<words from a browser tab's title>"}  {"switch": "<words from a window or tab title>"}  switch tabs and windows
{"powershell": "<command>"}  runs hidden as the user and returns its output: use it for anything else on Windows
(files, folders, settings, processes, network, installs).
{"wait": "<seconds, max 5>"}  {"ui_list": ""} returns the names of what you can click in the window in front
{"ui_map": ""} maps clickable & input controls as numbered [id] items (and annotated boxes when vision works): use for icon buttons, duplicate names, or forms.
{"click": "<name from ui_list>"} clicks it.  {"click_id": "<id from ui_map>"} clicks that numbered element.
{"fill_id": "<id>: <text>"} focuses and types into that numbered field.
{"fill_form": "<id_or_label>=<value> | ..."} fills multiple fields/checkboxes at once (never auto-submit payments/logins: ask first).
{"extract": "<what to pull and optional csv/json/clipboard>"} pulls structured data/tables from the active screen and copies/saves it.
{"workflow": "run:<name>|save:<name>|list|delete:<name>"} replays or manages saved multi-step routines.
{"scroll": "down 6"|"up 6"|"top"|"bottom"}  {"zoom": "in"|"out"}
{"mouse": "click"|"double"|"right"} clicks wherever the pointer is now (the user points with their hand).
{"move": "<words on screen>"} moves the mouse there without clicking.
{"click_text": "<words you can see on screen>"} clicks those words wherever they are, even in pictures or apps with no
accessible names.  {"read_screen": ""} returns the visible text of the window in front.
You may be given the user's screen: the front window, any selected text, the visible text, and sometimes a picture.
Use it to answer "what is this", "summarise this", "explain this error", "reply to this". To rewrite, fix or translate
selected text, put the new text in a type action: typing replaces the selection.
To work inside an app: open_app, wait, ui_map (or ui_list), click_id/fill_id/fill_form, press enter.
Set "done": false when you must read an output (powershell, ui_list, ui_map) before the next step. At most 5 actions per step.
Chat, questions, advice, jokes and facts: answer in "say" and leave "do" empty. Act, don't ask permission."""
PLEASANT = {"thank you", "thanks", "thank you so much", "thanks a lot", "ok", "okay", "cool", "nice", "great", "good", "awesome",
            "perfect", "bye", "goodbye", "that's all", "no thanks", "fine", "alright", "got it", "hmm", "yes", "no",
            "yeah", "yep", "nope", "sure", "right", "oh", "wow", "hello", "hi", "hey"}
BLOCKED_PATTERNS = [
    (r"\b(format[- ]volume|clear-disk|initialize-disk)\b|format\s+[a-z]:", "Disk format commands are blocked for system safety"),
    (r"remove-item\s+.*[cC]:\\(windows|system32|\*|\s*$)|rmdir\s+/[sS]\s+.*[cC]:\\(windows|system32)?$", "Critical system directory deletion is blocked"),
    (r"set-mppreference\s+-disablerealtime|disableantispyware", "Modifying system security and antivirus policies is blocked"),
    (r"remove-item.*[cC]:\\users\\?\*", "Bulk user directory deletion is blocked"),
]

CONFIRM_PATTERNS = [
    (r"\b(remove-item|del|rmdir|rd|erase|clear-content)\b", "delete files or directories"),
    (r"\b(stop-computer|restart-computer|shutdown(\.exe)?\s+/[sSrR])\b", "shutdown or restart the computer"),
    (r"\b(stop-process|taskkill(\.exe)?)\b", "terminate running processes"),
]


def audit_action_safety(kind, v):
    """Safety firewall: blocks catastrophic system destruction and requires confirmation for destructive actions."""
    if kind == "empty_recycle_bin":
        return "needs_confirmation", "empty the recycle bin"
    if kind == "powershell":
        cmd = v.strip()
        for pat, reason in BLOCKED_PATTERNS:
            if re.search(pat, cmd, re.I):
                return "blocked", reason
        for pat, desc in CONFIRM_PATTERNS:
            if re.search(pat, cmd, re.I):
                return "needs_confirmation", desc
    return "safe", None


ACTIONS = {"open_app", "focus_window", "open_url", "search_web", "type", "press", "window", "volume", "media",
           "powershell", "wait", "ui_list", "ui_map", "click", "click_id", "fill_id", "fill_form", "extract",
           "workflow", "scroll", "mouse", "zoom", "open_folder", "tab", "switch", "play",
           "focus_input", "dictate", "system_info", "clipboard", "empty_recycle_bin", "timer", "network", "open_download",
           "click_text", "read_screen", "move"}
FOLDERS = {"desktop": "shell:Desktop", "downloads": "shell:Downloads", "documents": "shell:Personal",
           "pictures": "shell:My Pictures", "music": "shell:My Music", "videos": "shell:My Video"}
WORKFLOWS_FILE = DATA / "workflows.json"
MAX_STEPS = 8
_local, _local_lock, _tts, _local_used = None, threading.Lock(), None, 0.0
_stt_lock, _tts_lock = threading.Lock(), threading.Lock()


def fetch(url, dest, unzip=False, progress=lambda done, size: None):
    """Download once into ~/.zehen. Refuses up front when the disk can't hold it."""
    DATA.mkdir(exist_ok=True)
    part = dest.with_suffix(f".{threading.get_ident()}.part")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ZEHEN"}), timeout=30) as r:
            size, free = int(r.headers.get("Content-Length", 0)), shutil.disk_usage(DATA).free
            if free < size + 5e8:
                raise RuntimeError(f"Needs {(size + 5e8) / 1e9:.1f} GB free on this drive, you have {free / 1e9:.1f} GB")
            with open(part, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
                    progress(f.tell(), size)
        if unzip:
            with zipfile.ZipFile(part) as z:
                z.extractall(DATA)
        else:
            part.replace(dest)
    finally:
        part.unlink(missing_ok=True)


def _unload_when_idle():
    """The offline brain is about 2 GB in memory: let it go after three quiet minutes, reload on the next request."""
    global _local
    while _local is not None:
        time.sleep(20)
        if time.monotonic() - _local_used > 60 and _local_lock.acquire(blocking=False):
            try:
                brain, _local = _local, None
                try:
                    brain.close()
                except Exception:
                    pass
                del brain
                import gc
                gc.collect()
                trim_memory()
            finally:
                _local_lock.release()


def local_llm(note=lambda s, frac=None: None, load=True):
    """The offline brain: Qwen3 1.7B through llama.cpp. Installed and downloaded on first use, free forever.
    load=False only makes sure it is installed and downloaded (first-run setup), without using the memory."""
    global _local, _local_used
    _local_used = time.monotonic()
    if _local is None:
        try:
            from llama_cpp import Llama
        except ImportError:
            if getattr(sys, "frozen", False):
                raise RuntimeError("The offline brain needs the Python install, not the .exe: paste a free key")
            note("Installing the offline brain…")
            if subprocess.run([sys.executable, "-m", "pip", "install", "llama-cpp-python", "--only-binary=:all:",
                               "--extra-index-url", LLAMA_WHEELS], capture_output=True,
                              creationflags=0x08000000).returncode:
                raise RuntimeError("Couldn't install the offline brain: paste a free key instead")
            from llama_cpp import Llama
        if not LOCAL_FILE.exists():
            fetch(LOCAL_URL, LOCAL_FILE, progress=lambda d, n: note(
                f"Downloading brain {d / 1e6:.0f}/{n / 1e6:.0f} MB", d / n if n else None))
        if not load:
            return None
        note("Waking the offline brain…")
        _local = Llama(model_path=str(LOCAL_FILE), n_ctx=2048, n_batch=256, n_threads=max(2, (os.cpu_count() or 4) // 2),
                       verbose=False)  # 2048 tokens is plenty for one request, and half the memory of 4096
        threading.Thread(target=_unload_when_idle, daemon=True).start()
    return _local


_stt = None
WHISPER_URL = "https://huggingface.co/Systran/faster-whisper-%s/resolve/main/"
WHISPER_FILES = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")


def stt_engine(cfg, note=lambda s, frac=None: None):
    """Whisper through faster-whisper, int8 on the CPU: about 0.4 s for a spoken command, 145 MB, downloaded once.
    It copes with accents, spells names properly and is told your app and window names, so "Jupyter" stays Jupyter."""
    global _stt, _stt_used
    with _stt_lock:
        _stt_used = time.monotonic()
        if _stt is None:
            name = cfg.get("stt_model", "base.en")  # tiny.en is quicker, small.en is sharper (480 MB)
            try:
                from faster_whisper import WhisperModel
            except ImportError:
                if getattr(sys, "frozen", False):
                    raise RuntimeError("Speech recognition needs the Python install, not the .exe")
                note("Installing speech recognition…")
                if subprocess.run([sys.executable, "-m", "pip", "install", "faster-whisper"], capture_output=True,
                                  creationflags=0x08000000).returncode:
                    raise RuntimeError("Couldn't install speech recognition")
                from faster_whisper import WhisperModel
            folder = DATA / ("whisper-" + name)
            folder.mkdir(parents=True, exist_ok=True)
            for f in WHISPER_FILES:
                if not (folder / f).exists():
                    fetch(WHISPER_URL % name + f, folder / f, progress=lambda d, n: note(
                        f"Downloading hearing {d / 1e6:.0f}/{n / 1e6:.0f} MB", d / n if n else None))
            _stt = WhisperModel(str(folder), device="cpu", compute_type="int8", cpu_threads=min(4, os.cpu_count() or 2))
        return _stt


def sane_transcript(text, hints=(), other=""):
    """False for what Whisper writes when there is nothing to hear: its hints read back, one phrase on repeat, or a
    long sentence where the other ear heard a word or two."""
    words = re.findall(r"[a-z0-9']+", text.lower())
    if not words:
        return False
    if len(words) >= 6 and len(set(words)) / len(words) < 0.5:
        return False
    hint_words = {w for h in hints for w in re.findall(r"[a-z0-9']+", h.lower())}
    if len(words) >= 3 and sum(w in hint_words for w in words) / len(words) > 0.6:
        return False
    return not (other and len(other.split()) <= 2 and len(words) > 6)


class HighPassFilter:
    """First-order ~80 Hz DC/rumble blocker (16 kHz) that removes laptop fan and AC hum before VAD/STT."""

    def __init__(self, alpha=0.969):
        self.alpha = float(alpha)
        self.prev_x = 0.0
        self.prev_y = 0.0

    def reset(self):
        self.prev_x = 0.0
        self.prev_y = 0.0

    def process(self, samples_f32):
        x = np.asarray(samples_f32, dtype=np.float64).reshape(-1)
        if not len(x):
            return np.empty(0, dtype=np.float32)
        out = np.empty(len(x), dtype=np.float32)
        a = self.alpha
        for s in range(0, len(x), 512):
            seg = x[s:s + 512]
            dx = np.empty(len(seg), dtype=np.float64)
            dx[0] = a * (seg[0] - self.prev_x)
            if len(seg) > 1:
                dx[1:] = a * (seg[1:] - seg[:-1])
            p = a ** np.arange(len(seg), dtype=np.float64)
            y = p * (a * self.prev_y + np.cumsum(dx / p))
            self.prev_x = float(seg[-1])
            self.prev_y = float(y[-1])
            out[s:s + 512] = y.astype(np.float32)
        return out


def resample_pcm16(pcm_bytes, src_rate, dst_rate=16000):
    """Linearly resample mono int16 PCM bytes from src_rate to dst_rate."""
    if not pcm_bytes or not src_rate or src_rate == dst_rate:
        return pcm_bytes
    x = np.frombuffer(pcm_bytes, np.int16).astype(np.float32)
    if len(x) < 2:
        return pcm_bytes
    n_out = max(1, int(round(len(x) * dst_rate / src_rate)))
    pos = np.linspace(0.0, len(x) - 1, n_out, dtype=np.float64)
    y = np.interp(pos, np.arange(len(x), dtype=np.float64), x)
    return np.clip(np.round(y), -32768, 32767).astype(np.int16).tobytes()


def normalize_pcm(pcm, target_peak=0.85, max_gain=8.0):
    """Peak-normalize 16-bit PCM while leaving pure silence untouched so room noise isn't amplified."""
    if not pcm:
        return pcm
    x = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
    if not len(x):
        return pcm
    x = x - float(np.mean(x))
    peak = float(np.percentile(np.abs(x), 99.5))
    if peak < 0.008:
        return pcm
    gain = min(max_gain, target_peak / max(peak, 1e-6))
    y = np.clip(x * gain, -0.98, 0.98)
    return (y * 32767.0).astype(np.int16).tobytes()


class SileroStreamVAD:
    """Streaming frame-by-frame Silero VAD v6 (512 samples / 32 ms at 16 kHz) using faster-whisper's bundled ONNX."""

    def __init__(self):
        self._model = None
        try:
            from faster_whisper.vad import get_vad_model
            self._model = get_vad_model()
        except Exception:
            self._model = None
        self.reset()

    def reset(self):
        self.h = np.zeros((1, 1, 128), dtype=np.float32)
        self.c = np.zeros((1, 1, 128), dtype=np.float32)
        self.ctx = np.zeros(64, dtype=np.float32)

    def prob(self, frame_f32):
        x = np.asarray(frame_f32, dtype=np.float32).reshape(-1)
        if not len(x):
            return 0.0
        if self._model is None:
            rms = float(np.sqrt(np.mean(x * x)))
            return min(1.0, max(0.0, (rms - 0.012) / 0.06))
        if len(x) != 512:
            best = 0.0
            for i in range(0, len(x), 512):
                chunk = x[i:i + 512]
                if len(chunk) < 512:
                    chunk = np.pad(chunk, (0, 512 - len(chunk)))
                best = max(best, self.prob(chunk))
            return best
        inp = np.concatenate((self.ctx, x))[None, :]
        out, self.h, self.c = self._model.session.run(None, {"input": inp, "h": self.h, "c": self.c})
        self.ctx = x[-64:].copy()
        return float(out.flat[0])


def strip_wake_prefix(text):
    """Remove leading wake-word forms ('Hey Zehen,', 'Zehenclick', 'the hen', 'He's a hen', etc.). Returns (cleaned, matched_wake)."""
    s = (text or "").strip()
    if not s:
        return "", False
    matched = False
    # Fused forms like "Zehenclick" or "Hey Zehenopen"
    m_fused = re.match(r"^(?:(?:hey|ok|okay)[\s,]+)?(?:zehen|zehn|zahen|zahan|sehen|sehan)([a-z]{2,}.*)$", s, flags=re.I)
    if m_fused:
        return m_fused.group(1).lstrip(" ,.:!-"), True
    # Multi-word Whisper homophones for "Hey Zehen" / "Zehen"
    m_hom = re.match(r"^(?:(?:hey|hi|ok|okay)[\s,]+)?(?:he's\s+a\s+hen|he\s+is\s+a\s+hen|is\s+a\s+hen|his\s+hen|the\s+hen|the\s+him|a\s+hen)(?:[\s,.:!-]+(.*))?$",
                     s, flags=re.I)
    if m_hom:
        return (m_hom.group(1) or "").strip(), True
    # Optional greeting word before wake word
    greetings = {"hey", "hi", "ok", "okay"}
    exact_wake = set(WAKE_SPELLINGS)
    fuzzy_wake = [w for w in WAKE_SPELLINGS if len(w) >= 4]
    def is_wake_tok(tok):
        if tok in exact_wake:
            return True
        return len(tok) >= 4 and bool(difflib.get_close_matches(tok, fuzzy_wake, 1, 0.72))
    # Peel greeting + wake, or "the hen/him", or up to 2 wake tokens
    for _ in range(3):
        first, _, rest = s.partition(" ")
        t0 = re.sub(r"^[^a-z0-9']+|[^a-z0-9']+$", "", first.lower())
        if not t0:
            break
        if not matched and t0 in greetings and rest:
            second = rest.lstrip(" ,.:!-").partition(" ")[0]
            t1 = re.sub(r"^[^a-z0-9']+|[^a-z0-9']+$", "", second.lower())
            if is_wake_tok(t1) or t1 == "the":
                s = rest.lstrip(" ,.:!-")
                matched = True
                continue
        if t0 == "the" and rest:
            second, _, rest2 = rest.lstrip(" ,.:!-").partition(" ")
            t1 = re.sub(r"^[^a-z0-9']+|[^a-z0-9']+$", "", second.lower())
            if t1 in {"hen", "him", "head", "end"}:
                s = rest2.lstrip(" ,.:!-")
                matched = True
                continue
        if is_wake_tok(t0):
            s = rest.lstrip(" ,.:!-") if rest else ""
            matched = True
            continue
        break
    return s.strip(), matched


def is_hallucination(text, speech_s=1.0):
    """True when Whisper emitted a known phantom silence phrase instead of real user speech."""
    norm = " ".join(re.sub(r"[^\w\s']", " ", (text or "").lower()).split())
    if not norm:
        return True
    if any(h in norm for h in HALLUCINATIONS):
        return True
    if speech_s < 0.45 and norm in {"thank you", "thanks", "you", "bye", "mbc", "peace"}:
        return True
    return False


def clean_for_speech(text):
    """Strip markdown, shrink URLs to domains, and expand symbols so TTS reads replies naturally."""
    s = (text or "").strip()
    if not s:
        return ""
    s = re.sub(r"```[\s\S]*?```", " ", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"\*\*([^*]+)\*\*|\*([^*]+)\*|__([^_]+)__|~~([^~]+)~~", lambda m: next(g for g in m.groups() if g is not None), s)
    s = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", s)
    s = re.sub(r"https?://(?:www\.)?([^/\s]+)\S*", r"\1", s)
    s = re.sub(r"(\d+)\s*%", r"\1 percent", s)
    s = s.replace("&", " and ")
    return " ".join(s.split())


def split_sentences(text):
    """Split cleaned text into speakable sentence chunks, keeping the first chunk brisk for low latency."""
    s = clean_for_speech(text)
    if not s:
        return []
    prefix_abbr = r"\b(Dr|Mr|Mrs|Ms|Prof|Sr|Jr|St|vs|No|U\.S|U\.K|e\.g|i\.e)\."
    end_abbr = r"\b(etc|a\.m|p\.m)\.(?!\s+[A-Z])"
    marked = re.sub(prefix_abbr, lambda m: m.group(0)[:-1] + "\x00", s, flags=re.I)
    marked = re.sub(end_abbr, lambda m: m.group(0)[:-1] + "\x00", marked, flags=re.I)
    marked = re.sub(r"(?<=\d)\.(?=\d)", "\x00", marked)
    raw = [p.replace("\x00", ".").strip() for p in re.split(r"(?<=[.!?])\s+|\n+", marked) if p.strip()]
    if not raw:
        return [s]
    # If the very first sentence is long, break once on a natural pause so audio starts fast
    if len(raw[0]) > 120:
        m = re.search(r"[,;—–]\s+", raw[0][28:115])
        if m:
            cut = 28 + m.end()
            raw = [raw[0][:cut].strip(), raw[0][cut:].strip(), *raw[1:]]
    out = []
    for chunk in raw:
        if out and len(chunk) < 6 and len(out[-1]) + len(chunk) < 140:
            out[-1] = out[-1] + " " + chunk
        else:
            out.append(chunk)
    return [c for c in out if c]


def hear_local(cfg, pcm, hints=()):
    """What was said, from 16 kHz int16 audio. Segments Whisper itself doubts are dropped."""
    pcm = normalize_pcm(pcm)
    x = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
    if len(x) < 3200:
        return ""
    prompt = "Zehen, voice commands for a PC assistant. " + ", ".join(h for h in list(hints)[:14] if h)[:260]
    segs, _ = stt_engine(cfg).transcribe(
        x, language=cfg.get("language", "en"), beam_size=2, temperature=0, without_timestamps=True,
        vad_filter=False, initial_prompt=prompt, condition_on_previous_text=False)
    return " ".join(g.text.strip() for g in segs if g.no_speech_prob < 0.65 and g.avg_logprob > -1.35).strip()


_tts_used = _stt_used = 0.0


def trim_memory():
    """Hand idle pages back to Windows so Task Manager shows what ZEHEN really needs right now."""
    if sys.platform == "win32":
        k = ctypes.windll.kernel32
        k.SetProcessWorkingSetSize(k.GetCurrentProcess(), ctypes.c_size_t(-1), ctypes.c_size_t(-1))


def memory_keeper():
    """Runs for the life of the app: Noor's voice and ear (about 300 MB between them) are dropped after two idle minutes
    and reload in 1 to 2 s, which is hidden behind you speaking; after a quiet minute the working set is trimmed."""
    global _tts, _stt
    import gc
    while True:
        time.sleep(20)
        now = time.monotonic()
        if _tts is not None and now - _tts_used > 900 and _tts_lock.acquire(blocking=False):
            try:
                _tts = None
                gc.collect()
            finally:
                _tts_lock.release()
        if _stt is not None and now - _stt_used > 900 and _stt_lock.acquire(blocking=False):
            try:
                _stt = None
                gc.collect()
            finally:
                _stt_lock.release()
        if now - max(_tts_used, _stt_used, _local_used) > 60:
            trim_memory()


def tts_engine():
    global _tts, _tts_used
    with _tts_lock:
        _tts_used = time.monotonic()
        if _tts is None:
            from kokoro_onnx import Kokoro
            for name in KOKORO_FILES:
                if not (DATA / name).exists():
                    fetch(KOKORO_URL + name, DATA / name)
            _tts = Kokoro(str(DATA / KOKORO_FILES[0]), str(DATA / KOKORO_FILES[1]))
        return _tts


NAMES = {"noor": "नूर", "zehen": "ज़ेहेन"}  # an English voice reads "Noor" as "nor": say them from Hindi spelling instead


def tts_phonemes(tts, text):
    """Phonemes for the voice: Devanagari runs (and our names, swapped to Devanagari) are read as Hindi, the rest
    as English, so "I'm Noor" comes out "nuur", not "nor"."""
    for en, hi in NAMES.items():
        text = re.sub(rf"\b{en}\b", hi, text, flags=re.I)
    return " ".join(tts.tokenizer.phonemize(p, "hi" if "\u0900" <= p.strip()[0] <= "\u097f" else "en-us")
                    for p in re.findall(r"[\u0900-\u097f]+|[^\u0900-\u097f]+", text) if p.strip())


def llm_endpoint(cfg):
    """(base_url, model, key) from the config or env, or None: then the offline model answers."""
    c = cfg.get("llm", {})
    key = c.get("api_key") or os.environ.get("ZEHEN_API_KEY", "")
    if not key:
        return None
    url, model = PROVIDER_DEFAULTS.get(provider_of(key, c), PROVIDER_DEFAULTS["Groq"])
    return c.get("base_url") or url, c.get("model") or model, key


def provider_of(key, llm=None):
    """Which service a key belongs to: the one you picked, else its prefix, else None."""
    chosen = (llm or {}).get("provider", "")
    return chosen if chosen in PROVIDER_DEFAULTS else next((n for p, n in KEY_PREFIXES if key.startswith(p)), None)


def verify_key(key, provider="Auto-detect", base_url="", model=""):
    """Ask the service one tiny question with this key. {ok, message, provider, base_url, model}: never raises."""
    name = provider if provider in PROVIDER_DEFAULTS else (provider_of(key) if provider == "Auto-detect" else None)
    url, mdl = PROVIDER_DEFAULTS.get(name, ("", ""))
    url, mdl = (base_url or url).strip(), (model or mdl).strip()
    label = name or "this service"
    out = {"ok": False, "provider": name or "Custom", "base_url": url, "model": mdl}
    if name == "Ollama" and not mdl:  # the model on this PC: the first one you pulled
        try:
            with urllib.request.urlopen(url.rstrip("/") + "/models", timeout=5) as r:
                mdl = out["model"] = next((m["id"] for m in json.load(r).get("data", [])), "")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError):
            out["message"] = ("Ollama isn't running on this PC. Install it from ollama.com/download, "
                              "then run: ollama pull qwen3:4b")
            return out
        if not mdl:
            out["message"] = "Ollama is running but has no model yet. Run: ollama pull qwen3:4b"
            return out
    if not url or not mdl:
        out["message"] = ("Couldn't tell which service that key is for. Pick one from the list, or choose Custom and "
                          "enter its address and model.")
        return out
    req = urllib.request.Request(url.rstrip("/") + "/chat/completions", json.dumps(
        {"model": mdl, "max_tokens": 8, "messages": [{"role": "user", "content": "Reply with the single word OK"}]}
    ).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + key, "User-Agent": "ZEHEN"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            json.load(r)["choices"][0]
        out.update(ok=True, message=f"Verified: {label} answered with {mdl}.")
    except urllib.error.HTTPError as e:
        out["message"] = {401: f"{label} rejected this key.", 403: f"{label} rejected this key.",
                          404: f"The key may be fine, but {label} has no model called '{mdl}'. Set another.",
                          410: f"The key may be fine, but {label} retired the model '{mdl}'. Set another.",
                          429: ""}.get(e.code, f"{label} replied with error {e.code}.")
        if e.code == 429:  # a valid key that is out of free requests for now
            out.update(ok=True, message=f"Verified: {label} knows this key (free limit reached for the moment).")
    except (urllib.error.URLError, TimeoutError, OSError):
        out["message"] = "Couldn't reach the service. Check your connection and the address."
    except (KeyError, ValueError, IndexError):
        out["message"] = f"{label} answered, but not in the OpenAI format. Is the address right?"
    return out


def parse_plan(text):
    """Model reply -> (say, actions, done). Only known actions with plain string values survive. Small models
    wrap JSON in <think> tags or write {"open_app", "x"} for {"open_app": "x"}: both are repaired, and raw model
    text is never shown or spoken."""
    text = re.sub(r"<think>.*?(?:</think>|$)", "", text, flags=re.S).strip()
    if "{" not in text:
        return text[:200], [], True  # it just talked: that is the answer
    try:
        plan = json.loads(text[text.index("{"):text.rindex("}") + 1])
        do = plan.get("do", [])
        do = [do] if isinstance(do, dict) else do if isinstance(do, list) else []
        acts = [a for a in do if isinstance(a, dict) and len(a) == 1]
        say, done = str(plan.get("say", "")), plan.get("done", True) is not False
    except (ValueError, AttributeError, TypeError):
        m = re.search(r'"say"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
        say = m[1].replace('\\"', '"').replace("\\n", " ") if m else ""
        acts = [{k: v} for k, v in re.findall(r'\{\s*"(\w+)"\s*[:,]\s*"((?:[^"\\]|\\.)*)"\s*\}', text) if k != "say"]
        done = not re.search(r'"done"\s*:\s*false', text)
        if not say and not acts:
            return "Sorry, I couldn't work that one out.", [], True
    acts = [a for a in acts if next(iter(a)) in ACTIONS and isinstance(next(iter(a.values())), str)]
    return say[:200], acts[:5], done


# everyday commands that need no AI, so they are instant, work with no key and no internet, and never misfire
QUICK_KEYS = {"go back": "alt+left", "back": "alt+left", "go forward": "alt+right", "forward": "alt+right",
              "refresh": "f5", "reload": "f5", "new tab": "ctrl+t", "open new tab": "ctrl+t", "close tab": "ctrl+w",
              "next tab": "ctrl+tab", "previous tab": "ctrl+shift+tab", "copy": "ctrl+c", "paste": "ctrl+v",
              "cut": "ctrl+x", "undo": "ctrl+z", "redo": "ctrl+y", "select all": "ctrl+a", "save": "ctrl+s",
              "save it": "ctrl+s", "find": "ctrl+f", "enter": "enter", "press enter": "enter", "escape": "esc",
              "cancel": "esc", "press escape": "esc", "tab": "tab", "delete": "delete", "backspace": "backspace",
              "page down": "pagedown", "page up": "pageup", "full screen": "f11", "fullscreen": "f11",
              "switch window": "alt+tab", "switch app": "alt+tab", "show desktop": "win+d", "task view": "win+tab",
              "screenshot": "win+shift+s", "take a screenshot": "win+shift+s", "mute": "volumemute",
              "unmute": "volumemute", "mute it": "volumemute",
              "snap left": "win+left", "snap right": "win+right", "snap up": "win+up", "snap down": "win+down",
              "tile left": "win+left", "tile right": "win+right",
              "lock pc": "win+l", "lock screen": "win+l", "lock computer": "win+l",
              "task manager": "ctrl+shift+esc", "open task manager": "ctrl+shift+esc",
              "file explorer": "win+e", "open file explorer": "win+e",
              "settings": "win+i", "open settings": "win+i", "windows settings": "win+i"}
QUICK_WORDS = {"play": "playpause", "pause": "playpause", "resume": "playpause", "play pause": "playpause",
               "pause music": "playpause", "play music": "playpause", "stop music": "playpause",
               "pause it": "playpause", "play it": "playpause", "next song": "nexttrack", "next track": "nexttrack",
               "skip": "nexttrack", "skip song": "nexttrack", "next": "nexttrack", "previous song": "prevtrack",
               "previous track": "prevtrack", "last song": "prevtrack", "previous": "prevtrack"}


QUICK_HEARD = {"scrawl": "scroll", "scrolling": "scroll", "scrolled": "scroll", "scrolls": "scroll", "clicks": "click",
               "clicked": "click", "clique": "click", "klick": "click", "clic": "click", "quick": "click", "opened": "open",
               "opening": "open", "opens": "open"}
SPLIT_WORDS = [("you tube", "youtube"), ("g mail", "gmail"), ("face book", "facebook"), ("insta gram", "instagram"),
               ("git hub", "github"), ("chat gpt", "chatgpt"), ("net flix", "netflix"), ("link din", "linkedin"),
               ("what's app", "whatsapp"), ("whats app", "whatsapp"), ("note pad", "notepad")]
QUICK_PHRASES = [*QUICK_KEYS, *QUICK_WORDS, "scroll down", "scroll up", "scroll down a lot", "scroll up a lot", "click",
                 "double click", "right click", "zoom in", "zoom out", "volume up", "volume down", "close window",
                 "minimize", "maximize", "battery", "battery level", "ram usage", "memory usage",
                 "read clipboard", "what app is this", "network status", "timer status", "cancel timer", "open latest download"]


SITES = {"youtube": "https://www.youtube.com", "gmail": "https://mail.google.com", "google": "https://www.google.com",
         "facebook": "https://www.facebook.com", "instagram": "https://www.instagram.com", "twitter": "https://x.com",
         "github": "https://github.com", "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai",
         "netflix": "https://www.netflix.com", "amazon": "https://www.amazon.com", "wikipedia": "https://www.wikipedia.org",
         "reddit": "https://www.reddit.com", "linkedin": "https://www.linkedin.com", "maps": "https://maps.google.com",
         "google maps": "https://maps.google.com", "google drive": "https://drive.google.com",
         "whatsapp web": "https://web.whatsapp.com", "stack overflow": "https://stackoverflow.com",
         "twitch": "https://www.twitch.tv", "pinterest": "https://www.pinterest.com", "outlook": "https://outlook.live.com"}


def _quick_one(t, text, apps):
    """One everyday command, already lower-cased and cleaned: (what to show, [actions]) or None."""
    if t in QUICK_KEYS:
        return t.capitalize(), [{"press": QUICK_KEYS[t]}]
    if t in QUICK_WORDS:
        return "Media: " + t, [{"media": QUICK_WORDS[t]}]
    if m := re.fullmatch(r"(?:scroll|go|move) (down|up)(?: (a lot|a bit|a little|more|fast|slightly|slowly))?", t):
        amount = {"a lot": 15, "more": 10, "fast": 15, "a bit": 3, "a little": 3, "slightly": 2, "slowly": 2}.get(m[2], 6)
        return "Scrolling " + m[1], [{"scroll": f"{m[1]} {amount}"}]
    if m := re.fullmatch(r"(?:scroll |go )?(?:to )?(?:the )?(top|bottom)(?: of the page)?", t):
        return "Scrolling to the " + m[1], [{"scroll": m[1]}]
    if re.fullmatch(r"(?:left |single )?(?:click|tap)(?: (?:it|this|that|on it))?|select (?:it|this|that)|press it", t):
        return "Click", [{"mouse": "click"}]
    if re.fullmatch(r"double (?:click|tap)(?: (?:it|this|that))?|open (?:it|this|that)", t):
        return "Double click", [{"mouse": "double"}]
    if re.fullmatch(r"right (?:click|tap)(?: (?:it|this|that))?", t):
        return "Right click", [{"mouse": "right"}]
    if m := re.fullmatch(r"zoom (in|out)", t):
        return "Zoom " + m[1], [{"zoom": m[1]}]
    if re.fullmatch(r"turn (?:the )?(?:volume )?(?:up|down)|(?:turn )?(?:the )?volume (?:up|down)|turn it (?:up|down)|louder|quieter|softer", t):
        d = "up" if "up" in t or t == "louder" else "down"
        return "Volume " + d, [{"volume": d}]
    if re.fullmatch(r"close (?:this |the )?(?:window|app|program)|close it", t):
        return "Closing", [{"window": "close"}]
    if re.fullmatch(r"minimi[sz]e(?: (?:this|it|the window))?", t):
        return "Minimize", [{"window": "min"}]
    if re.fullmatch(r"maximi[sz]e(?: (?:this|it|the window))?", t):
        return "Maximize", [{"window": "max"}]
    if (m := re.fullmatch(r"(?:type|write|dictate) (.+)", text.strip(" .,!?"), re.I)) and not re.match(
            r"(?:a|an|the|my|me|to|about|something|some|note|email|letter|message|story|poem)\b|.*\b(?:in|on|into|using) \w+$",
            m[1], re.I):  # "type hello" is quick; "write a note in notepad" needs the AI
        return "Typing", [{"type": m[1]}]
    if t in ("what time is it", "what's the time", "whats the time", "what is the time", "tell me the time", "the time",
             "current time", "time"):
        return time.strftime("It's %I:%M %p.").replace("It's 0", "It's "), []  # an answer, not an action
    if t in ("what is the date", "what's the date", "whats the date", "what day is it", "what is today's date",
             "today's date", "what is the day today", "what's today", "what day is today"):
        return time.strftime("Today is %A, %B %d.").replace(" 0", " "), []
    if re.fullmatch(r"(?:what is |what's |tell me )?(?:the |my )?battery(?: level| percentage| status)?|"
                    r"how much battery(?: do i have| is left)?(?: now)?", t):
        return system_battery(), []
    if re.fullmatch(r"(?:what is |what's |tell me )?(?:the |my )?(?:ram|memory|ram usage|memory usage)|"
                    r"how much (?:ram|memory)(?: is free| is used)?(?: now)?", t):
        return system_memory(), []
    if re.fullmatch(r"(?:what|which) (?:app|window|program) is (?:this|open in front|active|current|focused)|"
                    r"what am i looking at|current (?:window|app)", t):
        return active_window_title(), []
    if re.fullmatch(r"(?:what is |what's |tell me )?(?:on )?(?:my |the )?clipboard(?: contents)?|"
                    r"read (?:my |the )?clipboard|what did i copy", t):
        return clipboard_preview(), []
    if t in ("empty recycle bin", "clear recycle bin", "empty the recycle bin", "clear the recycle bin", "empty trash", "clear trash"):
        return "Empty recycle bin", [{"empty_recycle_bin": ""}]
    if m := re.fullmatch(r"(?:set )?(?:a )?timer (?:for )?(\d+)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)", t):
        num, unit = int(m[1]), m[2]
        secs = num * (3600 if "h" in unit else 60 if "m" in unit else 1)
        return _voice_timer.start(secs), []
    if re.fullmatch(r"(?:how much time (?:is )?left(?: on the timer)?|timer status|check timer|time left)", t):
        return _voice_timer.status(), []
    if re.fullmatch(r"(?:cancel|stop|clear|delete|remove) (?:the )?timer", t):
        return _voice_timer.cancel(), []
    if re.fullmatch(r"(?:what is |what's |tell me )?(?:my )?(?:local )?ip(?: address)?|network status|internet status|am i connected(?: to the internet)?", t):
        return system_network(), []
    if re.fullmatch(r"(?:open|show|launch)(?: me)?(?: my)? (?:latest|recent|last) download(?:ed file)?", t):
        return open_latest_download(), []
    if re.fullmatch(r"(?:set )?(?:the )?volume (?:to )?(?:max|maximum|full|100%?)", t):
        return "Volume max", [{"volume": "up 50"}]
    if (math_ans := quick_math(text) or quick_math(t)) is not None:
        return math_ans, []
    if m := re.fullmatch(r"(?:search google for|search for|google search|look up|search|google) (.+)", t):
        return "Searching", [{"search_web": m[1]}]
    if m := re.fullmatch(r"(?:(?:open|start|launch|run) )?(?:jupiter|jupyter)(?: (notebook|lab))?", t):  # no Start menu entry: it's a command
        tool = "lab" if m[1] == "lab" else "notebook"
        return "Starting Jupyter " + tool, [{"powershell": (
            "$j = Get-Command jupyter -ErrorAction SilentlyContinue; "
            f"if ($j) {{ Start-Process -FilePath $j.Source -ArgumentList '{tool}'; 'started' }} "
            f"else {{ python -c 'import {tool}' 2>$null; if ($LASTEXITCODE -eq 0) {{ Start-Process python "
            f"-ArgumentList '-m','{tool}'; 'started' }} else {{ 'NOTFOUND' }} }}")}]
    if t in ("install jupyter", "install jupiter", "install jupyter notebook"):
        return "Installing Jupyter", [{"powershell": "python -m pip install notebook 2>&1 | Select-Object -Last 1"}]
    if m := re.fullmatch(r"(?:play|open|watch|click|start)(?: on)?(?: the)? (first|second|third|fourth|fifth|top|1st|2nd|3rd|4th|5th|\d)"
                         r"(?: video| one| result| link| song)?", t):
        return "Playing video " + m[1], [{"play": m[1]}]
    if m := re.fullmatch(r"(?:play|watch|open)(?: the)?(?: video| song)? (.+?) (?:on youtube|video|video on youtube)", t):
        return "Playing " + m[1], [{"open_url": YT_SEARCH + urllib.parse.quote(m[1])}, {"wait": "4.5"}, {"play": "1"}]
    if m := re.fullmatch(r"(?:search|find|look for)(?: for)? (.+?) on youtube", t):
        return "Searching YouTube", [{"open_url": YT_SEARCH + urllib.parse.quote(m[1])}]
    if m := re.fullmatch(r"(?:click|select|focus|go to|open|use|put the cursor in)(?: on| in)?(?: the)? "
                         r"(search|type|text|message|chat|address|url|comment|input|reply|prompt)(?: bar| box| field| area| input)?", t):
        return "Text box", [{"focus_input": m[1]}]
    if re.fullmatch(r"(?:start )?(?:dictate|dictation|dictation mode|typing mode|start typing|type for me|take dictation)", t):
        return "Ready to type", [{"dictate": "on"}]
    if (m := re.fullmatch(r"(?:play|watch) (.+)", t)) and not re.search(r" on (?!youtube)\w+$", t):
        return "Playing " + m[1], [{"play": m[1]}]  # on the page, else found on YouTube
    if m := re.fullmatch(r"(?:switch|go|jump|change|move) (?:back )?to (?:the )?tab (\d)", t):
        return "Tab " + m[1], [{"press": "ctrl+" + m[1]}]
    if m := re.fullmatch(r"(?:(?:switch|go|jump|change|move)(?: back)? to|(?:open|show|select|find|focus))(?: the)? (.+?) tab", t):
        return "Switching to the " + m[1] + " tab", [{"tab": m[1]}]
    if m := re.fullmatch(r"(?:switch|jump|change|move|alt tab)(?: back)? to (?:the )?(.+?)(?: window| app)?", t):
        return "Switching to " + m[1], [{"switch": m[1]}]
    if m := re.fullmatch(r"(?:open|show|go to)(?: me)?(?: my| the)? (desktop|downloads|documents|pictures|music|videos)(?: folder)?", t):
        return "Opening " + m[1], [{"open_folder": m[1]}]
    if m := re.fullmatch(r"(?:open|launch|start|run|go to|visit)(?: the)?(?: website| site)? (.+?)(?: website| site)?", t):
        name = m[1].replace(" dot ", ".")
        exact = next((a for a in apps if fold(a[0]) == fold(name)), None)
        if exact:
            return "Opening " + exact[0], [{"open_app": exact[0]}]
        if name in SITES:
            return "Opening " + name, [{"open_url": SITES[name]}]
        if re.fullmatch(r"[\w-]+(?:\.[\w-]+)+", name):
            return "Opening " + name, [{"open_url": "https://" + name}]
        if search_apps(apps, name, 1):
            return "Opening " + name, [{"open_app": name}]
        return None
    if m := re.fullmatch(r"(?:move|put|take|bring)(?: the| my)? (?:mouse|cursor|pointer)(?: over)? (?:to|on|onto|over) (?:the )?(.+)", t):
        return "Moving to " + m[1], [{"move": m[1]}]
    if (m := re.fullmatch(r"(?:click|press|tap|select|choose)(?: on)?(?: the)? (.+)", t)) and m[1] not in (
            "it", "this", "that", "here", "there", "enter", "escape"):
        return "Clicking " + m[1], [{"click": m[1]}]
    return None


def quick_command(text, apps):
    """(what to show, [actions]) for "scroll down", "click", "open youtube", "click on videos", "go back",
    "type hello", and chains like "open youtube and click on trending"; None when it needs the AI."""
    def one(part):
        t = " ".join(re.sub(r"[^\w\s']", " ", re.sub(r"(?<=\w)\.(?=\w)", " dot ", part.lower())).split())
        t = re.sub(r"^((please|hey|hi|hello|ok|okay|can you|could you|would you|just|now) )+", "", t)
        t = re.sub(r"( (please|now|for me|here|there|again))+$", "", t)
        t = " ".join(QUICK_HEARD.get(w, w) for w in t.split())
        if t in ("like", "lick"):
            t = "click"  # Vosk's small model writes a short "click" as "like"
        for heard, word in SPLIT_WORDS:  # "you tube" -> "youtube"
            t = re.sub(rf"\b{heard}\b", word, t)
        got = _quick_one(t, part, apps)
        if not got:  # a small mishearing: "scroll dawn", "double clic"
            near = difflib.get_close_matches(t, QUICK_PHRASES, 1, 0.86)
            got = _quick_one(near[0], near[0], apps) if near and near[0] != t else None
        return got
    got = one(text)
    if got and got[1] and next(iter(got[1][0])) in ("type", "search_web"):
        return got  # "type cats and dogs", "search for salt and pepper": the "and" belongs to what you said
    parts = [p for p in re.split(r"\s*,\s*|\s+and then\s+|\s+then\s+|\s+and\s+", text.strip(" .")) if p.strip()]
    steps = [one(p) for p in parts] if len(parts) > 1 else []
    if not (steps and all(steps)):
        return got
    acts = []  # every part is a command of its own: do them in order
    for i, (_, a) in enumerate(steps):
        acts += a
        if i < len(steps) - 1 and any(k in ("open_url", "open_app", "search_web") for x in a for k in x):
            acts.append({"wait": "3.5"})  # let the page or app appear before the next step
    return steps[0][0] + ", then " + steps[-1][0].lower(), acts


def _chat_local(messages, note):
    last = {**messages[-1], "content": messages[-1]["content"] + " /no_think"}  # Qwen3: skip the long thinking
    with _local_lock:
        out = local_llm(note).create_chat_completion(  # json_object: the decoder can only write valid JSON
            messages=messages[:-1] + [last], max_tokens=300, temperature=0.1, response_format={"type": "json_object"})
    global _local_used
    _local_used = time.monotonic()  # the quiet minute starts when she finishes, not when she started
    return out["choices"][0]["message"]["content"]


_NO_EFFORT = set()  # services that turned down "reasoning_effort": asked once, then never again this run


def chat(cfg, messages, note=lambda s, frac=None: None):
    """One model call: the free cloud key if there is one, else the offline model. A key that is missing, rejected,
    out of free requests or offline never leaves her speechless: she falls back to the offline brain.
    Works with any OpenAI-compatible service: thinking models are asked to think briefly (Groq's gpt-oss answers in
    0.6 s instead of 1.4 s); a service that refuses that, or refuses a screenshot, gets one plain retry instead."""
    ep = llm_endpoint(cfg)
    if not ep:
        return _chat_local(messages, note)
    url, model, key = ep
    body = {"model": model, "temperature": 0.1, "max_tokens": 1200, "messages": messages}
    if url not in _NO_EFFORT:
        body["reasoning_effort"] = "low"
    try:
        try:
            for _ in range(3):
                req = urllib.request.Request(url.rstrip("/") + "/chat/completions", json.dumps(body).encode(), {
                    "Content-Type": "application/json", "Authorization": "Bearer " + key,
                    "User-Agent": "ZEHEN"})  # Cloudflare in front of some providers rejects Python's default agent
                try:
                    with urllib.request.urlopen(req, timeout=30) as r:
                        text = json.load(r)["choices"][0]["message"].get("content") or ""
                    if not text.strip():
                        raise RuntimeError("the AI sent back an empty answer")
                    return text
                except urllib.error.HTTPError as e:
                    if e.code == 400 and "reasoning_effort" in body:  # it doesn't know the setting: plain request
                        _NO_EFFORT.add(url)
                        del body["reasoning_effort"]
                    elif e.code == 400 and body["messages"] != _text_only(body["messages"]):  # it can't take pictures
                        body["messages"] = _text_only(body["messages"])
                    else:
                        raise RuntimeError({401: "key rejected: paste a new one", 403: "key rejected: paste a new one",
                                            404: "that model is gone: set another in .zehen.json",
                                            410: "that model was retired: set another in .zehen.json",
                                            429: "free limit reached"}.get(e.code, f"AI error {e.code}"))
            raise RuntimeError("the AI turned the request down")
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError, IndexError, TypeError):
            raise RuntimeError("couldn't reach the AI")
    except RuntimeError as cloud_error:
        note(f"{cloud_error}. Using my offline brain.")
        try:
            return _chat_local(_text_only(messages), note)
        except RuntimeError:
            raise cloud_error  # no offline brain either: say what went wrong with the key


def run_powershell(cmd, timeout=30):
    ps = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + cmd
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           encoding="utf-8", errors="replace", timeout=timeout, creationflags=0x08000000)
    except subprocess.TimeoutExpired:
        return "(timed out after %ds)" % timeout
    except Exception as e:
        return f"(command failed: {e})"
    return ((r.stdout + r.stderr).strip() or "(no output)")[:1500]


UI_KINDS = {"ButtonControl": "button", "EditControl": "text box", "ListItemControl": "item", "TabItemControl": "tab",
            "MenuItemControl": "menu", "HyperlinkControl": "link", "CheckBoxControl": "checkbox",
            "ComboBoxControl": "dropdown", "TreeItemControl": "item", "RadioButtonControl": "option"}


def _uia_top(auto, top=None):
    if top is not None:
        return top
    try:
        c = auto.GetForegroundControl()
        return c.GetTopLevelControl() if c else None
    except Exception:
        return None


def ui_controls(limit=400, top=None):
    """Clickable things in the window in front, read through Windows UI Automation (no screenshots, no vision
    model, almost no RAM): [(kind, name, control)]. Works with any app that exposes accessibility, which is
    nearly all of them, Electron and browsers included."""
    import uiautomation as auto
    out, t0 = [], time.monotonic()
    try:
        with auto.UIAutomationInitializerInThread():
            top = _uia_top(auto, top)
            for c, _ in auto.WalkControl(top, maxDepth=45) if top else []:  # web pages sit 25+ levels deep
                if time.monotonic() - t0 > 4 or len(out) >= limit:
                    break  # a huge page: work with what we have
                try:
                    if c.ControlTypeName in UI_KINDS and (name := c.Name.strip()) and not c.IsOffscreen:
                        out.append((UI_KINDS[c.ControlTypeName], name.replace("\n", " "), c))
                except Exception:
                    continue
    except Exception:
        pass
    return out


NUMWORDS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
            "eight": "8", "nine": "9", "ten": "10"}


def _toks(text):
    """'SEM7_ML_PB_2026.pdf' -> ['sem', '7', 'ml', 'pb', '2026', 'pdf']; 'sam seven' -> ['sam', '7']."""
    return [NUMWORDS.get(w, w) for w in re.findall(r"[a-z]+|\d+", fold(text))]


def match_score(q, name):
    """Share of the spoken words q (already tokenised) found in name, allowing spelling slips."""
    n = _toks(name)
    hit = sum(any(w == x or (len(w) >= 3 and len(x) >= 3 and (w in x or x in w
                  or difflib.SequenceMatcher(None, w, x).ratio() >= 0.66)) for x in n) for w in q)
    return hit / len(q) if q else 0


def best_match(query, names, need=0.6):
    """Index of the name that best matches what you said, or None. Forgiving of how speech writes things:
    "sam seven tfpb" finds "SEM7_ML_PB_2026_TEST-2.pdf" (digits, spelling, word order)."""
    q = _toks(query)
    best, pick = need - 1e-9, None
    for i, name in enumerate(names):
        score = match_score(q, name)
        if score > best:
            best, pick = score, i
    return pick


TARGET_FILLER = {"hello", "hey", "hi", "please", "the", "on", "a", "an", "of", "that", "this", "one", "button", "link"}
TARGET_ORDER = {"first": 1, "1st": 1, "top": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4,
                "fifth": 5, "5th": 5, "last": -1, "bottom": -1}


def parse_target(query):
    """("first Priyanshu 1") -> (1, "priyanshu 1"): which one you meant, and the words to look for."""
    words = re.findall(r"[\w'@.-]+", query.lower())
    order = next((TARGET_ORDER[w] for w in words if w in TARGET_ORDER), None)
    words = [w for w in words if w not in TARGET_ORDER and w not in TARGET_FILLER] or words
    if order is not None:  # "first Priyanshu 1": the number only echoes "first", it isn't part of the name
        words = [w for w in words if not w.isdigit()] or words
    return order, " ".join(words)


def pick_match(query, names, order=None, need=0.6):
    """Which of names (in reading order) you meant: the nth match when you said "first", "second", "last"; else the
    best one, the earliest on a tie. A stray number from speech ("Priyanshu 1") is dropped if nothing has it."""
    q = _toks(query)
    if not q:
        return None
    scores = [match_score(q, nm) for nm in names]
    good = [i for i, sc in enumerate(scores) if sc >= need]
    if not good:
        q2 = [w for w in q if not w.isdigit()]
        return pick_match(" ".join(q2), names, order, need) if q2 and q2 != q else None
    if order is not None:
        k = order - 1 if order > 0 else len(good) + order
        return good[k] if 0 <= k < len(good) else None
    exact = [i for i in good if fold(names[i]) == fold(query)]
    return exact[0] if exact else max(good, key=lambda i: (scores[i], -i))


def ui_tabs(top=None):
    """The tabs of the browser (or any tabbed app) in front: [(title, control)]."""
    import uiautomation as auto
    out = []
    try:
        with auto.UIAutomationInitializerInThread():
            top = _uia_top(auto, top)
            for c, _ in (auto.WalkControl(top, maxDepth=12) if top else []):
                try:
                    if c.ControlTypeName == "TabItemControl" and (name := c.Name.strip()) and not c.IsOffscreen:
                        out.append((name, c))
                except Exception:
                    continue
    except Exception:
        pass
    return out


def switch_tab(query, top=None):
    tabs = ui_tabs(top)
    i = best_match(query, [n for n, _ in tabs])
    if i is None:
        seen = ", ".join(n[:25] for n, _ in tabs[:4])
        return f"no tab like '{query}'." + (f" I can see: {seen}" if seen else " I don't see any tabs here.")
    tabs[i][1].Click()
    return "switched to " + re.sub(r" - (?:Memory usage|Audio playing|Camera|Microphone).*$", "", tabs[i][0])[:40]


def switch_to(query):
    """Windows first (apps), then the tabs of the window in front."""
    wins = list_windows()
    i = best_match(query, [t for _, t in wins])
    if i is not None:
        focus_window(wins[i][0])
        return "switched to " + wins[i][1][:40]
    out = switch_tab(query)
    return out if out.startswith("switched") else f"no window or tab like '{query}'."


def ui_list():
    return "\n".join(f"{k}: {n[:50]}" for k, n, _ in ui_controls(60)) or "(nothing clickable found)"


def ui_click(name):
    order, want = parse_target(name)
    found = ui_controls()
    i = pick_match(want, [n for _, n, _ in found], order)
    if i is None:
        return f"no '{name}' here: use ui_list"
    k, n, c = found[i]
    agent_at(c, "Clicking " + n.split("\n")[0][:32])
    c.Click()
    return f"clicked {k}: {n[:50]}"


_SOM_MAP, _SOM_RECT = {}, (0, 0, 0, 0)
_SOM_UNLABELED = {"ButtonControl", "EditControl", "ComboBoxControl", "CheckBoxControl", "HyperlinkControl"}


def ui_elements(limit=60, top=None):
    """Walk visible interactive controls (including unlabeled icon buttons), assign Set-of-Marks IDs 1..N,
    and cache them in _SOM_MAP. Returns (elems, win_rect) where each elem is dict(id, kind, name, rect, cx, cy)."""
    import uiautomation as auto
    global _SOM_MAP, _SOM_RECT
    rect = front_window_rect()
    raw, seen_pts, t0 = [], [], time.monotonic()
    try:
        with auto.UIAutomationInitializerInThread():
            root_c = _uia_top(auto, top)
            for c, _ in auto.WalkControl(root_c, maxDepth=45) if root_c else []:
                if time.monotonic() - t0 > 4 or len(raw) >= limit * 2:
                    break
                try:
                    ct = c.ControlTypeName
                    if ct not in UI_KINDS or c.IsOffscreen:
                        continue
                    name = (c.Name or "").strip().replace("\n", " ")
                    if not name:
                        if ct not in _SOM_UNLABELED:
                            continue
                        name = "(icon)"
                    r = c.BoundingRectangle
                    w, h = r.right - r.left, r.bottom - r.top
                    if w < 8 or h < 8 or r.right <= rect[0] or r.left >= rect[2] or r.bottom <= rect[1] or r.top >= rect[3]:
                        continue
                    cx, cy = (r.left + r.right) / 2.0, (r.top + r.bottom) / 2.0
                    if any(abs(cx - px) < 10 and abs(cy - py) < 10 for px, py in seen_pts):
                        continue
                    seen_pts.append((cx, cy))
                    raw.append((r.top // 24, r.left, UI_KINDS[ct], name[:50], (r.left, r.top, r.right, r.bottom), cx, cy))
                except Exception:
                    continue
    except Exception:
        pass
    raw.sort(key=lambda e: (e[0], e[1]))
    elems = []
    new_map = {}
    for idx, (_, _, kind, name, rbox, cx, cy) in enumerate(raw[:limit], 1):
        el = {"id": idx, "kind": kind, "name": name, "rect": rbox, "cx": cx, "cy": cy}
        elems.append(el)
        new_map[idx] = el
    _SOM_MAP, _SOM_RECT = new_map, rect
    return elems, rect


def render_som_image(img, rect, elems):
    """Draw Set-of-Marks bounding boxes and numbered [id] badges onto a copy of img."""
    from PIL import ImageDraw
    out = img.copy().convert("RGB")
    d = ImageDraw.Draw(out)
    rx, ry = rect[0], rect[1]
    for el in elems:
        x0, y0, x1, y1 = el["rect"]
        bx0, by0, bx1, by1 = max(0, x0 - rx), max(0, y0 - ry), min(out.width - 1, x1 - rx), min(out.height - 1, y1 - ry)
        if bx1 <= bx0 or by1 <= by0:
            continue
        d.rectangle([bx0, by0, bx1, by1], outline="#00e5ff", width=2)
        tag = f"[{el['id']}]"
        tx, ty = bx0, max(0, by0 - 13)
        d.rectangle([tx, ty, min(out.width - 1, tx + len(tag) * 7 + 4), ty + 13], fill="#08121a", outline="#00e5ff")
        d.text((tx + 2, ty + 1), tag, fill="#3dff9a")
    return out


def format_som_list(elems, rect):
    """Format Set-of-Marks elements as compact [id] kind 'name' @(x%, y%) lines for text or vision models."""
    rw, rh = max(1, rect[2] - rect[0]), max(1, rect[3] - rect[1])
    lines = []
    for el in elems:
        xp = min(100, max(0, int(round((el["cx"] - rect[0]) * 100 / rw))))
        yp = min(100, max(0, int(round((el["cy"] - rect[1]) * 100 / rh))))
        lines.append(f"[{el['id']}] {el['kind']} \"{el['name']}\" @({xp}%, {yp}%)")
    return "\n".join(lines) or "(no interactive elements found)"


def ui_map(include_image=False):
    """Scan the active window for numbered Set-of-Marks controls. Returns (text_list, annotated_PIL_image_or_None)."""
    img, rect = screen_shot()
    elems, _ = ui_elements()
    if not elems:
        _SOM_RECT_LOCAL = rect
        return "(no interactive elements found)", None
    return format_som_list(elems, rect), (render_som_image(img, rect, elems) if include_image else None)


def ui_click_id(id_str):
    """Click a numbered element from the last ui_map scan."""
    m = re.search(r"\d+", str(id_str or ""))
    idx = int(m.group(0)) if m else -1
    el = _SOM_MAP.get(idx)
    if not el:
        return f"invalid id '{id_str}': use ui_map"
    agent_point(el["cx"], el["cy"], f"Clicking [{idx}] {el['name'][:24]}")
    pyautogui.click(el["cx"], el["cy"])
    return f"clicked [#{idx}] {el['kind']}: {el['name']}"


def ui_fill_id(spec, type_fn=type_text):
    """Click and type into a numbered field ('<id>: <text>' or '<id>=<text>')."""
    m = re.match(r"^\s*#?(\d+)\s*[:=]\s*(.+)$", str(spec or ""), flags=re.S)
    if not m:
        return "invalid fill_id format: use '<id>: <text>'"
    idx, val = int(m.group(1)), m.group(2).strip()
    el = _SOM_MAP.get(idx)
    if not el:
        return f"invalid id '{idx}': use ui_map"
    agent_point(el["cx"], el["cy"], f"Filling [{idx}]", icon="type")
    pyautogui.click(el["cx"], el["cy"])
    time.sleep(0.05)
    pyautogui.hotkey("ctrl", "a")
    type_fn(val)
    return f"filled [#{idx}] {el['kind']}: {el['name']}"


def parse_form_pairs(spec):
    """Parse '<id_or_label>=<value> | ...' (or newline-separated) into [(target, value), ...]."""
    out = []
    for part in re.split(r"\s*\|\s*|\n+", str(spec or "").strip()):
        part = part.strip()
        if not part:
            continue
        sep = "=" if "=" in part else (":" if ":" in part else None)
        if not sep:
            continue
        k, v = part.split(sep, 1)
        if k.strip():
            out.append((k.strip(), v.strip()))
    return out


def ui_fill_form(spec, type_fn=type_text):
    """Fill multiple fields or checkboxes on screen in one pass from '<id_or_label>=<value> | ...'."""
    pairs = parse_form_pairs(spec)
    if not pairs:
        return "invalid fill_form format: use '<field>=<value> | <field>=<value>'"
    if not _SOM_MAP:
        ui_elements()
    elems = list(_SOM_MAP.values())
    if not elems:
        return "no form fields found on screen"
    names = [el["name"] for el in elems]
    filled, missed = [], []
    for target, val in pairs:
        el = _SOM_MAP.get(int(target)) if target.isdigit() else None
        if el is None:
            idx = best_match(target, names, need=0.55)
            el = elems[idx] if idx is not None else None
        if el is None:
            missed.append(target)
            continue
        if el["kind"] in ("checkbox", "option"):
            if val.lower() in {"true", "yes", "on", "1", "check", "checked"}:
                agent_point(el["cx"], el["cy"], f"Checking {el['name'][:24]}")
                pyautogui.click(el["cx"], el["cy"])
                filled.append(el["name"][:24])
            continue
        agent_point(el["cx"], el["cy"], f"Filling {el['name'][:24]}", icon="type")
        pyautogui.click(el["cx"], el["cy"])
        time.sleep(0.05)
        pyautogui.hotkey("ctrl", "a")
        type_fn(val)
        time.sleep(0.08)
        filled.append(el["name"][:24])
    if not filled:
        return "no matching form fields found (" + ", ".join(missed) + ")"
    return "filled " + ", ".join(filled) + (f" (missed: {', '.join(missed)})" if missed else "")


def screen_fingerprint():
    """Lightweight snapshot (hwnd, title, focus_name, focus_kind) used to verify whether an action changed state."""
    hwnd, title, fname, fkind = 0, "", "", ""
    if sys.platform == "win32":
        try:
            hwnd = int(u32.GetForegroundWindow() or 0)
            title = window_text(hwnd)[:60] if hwnd else ""
        except Exception:
            pass
    try:
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            c = auto.GetFocusedControl()
            if c:
                fname = (c.Name or "").strip()[:40]
                fkind = c.ControlTypeName or ""
    except Exception:
        pass
    return (hwnd, title, fname, fkind)


# --- ZEHEN's own cursor: you see where it is going before it acts ---

def bezier(x1, y1, x2, y2):
    """A CSS-style cubic-bezier easing curve as a function of progress 0..1 (Newton's method on x, then y)."""
    def axis(t, p1, p2):
        return 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3

    def curve(p):
        if p <= 0 or p >= 1:
            return min(max(p, 0.0), 1.0)
        t = p
        for _ in range(8):
            dx = 3 * (1 - t) ** 2 * x1 + 6 * (1 - t) * t * (x2 - x1) + 3 * t ** 2 * (1 - x2)
            if abs(dx) < 1e-6:
                break
            t = min(max(t - (axis(t, x1, x2) - p) / dx, 0.0), 1.0)
        return axis(t, y1, y2)
    return curve


EASE_IN_OUT = bezier(0.77, 0, 0.175, 1)  # moving across the screen
EASE_OUT = bezier(0.23, 1, 0.32, 1)      # things appearing or opening out (the click ripple)
AGENT = {"x": None, "y": None, "fx": 0.0, "fy": 0.0, "t0": -9.0, "dur": 0.0, "seen": -9.0, "label": "", "icon": "",
         "click_at": -9.0}
_reduce = None


def reduce_motion():
    """Windows' "Animation effects" switch (Settings, Accessibility, Visual effects). Off means: no gliding."""
    global _reduce
    if _reduce is None:
        on = ctypes.c_bool(True)
        if sys.platform == "win32":
            ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)  # SPI_GETCLIENTAREAANIMATION
        _reduce = not on.value
    return _reduce


def agent_pos(now):
    """Where ZEHEN's cursor is right now, part way along its glide."""
    a = AGENT
    k = 1.0 if a["dur"] <= 0 else min(1.0, (now - a["t0"]) / a["dur"])
    e = EASE_IN_OUT(k)
    return a["fx"] + (a["x"] - a["fx"]) * e, a["fy"] + (a["y"] - a["fy"]) * e


ACTIVE_S, HOME_S = 2.2, 0.3  # how long it stays at a spot after acting; how long the trip home takes


def agent_where(now):
    """Where ZEHEN's cursor is drawn right now: gliding out, at the spot it acted on, or gliding back to its home
    beside the pill. None before the HUD has given it a home."""
    a, home = AGENT, AGENT.get("home")
    if a["x"] is None:
        return home
    age = now - a["seen"]
    if age <= ACTIVE_S or home is None:
        return agent_pos(now)
    k = 1.0 if reduce_motion() else min(1.0, (age - ACTIVE_S) / HOME_S)
    e = EASE_IN_OUT(k)
    return a["x"] + (home[0] - a["x"]) * e, a["y"] + (home[1] - a["y"]) * e


def rest_spot(pin, dock, W, H, R):
    """Where the buddy rests: the spot you dragged it to (kept on screen), or docked beside the pill when there is
    none or you dropped it close to the pill again."""
    if not pin or math.hypot(pin[0] - dock[0], pin[1] - dock[1]) < 6 * R:
        return dock
    return min(max(0, pin[0]), W - 3 * R), min(max(0, pin[1]), H - 3 * R)


def agent_point(x, y, label="", icon="click", click=True, glide=True):
    """Show ZEHEN's cursor gliding to (x, y) with what it is about to do, and a ripple if it clicks. It waits for the
    glide, so the real action happens the moment the cursor arrives. A new target mid-glide starts from wherever the
    cursor is, never from where it was heading."""
    now, a = time.monotonic(), AGENT
    fx, fy = agent_where(now) or pyautogui.position()  # it sets off from wherever it is, usually home by the pill
    far = math.hypot(x - fx, y - fy)
    dur = 0.0 if not glide or reduce_motion() or far <= 4 else min(0.30, 0.16 + far / 8000)  # short hops are quicker
    a.update(x=x, y=y, fx=fx, fy=fy, t0=now, dur=dur, seen=now, label=label, icon=icon,
             click_at=now + dur if click else -9.0)
    if dur:
        time.sleep(dur + 0.02)


def agent_at(control, label, icon="click"):
    """agent_point at the middle of a UI Automation control."""
    try:
        r = control.BoundingRectangle
        agent_point((r.left + r.right) / 2, (r.top + r.bottom) / 2, label, icon)
    except Exception:
        pass


# --- Seeing the screen: what is in front, read on this PC; a picture only for AI keys that can see ---

_hud_boxes = []  # where ZEHEN's own pill, panel and captions are: blanked out so it never reads itself
SCREEN_ASK = re.compile(r"\b(?:screen|this|that|these|those|here|selected|selection|highlighted|page|window|article|"
                        r"email|mail|message|chat|error|code|document|pdf|says?|read|summari[sz]e|explain|translate|"
                        r"rewrite|reply|respond|answer|look|see|showing|what am i|extract|scrape|pull|table|csv|excel|"
                        r"spreadsheet|prices?|invoice|emails?|links?|form|fill|button|icon)\b")
READ_ALOUD = {"read this", "read it", "read that", "read this out", "read it out", "read that out", "read the screen",
              "read my screen", "read it to me", "read this to me", "read the selection", "read selected text"}


def front_window_rect():
    """(left, top, right, bottom) of the window in front, clamped to the main screen; the whole screen otherwise."""
    sw, sh = pyautogui.size()
    if sys.platform == "win32":
        h = u32.GetForegroundWindow()
        r = wintypes.RECT()
        if h and ctypes.windll.user32.GetWindowRect(wintypes.HWND(h), ctypes.byref(r)):
            box = max(r.left, 0), max(r.top, 0), min(r.right, sw), min(r.bottom, sh)
            if box[2] - box[0] > 80 and box[3] - box[1] > 60:
                return box
    return 0, 0, sw, sh


def screen_shot(rect=None):
    """A picture of the window in front, with ZEHEN's own overlay painted out.
    ponytail: main monitor only; a window on a second screen is cropped to the first."""
    from PIL import ImageDraw, ImageGrab
    rect = rect or front_window_rect()
    img = ImageGrab.grab(bbox=rect)
    if _hud_boxes:
        d = ImageDraw.Draw(img)
        for x0, y0, x1, y1 in list(_hud_boxes):
            d.rectangle([x0 - rect[0], y0 - rect[1], x1 - rect[0], y1 - rect[1]], fill="black")
    return img, rect


def ocr(img, timeout=6.0):
    """Windows' own text recognition (offline, free, about half a second): [(line, (x0, y0, x1, y1), words)] in
    image pixels, where words is [(word, box)]. Polled like the handwriting recogniser, for the same reason."""
    from winrt.windows.foundation import AsyncStatus
    from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter
    scale = 2.0 if img.width < 1400 else 1.0  # small interface text reads better a little larger
    limit = OcrEngine.max_image_dimension
    scale = min(scale, limit / max(img.size))
    if scale != 1.0:
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    writer = DataWriter()
    writer.write_bytes(img.convert("RGBA").tobytes("raw", "BGRA"))
    bmp = SoftwareBitmap.create_copy_with_alpha_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8, img.width,
                                                            img.height, BitmapAlphaMode.PREMULTIPLIED)
    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise RuntimeError("Windows has no OCR language installed")
    op, give_up = engine.recognize_async(bmp), time.monotonic() + timeout
    while op.status == AsyncStatus.STARTED:
        if time.monotonic() > give_up:
            op.cancel()
            raise RuntimeError("reading the screen took too long")
        time.sleep(0.01)
    out = []
    for line in op.get_results().lines:
        words = [(w.text, (w.bounding_rect.x / scale, w.bounding_rect.y / scale,
                           (w.bounding_rect.x + w.bounding_rect.width) / scale,
                           (w.bounding_rect.y + w.bounding_rect.height) / scale)) for w in line.words]
        if words:
            box = (min(b[0] for _, b in words), min(b[1] for _, b in words),
                   max(b[2] for _, b in words), max(b[3] for _, b in words))
            out.append((line.text, box, words))
    return out


def locate_text(lines, query):
    """Where on the picture the words you said are: the centre of the best-matching run of words, or None.
    "first Priyanshu" means the first line that matches, top to bottom."""
    order, query = parse_target(query)
    i = pick_match(query, [t for t, _, _ in lines], order)
    if i is None:
        return None
    _, box, words = lines[i]
    for size in range(1, len(words) + 1):  # the shortest run of words that holds everything you said
        for start in range(len(words) - size + 1):
            run = words[start:start + size]
            if best_match(query, [" ".join(w for w, _ in run)], need=0.99) == 0:
                box = (min(b[0] for _, b in run), min(b[1] for _, b in run),
                       max(b[2] for _, b in run), max(b[3] for _, b in run))
                return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2  # close but not exact: the middle of the line


def screen_text(limit=3000):
    """The visible text of the window in front, top to bottom."""
    img, _ = screen_shot()
    return "\n".join(t for t, _, _ in ocr(img))[:limit]


def click_text(query):
    """Click words you can see, anywhere in the window in front: buttons with no accessible name, text in pictures,
    canvas apps, games' menus."""
    img, rect = screen_shot()
    spot = locate_text(ocr(img), query)
    if spot is None:
        return f"no '{query}' on screen"
    x, y = rect[0] + spot[0], rect[1] + spot[1]
    agent_point(x, y, "Clicking " + parse_target(query)[1][:32])
    pyautogui.click(x, y)
    return f"clicked {query}"


def move_to(query):
    """Glide the mouse onto something you named, without clicking: by accessible name, else by the words on screen."""
    order, want = parse_target(query)
    found = ui_controls()
    i = pick_match(want, [n for _, n, _ in found], order)
    if i is not None:
        r = found[i][2].BoundingRectangle
        x, y = (r.left + r.right) / 2, (r.top + r.bottom) / 2
    else:
        img, rect = screen_shot()
        spot = locate_text(ocr(img), query)
        if spot is None:
            return f"no '{query}' on screen"
        x, y = rect[0] + spot[0], rect[1] + spot[1]
    agent_point(x, y, "Here: " + want[:32], icon="move", click=False)
    pyautogui.moveTo(x, y)
    return f"moved to {want}"


def selected_text():
    """What you have highlighted in the app in front, read through UI Automation (no clipboard involved)."""
    try:
        import uiautomation as auto
        c = auto.GetFocusedControl()
        p = c.GetTextPattern() if c else None
        if p:
            return "".join(r.GetText(-1) for r in p.GetSelection()).strip()[:4000]
    except Exception:
        pass
    return ""


def vision_ok(cfg):
    """True when the saved key's service can look at pictures. Groq's free model can't; Gemini and OpenAI can."""
    ep = llm_endpoint(cfg)
    if not ep or not cfg.get("vision", True):
        return False
    return cfg.get("llm", {}).get("vision", provider_of(ep[2], cfg.get("llm", {})) in ("Gemini", "OpenAI"))


def jpeg_data_url(img, width=1280):
    import base64
    if img.width > width:
        img = img.resize((width, int(img.height * width / img.width)))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=70)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _text_only(messages):
    """The same conversation without pictures, for a brain that can't see."""
    return [{**m, "content": " ".join(p.get("text", "") for p in m["content"] if p.get("type") == "text")}
            if isinstance(m["content"], list) else m for m in messages]


def parse_extract_result(raw):
    """Parse structured extraction JSON from an LLM reply into {summary, rows, fields}."""
    txt = re.sub(r"<think>.*?(?:</think>|$)", "", str(raw or ""), flags=re.S).strip()
    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.I | re.S).strip()
    if "{" in txt and "}" in txt:
        try:
            obj = json.loads(txt[txt.index("{"):txt.rindex("}") + 1])
            if isinstance(obj, dict):
                rows = [r for r in obj.get("rows", []) if isinstance(r, dict)] if isinstance(obj.get("rows"), list) else []
                fields = obj.get("fields", {}) if isinstance(obj.get("fields"), dict) else {}
                summary = str(obj.get("summary", "")).strip()
                return {"summary": summary, "rows": rows, "fields": fields}
        except (ValueError, TypeError):
            pass
    return {"summary": txt[:200], "rows": [], "fields": {}}


def format_extract_output(data, fmt="tsv"):
    """Format parsed extraction {rows, fields} as clean TSV, CSV, JSON, or key-value text."""
    rows = data.get("rows") or []
    fields = data.get("fields") or {}
    if fmt == "json":
        return json.dumps({"fields": fields, "rows": rows}, indent=2, ensure_ascii=False)
    if rows:
        cols = []
        for r in rows:
            for k in r.keys():
                if k not in cols:
                    cols.append(k)
        buf = io.StringIO()
        w = csv.writer(buf, delimiter="\t" if fmt == "tsv" else ",", lineterminator="\n")
        w.writerow(cols)
        for r in rows:
            w.writerow([r.get(c, "") for c in cols])
        return buf.getvalue().strip()
    if fields:
        return "\n".join(f"{k}: {v}" for k, v in fields.items())
    return data.get("summary", "")


def extract_screen_data(cfg, instruction, note=lambda s, frac=None: None):
    """Extract structured rows/fields from the active window (UIA + OCR + optional screenshot), copy to clipboard,
    and save CSV/JSON on Desktop if requested."""
    front = active_window_title()
    sel = selected_text()
    img, _ = screen_shot()
    try:
        ocr_txt = "\n".join(t for t, _, _ in ocr(img))[:4500]
    except Exception:
        ocr_txt = ""
    uia_txt = "\n".join(f"{k}: {n}" for k, n, _ in ui_controls(80))[:2000]
    prompt = (
        f"Extract the requested structured data from this screen.\n"
        f"Instruction: {instruction}\nWindow: {front}\n"
        + (f"Selected text:\n{sel[:1500]}\n" if sel else "")
        + (f"Visible OCR text:\n{ocr_txt}\n" if ocr_txt else "")
        + (f"UI controls:\n{uia_txt}\n" if uia_txt else "")
        + 'Reply ONLY with JSON: {"summary": "<short spoken summary>", "fields": {...}, "rows": [{...}, ...]}'
    )
    img_url = jpeg_data_url(img) if vision_ok(cfg) else None
    msgs = [
        {"role": "system", "content": "You are a precise data extraction engine. Output valid JSON only, no markdown."},
        {"role": "user", "content": [{"type": "text", "text": prompt},
                                     {"type": "image_url", "image_url": {"url": img_url}}] if img_url else prompt},
    ]
    raw = chat(cfg, msgs, note)
    data = parse_extract_result(raw)
    low = (instruction or "").lower()
    want_json = "json" in low
    want_file = any(w in low for w in ("csv", "excel", "spreadsheet", "json", "save", "file", "export"))
    clip_fmt = "json" if want_json else "tsv"
    clip_text = format_extract_output(data, clip_fmt)
    if clip_text:
        set_clipboard_text(clip_text)
    saved_msg = ""
    if want_file and clip_text:
        ext = "json" if want_json else "csv"
        file_text = clip_text if want_json else format_extract_output(data, "csv")
        desk = Path.home() / "Desktop"
        desk.mkdir(exist_ok=True)
        out_path = desk / f"zehen_extract_{time.strftime('%Y%m%d_%H%M%S')}.{ext}"
        out_path.write_text(file_text, encoding="utf-8")
        saved_msg = f" Saved {out_path.name} on Desktop."
    count = len(data["rows"])
    if count:
        return (data["summary"] or f"Extracted {count} items and copied them to your clipboard.") + saved_msg
    if data["fields"]:
        return (data["summary"] or "Extracted the fields and copied them to your clipboard.") + saved_msg
    return data["summary"] or "I couldn't find structured data to extract here."


def load_workflows(path=WORKFLOWS_FILE):
    """Load saved multi-step voice workflows from disk."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_workflows(wfs, path=WORKFLOWS_FILE):
    """Persist saved multi-step voice workflows to disk."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(wfs, indent=2, ensure_ascii=False), encoding="utf-8")


ORDINALS = {"first": 1, "1st": 1, "top": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4,
            "fifth": 5, "5th": 5}
YT_SEARCH = "https://www.youtube.com/results?search_query="


def video_links(top=None):
    """Videos on the page in front, in reading order: YouTube and most video sites name a video's link with its title and
    length ("... 7 minutes, 6 seconds"). Ads are skipped."""
    import uiautomation as auto
    found, t0 = [], time.monotonic()
    try:
        with auto.UIAutomationInitializerInThread():
            top = _uia_top(auto, top)
            for c, _ in auto.WalkControl(top, maxDepth=60) if top else []:
                if time.monotonic() - t0 > 5:
                    break
                try:
                    if c.ControlTypeName == "HyperlinkControl":
                        n = c.Name.strip()
                        if re.search(r"\b\d+\s+(?:second|minute|hour)s?\b", n) and not re.search(r"sponsored|\bad\b", n, re.I) \
                                and not c.IsOffscreen and c.BoundingRectangle.width() >= 120:
                            r = c.BoundingRectangle
                            found.append((r.top // 40, r.left, n, c))  # rows of 40 px, then left to right
                except Exception:
                    continue
    except Exception:
        pass
    found.sort(key=lambda f: (f[0], f[1]))
    return [(n, c) for _, _, n, c in found]


def play_video(query, top=None):
    """"1" (the first), "3", or words from a title. Words that match nothing on the page search YouTube and play the
    top result."""
    q = query.strip().lower()
    vids = video_links(top)
    if q.isdigit() or q in ORDINALS:
        i = (int(q) if q.isdigit() else ORDINALS[q]) - 1
        if i < len(vids):
            agent_at(vids[i][1], "Playing", icon="play")
            vids[i][1].Click()
            return "playing " + re.sub(r" \d+ (?:second|minute|hour).*$", "", vids[i][0])[:60]
        return "no video here: " + (f"only {len(vids)} on the page" if vids else "none on this page")
    i = best_match(query, [n for n, _ in vids])
    if i is not None:
        agent_at(vids[i][1], "Playing", icon="play")
        vids[i][1].Click()
        return "playing " + re.sub(r" \d+ (?:second|minute|hour).*$", "", vids[i][0])[:60]
    webbrowser.open(YT_SEARCH + urllib.parse.quote(query))  # not on this page: find it on YouTube
    for _ in range(4):
        time.sleep(2.5)
        top_now = None
        if (vids := video_links(top_now)):
            agent_at(vids[0][1], "Playing", icon="play")
            vids[0][1].Click()
            return "playing " + re.sub(r" \d+ (?:second|minute|hour).*$", "", vids[0][0])[:60]
    return f"no video like '{query}' found"


def focus_input(hint="", top=None):
    """Put the cursor in a text box of the app in front, ready for you to speak: "search" finds the search bar,
    "message" the chat box, otherwise the biggest box on screen."""
    boxes = [(n, c) for k, n, c in ui_controls(400, top) if k == "text box"]
    words = _toks(hint)
    key = [w for w in words if w in ("search", "address", "url", "message", "chat", "comment", "reply", "prompt", "type")]
    pick = next((c for n, c in boxes if any(w in _toks(n) or (w == "url" and "address" in _toks(n)) for w in key)), None)
    if pick is None and boxes:
        pick = max(boxes, key=lambda b: b[1].BoundingRectangle.width() * b[1].BoundingRectangle.height())[1]
    if pick is None:
        return "no text box here"
    agent_at(pick, "Ready to type", icon="type")
    pick.Click()
    try:
        pick.SetFocus()
    except Exception:
        pass
    return "ready to type"


def whisper(cfg, pcm):
    """Accurate speech-to-text through Groq Whisper or OpenAI transcription when such a key is set; '' falls back locally."""
    ep = llm_endpoint(cfg)
    if not ep:
        return ""
    url, _, key = ep
    is_groq = key.startswith("gsk_") or "groq.com" in url
    is_openai = (key.startswith("sk-") and not key.startswith("sk-or-")) or "api.openai.com" in url
    if not (is_groq or is_openai):
        return ""
    pcm = normalize_pcm(pcm)
    if len(pcm) < 3200:
        return ""
    wav = io.BytesIO()
    with wave.open(wav, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(pcm)
    b = uuid.uuid4().hex
    field = lambda k, v: f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    lang = cfg.get("language", "en")  # never let it guess: "Zehen" alone sounds like Urdu or Arabic to Whisper
    stt_model = "whisper-large-v3-turbo" if is_groq else "gpt-4o-mini-transcribe"
    body = (field("model", stt_model) + field("response_format", "text") + field("temperature", "0")
            + field("language", lang) + field("prompt", "Zehen, open YouTube and click on the first video.")
            + f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
              'Content-Type: audio/wav\r\n\r\n'.encode() + wav.getvalue() + f"\r\n--{b}--\r\n".encode())
    req = urllib.request.Request(url.rstrip("/") + "/audio/transcriptions", body, {
        "Content-Type": "multipart/form-data; boundary=" + b, "Authorization": "Bearer " + key,
        "User-Agent": "ZEHEN"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            text = r.read().decode().strip()
    except Exception:
        return ""
    return text if lang != "en" or latin_script(text) else ""  # a wrong-script guess: use the PC's own ear instead


def latin_script(text):
    """True when the letters are mostly Latin (English, with accents), not Arabic, Devanagari, Cyrillic..."""
    letters = [ch for ch in text if ch.isalpha()]
    return not letters or sum(ord(ch) <= 0x24F for ch in letters) >= 0.7 * len(letters)


_MEL = None


def mfcc(pcm):
    """12 cepstral coefficients per 10 ms of 16 kHz audio (bytes of int16), loudness and mic tone removed.
    The voice's fingerprint for one short word."""
    import numpy as np
    global _MEL
    x = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
    if len(x) < 1200:
        return None
    x = np.append(x[0], x[1:] - np.float32(0.97) * x[:-1])  # pre-emphasis
    frames = 1 + (len(x) - 400) // 160
    if _MEL is None:  # 26 mel filters from 80 Hz to 7.6 kHz, and the DCT that turns them into cepstra
        mel = lambda f: 2595 * np.log10(1 + f / 700)
        pts = 700 * (10 ** (np.linspace(mel(80), mel(7600), 28) / 2595) - 1)
        bins = np.floor((512 + 1) * pts / 16000).astype(int)
        fb = np.zeros((26, 257), dtype=np.float32)
        for m in range(26):
            l, c, r = bins[m], bins[m + 1], bins[m + 2]
            fb[m, l:c] = (np.arange(l, c) - l) / max(c - l, 1)
            fb[m, c:r] = (r - np.arange(c, r)) / max(r - c, 1)
        dct = np.cos(np.pi / 26 * (np.arange(26) + .5)[None, :] * np.arange(1, 13)[:, None]).astype(np.float32)
        _MEL = (fb, dct, np.hamming(400).astype(np.float32))
    fr = x[np.arange(400)[None, :] + 160 * np.arange(frames)[:, None]] * _MEL[2]
    power = np.abs(np.fft.rfft(fr, 512)) ** 2
    c = np.log(power @ _MEL[0].T + np.float32(1e-10)) @ _MEL[1].T
    energy = power.sum(1)
    voiced = energy > np.percentile(energy, 25)
    return c - (c[voiced].mean(0) if voiced.any() else c.mean(0))


def dtw(template, audio):
    """How far `audio` is from saying `template`: dynamic time warping, free start within the first 0.3 s and free
    end, so a word spoken fast or slow still lines up. Returns (score, end frame); lower is closer."""
    import numpy as np
    T, N = len(template), len(audio)
    if not T or not N:
        return float("inf"), 0
    cost = np.linalg.norm(template[:, None, :] - audio[None, :, :], axis=-1).astype(np.float32)
    D = np.full((T, N), np.inf, dtype=np.float32)
    free = min(N, 30)
    D[0, :free] = cost[0, :free]
    for j in range(free, N):
        D[0, j] = cost[0, j] + D[0, j - 1]
    for i in range(1, T):
        prev, row = D[i - 1], cost[i]
        cur = np.empty(N, dtype=np.float32)
        cur[0] = row[0] + prev[0]
        cur[1:] = row[1:] + np.minimum(prev[:-1], prev[1:])
        for j in range(1, N):
            if cur[j - 1] + row[j] < cur[j]:
                cur[j] = cur[j - 1] + row[j]
        D[i] = cur
    start = min(int(T * .6), N - 1)
    j = int(D[T - 1, start:].argmin())
    return float(D[T - 1, start + j] / T), start + j


class Voice:
    """Hands-free: Silero VAD + Vosk/DTW wake word ("Zehen") -> streaming-gated Whisper STT -> on_text ->
    pipelined sentence-streaming Kokoro TTS with instant barge-in."""

    FRAME = 512  # 32 ms at 16 kHz (matches Silero VAD v6's native frame size)

    def __init__(self, cfg, on_text, paused, note=lambda s, frac=None: None, chatty=lambda: False, hints=lambda: [],
                 keep=lambda: False, setup=None):
        self.setup = setup
        self.cfg, self.on_text, self.paused, self.note, self.chatty = cfg, on_text, paused, note, chatty
        self.keep = keep  # dictating: stay in listening mode, no wake word needed
        self.hints, self.alts = hints, []  # names to listen for; the other ear's version of the last request
        self.state, self.error, self.muted = "loading", "", False  # loading|idle|listening|thinking|speaking|off
        self.level, self.speak_level, self.speak_rms, self.spoke = 0.0, 0.0, 0.0, False
        self.ready, self.talk = threading.Event(), threading.Lock()  # greeting done; one voice at a time
        self.follow, self.chain, self.chain_on = False, 0, False  # keep listening only after a question of hers
        self.follow_pending = False
        self.partial, self.heard, self.heard_at = "", "", -99.0  # your words as you speak them, and the last request
        self.wake_score = 0.0  # how close the last wake word was; a borderline one is double-checked by Whisper
        self.tpl, self.thr = self._load_templates()  # your own "Zehen", learned from three samples (see enroll)
        self.enroll_left, self.samples, self.enrolled_now = 0, [], False
        self.go, self._stop_speak = threading.Event(), threading.Event()
        self._vad, self._hpf = None, HighPassFilter()
        self.words, self.tts_ok = cfg.get("wake", WAKE_WORDS), True

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    @staticmethod
    def _load_templates():
        try:
            import numpy as np
            z = np.load(DATA / "wake.npz")
            return [z[k] for k in sorted(z.files) if k.startswith("t")], float(z["thr"])
        except (OSError, ValueError, ImportError):
            return None, 0.0

    def enroll(self):
        """Learn how you say "Zehen": three samples. After this it wakes faster and over her own voice."""
        self.samples, self.enroll_left, self.enrolled_now = [], 3, False

    def _take_sample_pcm(self, pcm):
        self.samples.append(pcm)
        self.enroll_left -= 1
        if self.enroll_left:
            self.say(random.choice(["Again.", "Once more.", "One more time."]))
            return
        tpl = [f for f in (mfcc(x) for x in self.samples) if f is not None]
        if len(tpl) < 3:
            self.enroll_left, self.samples = 3, []
            self.say("That was too short. Let's try again. Say Zehen.")
            return
        intra = [dtw(tpl[i], tpl[j])[0] for i in range(3) for j in range(3) if i != j]
        self.tpl, self.thr = tpl, min(max(intra) * 2.6, 19.0)
        DATA.mkdir(exist_ok=True)
        np.savez(DATA / "wake.npz", thr=self.thr, **{f"t{i}": t for i, t in enumerate(tpl)})
        self.enrolled_now = True
        self.say("Got it. I'll know you by your voice now.")

    def _dtw_wake_pcm(self, pcm):
        """(is it your wake word?, where it ends in seconds from phrase start) on filtered 16 kHz PCM."""
        f = mfcc(pcm[:64000])  # up to 2.0 s
        if f is None:
            return False, None
        score, end = min(dtw(t, f) for t in self.tpl)
        end_s = end * 0.01
        if score >= self.thr and len(pcm) > 18000:  # try skipping a leading "hey" / "ok" (~0.25 s)
            f2 = mfcc(pcm[8000:64000])
            if f2 is not None:
                s2, e2 = min(dtw(t, f2) for t in self.tpl)
                if s2 < score:
                    score, end_s = s2, 0.25 + e2 * 0.01
        self.wake_score = score
        if os.environ.get("ZEHEN_DEBUG"):
            print(f"[wake] score {score:.1f} / limit {self.thr:.1f} -> {'WAKE' if score < self.thr else 'no'}", flush=True)
        return score < self.thr, end_s

    def listen_now(self):
        if self.muted:
            self.shush()
        self.go.set()

    def shush(self):
        """"Stop" / "be quiet": cut her off mid-sentence immediately."""
        self._stop_speak.set()
        try:
            import sounddevice as sd
            sd.stop()
        except Exception:
            pass

    def say(self, text):
        """Speak without blocking the caller (the tutorial's voice)."""
        threading.Thread(target=self.speak, args=(text,), daemon=True).start()

    def _prewarm(self):
        for load in (lambda: stt_engine(self.cfg), tts_engine):
            try:
                load()
            except Exception:
                pass

    def _warm_ears(self):
        try:
            stt_engine(self.cfg, self.note)
            self.note("")
        except Exception:
            pass  # the small model still hears; she tries again next launch

    def _warm_voice(self):
        try:
            tts_engine()
        except Exception:
            pass  # speak() falls back to Windows' voice
        if self.cfg.get("greeting", True):
            h = time.localtime().tm_hour
            part = "morning" if h < 12 else "afternoon" if h < 18 else "evening"
            self.speak(random.choice(GREETINGS).format(part=part))
        brain = self.setup.item("brain") if self.setup is not None and self.cfg.get("brain_setup", True) else None
        need_brain = brain is not None and brain["state"] in ("pending", "working")
        if need_brain:
            self.speak("Before we start, I need to set up my brain. It's a one-time download of about a gigabyte. "
                       "Carry on with the tutorial. I'll tell you when I'm ready.")
        self.ready.set()
        if need_brain:
            brain["finished"].wait()  # the checklist does the downloading; the panel shows it
            self.note("")
            if brain["state"] == "done":
                self.say("My brain is installed. Ready when you are.")
            elif brain["state"] == "failed":
                self.say("I couldn't finish setting up my brain. You can add a free key from the panel instead.")

    def _run(self):
        try:
            self._loop()
        except ImportError:
            self.state, self.error = "off", "Voice needs: pip install vosk sounddevice"
        except Exception as e:
            self.state, self.error = "off", str(e) if isinstance(e, RuntimeError) else f"Voice: {e}"[:90]

    @staticmethod
    def _drain(q):
        import queue
        while True:
            try:
                q.get_nowait()
            except queue.Empty:
                break

    def _open_input_stream(self, q):
        """Open a 16 kHz mono int16 RawInputStream (resampling live if hardware rejects 16 kHz) pushing 512-sample frames."""
        import queue
        import sounddevice as sd
        dev = self.cfg.get("mic_device")
        rate = 16000
        try:
            sd.check_input_settings(device=dev, samplerate=16000, channels=1, dtype="int16")
        except Exception:
            try:
                info = sd.query_devices(dev, "input")
                rate = int(round(info.get("default_samplerate") or 16000))
            except Exception:
                rate = 48000
        block_samples = max(self.FRAME, int(round(rate * 0.032)))
        carry = bytearray()
        frame_bytes = self.FRAME * 2

        def cb(indata, frames, time_info, status):
            raw = bytes(indata)
            if rate != 16000:
                raw = resample_pcm16(raw, rate, 16000)
            carry.extend(raw)
            while len(carry) >= frame_bytes:
                chunk = bytes(carry[:frame_bytes])
                del carry[:frame_bytes]
                if q.full():
                    try:
                        q.get_nowait()
                    except queue.Empty:
                        pass
                try:
                    q.put_nowait(chunk)
                except queue.Full:
                    pass

        stream = sd.RawInputStream(device=dev, samplerate=rate, blocksize=block_samples,
                                   dtype="int16", channels=1, callback=cb)
        stream.start()
        return stream, rate

    def _loop(self):
        import queue
        import sounddevice as sd
        import vosk
        vosk.SetLogLevel(-1)
        if self.setup is not None:
            self.setup.core.wait()
        if not VOSK_DIR.exists():
            fetch(VOSK_URL, VOSK_DIR, unzip=True)
        model = vosk.Model(str(VOSK_DIR))
        self._vad = SileroStreamVAD()
        threading.Thread(target=self._warm_voice, daemon=True).start()
        threading.Thread(target=self._warm_ears, daemon=True).start()
        q = queue.Queue(maxsize=64)
        wake = lambda: vosk.KaldiRecognizer(model, 16000, json.dumps(self.words + ["[unk]"]))
        barge_wake = lambda: vosk.KaldiRecognizer(model, 16000, json.dumps(["stop", "quiet", "cancel", *self.words, "[unk]"]))
        rec, brec = wake(), barge_wake()
        preroll = collections.deque(maxlen=45)  # ~1.44 s of 32 ms frames
        speech_buf, vosk_acc, barge_acc = [], bytearray(), bytearray()
        in_speech, speech_frames, vad_on_n, vad_off_n = False, 0, 0, 0
        stable, bstable, checked_18, checked_28 = 0, 0, False, False
        empty_n, reopen_fails = 0, 0
        stream, _ = self._open_input_stream(q)
        try:
            self.state = "idle"
            while True:
                try:
                    block = q.get(timeout=0.5)
                    empty_n = reopen_fails = 0
                except queue.Empty:
                    if self.paused():
                        continue
                    empty_n += 1
                    if empty_n >= 6:  # 3 s with no mic callbacks: device disconnected or swapped
                        empty_n = 0
                        try:
                            stream.close()
                        except Exception:
                            pass
                        try:
                            if reopen_fails >= 2 and not self.muted:
                                sd._terminate()
                                sd._initialize()
                            stream, _ = self._open_input_stream(q)
                            self._drain(q)
                            self._vad.reset()
                            self._hpf.reset()
                            reopen_fails = 0
                        except Exception:
                            reopen_fails += 1
                    continue
                if self.paused():
                    self.go.clear()
                    in_speech = False
                    speech_frames = vad_on_n = vad_off_n = stable = bstable = 0
                    checked_18 = checked_28 = False
                    speech_buf.clear()
                    vosk_acc.clear()
                    barge_acc.clear()
                    rec.Reset()
                    brec.Reset()
                    self._vad.reset()
                    self.level = 0.0
                    continue
                talking = self.muted
                if self.follow_pending and not talking:
                    self.follow_pending = False
                    time.sleep(0.2)
                    self._drain(q)
                    self._vad.reset()
                    self._hpf.reset()
                    preroll.clear()
                    self.go.set()
                raw_f32 = np.frombuffer(block, np.int16).astype(np.float32) / 32768.0
                filt_f32 = self._hpf.process(raw_f32)
                filt_pcm = (np.clip(filt_f32, -0.999, 0.999) * 32767.0).astype(np.int16).tobytes()
                rms = float(np.sqrt(np.mean(filt_f32 * filt_f32))) * 32768.0
                self.level = self.level * 0.55 + 0.45 * min(1.0, math.sqrt(rms / 2200.0))
                p = self._vad.prob(filt_f32)
                preroll.append(filt_pcm)

                if self.go.is_set():
                    if self.muted:
                        self.shush()
                        stop_by = time.monotonic() + 0.6
                        while self.muted and time.monotonic() < stop_by:
                            time.sleep(0.01)
                    self.go.clear()
                    self._drain(q)
                    self._vad.reset()
                    rec.Reset()
                    brec.Reset()
                    speech_buf.clear()
                    vosk_acc.clear()
                    barge_acc.clear()
                    in_speech = False
                    speech_frames = vad_on_n = vad_off_n = stable = bstable = 0
                    checked_18 = checked_28 = False
                    self.spoke, self.follow, self.chain_on = False, False, bool(self.chain)
                    self._command(model, q, b"", None, confirm=False, manual=True)
                    rec, brec = wake(), barge_wake()
                    self._vad.reset()
                    preroll.clear()
                    self.follow_pending = self.follow or self.keep()
                    if self.state != "speaking":
                        self.state = "idle"
                    continue

                prev_in = in_speech
                if not in_speech:
                    vad_on_n = vad_on_n + 1 if p >= 0.45 else 0
                    if vad_on_n >= 2:
                        in_speech = True
                        vad_off_n = 0
                        speech_buf = list(preroll)[-10:]
                        speech_frames = 0
                        stable = bstable = 0
                        checked_18 = checked_28 = False
                        vosk_acc.clear()
                        barge_acc.clear()
                        rec.Reset()
                        brec.Reset()
                else:
                    speech_buf.append(filt_pcm)
                    speech_frames += 1
                    vad_off_n = 0 if p >= 0.25 else vad_off_n + 1
                    if vad_off_n >= 12 or len(speech_buf) >= 320:
                        in_speech = False
                        vad_on_n = 0

                if talking:
                    woke, pre, cut = False, b"", None
                    if self.tpl and rms > max(550.0, self.speak_rms * 1.6) and p >= 0.60 and in_speech:
                        if speech_frames in (18, 28):
                            woke, cut = self._dtw_wake_pcm(b"".join(speech_buf))
                            if woke and self.wake_score > 0.80 * self.thr:
                                woke = False
                            elif woke:
                                pre = b"".join(speech_buf)
                    elif rms > max(900.0, self.speak_rms * 2.2) and p >= 0.72:
                        barge_acc.extend(filt_pcm)
                        if len(barge_acc) >= 3072:
                            bchunk = bytes(barge_acc)
                            barge_acc.clear()
                            done_b = brec.AcceptWaveform(bchunk)
                            bw = json.loads(brec.Result() if done_b else brec.PartialResult()).get(
                                "text" if done_b else "partial", "").split()
                            if bw and bw[0] in {"stop", "quiet", "cancel"}:
                                self.shush()
                            elif bw and bw[0] in self.words:
                                bstable += 1
                                if bstable >= 2:
                                    woke = True
                                    pre = b"".join(speech_buf) or b"".join(list(preroll)[-15:])
                            else:
                                bstable = 0
                    if woke:
                        self.shush()
                        stop_by = time.monotonic() + 0.6
                        while self.muted and time.monotonic() < stop_by:
                            time.sleep(0.01)
                        self._drain(q)
                        self._vad.reset()
                        speech_buf.clear()
                        vosk_acc.clear()
                        barge_acc.clear()
                        in_speech = False
                        speech_frames = vad_on_n = vad_off_n = stable = bstable = 0
                        self.spoke, self.follow, self.chain_on = False, False, False
                        self.chain = 0
                        self._command(model, q, pre, cut, confirm=False, manual=False)
                        rec, brec = wake(), barge_wake()
                        self._vad.reset()
                        preroll.clear()
                        self.follow_pending = self.follow or self.keep()
                        if self.state != "speaking":
                            self.state = "idle"
                    continue

                if self.enroll_left:
                    if prev_in and not in_speech:
                        if 7 <= speech_frames <= 75:
                            self._take_sample_pcm(b"".join(speech_buf))
                        speech_buf.clear()
                        speech_frames = 0
                    continue

                if not (in_speech or (prev_in and not in_speech)):
                    continue

                woke, pre, cut, confirm = False, b"", None, False
                vosk_acc.extend(filt_pcm)
                if len(vosk_acc) >= 3072 or (prev_in and not in_speech and vosk_acc):
                    vchunk = bytes(vosk_acc)
                    vosk_acc.clear()
                    if self._heard_wake(rec, vchunk):
                        stable += 1 if stable >= 0 else 0
                    else:
                        stable = 0 if stable >= 0 else stable
                    if stable >= WAKE_STABLE:
                        cand_pcm = b"".join(speech_buf)
                        if self._wake_like(model, cand_pcm):
                            woke, pre = True, cand_pcm
                        else:
                            stable = -10 ** 6

                if not woke and self.tpl:
                    do_dtw = False
                    if speech_frames == 18 and not checked_18:
                        checked_18 = do_dtw = True
                    elif speech_frames == 28 and not checked_28:
                        checked_28 = do_dtw = True
                    elif prev_in and not in_speech and not checked_28 and 7 <= speech_frames <= 35:
                        checked_28 = do_dtw = True
                    if do_dtw:
                        cand_pcm = b"".join(speech_buf)
                        dtw_ok, dtw_cut = self._dtw_wake_pcm(cand_pcm)
                        if dtw_ok:
                            woke, pre, cut = True, cand_pcm, dtw_cut
                            confirm = self.wake_score >= 0.9 * self.thr

                if prev_in and not in_speech and not woke:
                    speech_buf.clear()
                    vosk_acc.clear()
                    rec.Reset()
                    stable = 0
                    speech_frames = 0

                if woke:
                    rec.Reset()
                    speech_buf.clear()
                    vosk_acc.clear()
                    preroll.clear()
                    in_speech = False
                    speech_frames = vad_on_n = vad_off_n = stable = bstable = 0
                    checked_18 = checked_28 = False
                    self.spoke, self.follow, self.chain_on = False, False, False
                    self.chain = 0
                    self._command(model, q, pre, cut, confirm=confirm, manual=False)
                    rec, brec = wake(), barge_wake()
                    self._vad.reset()
                    preroll.clear()
                    self.follow_pending = self.follow or self.keep()
                    if self.state != "speaking":
                        self.state = "idle"
        finally:
            try:
                stream.close()
            except Exception:
                pass

    def _heard_wake(self, rec, block):
        """True only when a phrase *begins* with the wake word (or 'hey/ok/okay <wake>')."""
        done = rec.AcceptWaveform(block)
        text = json.loads(rec.Result() if done else rec.PartialResult()).get("text" if done else "partial", "")
        words = text.split()
        if not words:
            return False
        return (words[0] in self.words
                or (len(words) >= 2 and (words[0] + " " + words[1]) in self.words)
                or (words[0] in {"hey", "ok", "okay"} and len(words) == 1))

    @staticmethod
    def _wake_like(model, pcm):
        import vosk
        r = vosk.KaldiRecognizer(model, 16000)
        r.AcceptWaveform(pcm)
        words = json.loads(r.FinalResult())["text"].split()
        if not words:
            return False
        if words[0] in {"hey", "ok", "okay"} and len(words) >= 2:
            return words[1] in WAKE_LIKE
        return words[0] in WAKE_LIKE

    def _command(self, model, q, phrase=b"", cut=None, confirm=False, manual=False):
        """Hear the request with Silero VAD gating, adaptive end-of-turn pause, and Whisper + Vosk transcription."""
        import queue
        import vosk
        self.state = "listening"
        self.partial = ""
        threading.Thread(target=self._prewarm, daemon=True).start()
        rec = vosk.KaldiRecognizer(model, 16000)
        rec.SetWords(True)
        cmd_vad = self._vad or SileroStreamVAD()
        cmd_vad.reset()
        frames, words, vosk_acc = [], [], bytearray()
        feed = [phrase[i:i + 1024] for i in range(0, len(phrase), 1024)]
        cut_frames = int(round((cut or 0.0) / 0.032)) if cut is not None else None
        n_pre, cmd_speech, silence_n = 0, 0, 0
        in_sp, vad_on, vad_off = False, 0, 0
        t0 = time.monotonic()
        max_wait_s = 10.0 if self.keep() else (7.0 if manual else 6.0)
        while time.monotonic() - t0 < 18.0:
            live = not feed
            if feed:
                block = feed.pop(0)
                n_pre += 1
                filt_pcm = block
                f32 = np.frombuffer(block, np.int16).astype(np.float32) / 32768.0
            else:
                try:
                    block = q.get(timeout=0.5)
                except queue.Empty:
                    if cmd_speech < 5 and time.monotonic() - t0 > max_wait_s:
                        self.state = "idle"
                        self.partial = ""
                        return
                    continue
                raw_f32 = np.frombuffer(block, np.int16).astype(np.float32) / 32768.0
                f32 = self._hpf.process(raw_f32)
                filt_pcm = (np.clip(f32, -0.999, 0.999) * 32767.0).astype(np.int16).tobytes()
                rms = float(np.sqrt(np.mean(f32 * f32))) * 32768.0
                self.level = self.level * 0.55 + 0.45 * min(1.0, math.sqrt(rms / 2200.0))

            p = cmd_vad.prob(f32)
            if p >= 0.45:
                vad_on += 1
                vad_off = 0
                is_sp = True if in_sp else vad_on >= 2
            elif p >= 0.25 and in_sp:
                vad_off = 0
                is_sp = True
            else:
                vad_on = 0
                vad_off += 1
                is_sp = in_sp and vad_off < 4
            in_sp = is_sp
            frames.append((filt_pcm, is_sp))

            is_cmd_region = live or (cut_frames is not None and n_pre >= cut_frames + 3) or (cut_frames is None and n_pre > 18)
            if is_cmd_region:
                if is_sp:
                    cmd_speech += 1
                    silence_n = 0
                elif live and cmd_speech >= 5:
                    silence_n += 1

            vosk_acc.extend(filt_pcm)
            if len(vosk_acc) >= 3072 or (live and not feed and len(vosk_acc) >= 1024 and silence_n >= 10):
                vchunk = bytes(vosk_acc)
                vosk_acc.clear()
                if rec.AcceptWaveform(vchunk):
                    words += json.loads(rec.Result()).get("result", [])
                    raw_part = " ".join(w["word"] for w in words)
                else:
                    part = json.loads(rec.PartialResult())["partial"]
                    raw_part = (" ".join(w["word"] for w in words) + " " + part).strip() if part else ""
                if raw_part:
                    self.partial = strip_wake_prefix(raw_part)[0] if phrase else raw_part

            if live:
                if cmd_speech < 5:
                    if time.monotonic() - t0 > max_wait_s:
                        self.state = "idle"
                        self.partial = ""
                        return
                else:
                    ptoks = self.partial.split()
                    last_w = ptoks[-1].lower() if ptoks else ""
                    need_silence = 39 if last_w in DANGLING_WORDS else 20  # ~1.25 s if mid-clause, else ~0.64 s
                    if silence_n >= need_silence:
                        break

        if vosk_acc:
            rec.AcceptWaveform(bytes(vosk_acc))
            vosk_acc.clear()
        words += json.loads(rec.FinalResult()).get("result", [])
        if cmd_speech < 3:
            self.state = "idle"
            self.partial = ""
            return

        sp_idxs = [i for i, (_, sp) in enumerate(frames) if sp]
        if not sp_idxs:
            self.state = "idle"
            self.partial = ""
            return
        i0 = max(0, sp_idxs[0] - 7)
        i1 = min(len(frames), sp_idxs[-1] + 8)
        pcm = b"".join(b for b, _ in frames[i0:i1])
        speech_s = len(sp_idxs) * 0.032

        cut_s = 0.0 if cut is None else cut
        if phrase and words and cut is None:
            g = vosk.KaldiRecognizer(model, 16000, json.dumps(self.words + ["[unk]"]))
            g.SetWords(True)
            g.AcceptWaveform(b"".join(b for b, _ in frames))
            gwords = json.loads(g.FinalResult()).get("result", [])
            cut_s = next((w["end"] for w in gwords if w["word"] in self.words or w["word"] in {"hey", "ok", "okay"}),
                         words[0]["start"] + 0.4)
        text = " ".join(w["word"] for w in words if w["start"] >= cut_s) if (phrase and not manual) else " ".join(
            w["word"] for w in words)
        if phrase and not manual and text:
            text = strip_wake_prefix(text)[0]
        self.partial = ""
        if os.environ.get("ZEHEN_DEBUG"):
            print(f"[heard] cut {cut_s:.2f}s speech {speech_s:.2f}s words {[(w['word'], round(w['start'], 2)) for w in words]}",
                  flush=True)

        self.state = "thinking"
        small = text
        heard = whisper(self.cfg, pcm)
        if not heard:
            try:
                hints = self.hints()
                heard = hear_local(self.cfg, pcm, hints)
                if heard and (not sane_transcript(heard, hints, small) or is_hallucination(heard, speech_s)):
                    heard = ""
            except Exception:
                heard = ""
        if os.environ.get("ZEHEN_DEBUG"):
            print(f"[ear] whisper {heard!r} | vosk {small!r} | confirm {confirm}", flush=True)
        if heard:
            cleaned, matched_wake = strip_wake_prefix(heard)
            if not manual and phrase and confirm and not matched_wake and speech_s < 0.9:
                self.state = "idle"
                return
            text = cleaned or heard
        if is_hallucination(text, speech_s):
            self.state = "idle"
            return
        self.alts = [small] if small and small.lower().strip(" .") != text.lower().strip(" .") else []
        if len(text.strip()) > 1:
            self.heard, self.heard_at = text.strip(), time.monotonic()
            reply = self.on_text(text.strip())
            self.say(reply)
            started = time.monotonic() + 1.5
            while reply and not self.muted and time.monotonic() < started:
                time.sleep(0.01)
            self.chain = self.chain + 1 if self.chain_on else 0
            self.follow = (bool(reply) and self.chatty() and reply.rstrip().endswith("?") and self.chain < 3
                           and not self.cfg.get("no_follow_up"))
        else:
            self.state = "idle"

    @staticmethod
    def _resolve_voice(tts, spec):
        """Resolve a single voice ('af_heart') or weighted blend ('af_heart:0.7+af_bella:0.3')."""
        spec = (spec or VOICE_NAME).strip()
        if "+" not in spec and ":" not in spec:
            return spec
        try:
            parts = [p.strip() for p in spec.split("+") if p.strip()]
            weights, styles = [], []
            for part in parts:
                name, _, w = part.partition(":")
                styles.append(tts.get_voice_style(name.strip()))
                weights.append(float(w) if w else 1.0)
            total = sum(weights) or 1.0
            blend = sum(s * (w / total) for s, w in zip(styles, weights))
            return blend
        except Exception:
            return VOICE_NAME

    def speak(self, text):
        """Say it out loud via pipelined sentence-streaming Kokoro TTS (or Windows SAPI5 if Kokoro isn't installed).
        Streams chunk-by-chunk for low latency, drives real lip-sync levels, and halts cleanly on barge-in."""
        chunks = split_sentences(text)
        if not chunks:
            return
        import queue
        self.talk.acquire()
        self._stop_speak.clear()
        self.state, self.muted, self.spoke = "speaking", True, True
        try:
            if self.tts_ok:
                try:
                    tts = tts_engine()
                except Exception:
                    self.tts_ok = False
                    tts = None
                if tts is not None:
                    import sounddevice as sd
                    style = self._resolve_voice(tts, self.cfg.get("voice_name", VOICE_NAME))
                    speed = float(self.cfg.get("voice_speed", 1.02))
                    audio_q = queue.Queue(maxsize=2)
                    prod_err = []

                    def produce():
                        try:
                            for sent in chunks:
                                if self._stop_speak.is_set():
                                    break
                                samples, rate = tts.create(tts_phonemes(tts, sent), voice=style, speed=speed, is_phonemes=True)
                                s = np.asarray(samples, dtype=np.float32).reshape(-1)
                                fade = min(240, len(s) // 4)
                                if fade > 1:
                                    ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
                                    s[:fade] *= ramp
                                    s[-fade:] *= ramp[::-1]
                                while not self._stop_speak.is_set():
                                    try:
                                        audio_q.put((s, int(rate)), timeout=0.1)
                                        break
                                    except queue.Full:
                                        continue
                        except Exception as ex:
                            prod_err.append(ex)
                        finally:
                            for _ in range(10):
                                try:
                                    audio_q.put(None, timeout=0.05)
                                    break
                                except queue.Full:
                                    if self._stop_speak.is_set():
                                        break

                    threading.Thread(target=produce, daemon=True).start()
                    first = None
                    while not self._stop_speak.is_set():
                        try:
                            first = audio_q.get(timeout=0.1)
                            break
                        except queue.Empty:
                            continue
                    if first is not None and not self._stop_speak.is_set():
                        rate = first[1]
                        stream = None
                        for attempt in range(2):
                            try:
                                stream = sd.OutputStream(samplerate=rate, channels=1, dtype="float32", blocksize=1024)
                                stream.start()
                                break
                            except Exception:
                                stream = None
                                if attempt == 0:
                                    time.sleep(0.05)
                        if stream is not None:
                            try:
                                item = first
                                while item is not None and not self._stop_speak.is_set():
                                    s, _ = item
                                    for i in range(0, len(s), 1024):
                                        blk = s[i:i + 1024]
                                        if self._stop_speak.is_set():
                                            cut_n = min(240, len(blk))
                                            if cut_n > 1:
                                                fade_out = blk[:cut_n] * np.linspace(1.0, 0.0, cut_n, dtype=np.float32)
                                                stream.write(fade_out[:, None])
                                            break
                                        rms = float(np.sqrt(np.mean(blk * blk)))
                                        self.speak_rms = rms * 32768.0
                                        self.speak_level = self.speak_level * 0.4 + 0.6 * min(1.0, math.sqrt(rms / 0.12))
                                        stream.write(blk[:, None])
                                    if self._stop_speak.is_set():
                                        break
                                    while not self._stop_speak.is_set():
                                        try:
                                            item = audio_q.get(timeout=0.1)
                                            break
                                        except queue.Empty:
                                            continue
                                if not self._stop_speak.is_set():
                                    stream.write(np.zeros((int(rate * 0.08), 1), dtype=np.float32))
                                return
                            except Exception:
                                return
                            finally:
                                try:
                                    stream.close()
                                except Exception:
                                    pass
                        return
                    if not prod_err:
                        return
            ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  "$s.SelectVoiceByHints('Female'); $s.Speak($env:ZEHEN_SAY)")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], env={**os.environ, "ZEHEN_SAY": clean_for_speech(text)},
                           timeout=30, creationflags=0x08000000)
        except (OSError, subprocess.TimeoutExpired):
            pass
        finally:
            self.speak_level = 0.0
            self.speak_rms = 0.0
            self.muted = False
            if self.state == "speaking":
                self.state = "idle"
            self.talk.release()


def clipboard_text():
    """Read text from the clipboard. Uses native Win32 APIs when available to avoid PowerShell process lag."""
    if sys.platform == "win32":
        if u32.OpenClipboard(None):
            try:
                h = u32.GetClipboardData(13)  # CF_UNICODETEXT
                if h:
                    ptr = k32.GlobalLock(h)
                    if ptr:
                        try:
                            return ctypes.wstring_at(ptr).strip()
                        finally:
                            k32.GlobalUnlock(h)
            finally:
                u32.CloseClipboard()
        return ""
    ps = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"
    return subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, encoding="utf-8",
                          timeout=10, creationflags=0x08000000).stdout.strip()


def set_clipboard_text(text):
    """Copy Unicode text to the Windows clipboard via native Win32 APIs (fallback: clip.exe)."""
    s = str(text or "")
    if sys.platform == "win32":
        raw = (s + "\0").encode("utf-16-le")
        if u32.OpenClipboard(None):
            try:
                u32.EmptyClipboard()
                h = k32.GlobalAlloc(0x0002, len(raw))  # GMEM_MOVEABLE
                if h:
                    ptr = k32.GlobalLock(h)
                    if ptr:
                        try:
                            ctypes.memmove(ptr, raw, len(raw))
                        finally:
                            k32.GlobalUnlock(h)
                        if u32.SetClipboardData(13, h):
                            return True
            finally:
                u32.CloseClipboard()
    try:
        subprocess.run(["clip"], input=s, text=True, encoding="utf-8", creationflags=0x08000000, timeout=5)
        return True
    except Exception:
        return False


def ctrl_scroll(notches):
    pyautogui.keyDown("ctrl")
    try:
        pyautogui.scroll(notches * (120 if sys.platform == "win32" else 1))
    finally:
        pyautogui.keyUp("ctrl")


def make_detector():
    if not MODEL.exists():
        urllib.request.urlretrieve(MODEL_URL, MODEL)
    return vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)), running_mode=vision.RunningMode.VIDEO,
        num_hands=2, min_hand_detection_confidence=0.6, min_tracking_confidence=0.6))


# --- First run: one checklist for everything ZEHEN needs. What is already on this PC is skipped. ---

SETUP_MODULES = {"vosk": "vosk", "sounddevice": "sounddevice", "faster_whisper": "faster-whisper",
                 "kokoro_onnx": "kokoro-onnx", "uiautomation": "uiautomation", "PIL": "pillow",
                 "winrt.windows.media.ocr": "winrt-Windows.Media.Ocr==3.2.1",
                 "winrt.windows.graphics.imaging": "winrt-Windows.Graphics.Imaging==3.2.1",
                 "winrt.windows.storage.streams": "winrt-Windows.Storage.Streams==3.2.1"}


def _missing_packages():
    import importlib.util
    return [pip for mod, pip in SETUP_MODULES.items() if importlib.util.find_spec(mod) is None]


def _install_packages(note):
    if getattr(sys, "frozen", False):
        raise RuntimeError("these are bundled in the .exe")
    miss = _missing_packages()
    note("Installing " + ", ".join(miss))
    if subprocess.run([sys.executable, "-m", "pip", "install", *miss], capture_output=True,
                      creationflags=0x08000000).returncode:
        raise RuntimeError("pip couldn't install " + ", ".join(miss))


def _fetch_all(base, folder, files, label):
    """Run-function for a model made of several files: only the missing ones are downloaded."""
    def run(note):
        folder.mkdir(parents=True, exist_ok=True)
        for i, f in enumerate(files):
            if not (folder / f).exists():
                fetch(base + f, folder / f, progress=lambda d, n, i=i: note(
                    f"{label} {d / 1e6:.0f}/{n / 1e6:.0f} MB", (i + (d / n if n else 0)) / len(files)))
    return run


def setup_items(cfg):
    """The checklist, in order. check(): already here? skip(): not needed right now. run(note): get it."""
    name = cfg.get("stt_model", "base.en")
    whisper_dir = DATA / ("whisper-" + name)
    items = [
        dict(key="packages", name="Python packages", core=True, check=lambda: not _missing_packages(),
             run=_install_packages),
        dict(key="hands", name="Hand tracking model", core=False, check=MODEL.exists,
             run=lambda note: fetch(MODEL_URL, MODEL, progress=lambda d, n: note(
                 f"Hand model {d / 1e6:.0f}/{n / 1e6:.0f} MB", d / n if n else None)))]
    if cfg.get("voice", True):
        items += [
            dict(key="wake", name="Wake word (Vosk)", core=True, check=VOSK_DIR.exists,
                 run=lambda note: fetch(VOSK_URL, VOSK_DIR, unzip=True, progress=lambda d, n: note(
                     f"Wake word {d / 1e6:.0f}/{n / 1e6:.0f} MB", d / n if n else None))),
            dict(key="voice", name="Her voice (Kokoro)", core=True,
                 check=lambda: all((DATA / f).exists() for f in KOKORO_FILES),
                 run=_fetch_all(KOKORO_URL, DATA, KOKORO_FILES, "Voice")),
            dict(key="hearing", name="Hearing (Whisper)", core=True,
                 check=lambda: all((whisper_dir / f).exists() for f in WHISPER_FILES),
                 run=_fetch_all(WHISPER_URL % name, whisper_dir, WHISPER_FILES, "Hearing")),
            dict(key="brain", name="Offline brain (Qwen3)", core=False,
                 skip=lambda: "using your cloud key" if llm_endpoint(cfg) else "",
                 check=lambda: LOCAL_FILE.exists() and _llama_ready(),
                 run=lambda note: local_llm(note, load=False))]
    return items


def _llama_ready():
    import importlib.util
    return importlib.util.find_spec("llama_cpp") is not None or bool(getattr(sys, "frozen", False))


class Setup:
    """Runs the checklist on a thread. State per item: pending, working, found (already here), skipped, done, failed.
    Anything missing is fetched; anything present is left alone, so a fork's first run gets everything and every later
    run takes a blink. A failure (offline, disk full) is shown and retried next launch."""

    def __init__(self, cfg, items=None):
        self.items = items if items is not None else setup_items(cfg)
        for it in self.items:
            it.setdefault("skip", lambda: "")
            it.update(state="pending", frac=None, msg="", finished=threading.Event())
        self.core, self.done, self.running = threading.Event(), threading.Event(), False

    def start(self):
        if self.running:
            return
        self.running = True
        self.done.clear()
        for it in self.items:
            it["finished"].clear()
            it["state"], it["msg"] = "pending", ""
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        for it in self.items:
            it["state"] = "working"
            try:
                if why := it["skip"]():
                    it["state"], it["msg"] = "skipped", why
                elif it["check"]():
                    it["state"], it["msg"] = "found", "already here"
                else:
                    it["run"](lambda msg, frac=None, it=it: it.update(msg=msg, frac=frac))
                    it["state"], it["msg"] = "done", ""
            except Exception as e:
                it["state"], it["msg"] = "failed", (str(e) or type(e).__name__)[:70]
            it["frac"] = None
            it["finished"].set()
            if all(i["finished"].is_set() for i in self.items if i.get("core")):
                self.core.set()
        self.core.set()
        self.running = False
        self.done.set()

    def item(self, key):
        return next((i for i in self.items if i["key"] == key), None)

    def progress(self):
        """(finished, total, the item being worked on or None)."""
        total = len(self.items)
        return (sum(i["state"] in ("found", "skipped", "done", "failed") for i in self.items), total,
                next((i for i in self.items if i["state"] == "working"), None))


class Tracker:
    """Camera + gestures on a background thread. The UI only reads self.state, a fresh snapshot per frame.
    Main hand (right, or whichever is alone) drives the cursor; the other hand zooms and switches apps."""

    def __init__(self, cam, cfg, start=True):
        self.cam, self.cfg = cam, cfg
        self.running, self.paused, self.error, self.mouse_down = True, False, None, False
        self.lock = threading.Lock()  # guards self.ink: the recognizer thread trims it while we draw into it
        self.mode, self.search = None, False  # mode: None | "launcher" | "pad" | "keyboard"
        self.reply, self.reply_at, self.dl = "", -99.0, None  # voice: what it last said, or what went wrong, and when
        self.ink, self.stroke, self.ink_at, self.recognizing = [], None, 0.0, False
        self.chunks, self.query, self.alts = [], "", []  # chunks: text the pad typed, so "⌫ word" can undo it
        self.windows, self.apps, self.search_cache = [], [], ("", [])
        self.pending_action = None
        _voice_timer.on_alarm = lambda lbl: (self.voice.say(f"Your {lbl} timer is done.") if getattr(self, "voice", None) else None)
        self.hover, self.pressed, self.pressed_until = None, None, 0.0
        self.flash, self.flash_until = "", 0.0
        self.pinch2, self.zoom_d0, self.zoom_since = False, None, 0.0
        self.swipe_hist, self.swipe_at, self.swipe_cool = [], -9.0, 0.0
        self.last_set, self.mouse_free_at = None, 0.0  # where we last put the cursor; when we may again
        self.tap_at, self.tap_pos, self.double_at = -9.0, None, -9.0  # last quick click: double-pinch detection
        self.ui, self.aspect = panel(), 16 / 9
        self._publish(0.0, [], None, None, 0.0, None, 0.0, False)
        self.setup = Setup(cfg) if start else None  # first run: fetch whatever is missing, skip what is here
        if start:
            threading.Thread(target=memory_keeper, daemon=True).start()
        self.memory, self.camera_on = [], cfg.get("camera_on", True)  # memory: the last few things you asked
        self.last_acts, self._som_img = [], None
        self.chatty = False  # the last request was a conversation (no actions): she keeps listening for your reply
        self.dict_until, self.last_typed = 0.0, ""  # dictation: what you say is typed, until you say stop
        self.voice = (Voice(cfg, self._agent, lambda: self.paused, self._say, lambda: self.chatty, self._hints,
                      self.dictating, self.setup)
                      if start and cfg.get("voice", True) else None)
        if start:
            self.setup.start()
            if self.voice and sys.platform == "win32":
                self.voice.start()
            threading.Thread(target=self._load_apps, daemon=True).start()
            threading.Thread(target=self._run, daemon=True).start()

    def _load_apps(self):
        cache = DATA / "apps.json"  # last time's list is there at once; today's replaces it a few seconds later
        try:
            self.apps = [tuple(a) for a in json.loads(cache.read_text(encoding="utf-8"))]
        except (OSError, ValueError):
            pass
        try:
            self.apps = installed_apps()
            DATA.mkdir(exist_ok=True)
            cache.write_text(json.dumps(self.apps), encoding="utf-8")
        except Exception:
            pass  # launcher still has windows, controls and the writing pad

    def _run(self):
        try:
            self._loop()
        except Exception as e:
            self.error = str(e) if isinstance(e, RuntimeError) else f"{type(e).__name__}: {e}"
        finally:
            self.running = False
            if self.mouse_down:
                pyautogui.mouseUp()  # never leave the button stuck

    def _release(self):
        if self.mouse_down:
            pyautogui.mouseUp()
            self.mouse_down = False

    def _flash(self, text, secs=1.2):
        self.flash, self.flash_until = text, time.monotonic() + secs

    def _loop(self):
        if self.setup is not None:
            self.setup.item("hands")["finished"].wait(180)  # its file may still be arriving on a first run
        det = make_detector()  # released while the camera is off, loaded again when it is back
        sw, sh = pyautogui.size()
        fx, fy = OneEuro(), OneEuro()
        pfx, pfy = OneEuro(INK_MIN_CUTOFF, INK_BETA), OneEuro(INK_MIN_CUTOFF, INK_BETA)
        self.aspect = sw / sh
        last_timestamp_ms = -1
        raw, count, gesture, since, fired = None, 0, None, 0.0, False
        lock_until, scroll_y0, main_label = 0.0, None, None
        m = lambda v: min(max((v - MARGIN) / (1 - 2 * MARGIN), 0.0), 1.0)
        try:
            while self.running:
                now = time.monotonic()
                if not self.camera_on:  # voice only: release the camera so its light goes out
                    if self.cam is not None:
                        self.cam.release()
                        self.cam = None
                        if det is not None:
                            det.close()
                            det = None
                    self._release()
                    self._end_stroke(now)
                    raw, count, gesture, scroll_y0, self.zoom_d0, self.hover = None, 0, None, None, None, None
                    self.ui = self._layout()
                    self._publish(now, [], None, None, 0.0, None, now, False)
                    time.sleep(0.1)
                    continue
                if det is None:
                    det = make_detector()
                if self.cam is None:
                    self.cam = open_camera(self.cfg.get("camera", 0))
                    if self.cam is None:
                        self.camera_on = False  # couldn't reopen it: stay voice only rather than crash
                        self._say("Camera won't open. Staying voice only.")
                        continue
                ok, frame = self.cam.read()
                if not ok:
                    raise RuntimeError(CAMERA_HELP)
                rgb = cv2.cvtColor(cv2.flip(frame, 1), cv2.COLOR_BGR2RGB)  # mirror: move right = cursor right
                timestamp_ms = max(int(now * 1000), last_timestamp_ms + 1)
                last_timestamp_ms = timestamp_ms
                res = det.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), timestamp_ms)
                # MediaPipe labels handedness assuming a mirrored image, which we give it, so labels are real
                main = self.cfg.get("main_hand", "Right")
                hands = [] if self.paused else sorted(
                    zip((h[0].category_name for h in res.handedness), res.hand_landmarks), key=lambda h: h[0] != main)
                self.ui = self._layout()
                if not hands:
                    self._release()  # hand left mid-drag: never leave the button stuck
                    self._end_stroke(now)
                    raw, count, gesture, scroll_y0, self.zoom_d0, self.hover = None, 0, None, None, None, None
                    self._publish(now, [], None, None, 0.0, None, now, False)
                    continue
                (label, lm), lm2 = hands[0], (hands[1][1] if len(hands) > 1 else None)
                if label != main_label:  # the other hand took over the cursor: don't smooth across hands
                    main_label, fx, fy = label, OneEuro(), OneEuro()
                    pfx, pfy = OneEuro(INK_MIN_CUTOFF, INK_BETA), OneEuro(INK_MIN_CUTOFF, INK_BETA)

                # pointer = index knuckle: it stays put while pinching, unlike the fingertip
                x, y = fx(m(lm[5].x) * sw, now), fy(m(lm[5].y) * sh, now)
                # the pen is where a pen would be: between the pinched thumb and index tips
                pen = pfx(m((lm[4].x + lm[8].x) / 2) * sw, now), pfy(m((lm[4].y + lm[8].y) / 2) * sh, now)
                if self.mode == "pad":
                    x, y = pen
                nx, ny = x / sw, y / sh
                self.hover = next((b.id for b in self.ui.buttons if inside(b.r, nx, ny)), None)
                g2 = classify(lm2, self.pinch2) if lm2 is not None else None
                self.pinch2 = g2 == "pinch"

                g = classify(lm, raw == "pinch")
                count, raw = (count + 1 if g == raw else 1), g
                if count >= STABLE_FRAMES and g != gesture:  # gesture changed (debounced)
                    prev, held = gesture, now - since
                    gesture, since, fired = g, now, False
                    if prev == "pinch":
                        if self.mouse_down and held < TAP_S:  # a quick click: a second one soon means "open"
                            self.tap_at = now
                        self._release()
                        self._end_stroke(now)
                    if g == "pinch":
                        self._pinch_start(nx, ny, both_hands=self.pinch2)
                        lock_until = now + CLICK_LOCK_S
                    elif g == "rpinch" and not self.mode:
                        pyautogui.rightClick()

                progress = 0.0
                if gesture in ("palm", "three") and not fired:
                    progress = min((now - since) / HOLD_S, 1.0)
                    if progress >= 1:
                        fired = True
                        if gesture == "palm":
                            self.set_mode(None if self.mode else "launcher")
                        else:
                            self.set_mode(None if self.mode == "pad" else "pad")

                if self.stroke is not None and gesture == "pinch":  # writing: extend the ink line
                    lx, ly = self.stroke[-1]
                    if abs(nx - lx) + abs(ny - ly) > 0.002:
                        self.stroke.append((nx, ny))

                zoom = not self.mode and gesture == "pinch" and self.pinch2
                if zoom:
                    self._release()  # a two-hand pinch is a zoom, never a drag
                    d = math.hypot(lm[5].x - lm2[5].x, lm[5].y - lm2[5].y)
                    if self.zoom_d0 is None:
                        self.zoom_d0, self.zoom_since = d, now
                    elif abs(d / self.zoom_d0 - 1) > ZOOM_STEP:
                        ctrl_scroll(1 if d > self.zoom_d0 else -1)
                        self.zoom_d0 = d
                else:
                    self.zoom_d0 = None

                if lm2 is not None and g2 == "palm" and not zoom:  # other hand waves sideways -> switch app
                    self.swipe_hist = [(t, sx) for t, sx in self.swipe_hist if now - t < SWIPE_S] + [(now, lm2[9].x)]
                    if now > self.swipe_cool and abs(self.swipe_hist[-1][1] - self.swipe_hist[0][1]) > SWIPE_DIST:
                        pyautogui.hotkey("alt", "tab")
                        self.swipe_at, self.swipe_cool, self.swipe_hist = now, now + SWIPE_COOLDOWN, []
                        self._flash("⇄  SWITCH APP", 0.8)
                else:
                    self.swipe_hist = []

                if (not self._mouse_taken(now) and not self.mode and not zoom and gesture in ("point", "pinch")
                        and now >= lock_until and now >= self.tap_at + DOUBLE_TAP_S):
                    # (after a quick click the cursor holds still, so a second pinch opens the same thing)
                    self.last_set = (int(min(max(x, 0), sw - 1)), int(min(max(y, 0), sh - 1)))
                    pyautogui.moveTo(*self.last_set)
                else:
                    self.last_set = None
                if gesture == "scroll" and not self.mode:
                    scroll_y0 = lm[5].y if scroll_y0 is None else scroll_y0
                    off = scroll_y0 - lm[5].y  # joystick: distance from where the V started
                    if abs(off) > SCROLL_DEADZONE:
                        pyautogui.scroll(int((off - math.copysign(SCROLL_DEADZONE, off)) * SCROLL_SPEED))
                else:
                    scroll_y0 = None

                if (self.mode == "pad" and self.ink and self.stroke is None and not self.recognizing
                        and now - self.ink_at > INK_PAUSE_S):
                    self.recognizing = True
                    threading.Thread(target=self._recognize, args=([list(s) for s in self.ink],), daemon=True).start()

                ptr2 = (m(lm2[5].x), m(lm2[5].y)) if lm2 is not None else None
                self._publish(now, [lm] + ([lm2] if lm2 is not None else []), (nx, ny), ptr2, progress,
                              gesture, since, zoom)
        finally:
            if det is not None:
                try:
                    det.close()
                except Exception:
                    pass
            if self.cam is not None:
                self.cam.release()

    def _publish(self, now, hands, ptr, ptr2, progress, gesture, since, zoom):
        active, active_since = gesture, since
        if zoom:
            active, active_since = "zoom", self.zoom_since
        if now - self.swipe_at < 0.6:
            active, active_since = "swipe", self.swipe_at
        if now - self.double_at < 0.6:
            active, active_since = "double", self.double_at
        with self.lock:
            ink = [list(s) for s in self.ink]
        self.state = SimpleNamespace(
            hands=[[(p.x, p.y) for p in lm] for lm in hands], gesture=gesture, active=active, since=active_since,
            ptr=ptr, ptr2=ptr2, progress=progress, zoom=zoom, mode=self.mode, ui=self.ui, hover=self.hover,
            pressed=self.pressed if now < self.pressed_until else None, ink=ink,
            flash=self.flash if now < self.flash_until else "")

    # --- panels: launcher, writing pad, keyboard ---

    def set_mode(self, mode, search=False):
        self._release()
        with self.lock:
            self.ink, self.stroke = [], None
        self.mode, self.search, self.query, self.alts, self.chunks = mode, search, "", [], []
        if mode == "launcher":
            self.windows = list_windows()

    def _pinch_start(self, nx, ny, both_hands):
        if self.mode:
            b = next((b for b in self.ui.buttons if b.id == self.hover), None)
            if b:
                self.pressed, self.pressed_until = b.id, time.monotonic() + 0.3
                b.action()
            elif self.ui.pad and inside(self.ui.pad, nx, ny):
                with self.lock:
                    self.stroke = [(nx, ny)]
                    self.ink.append(self.stroke)
        elif not both_hands and time.monotonic() >= self.mouse_free_at:
            now = time.monotonic()
            if now - self.tap_at < DOUBLE_TAP_S:
                # Windows only counts a double-click if both land within ~4 px and 0.5 s; hand clicks miss that,
                # so send a real one at exactly where the first click went
                pyautogui.doubleClick(*self.tap_pos)
                self.tap_at, self.double_at = -9.0, now
                self._flash("↗  OPEN", 0.6)
                return
            self.tap_pos = pyautogui.position()
            pyautogui.mouseDown()
            self.mouse_down = True

    def _mouse_taken(self, now):
        """True while you're using the real mouse or touchpad: the cursor isn't where we left it last frame,
        so ZEHEN keeps its hands off it for a moment instead of fighting you."""
        if self.last_set is not None:
            cx, cy = pyautogui.position()
            if abs(cx - self.last_set[0]) + abs(cy - self.last_set[1]) > MOUSE_TAKEOVER_PX:
                self._release()
                self.last_set, self.mouse_free_at = None, now + MOUSE_TAKEOVER_S
                self._flash("🖱  MOUSE IN USE", MOUSE_TAKEOVER_S)
        return now < self.mouse_free_at

    def _end_stroke(self, now):
        if self.stroke is not None:
            with self.lock:  # swap in the cleaned-up stroke: what you see is what gets read
                if self.ink and self.ink[-1] is self.stroke:
                    self.ink[-1] = beautify(self.stroke, self.aspect)
            self.stroke, self.ink_at = None, now

    def _recognize(self, strokes):
        try:
            cands = recognize(strokes, *pyautogui.size())
            if cands:
                self._got_text(cands)
        except Exception as e:
            self._flash(f"Handwriting failed: {e}", 3)
        finally:
            with self.lock:
                self.ink = self.ink[len(strokes):]  # keep anything written while we were reading
            self.recognizing = False

    def _got_text(self, cands):
        best, self.alts = cands[0], cands[1:4]
        if self.search:
            self.query = f"{self.query} {best}".strip()
        else:
            gap = " " if self.chunks and self.chunks[-1][-1:].isalnum() and best[:1].isalnum() else ""
            self._type(gap + best)

    def _type(self, text):
        if sys.platform == "win32" and not text.isascii():
            type_text(text)
        else:
            pyautogui.write(text, interval=0.015)
        self.chunks.append(text)

    def _use_alt(self, alt):
        if self.search:
            self.query = " ".join(self.query.split(" ")[:-1] + [alt])
        elif self.chunks:
            last = self.chunks.pop()
            pyautogui.press("backspace", presses=len(last))
            self._type((" " if last.startswith(" ") else "") + alt)
        self.alts = []

    def _backspace(self):
        if self.search:
            self.query = self.query[:-1]
            return
        pyautogui.press("backspace")
        if self.chunks:
            self.chunks[-1] = self.chunks[-1][:-1]
            if not self.chunks[-1]:
                self.chunks.pop()

    def _delete_word(self):
        if self.search:
            self.query = self.query.rpartition(" ")[0]
        elif self.chunks:
            pyautogui.press("backspace", presses=len(self.chunks.pop()))
        else:
            pyautogui.hotkey("ctrl", "backspace")  # nothing written here yet: delete the app's previous word
        self.alts = []

    def _space(self):
        if self.search:
            self.query += " "
        else:
            self._type(" ")

    def dictating(self):
        return time.monotonic() < self.dict_until

    def _dictate(self, text):
        """While dictating, what you say is typed as you say it (Whisper's punctuation and capitals included). A few
        phrases control it. Returns what to say back, or None when this isn't a dictation matter."""
        t = " ".join(re.sub(r"[^\w\s']", " ", text.lower()).split())
        if t in ("stop typing", "stop dictation", "stop dictating", "finish typing", "done typing", "end dictation",
                 "i'm done", "that's all", "stop", "cancel"):
            self.dict_until = 0.0
            return "Done typing."
        if t in ("enter", "press enter", "send", "send it", "send message", "submit", "search", "go", "search it"):
            pyautogui.press("enter")
            self.dict_until = 0.0  # you sent it: the text box is done
            return ""
        if t in ("new line", "next line", "new paragraph"):
            pyautogui.press("enter")
        elif t in ("delete that", "scratch that", "undo that", "remove that"):
            pyautogui.press("backspace", presses=max(len(self.last_typed), 1))
            self.last_typed = ""
        elif t in ("clear", "clear all", "clear everything"):
            pyautogui.hotkey("ctrl", "a")
            pyautogui.press("backspace")
        else:
            self._type(text.strip() + " ")
            self.last_typed = text.strip() + " "
        self.dict_until = time.monotonic() + 25
        self._say("")
        return ""

    def _hints(self):
        """Words worth listening for: your apps, the sites she knows, the windows open right now."""
        return [n for n, _ in self.apps[:40]] + [k.title() for k in list(SITES)[:12]] + [
            t[:30] for _, t in list_windows()[:5]]

    def _say(self, text, frac=None):
        self.reply, self.reply_at, self.dl = text, time.monotonic(), frac  # frac: download progress 0..1, else None

    def _agent(self, text):
        """Voice: ask the model, do what it says, show it the output, repeat until done. Runs on the voice thread.
        Pausing (fist or ⏸) stops it between steps. Returns what to say back."""
        # Safeguard: Check if user is confirming or cancelling a pending destructive action
        if getattr(self, "pending_action", None) and (time.monotonic() - self.pending_action.get("time", 0) <= 35.0):
            t_conf = " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())
            pending = self.pending_action
            if t_conf in ("confirm", "yes confirm", "yes", "yes proceed", "proceed", "yes do it", "do it", "sure proceed", "go ahead"):
                self.pending_action = None
                self._say(f"Confirmed. Executing {pending['desc']}...")
                res = self._do(pending["kind"], pending["v"], confirmed=True)
                return f"Confirmed. {pending['desc'].capitalize()} completed." if res is None else f"Confirmed. {res}"
            elif t_conf in ("cancel", "no", "don't", "abort", "cancel that", "stop", "never mind", "nevermind", "no cancel"):
                self.pending_action = None
                return "Cancelled. No files or system settings were modified."
        self.pending_action = None

        if m := re.search(r"\b(?:(?:turn|switch) (on|off) (?:the )?camera|camera (on|off)|(voice only|no camera))\b",
                          fold(text)):
            on = (m[1] or m[2]) == "on"
            self.set_camera(on)
            return "Camera on. Hands are back." if on else "Camera off. Voice only, as requested."
        if self.voice and re.search(r"\b(?:learn|train|teach|retrain|calibrate|recalibrate)\b.*\bvoice\b", fold(text)):
            self.voice.enroll()
            return "Say Zehen, three times, with a short pause between each."
        fresh = load_config()  # the file is the truth: delete the key there and the next request is offline
        if "llm" in fresh:
            self.cfg["llm"] = fresh["llm"]
        else:
            self.cfg.pop("llm", None)
        t = " ".join(re.sub(r"[^\w\s']", " ", text.lower()).split())
        if re.fullmatch(r"(?:remove|delete|forget|clear|drop) (?:my |the |your )?(?:api )?key|(?:use|go) (?:the )?(?:offline|local)(?: brain| mode)?", t):
            self.cfg.pop("llm", None)
            save_config(self.cfg)
            return "Key removed. I'm using my offline brain now."
        if t in ("stop", "shut up", "be quiet", "quiet", "silence", "stop talking", "enough", "that's enough", "hush",
                 "never mind", "nevermind", "cancel that", "cancel"):
            if self.voice:
                self.voice.shush()
            return ""
        if t in PLEASANT:  # "thanks", "okay", "cool": no reply, and certainly no chat
            return ""
        if self.dictating() and (r := self._dictate(text)) is not None:
            return r
        if self.setup and re.search(r"\b(?:run|do|check|redo|repeat|finish|start)\b.*\bset ?up\b|\binstall everything\b|"
                                    r"\bdownload (?:everything|what you need)\b", fold(text)):
            self.setup.start()
            return "Checking what I need. I'll only fetch what's missing."
        if t in ("list workflows", "list routines", "my workflows", "my routines", "show workflows"):
            wfs = load_workflows()
            return "Saved workflows: " + ", ".join(w["name"] for w in wfs.values()) + "." if wfs else "No workflows saved yet."
        if m_wf := re.fullmatch(r"(?:save (?:that|this|last)?\s*(?:as )?(?:workflow|routine)?\s*|save (?:workflow|routine) )(.+)", t):
            name = m_wf.group(1).strip()
            if not self.last_acts:
                return "Do a task first, then tell me to save it."
            wfs = load_workflows()
            wfs[fold(name)] = {"name": name, "steps": self.last_acts[:10]}
            save_workflows(wfs)
            return f"Saved workflow {name}."
        if m_wf := re.fullmatch(r"(?:delete|remove) (?:the )?(?:workflow|routine) (.+)", t):
            name = m_wf.group(1).strip()
            wfs = load_workflows()
            if fold(name) in wfs:
                del wfs[fold(name)]
                save_workflows(wfs)
                return f"Deleted workflow {name}."
            return f"No workflow named {name}."
        if m_wf := re.fullmatch(r"(?:run|start|execute) (?:the )?(?:(?:workflow|routine) (.+)|(.+?) (?:workflow|routine))", t):
            name = (m_wf.group(1) or m_wf.group(2) or "").strip()
            return self._run_workflow(name)
        if t in READ_ALOUD:  # no AI needed: read the selection, else the window's text
            try:
                words = selected_text() or screen_text(1200)
            except Exception:
                words = ""
            if not words:
                return "I can't see any text to read here."
            words = " ".join(words.split())
            self._say(words[:200])
            return words[:700]
        alts = self.voice.alts if self.voice else []
        for heard in [text, *alts]:  # the other ear may have caught it ("click" for "like"): try every version
            quick = quick_command(heard, self.apps)
            if quick:
                text = heard
                break
        if not quick and len(text.split()) < 2:
            return ""  # one stray word ("hand") is noise, not a request: she does not make something up
        if quick and not quick[1]:  # a fact she knows for certain (the time): say it, no model to make one up
            self._say(quick[0])
            return quick[0]
        if quick:  # no model, no wait: scroll, click, go back... happen at once and quietly
            self._say(quick[0])
            self.last_acts = list(quick[1])
            out = [o for o in (self._do(*next(iter(a.items()))) for a in quick[1]) if o]
            self.memory = (self.memory + [f"{text} => {quick[0]}"])[-5:]
            if warn := next((o for o in out if o.startswith(("Warning:", "Action blocked:"))), ""):
                return warn
            lost = next((o for o in out if o.startswith(("no tab", "no window"))), "")
            if lost:  # tell her what is there, so you can say it again properly
                return lost.replace("no tab like", "I can't find a tab like").replace("no window or tab like", "I can't find")
            if any(o.startswith(("ready", "clicked text box")) for o in out):  # a text box has the cursor: speak now
                self.dict_until = time.monotonic() + 25
                return "Ready to type."
            playing = next((o for o in out if o.startswith("playing")), "")
            if playing:
                self._say(playing.capitalize() + ".")
                return ""
            if any(o.startswith("no video") for o in out):
                return "I can't find that video here."
            if any(o.startswith("no text box") for o in out):
                return "I can't find a text box here."
            bad = next((o for o in out if o.startswith("no '")), "")
            if any("NOTFOUND" in o for o in out):
                return "Jupyter isn't installed on this PC. Say: install Jupyter, and I'll add it."
            return ("I can't find that here." if bad else "")
        windows = "; ".join(t[:40] for _, t in list_windows()[:10]) or "none"
        earlier = "".join(f"Earlier: {e}\n" for e in self.memory)  # so "now click the first one" makes sense
        screen, image = self._look(text)
        ask = (f"Installed apps: {', '.join(n for n, _ in self.apps[:80])}\nOpen windows: {windows}\n{screen}{earlier}"
               + (f"Another transcript of the same audio: {alts[0]}\n" if alts else "")
               + f"Request (from speech recognition): {text}")
        msgs = [{"role": "system", "content": ASK_SYSTEM},
                {"role": "user", "content": [{"type": "text", "text": ask},
                                             {"type": "image_url", "image_url": {"url": image}}] if image else ask}]
        self._say("")
        say, acts, failed, worked, executed, recoveries = "", [], [], [], [], 0
        self.chatty = False
        self._som_img = None
        try:
            for step_i in range(MAX_STEPS):
                reply = chat(self.cfg, msgs, self._say)
                say, acts, done = parse_plan(reply)
                if (meant := re.search(r'"think"\s*:\s*"([^"]{3,90})"', reply)) and acts:
                    self._say(meant[1][:1].upper() + meant[1][1:])  # the pill shows what it understood while it works
                before = screen_fingerprint() if acts else None
                out, step_ui_miss = [], False
                for a in acts:
                    executed.append(a)
                    kind, v = next(iter(a.items()))
                    self._say(self._describe(kind, v))  # shows in the pill while it works: what she is doing right now
                    if (o := self._do(kind, v)):
                        out.append(o)
                        if o.startswith(("Warning:", "Action blocked:")):
                            return o
                        if o.startswith(("no ", "invalid id")):
                            failed.append(o)
                            if o.startswith(("no '", "invalid id")):
                                step_ui_miss = True
                        elif o.startswith(("opened", "switched", "playing", "clicked", "filled", "extracted")):
                            worked.append(o)
                ui_act = any(k in ("click", "click_id", "click_text", "fill_id", "fill_form", "ui_map", "ui_list",
                                   "open_app", "switch", "tab", "focus_window", "press") for a in acts for k in a)
                if ui_act:
                    time.sleep(0.12)
                after = screen_fingerprint() if ui_act else None
                if done and step_ui_miss and recoveries < 1 and step_i < MAX_STEPS - 1:
                    recoveries += 1
                    failed.clear()
                    done = False
                    out.append("Hint: element missed. Call ui_map or click_text to locate it accurately.")
                if done or not out or self.paused:
                    break
                state_note = ""
                if before is not None and after is not None:
                    state_note = f"\nScreen state: window='{after[1]}', focus='{after[2]}' ({'changed' if after != before else 'unchanged'})"
                next_txt = "Output:\n" + "\n".join(out) + state_note
                if self._som_img is not None and vision_ok(self.cfg):
                    som_url = jpeg_data_url(self._som_img)
                    self._som_img = None
                    next_content = [{"type": "text", "text": next_txt}, {"type": "image_url", "image_url": {"url": som_url}}]
                else:
                    self._som_img = None
                    next_content = next_txt
                msgs += [{"role": "assistant", "content": reply},
                         {"role": "user", "content": next_content}]
        except RuntimeError as e:
            say = str(e)
        except Exception as e:
            say = f"{type(e).__name__}: {e}"
        if executed and not any("workflow" in a for a in executed):
            self.last_acts = executed[:10]
        say = " ".join(re.split(r"(?<=[.!?]) ", say)[:2])  # two sentences at most: she talks to be useful, not to talk
        say = re.sub(r"\s+", " ", re.sub(r"[^\w\s.,!?'\-:;()%/&+@#$]", "", say)).strip()  # no emoji or markdown to read aloud
        if failed:  # it didn't work: say so, whatever the model claimed
            what = failed[0].split("'")[1] if "'" in failed[0] else "that"
            say = f"I couldn't find {what}."
        elif acts and say.lower().strip(" .!") in ("", "done", "ok", "okay"):
            say = (worked[-1][:1].upper() + worked[-1][1:] if worked else  # what really happened, not "Done"
                   self._describe(*next(iter(acts[-1].items())), past=True)) + "."
        elif not acts and say.lower().strip(" .!") in ("", "done", "ok", "okay", "sure", "alright"):
            say = ""  # nothing to do and nothing to say: stay quiet rather than make something up
        self.chatty = not acts and bool(say)
        self._say(say)  # also clears any download bar
        self.memory = (self.memory + [f"{text} => {self.reply}"])[-5:]
        return self.reply

    def _look(self, text):
        """What the user is looking at, for requests about the screen ("this", "summarise", "what is this error"):
        the front window's title, the selected text and the visible text, all read on this PC; plus a picture when
        the saved key's service can see. Everything else gets only the window title. Returns (text, image or None)."""
        front = ""
        if sys.platform == "win32" and (h := u32.GetForegroundWindow()):
            front = window_text(h)[:80]
        screen = f"Front window: {front}\n" if front else ""
        if not self.cfg.get("screen", True) or not SCREEN_ASK.search(fold(text)):
            return screen, None
        self._say("Looking at your screen")
        try:
            sel = selected_text()
            img, _ = screen_shot()
            visible = "\n".join(t for t, _, _ in ocr(img))[:2500]
        except Exception:
            return screen, None  # no OCR on this PC: the window title still helps
        screen += (f"Selected text: {sel}\n" if sel else "") + (
            f"Visible text in that window (read by OCR, top to bottom):\n{visible}\n" if visible else "")
        return screen, (jpeg_data_url(img) if vision_ok(self.cfg) else None)

    @staticmethod
    def _describe(kind, v, past=False):
        """One honest phrase for an action: "Opening Spotify" while it runs, "Opened Spotify" when it has."""
        host = urllib.parse.urlparse(v).netloc.removeprefix("www.") if kind == "open_url" else v
        now, then = {"open_app": ("Opening {}", "Opened {}"), "focus_window": ("Switching to {}", "Switched to {}"),
                     "open_url": ("Opening {}", "Opened {}"), "search_web": ("Searching for {}", "Searched for {}"),
                     "type": ("Typing", "Typed it"), "press": ("Pressing {}", "Pressed {}"),
                     "powershell": ("Running a command", "Ran the command"), "click": ("Clicking {}", "Clicked {}"),
                     "play": ("Finding the video", "Playing it"), "tab": ("Switching tabs", "Switched tabs"),
                     "switch": ("Switching to {}", "Switched to {}"), "scroll": ("Scrolling", "Scrolled"),
                     "open_folder": ("Opening {}", "Opened {}"), "ui_list": ("Looking at the screen", "Looked"),
                     "ui_map": ("Mapping controls", "Mapped controls"), "click_id": ("Clicking #{}", "Clicked #{}"),
                     "fill_id": ("Filling field", "Filled field"), "fill_form": ("Filling form", "Filled form"),
                     "extract": ("Extracting data", "Extracted data"), "workflow": ("Running workflow", "Ran workflow"),
                     "wait": ("Waiting", "Waited"), "volume": ("Volume {}", "Volume {}"), "window": ("Window {}", "Window {}"),
                     "media": ("Media", "Media"), "mouse": ("Clicking", "Clicked"), "zoom": ("Zooming", "Zoomed"),
                     "focus_input": ("Finding the text box", "Ready to type"), "dictate": ("Ready to type", "Ready to type"),
                     "click_text": ("Clicking {}", "Clicked {}"), "move": ("Moving to {}", "Moved to {}"), "read_screen": ("Reading the screen", "Read the screen"),
                     "system_info": ("Checking system status", "Checked system status"),
                     "clipboard": ("Accessing clipboard", "Accessed clipboard"),
                     "empty_recycle_bin": ("Emptying recycle bin", "Emptied recycle bin"),
                     "timer": ("Managing timer", "Timer updated"),
                     "network": ("Checking network", "Checked network"),
                     "open_download": ("Opening download", "Opened download")
                     }.get(kind, ("Working", "Done"))
        return (then if past else now).format(host[:40])

    def set_camera(self, on):
        """Camera off = voice only: the sensor really stops (its light goes out) and hands are ignored."""
        self.camera_on = on
        self.cfg["camera_on"] = on
        save_config(self.cfg)

    def _do(self, kind, v, confirmed=False):
        """Run one model-chosen action; powershell returns its output so the model can see it."""
        safety, reason = audit_action_safety(kind, v)
        if safety == "blocked":
            return f"Action blocked: {reason}."
        if safety == "needs_confirmation" and not confirmed:
            self.pending_action = {"kind": kind, "v": v, "desc": reason, "time": time.monotonic()}
            if self.voice:
                self.voice.follow = True
            return f"Warning: This will {reason}. Are you sure? Say 'confirm' to proceed or 'cancel' to abort."

        if kind == "open_app":
            if m := search_apps(self.apps, v, 1):
                launch(m[0][1])
                return "opened " + m[0][0]
            return f"no app like '{v}'"
        elif kind == "focus_window":
            wins = list_windows()
            if m := next((h for h, t in wins if fold(v) in fold(t)), None):
                focus_window(m)
                return "switched to " + v
            if (idx := best_match(v, [t for _, t in wins])) is not None:
                focus_window(wins[idx][0])
                return "switched to " + wins[idx][1][:40]
            return f"no window like '{v}'"
        elif kind == "open_url":
            target = v if v.startswith(("http://", "https://")) else f"https://{v}" if "." in v else None
            if target:
                webbrowser.open(target)
                return "opened " + urllib.parse.urlparse(target).netloc
            return f"no link like '{v}'"
        elif kind == "search_web":
            webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(v))
        elif kind == "type":
            self._type(v)
        elif kind == "press":
            keys = [k.strip().lower() for k in v.split("+")]
            if all(k in pyautogui.KEYBOARD_KEYS for k in keys):
                pyautogui.hotkey(*keys)
        elif kind == "window":
            cmd = {"maximize": "max", "minimize": "min", "close window": "close"}.get(v.lower().strip(), v.lower().strip())
            if cmd in ("max", "min", "close"):
                window_cmd(cmd)
        elif kind == "volume":
            v_low = v.lower().strip()
            if v_low in ("mute", "unmute"):
                pyautogui.press("volumemute")
            elif "up" in v_low or "down" in v_low:
                digits = re.search(r"\d+", v_low)
                presses = int(digits[0]) if digits else 5
                pyautogui.press("volumeup" if "up" in v_low else "volumedown", presses=presses)
        elif kind == "media" and v in ("playpause", "nexttrack", "prevtrack"):
            pyautogui.press(v)
        elif kind == "powershell":
            return run_powershell(v)
        elif kind == "scroll":
            x, y = pyautogui.position()
            agent_point(x, y, "Scrolling", icon="scroll", click=False, glide=False)
            parts = v.strip().lower().split()
            d = parts[0] if parts else "down"
            if d in ("top", "bottom"):
                pyautogui.press("home" if d == "top" else "end")
            elif d in ("up", "down"):
                amt_str = " ".join(parts[1:])
                digits = re.search(r"\d+", amt_str)
                amt = int(digits[0]) if digits else {"a lot": 15, "fast": 15, "more": 10, "a bit": 3, "a little": 3}.get(amt_str, 6)
                pyautogui.scroll((1 if d == "up" else -1) * amt * (120 if sys.platform == "win32" else 1))
        elif kind == "mouse":
            x, y = pyautogui.position()
            agent_point(x, y, {"double": "Double click", "right": "Right click"}.get(v, "Click"), glide=False)
            {"click": pyautogui.click, "double": pyautogui.doubleClick, "right": pyautogui.rightClick}.get(
                v, lambda: None)()
        elif kind == "move":
            return move_to(v)
        elif kind == "zoom":
            ctrl_scroll(3 if v == "in" else -3)
        elif kind == "play":
            return play_video(v)
        elif kind == "focus_input":
            return focus_input(v)
        elif kind == "dictate":
            self.dict_until = time.monotonic() + 25 if v == "on" else 0.0
            return "ready to type"
        elif kind == "tab":
            return switch_tab(v)
        elif kind == "switch":
            return switch_to(v)
        elif kind == "open_folder" and v in FOLDERS:
            os.startfile(FOLDERS[v])
        elif kind == "wait":
            m = re.search(r"\d+(?:\.\d+)?", v)
            time.sleep(min(float(m[0]) if m else 1.0, 5.0))
        elif kind == "ui_list":
            return ui_list()
        elif kind == "ui_map":
            txt, som_img = ui_map(include_image=vision_ok(self.cfg))
            self._som_img = som_img
            return txt
        elif kind == "click_id":
            return ui_click_id(v)
        elif kind == "fill_id":
            return ui_fill_id(v, self._type)
        elif kind == "fill_form":
            return ui_fill_form(v, self._type)
        elif kind == "extract":
            return extract_screen_data(self.cfg, v, self._say)
        elif kind == "workflow":
            act, _, arg = v.partition(":")
            act, arg = act.strip().lower(), arg.strip()
            if act == "list":
                wfs = load_workflows()
                return "Saved workflows: " + ", ".join(w["name"] for w in wfs.values()) if wfs else "no workflows saved"
            if act == "save" and arg:
                if not self.last_acts:
                    return "no recent actions to save"
                wfs = load_workflows()
                wfs[fold(arg)] = {"name": arg, "steps": self.last_acts[:10]}
                save_workflows(wfs)
                return f"saved workflow {arg}"
            if act == "delete" and arg:
                wfs = load_workflows()
                if fold(arg) in wfs:
                    del wfs[fold(arg)]
                    save_workflows(wfs)
                    return f"deleted workflow {arg}"
                return f"no workflow named {arg}"
            return self._run_workflow(arg or v)
        elif kind == "click":
            out = ui_click(v)
            if out.startswith("no '"):  # no accessible name for it: find the words on screen instead
                try:
                    out2 = click_text(v)
                    return out2 if out2.startswith("clicked") else out
                except Exception:
                    return out
            return out
        elif kind == "click_text":
            return click_text(v)
        elif kind == "read_screen":
            return screen_text(2500) or "(no text found on screen)"
        elif kind == "system_info":
            if v in ("battery", "power"):
                return system_battery()
            elif v in ("memory", "ram"):
                return system_memory()
            elif v in ("window", "app"):
                return active_window_title()
            return f"unknown system info '{v}'"
        elif kind == "clipboard":
            if v in ("read", "preview", "get"):
                return clipboard_preview()
            elif v == "clear":
                if sys.platform == "win32" and u32.OpenClipboard(None):
                    try:
                        u32.EmptyClipboard()
                        return "clipboard cleared"
                    finally:
                        u32.CloseClipboard()
            return f"unknown clipboard action '{v}'"
        elif kind == "empty_recycle_bin":
            return empty_recycle_bin()
        elif kind == "timer":
            if v.startswith("start "):
                try:
                    return _voice_timer.start(int(v.split()[1]))
                except Exception:
                    return "Invalid timer duration"
            elif v in ("status", "check"):
                return _voice_timer.status()
            elif v in ("cancel", "stop"):
                return _voice_timer.cancel()
            return f"unknown timer action '{v}'"
        elif kind == "network":
            return system_network()
        elif kind == "open_download":
            return open_latest_download()

    def _run_workflow(self, name):
        """Replay a saved workflow step-by-step with safety checks and 1-retry recovery on UI lookup misses."""
        wfs = load_workflows()
        if not wfs:
            return "No workflows saved yet."
        key = fold(name)
        wf = wfs.get(key)
        if wf is None:
            idx = best_match(name, [w["name"] for w in wfs.values()], need=0.55)
            wf = list(wfs.values())[idx] if idx is not None else None
        if wf is None:
            return f"I couldn't find a workflow named {name}."
        self._say(f"Running {wf['name']}…")
        for step in wf.get("steps", []):
            if self.paused:
                return "Paused workflow."
            kind, v = next(iter(step.items()))
            self._say(self._describe(kind, v))
            res = self._do(kind, v)
            if isinstance(res, str) and res.startswith(("Warning:", "Action blocked:")):
                return res
            if isinstance(res, str) and res.startswith(("no ", "invalid id")):
                time.sleep(0.6)
                res = self._do(kind, v)
                if isinstance(res, str) and res.startswith(("no ", "invalid id")):
                    return f"Workflow {wf['name']} stopped: {res}."
        return f"Finished {wf['name']}."

    def _paste_key(self):
        key = clipboard_text()
        if len(key) < 20 or " " in key or "\n" in key:
            self._say("Copy your key first, then say: paste my key")
            return
        self._say("Checking the key…")
        res = verify_key(key)
        if res["ok"]:
            self.cfg["llm"] = {"api_key": key, "provider": res["provider"], "verified": True}
            save_config(self.cfg)
        self._say(res["message"])

    def _enter(self):
        if self.search:
            if results := self._results():
                self._launch(*results[0])
        else:
            pyautogui.press("enter")
            self.chunks = []

    def _clear_ink(self):
        with self.lock:
            self.ink, self.stroke = [], None

    def _results(self):
        if self.search_cache[0] != self.query:
            self.search_cache = (self.query, search_apps(self.apps, self.query))
        return self.search_cache[1]

    def _launch(self, name, app_id):
        launch(app_id)
        self._flash(f"▶  {name.upper()}")
        self.set_mode(None)

    def _then_close(self, fn):
        return lambda: (fn(), self.set_mode(None))

    def _key(self, k):
        if k == "✕":
            self.set_mode(None)
        else:
            pyautogui.press(SPECIAL.get(k, k.lower()))

    def _layout(self):
        if self.mode == "launcher":
            return self._launcher()
        if self.mode == "pad":
            return self._pad()
        if self.mode == "keyboard":
            return panel(buttons=[btn(k, k, *r, lambda k=k: self._key(k), 18 if len(k) == 1 else 13)
                                  for k, *r in KEYS])
        return panel()

    def _launcher(self):
        X0, X1, COLS, TH, GAP = 0.12, 0.88, 6, 0.1, 0.008
        tw = (X1 - X0) / COLS
        texts = [("◉ ZEHEN", X0, 0.105, 22, "cyan", "w"),
                 ("point and pinch to tap · hold open palm to close", X1, 0.105, 12, "dim", "e")]
        buttons, y = [], 0.145

        def section(title, items, empty):
            nonlocal y
            texts.append((title, X0, y, 12, "dim", "w"))
            y += 0.02
            if not items:
                texts.append((empty, X0, y + 0.03, 13, "white", "w"))
                y += 0.07
                return
            for i, (label, action) in enumerate(items):
                r, c = divmod(i, COLS)
                top = y + r * (TH + GAP)
                buttons.append(btn(f"{title}{i}", label, X0 + c * tw + 0.003, top, X0 + (c + 1) * tw - 0.003,
                                   top + TH, action, 13))
            y += math.ceil(len(items) / COLS) * (TH + GAP) + 0.025

        section("OPEN WINDOWS", [(window_label(t), self._then_close(lambda h=h: focus_window(h)))
                                 for h, t in self.windows[:COLS]], "No open windows")
        names = {fold(n): (n, a) for n, a in self.apps}
        favs = [names[fold(n)] for n in self.cfg.get("apps", DEFAULT_APPS) if fold(n) in names][:COLS - 2]
        section("APPS", [(f"▶\n{n}", lambda n=n, a=a: self._launch(n, a)) for n, a in favs]
                + [("🔍\nSearch all apps", lambda: self.set_mode("pad", search=True)),
                   ("🎙\nVoice", self._then_close(lambda: self.voice and self.voice.listen_now()))], "")
        section("CONTROLS", [
            ("⌨\nKeyboard", lambda: self.set_mode("keyboard")),
            ("✍\nWriting pad", lambda: self.set_mode("pad")),
            ("📂\nFiles", self._then_close(open_folder)),
            ("🖥\nDesktop", self._then_close(lambda: pyautogui.hotkey("win", "d"))),
            ("🗂\nTask view", self._then_close(lambda: pyautogui.hotkey("win", "tab"))),
            ("📸\nScreenshot", self._then_close(lambda: pyautogui.hotkey("win", "shift", "s"))),
            ("⬜\nMaximize", self._then_close(lambda: window_cmd("max"))),
            ("➖\nMinimize", self._then_close(lambda: window_cmd("min"))),
            ("✖\nClose window", self._then_close(lambda: window_cmd("close"))),
            ("🔉\nVolume −", lambda: pyautogui.press("volumedown", presses=5)),  # stays open: tap again
            ("🔊\nVolume +", lambda: pyautogui.press("volumeup", presses=5)),
            ("⏯\nPlay / Pause", lambda: pyautogui.press("playpause"))], "")
        return panel(boxes=[(0.1, 0.07, 0.9, y)], texts=texts, buttons=buttons)

    def _pad(self):
        L, R, T, B = 0.2, 0.8, 0.21, 0.62
        texts = [("🔍 SEARCH APPS" if self.search else "✍ WRITING PAD", L, 0.105, 20, "cyan", "w"),
                 ("pinch and write in the box · pause and it turns into text", R, 0.105, 12, "dim", "e"),
                 (f"🔍  {self.query}▏" if self.search else "typed:  " + "".join(self.chunks)[-44:],
                  L, 0.165, 16, "white", "w")]
        buttons = []
        if self.recognizing:
            texts.append(("reading your handwriting…", R, 0.165, 13, "green", "e"))
        elif self.alts:  # "did you mean" chips: tap one to swap the last word
            for i, a in enumerate(reversed(self.alts)):
                buttons.append(btn(f"alt{i}", a, R - (i + 1) * 0.095 + 0.003, 0.145, R - i * 0.095 - 0.003,
                                   0.188, lambda a=a: self._use_alt(a), 13))
        keys = [("⌫", self._backspace), ("⌫ word", self._delete_word), ("␣ space", self._space),
                ("↵ enter", self._enter), ("clear ink", self._clear_ink), ("✕ close", lambda: self.set_mode(None))]
        kw = (R - L) / len(keys)
        buttons += [btn(f"pad{i}", label, L + i * kw + 0.003, B + 0.015, L + (i + 1) * kw - 0.003, B + 0.085, fn, 16)
                    for i, (label, fn) in enumerate(keys)]
        bottom = B + 0.1
        if self.search:
            results = self._results()
            texts.append(("matches · tap to open" if results else "write an app name in the box",
                          L, bottom + 0.012, 12, "dim", "w"))
            rw = (R - L) / 5
            buttons += [btn(f"app{i}", f"▶\n{n}", L + i * rw + 0.003, bottom + 0.03, L + (i + 1) * rw - 0.003,
                            bottom + 0.13, lambda n=n, a=a: self._launch(n, a), 13)
                        for i, (n, a) in enumerate(results)]
            bottom += 0.145
        return panel(boxes=[(L - 0.02, 0.07, R + 0.02, bottom)], texts=texts, buttons=buttons, pad=(L, T, R, B))


def click_through(win, clicks=False):
    """Windows: keep the window out of the taskbar and from stealing focus (typing must reach your app).
    clicks=False also lets mouse clicks fall through to whatever is underneath."""
    if sys.platform != "win32":
        return  # ponytail: overlay blocks clicks on macOS/Linux; needs native window flags there
    u = ctypes.windll.user32
    win.update_idletasks()
    hwnd = u.GetParent(win.winfo_id())
    style = u.GetWindowLongW(hwnd, -20) | 0x80000 | 0x80 | 0x08000000  # LAYERED | TOOLWINDOW | NOACTIVATE
    u.SetWindowLongW(hwnd, -20, style & ~0x20 if clicks else style | 0x20)  # TRANSPARENT = click-through


def glass(win, tint):
    """Windows: frosted-acrylic blur behind the window (tint is 0xAABBGGRR) and rounded corners.
    Pixels drawn in the window's transparent colour show the blur. Returns False where Windows can't."""
    if sys.platform != "win32":
        return False
    win.update_idletasks()
    hwnd = u32.GetParent(win.winfo_id())

    class Accent(ctypes.Structure):
        _fields_ = [("state", ctypes.c_int), ("flags", ctypes.c_int), ("tint", ctypes.c_uint), ("anim", ctypes.c_int)]

    class Data(ctypes.Structure):
        _fields_ = [("attr", ctypes.c_int), ("data", ctypes.c_void_p), ("size", ctypes.c_size_t)]
    u32.SetWindowCompositionAttribute.argtypes = [wintypes.HWND, ctypes.c_void_p]
    dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)  # DWMWA_WINDOW_CORNER_PREFERENCE: round (Win 11)
    accent = Accent(4, 2, tint, 0)  # 4 = ACCENT_ENABLE_ACRYLICBLURBEHIND
    data = Data(19, ctypes.cast(ctypes.byref(accent), ctypes.c_void_p), ctypes.sizeof(accent))  # 19 = WCA_ACCENT_POLICY
    return bool(u32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data)))


def make_aura_grid(W, H):
    """Precompute 1/6-res perimeter & corner geometry for EdgeAura so per-frame updates take ~3-4 ms."""
    sw, sh = max(160, W // 6), max(90, H // 6)
    ys = np.linspace(0.0, 1.0, sh, dtype=np.float32)[:, None]
    xs = np.linspace(0.0, 1.0, sw, dtype=np.float32)[None, :]
    dx, dy = np.minimum(xs, 1.0 - xs), np.minimum(ys, 1.0 - ys)
    aspect = max(0.5, W / max(1, H))
    d_edge = np.minimum(dx * aspect, dy)
    d_corner = np.sqrt((dx * aspect) ** 2 + dy ** 2)
    angle = np.arctan2(ys - 0.5, (xs - 0.5) * aspect)
    mask = (d_edge < 0.055) | (d_corner < 0.30)
    return sw, sh, mask, d_edge[mask], d_corner[mask], angle[mask]


def compute_aura_frame(small, mask, de_m, dc_m, ang_m, t, mode="working", intensity=1.0, energy=0.0, static=False):
    """Fill `small` (sh, sw, 4) premultiplied BGRA with a low-light wavy perimeter & corner gradient aura."""
    intensity = float(max(0.0, min(1.0, intensity)))
    if intensity <= 0.001:
        small.fill(0)
        return small
    energy = float(max(0.0, min(1.0, energy)))
    wave = 0.5 if static else (0.5 + 0.30 * np.sin(ang_m * 3.0 - t * 2.2) + 0.20 * np.cos(ang_m * 5.0 + t * 1.5))
    bw = 0.012 + (0.014 + 0.008 * energy) * wave
    cw = 0.16 + (0.070 + 0.050 * energy) * wave
    a_b = np.clip(1.0 - de_m / bw, 0.0, 1.0) ** 2.05 * 0.48
    a_c = np.clip(1.0 - dc_m / cw, 0.0, 1.0) ** 2.15 * 0.78
    alpha = np.clip(np.maximum(a_b, a_c) * (0.76 + 0.24 * wave) * intensity, 0.0, 0.80)
    phase = 0.0 if static else t
    g1 = 0.5 + 0.5 * np.sin(ang_m * 2.0 - phase * 1.7)
    g2 = 0.5 + 0.5 * np.cos(ang_m * 3.0 + phase * 1.2)
    if mode in ("listening", "enrolling"):
        r = 12.0 + 58.0 * g2
        g = 205.0 + 50.0 * g1
        b = 225.0 + 30.0 * (1.0 - g2 * 0.5)
    elif mode == "speaking":
        r = 18.0 + 72.0 * g1
        g = 220.0 + 35.0 * (1.0 - g2 * 0.4)
        b = 175.0 + 75.0 * g2
    elif mode == "boot":
        r = 16.0 + 160.0 * g2
        g = 215.0 * (1.0 - 0.45 * g2) + 55.0 * g1
        b = 245.0 + 10.0 * g1
    else:  # working / active agent
        r = 22.0 + 165.0 * g2
        g = 175.0 * (1.0 - 0.42 * g2) + 65.0 * g1
        b = 255.0 * (0.76 + 0.24 * g1)
    a8 = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    af = a8.astype(np.float32) / 255.0
    small[mask, 0] = (np.clip(b, 0.0, 255.0) * af).astype(np.uint8)
    small[mask, 1] = (np.clip(g, 0.0, 255.0) * af).astype(np.uint8)
    small[mask, 2] = (np.clip(r, 0.0, 255.0) * af).astype(np.uint8)
    small[mask, 3] = a8
    return small


class EdgeAura:
    """Native Win32 click-through layered window rendering a full-screen low-light wavy gradient border & corner aura."""

    def __init__(self, root, W, H):
        self.W, self.H = int(W), int(H)
        self.enabled, self.visible, self.last_ok = False, False, False
        self.intensity, self._last_t = 0.0, 0.0
        self.hwnd = self._hdc_scr = self._hdc_mem = self._hbmp = self._old_obj = self._dib = None
        if sys.platform != "win32":
            return
        try:
            self._init_win32()
        except Exception:
            self.close()

    def _init_win32(self):
        gdi32 = ctypes.WinDLL("gdi32")
        self._gdi32 = gdi32

        class _POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        class _SIZE(ctypes.Structure):
            _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]

        class _BLENDFUNCTION(ctypes.Structure):
            _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                        ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]

        class _BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                        ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

        u32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        u32.CreateWindowExW.restype = wintypes.HWND
        u32.DestroyWindow.argtypes, u32.DestroyWindow.restype = [wintypes.HWND], wintypes.BOOL
        u32.GetDC.argtypes, u32.GetDC.restype = [wintypes.HWND], wintypes.HDC
        u32.ReleaseDC.argtypes, u32.ReleaseDC.restype = [wintypes.HWND, wintypes.HDC], ctypes.c_int
        u32.UpdateLayeredWindow.argtypes = [
            wintypes.HWND, wintypes.HDC, ctypes.POINTER(_POINT), ctypes.POINTER(_SIZE),
            wintypes.HDC, ctypes.POINTER(_POINT), wintypes.COLORREF, ctypes.POINTER(_BLENDFUNCTION), wintypes.DWORD]
        u32.UpdateLayeredWindow.restype = wintypes.BOOL
        gdi32.CreateCompatibleDC.argtypes, gdi32.CreateCompatibleDC.restype = [wintypes.HDC], wintypes.HDC
        gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                          ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
        gdi32.CreateDIBSection.restype = wintypes.HBITMAP
        gdi32.SelectObject.argtypes, gdi32.SelectObject.restype = [wintypes.HDC, wintypes.HGDIOBJ], wintypes.HGDIOBJ
        gdi32.DeleteObject.argtypes, gdi32.DeleteObject.restype = [wintypes.HGDIOBJ], wintypes.BOOL
        gdi32.DeleteDC.argtypes, gdi32.DeleteDC.restype = [wintypes.HDC], wintypes.BOOL

        self._pt_dst = _POINT(0, 0)
        self._pt_src = _POINT(0, 0)
        self._sz = _SIZE(self.W, self.H)
        self._blend = _BLENDFUNCTION(0, 0, 255, 1)  # AC_SRC_OVER, AC_SRC_ALPHA

        ex = 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000 | 0x00000008  # LAYERED|TRANSPARENT|TOOLWINDOW|NOACTIVATE|TOPMOST
        self.hwnd = u32.CreateWindowExW(ex, "STATIC", "", 0x80000000, 0, 0, self.W, self.H, None, None, None, None)
        if not self.hwnd:
            raise RuntimeError("CreateWindowExW failed")

        bmi = _BITMAPINFOHEADER(ctypes.sizeof(_BITMAPINFOHEADER), self.W, -self.H, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        self._hdc_scr = u32.GetDC(None)
        self._hdc_mem = gdi32.CreateCompatibleDC(self._hdc_scr)
        self._hbmp = gdi32.CreateDIBSection(self._hdc_scr, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        if not (self._hdc_mem and self._hbmp and bits.value):
            raise RuntimeError("CreateDIBSection failed")
        self._old_obj = gdi32.SelectObject(self._hdc_mem, self._hbmp)
        buf = (ctypes.c_uint8 * (self.W * self.H * 4)).from_address(bits.value)
        self._dib = np.ctypeslib.as_array(buf).reshape((self.H, self.W, 4))
        self._sw, self._sh, self._mask, self._de, self._dc, self._ang = make_aura_grid(self.W, self.H)
        self._small = np.zeros((self._sh, self._sw, 4), dtype=np.uint8)
        self.enabled = True

    def update(self, now, mode, active, energy=0.0):
        if not self.enabled:
            return
        target = 1.0 if active else 0.0
        self.intensity += (target - self.intensity) * (0.24 if active else 0.14)
        if self.intensity < 0.006 and not active:
            self.intensity = 0.0
            if self.visible:
                u32.ShowWindow(self.hwnd, 0)
                self.visible = False
            return
        if now - self._last_t < 0.032:
            return
        self._last_t = now
        compute_aura_frame(self._small, self._mask, self._de, self._dc, self._ang,
                           now, mode=mode, intensity=self.intensity, energy=energy, static=reduce_motion())
        cv2.resize(self._small, (self.W, self.H), dst=self._dib, interpolation=cv2.INTER_LINEAR)
        if not self.visible:
            u32.ShowWindow(self.hwnd, 8)  # SW_SHOWNA: show without stealing focus
            self.visible = True
        self.last_ok = bool(u32.UpdateLayeredWindow(
            self.hwnd, self._hdc_scr, ctypes.byref(self._pt_dst), ctypes.byref(self._sz),
            self._hdc_mem, ctypes.byref(self._pt_src), 0, ctypes.byref(self._blend), 2))

    def close(self):
        self.enabled = False
        g = getattr(self, "_gdi32", None)
        if g:
            if self._hdc_mem and self._old_obj:
                g.SelectObject(self._hdc_mem, self._old_obj)
            if self._hbmp:
                g.DeleteObject(self._hbmp)
            if self._hdc_mem:
                g.DeleteDC(self._hdc_mem)
        if self._hdc_scr:
            u32.ReleaseDC(None, self._hdc_scr)
        if self.hwnd:
            try:
                u32.DestroyWindow(self.hwnd)
            except Exception:
                pass
        self.hwnd = self._hdc_scr = self._hdc_mem = self._hbmp = self._old_obj = self._dib = None


class HUD:
    def __init__(self, root, tracker, cfg):
        self.root, self.t, self.cfg = root, tracker, cfg
        self.s = root.winfo_fpixels("1i") / 96  # Windows display scaling (125% -> 1.25)
        self.W, self.H = root.winfo_screenwidth(), root.winfo_screenheight()
        self.tut = None if cfg.get("tutorial_done") else 0
        self.great_until = self.step_start = 0.0
        self.open, self.armed, self.over_since, self.left_at = False, True, None, None  # side panel: pill or full
        self.tab = "home"  # home | settings | workflows
        self._mics, self._wfs_cache, self._wfs_at = None, [], 0.0
        self.cw = self.ch = None  # the panel's current (eased) size
        self.bars, self.pill_bottom = [3.0] * 5, 0  # the wave's bar heights; where the pill ends (captions go below)
        self.spoken, self.praise = None, False  # which tutorial step she last spoke
        self.next_frame = time.perf_counter()
        self.held, self.grabbable, self.mouse = None, False, (0, 0)  # you can pick the buddy up and put it anywhere
        if sys.platform == "win32":  # Windows timers tick every 15.6 ms unless asked: 33 ms became 47 ms (21 fps)
            ctypes.windll.winmm.timeBeginPeriod(1)

        root.overrideredirect(True)
        root.geometry(f"{self.W}x{self.H}+0+0")
        root.attributes("-topmost", True)
        root.attributes("-transparentcolor", KEY)
        root.config(bg=KEY)
        self.c = tk.Canvas(root, bg=KEY, highlightthickness=0)
        self.c.pack(fill="both", expand=True)
        click_through(root)
        self.c.bind("<ButtonPress-1>", self.grab)
        self.c.bind("<ButtonRelease-1>", self.drop)

        self.panel = tk.Toplevel(root)
        self.panel.overrideredirect(True)
        self.panel.attributes("-topmost", True)
        self.pc = tk.Canvas(self.panel, bg=KEY, highlightthickness=0)
        self.pc.pack(fill="both", expand=True)
        self.pc.bind("<Button-1>", self._on_panel_click)
        bindings = [
            ("btn_pause", self.toggle_pause), ("btn_min", self.toggle_open),
            ("btn_open_pill", self.open_panel),
            ("btn_quit", self.quit), ("btn_tut", self.restart_tutorial), ("btn_skip", self.skip_tutorial),
            ("btn_voice", lambda: self.t.voice and self.t.voice.listen_now()),
            ("btn_cam", lambda: self.t.set_camera(not self.t.camera_on)),
            ("btn_addkey", lambda: self.open_key_dialog()),
            ("btn_getkey", lambda: webbrowser.open(KEY_PAGE)),
            ("btn_pastekey", lambda: threading.Thread(target=self.t._paste_key, daemon=True).start()),
            ("tab_home", lambda: self.set_tab("home")),
            ("tab_settings", lambda: self.set_tab("settings")),
            ("tab_workflows", lambda: self.set_tab("workflows")),
            ("set_glow", self._toggle_glow),
            ("set_glow_preview", self._preview_glow),
            ("set_voice", self._cycle_voice),
            ("set_voice_test", lambda: self.t.voice and self.t.voice.say("Hi, I'm Noor. Ready when you are.")),
            ("set_speed", self._cycle_speed),
            ("set_mic", self._cycle_mic),
            ("set_enroll", self._retrain_wake),
            ("set_screen", self._toggle_screen),
            ("set_followup", self._toggle_followup),
        ]
        for idx in range(7):
            bindings.append((f"wf_run_{idx}", lambda i=idx: self._run_wf_idx(i)))
            bindings.append((f"wf_del_{idx}", lambda i=idx: self._del_wf_idx(i)))
        for tag, fn in bindings:
            self.pc.tag_bind(tag, "<Button-1>", lambda e, fn=fn: fn())
        click_through(self.panel, clicks=True)
        self.frosted = glass(self.panel, 0x661A1208)  # tint = BG at ~40%: the desktop shows through, blurred
        if self.frosted:
            self.panel.attributes("-transparentcolor", KEY)  # undrawn pixels become the blurred glass
        else:
            self.pc.config(bg=BG, highlightthickness=1, highlightbackground=DIM)  # older Windows: solid panel
        self.aura_boot_until = time.monotonic() + 4.5
        self.aura_preview_until = 0.0
        self.aura = EdgeAura(root, self.W, self.H)
        self.tick()

    def px(self, v):
        return int(v * self.s)

    def font(self, size, bold=False):
        return ("Segoe UI", self.px(size) * -1, "bold" if bold else "normal")  # negative = pixels

    # --- controls ---
    def grab(self, e):
        """You pressed on the resting buddy: it is in your hand until you let go."""
        hx, hy = AGENT["home"]
        self.held = (e.x_root - hx, e.y_root - hy)  # where you hold it, so it doesn't jump to your pointer

    def drop(self, e):
        """Let go: it stays right there, also after a restart. Dropped next to the pill, it docks there again."""
        if self.held is None:
            return
        self.held = None
        hx, hy = AGENT["home"]
        docked = rest_spot([hx, hy], self.dock, self.W, self.H, 15 * self.s) == self.dock
        self.cfg["buddy_at"] = None if docked else [int(hx), int(hy)]
        save_config(self.cfg)

    def toggle_pause(self):
        self.t.paused = not self.t.paused

    def toggle_open(self):
        self.open = not self.open
        self.armed = False  # pointing at the pill that just closed must not reopen it: leave first
        self._just_toggled = time.monotonic()

    def open_panel(self):
        self.open, self.over_since, self.left_at = True, None, None

    def _on_panel_click(self, e):
        if time.monotonic() - getattr(self, "_just_toggled", 0.0) < 0.25:
            return
        if not self.open and self.tut is None and not self.t.state.mode:
            self.open_panel()

    def set_tab(self, tab):
        self.tab, self.left_at = tab, None
        if tab == "workflows":
            self._wfs_at = 0.0

    def _toggle_glow(self):
        on = not self.cfg.get("edge_glow", True)
        self.cfg["edge_glow"] = on
        save_config(self.cfg)
        if on:
            self.aura_preview_until = time.monotonic() + 3.0

    def _preview_glow(self):
        if not self.cfg.get("edge_glow", True):
            self.cfg["edge_glow"] = True
            save_config(self.cfg)
        self.aura_preview_until = time.monotonic() + 5.0

    def _cycle_voice(self):
        cur = self.cfg.get("voice_name", VOICE_NAME)
        specs = [sp for _, sp in VOICE_PRESETS]
        nxt = specs[(specs.index(cur) + 1) % len(specs)] if cur in specs else specs[0]
        self.cfg["voice_name"] = nxt
        save_config(self.cfg)

    def _cycle_speed(self):
        cur = float(self.cfg.get("voice_speed", 1.02))
        idx = min(range(len(SPEED_PRESETS)), key=lambda i: abs(SPEED_PRESETS[i] - cur))
        self.cfg["voice_speed"] = SPEED_PRESETS[(idx + 1) % len(SPEED_PRESETS)]
        save_config(self.cfg)

    def _cycle_mic(self):
        if self._mics is None:
            self._mics = list_input_devices()
        cur = self.cfg.get("mic_device")
        ids = [d for d, _ in self._mics]
        nxt_i = (ids.index(cur) + 1) % len(ids) if cur in ids else 0
        self.cfg["mic_device"] = ids[nxt_i]
        save_config(self.cfg)
        self.t._say("Mic saved (applies on restart)")

    def _retrain_wake(self):
        if self.t.voice:
            self.t.voice.enroll()
            self.t.voice.say("Say Zehen, three times, with a short pause between each.")

    def _toggle_screen(self):
        self.cfg["screen"] = not self.cfg.get("screen", True)
        save_config(self.cfg)

    def _toggle_followup(self):
        self.cfg["no_follow_up"] = not self.cfg.get("no_follow_up", False)
        save_config(self.cfg)

    def _run_wf_idx(self, idx):
        if 0 <= idx < len(self._wfs_cache):
            name = self._wfs_cache[idx][1]["name"]
            def run():
                res = self.t._run_workflow(name)
                if self.t.voice and res:
                    self.t.voice.say(res)
            threading.Thread(target=run, daemon=True).start()

    def _del_wf_idx(self, idx):
        if 0 <= idx < len(self._wfs_cache):
            key = self._wfs_cache[idx][0]
            wfs = load_workflows()
            if key in wfs:
                del wfs[key]
                save_workflows(wfs)
                self._wfs_at = 0.0

    def open_key_dialog(self):
        """A small window with a box to paste any AI key into, a Verify button that really asks the service, and
        a way to remove the key again. Any OpenAI-compatible service works: pick Custom and give its address."""
        from tkinter import ttk
        if getattr(self, "keywin", None) is not None and self.keywin.winfo_exists():
            return self.keywin.lift()
        win = self.keywin = tk.Toplevel(self.root)
        win.title("ZEHEN: AI key")
        win.configure(bg=BG, padx=22, pady=18)
        win.attributes("-topmost", True)
        win.resizable(False, False)
        lab = lambda text, **kw: tk.Label(win, text=text, bg=BG, fg=kw.pop("fg", SUB), font=("Segoe UI", 10), anchor="w", **kw)
        lab("Paste an API key, or pick Ollama to use a free open-source brain on this PC (no key).",
            fg=TEXT).grid(row=0, column=0, columnspan=3, sticky="w")
        lab("Free brains: Groq, Gemini, OpenRouter, NVIDIA, or Ollama. Pick one below for its link.").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(0, 10))
        key = tk.StringVar()
        box = tk.Entry(win, textvariable=key, width=52, show="\u2022", bg=TILE, fg=TEXT, insertbackground=CYAN,
                       relief="flat", font=("Consolas", 11), highlightthickness=1, highlightbackground=DIM,
                       highlightcolor=CYAN)
        box.grid(row=2, column=0, columnspan=2, sticky="we", ipady=6)
        btn = lambda text, cmd, **kw: tk.Button(win, text=text, command=cmd, bg=CHIP, fg=kw.pop("fg", CYAN), relief="flat",
                                                activebackground=DARK, activeforeground=CYAN, padx=12, pady=4,
                                                font=("Segoe UI", 10, "bold"), cursor="hand2", **kw)
        def paste():
            try:
                key.set(win.clipboard_get().strip())
            except tk.TclError:
                status.config(text="The clipboard is empty: copy your key first.", fg=AMBER)
        btn("Paste", paste).grid(row=2, column=2, padx=(8, 0))
        show = tk.IntVar()
        tk.Checkbutton(win, text="show key", variable=show, bg=BG, fg=SUB, selectcolor=BG, activebackground=BG,
                       activeforeground=SUB, command=lambda: box.config(show="" if show.get() else "\u2022")
                       ).grid(row=3, column=0, sticky="w", pady=(4, 0))
        lab("Service").grid(row=4, column=0, sticky="w", pady=(8, 0))
        who = tk.StringVar(value="Auto-detect")
        pick = ttk.Combobox(win, textvariable=who, values=PROVIDER_NAMES, state="readonly", width=18)
        pick.grid(row=5, column=0, sticky="w")
        link = tk.Label(win, bg=BG, fg=CYAN, font=("Segoe UI", 10, "underline"), cursor="hand2", anchor="w")
        link.grid(row=5, column=1, columnspan=2, sticky="w", padx=(10, 0))
        link.bind("<Button-1>", lambda e: PROVIDER_INFO[who.get()][0] and webbrowser.open(PROVIDER_INFO[who.get()][0]))
        note = tk.Label(win, bg=BG, fg=SUB, font=("Segoe UI", 9), anchor="w", wraplength=470, justify="left")
        note.grid(row=9, column=0, columnspan=3, sticky="w", pady=(10, 0))

        def show_info(*_):
            page, catch = PROVIDER_INFO[who.get()]
            link.config(text=("Get it free" if who.get() == "Ollama" else "Get a free key" if who.get() != "OpenAI"
                              else "Get a key") if page else "")
            note.config(text=catch)
        show_info()
        url, mdl = tk.StringVar(), tk.StringVar()
        custom = tk.Frame(win, bg=BG)
        for r, (name, var) in enumerate((("Address (ends in /v1)", url), ("Model", mdl))):
            tk.Label(custom, text=name, bg=BG, fg=SUB, font=("Segoe UI", 9)).grid(row=r, column=0, sticky="w")
            tk.Entry(custom, textvariable=var, width=44, bg=TILE, fg=TEXT, insertbackground=CYAN, relief="flat",
                     font=("Consolas", 10)).grid(row=r, column=1, padx=8, pady=2, ipady=3)
        pick.bind("<<ComboboxSelected>>", lambda e: (show_info(), custom.grid(row=6, column=0, columnspan=3, sticky="w",
                  pady=(8, 0)) if who.get() == "Custom" else custom.grid_remove()))
        saved = self.cfg.get("llm", {})
        status = tk.Label(win, bg=BG, fg=GREEN if saved.get("api_key") else SUB, font=("Segoe UI", 10), anchor="w",
                          wraplength=470, justify="left",
                          text="A key is saved and verified." if saved.get("verified") else
                          "A key is saved." if saved.get("api_key") else "No key yet: ZEHEN uses its offline brain.")
        status.grid(row=7, column=0, columnspan=3, sticky="w", pady=(12, 8))
        bar = tk.Frame(win, bg=BG)
        bar.grid(row=8, column=0, columnspan=3, sticky="we")

        def verify():
            k = key.get().strip() or ("ollama" if who.get() == "Ollama" else "")  # Ollama on this PC needs no key
            if not k:
                return status.config(text="Paste a key first.", fg=AMBER)
            status.config(text="Asking the service…", fg=AMBER)
            go.config(state="disabled")
            args = (k, who.get(), url.get(), mdl.get())

            def work():
                res = verify_key(*args)
                win.after(0, lambda: done(k, res))
            threading.Thread(target=work, daemon=True).start()

        def done(k, res):
            go.config(state="normal")
            status.config(text=res["message"], fg=GREEN if res["ok"] else "#ff6b6b")
            if res["ok"]:  # verified: keep it, and the next request already uses it
                llm = {"api_key": k, "provider": res["provider"], "verified": True}
                if who.get() in ("Custom", "Ollama") or url.get().strip() or mdl.get().strip():
                    llm.update(base_url=res["base_url"], model=res["model"])
                self.cfg["llm"] = llm
                save_config(self.cfg)
                self.t._say(f"{res['provider']} key verified.")
                win.after(1600, win.destroy)

        def remove():
            self.cfg.pop("llm", None)
            save_config(self.cfg)
            status.config(text="Key removed. ZEHEN is using its offline brain.", fg=GREEN)
            self.t._say("Key removed. Using my offline brain.")
        go = btn("Verify and save", verify)
        go.pack(in_=bar, side="left")
        btn("Remove key", remove, fg=AMBER).pack(in_=bar, side="left", padx=8)
        btn("Close", win.destroy, fg=SUB).pack(in_=bar, side="right")
        box.focus_set()
        win.bind("<Return>", lambda e: verify())
        win.update_idletasks()
        win.geometry(f"+{(self.W - win.winfo_width()) // 2}+{(self.H - win.winfo_height()) // 3}")

    def restart_tutorial(self):
        self.tut, self.step_start, self.spoken = 0, time.monotonic(), None

    def narrate(self, now):
        """The tutorial out loud, step by step, so you can watch your hand instead of reading."""
        v = self.t.voice
        if not v or not self.cfg.get("tutorial_voice", True) or not v.ready.is_set() or now < self.great_until:
            return
        if self.spoken != self.tut:
            self.spoken = self.tut
            text = TUTORIAL_SPEECH[self.tut] if self.tut < len(TUTORIAL) else TUTORIAL_END
            v.say((random.choice(PRAISE) + " " if self.praise else "") + text)
            self.praise = False
            if self.tut < len(TUTORIAL) and TUTORIAL[self.tut][0] == "enroll":
                v.enroll()  # listens as soon as she has finished speaking

    def skip_tutorial(self):
        self.tut, self.great_until = len(TUTORIAL), 0.0

    def quit(self):
        self.t.running = False
        if getattr(self, "aura", None):
            self.aura.close()
        if sys.platform == "win32":
            ctypes.windll.winmm.timeEndPeriod(1)
        self.root.destroy()

    def animating(self, now, s):
        """True while something on screen is moving: the buddy flying or coming home, a ripple, the voice wave or
        mouth, a download bar. Then the HUD draws at 60 fps; otherwise 30 is plenty and saves battery."""
        a = AGENT
        glow_live = bool(self.aura and self.cfg.get("edge_glow", True) and (
            self.aura.intensity > 0.006 or now < self.aura_boot_until or now < self.aura_preview_until))
        return (self.held is not None or (a["x"] is not None and now - a["seen"] < ACTIVE_S + HOME_S)
                or self.voice_mode(now) in ("listening", "speaking", "working")
                or glow_live
                or self.cw is None or abs(self.cw - self.px(316 if (self.tut is not None or self.open) else 248)) > 1)

    # --- frame loop ---
    def tick(self):
        if self.t.error:
            messagebox.showerror("ZEHEN", self.t.error)
            return self.quit()
        now, s = time.monotonic(), self.t.state
        if self.tut is not None and now > self.great_until:
            if self.tut == len(TUTORIAL):
                self.tut = None
                self.cfg["tutorial_done"] = True
                save_config(self.cfg)
            else:
                g, hold = TUTORIAL[self.tut][:2]
                # the gesture must start after the step appeared, so one long pinch can't pass two steps
                voice = self.t.voice
                if g in ("voice", "enroll") and not voice:
                    self.tut += 1  # no voice on this PC: nothing to try
                elif (voice and voice.enrolled_now if g == "enroll" else
                      voice and voice.state in ("listening", "thinking", "speaking") if g == "voice" else
                        s.active == g and s.since >= self.step_start and now - s.since >= hold):
                    self.tut += 1
                    self.praise = True
                    self.great_until = now + (3.0 if self.tut == len(TUTORIAL) else 1.0)
                    self.step_start = self.great_until
        if self.tut is not None:
            self.narrate(now)
        self.draw_overlay(s, now)
        self.draw_panel(s, now)
        if getattr(self, "aura", None):
            v, vmode = self.t.voice, self.voice_mode(now)
            glow_on = self.cfg.get("edge_glow", True)
            if not glow_on:
                amode, aactive, aenergy = "working", False, 0.0
            elif now < self.aura_boot_until or now < self.aura_preview_until:
                amode, aactive, aenergy = "boot", True, 0.65
            elif vmode in ("listening", "enrolling"):
                amode, aactive, aenergy = "listening", True, (v.level if v else 0.25)
            elif vmode == "working" or (AGENT["x"] is not None and now - AGENT["seen"] < ACTIVE_S + 0.4):
                amode, aactive, aenergy = "working", True, 0.55
            elif vmode == "speaking":
                amode, aactive, aenergy = "speaking", True, (getattr(v, "speak_level", 0.35) if v else 0.35)
            else:
                amode, aactive, aenergy = "working", False, 0.0
            self.aura.update(now, amode, aactive, aenergy)
        # frames on a fixed clock, so a slow one doesn't push every later one back: 60 fps while things move
        step = 1 / 60 if self.animating(now, s) else 1 / 30
        self.next_frame = max(self.next_frame + step, time.perf_counter())
        self.root.after(max(1, int((self.next_frame - time.perf_counter()) * 1000)), self.tick)

    def draw_overlay(self, s, now):
        c, W, H, px = self.c, self.W, self.H, self.px
        c.delete("all")
        ui = s.ui
        for x0, y0, x1, y1 in ui.boxes:
            c.create_rectangle(x0 * W, y0 * H, x1 * W, y1 * H, fill=BG, outline=DIM, width=2)
        if ui.pad:
            x0, y0, x1, y1 = ui.pad
            c.create_rectangle(x0 * W, y0 * H, x1 * W, y1 * H, fill=TILE, outline=CYAN, width=2)
            c.create_line(x0 * W + px(20), y0 * H + (y1 - y0) * H * 0.72, x1 * W - px(20),
                          y0 * H + (y1 - y0) * H * 0.72, fill=DARK, width=2)  # baseline, like ruled paper
            if not s.ink:
                c.create_text((x0 + x1) / 2 * W, (y0 + y1) / 2 * H, text="write here", fill=DARK,
                              font=self.font(40, True))
        for b in ui.buttons:
            x0, y0, x1, y1 = b.r
            on, hit = b.id == s.hover, b.id == s.pressed
            c.create_rectangle(x0 * W, y0 * H, x1 * W, y1 * H, fill=GREEN if hit else CYAN if on else TILE,
                               outline=CYAN if on else DIM, width=2)
            c.create_text((x0 + x1) / 2 * W, (y0 + y1) / 2 * H, text=b.label, justify="center",
                          fill=BG if on or hit else CYAN, font=self.font(b.size, True), width=(x1 - x0) * W - 8)
        for text, x, y, size, col, anchor in ui.texts:
            c.create_text(x * W, y * H, text=text, anchor=anchor, fill=COLORS[col], font=self.font(size, True))
        for stroke in s.ink:
            if len(stroke) > 1:
                c.create_line(*[v for x, y in stroke for v in (x * W, y * H)], fill=CYAN, width=px(5),
                              capstyle="round", joinstyle="round", smooth=True)
            else:
                (x, y), r = stroke[0], px(3)
                c.create_oval(x * W - r, y * H - r, x * W + r, y * H + r, fill=CYAN, outline="")
        if s.ptr2:
            x2, y2, r2 = s.ptr2[0] * W, s.ptr2[1] * H, px(14)
            c.create_oval(x2 - r2, y2 - r2, x2 + r2, y2 + r2, outline=GREEN, width=px(2))
            if s.zoom:
                c.create_line(x2, y2, s.ptr[0] * W, s.ptr[1] * H, fill=GREEN, width=px(2), dash=(6, 4))
        if s.ptr:
            self.draw_pointer(c, s, now)
        if s.flash:
            c.create_text(W / 2 + 2, px(40) + 2, text=s.flash, fill=DARK, font=self.font(28, True))
            c.create_text(W / 2, px(40), text=s.flash, fill=CYAN, font=self.font(28, True))
        self.draw_agent(c, now)
        v, y = self.t.voice, self.pill_bottom + px(12)
        you = (v.partial or (v.heard if now - v.heard_at < 8 else "")) if v else ""
        if you:  # what you said, small and quiet, as you say it
            for dx, dy, fg in ((1, 1, "#02060a"), (0, 0, SUB)):
                c.create_text(W - px(18) + dx, y + dy, text="\u201c" + you + "\u201d", anchor="ne", justify="right",
                              fill=fg, font=("Segoe UI", -px(11), "italic"), width=px(300))
            y += px(20) * (1 + len(you) // 48)
        age = now - self.t.reply_at
        if self.t.reply and age < 7 and self.voice_mode(now) != "working":  # what she said: small, below the pill
            col = TEXT if age < 5.5 else SUB if age < 6.3 else DIM  # fades out
            for dx, dy, fg in ((1, 1, "#02060a"), (0, 0, col)):
                c.create_text(W - px(18) + dx, y + dy, text=self.t.reply, anchor="ne",
                              justify="right", fill=fg, font=self.font(13), width=px(300))

    def draw_icon(self, c, kind, x, y, col):
        """Small line icons drawn on the canvas, so they match the HUD on every Windows font: tap, play, type, scroll,
        move, look."""
        px, w = self.px, self.px(1.6)
        if kind == "play":
            c.create_polygon(x - px(4), y - px(5.5), x - px(4), y + px(5.5), x + px(6), y, fill=col, outline="")
        elif kind == "type":  # a keyboard: body, two rows of keys, a space bar
            c.create_rectangle(x - px(7), y - px(5), x + px(7), y + px(5), outline=col, width=w)
            for row in (-2, 0.5):
                for k in range(4):
                    kx = x - px(4.5) + k * px(3)
                    c.create_line(kx, y + px(row), kx + px(1.2), y + px(row), fill=col, width=w)
            c.create_line(x - px(3), y + px(3), x + px(3), y + px(3), fill=col, width=w)
        elif kind == "scroll":  # a double-headed vertical arrow
            c.create_line(x, y - px(6), x, y + px(6), fill=col, width=w, arrow="both", arrowshape=(px(4), px(4), px(3)))
        elif kind == "move":  # a crosshair: where it will land
            c.create_oval(x - px(4.5), y - px(4.5), x + px(4.5), y + px(4.5), outline=col, width=w)
            for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
                c.create_line(x + dx * px(3), y + dy * px(3), x + dx * px(7), y + dy * px(7), fill=col, width=w)
        elif kind == "look":  # an eye
            c.create_oval(x - px(7), y - px(4), x + px(7), y + px(4), outline=col, width=w)
            c.create_oval(x - px(2), y - px(2), x + px(2), y + px(2), fill=col, outline="")
        else:  # tap: a dot with a ring around it
            c.create_oval(x - px(2.2), y - px(2.2), x + px(2.2), y + px(2.2), fill=col, outline="")
            c.create_oval(x - px(6), y - px(6), x + px(6), y + px(6), outline=col, width=w)

    def draw_agent(self, c, now):
        """ZEHEN's own cursor, a little glass orb with a face: it glides to where it is about to act, its eyes look
        where it is going, it opens a ripple and squints happily when it clicks, and a chip says what it is doing.
        Motion is for showing where, so nothing moves when it is idle."""
        a, px = AGENT, self.px
        spot = agent_where(now)
        if spot is None:
            return
        x, y = spot
        age = now - a["seen"]
        busy = a["x"] is not None and age <= ACTIVE_S  # out acting; otherwise home (or on its way back) by the pill
        late = False
        mode = self.voice_mode(now)
        if busy and a["click_at"] > 0 and 0 <= now - a["click_at"] < 0.28:  # the click opening out
            t = (now - a["click_at"]) / 0.28
            for lag, wd in ((0.0, 2.4), (0.25, 1.6)):
                tt = max(0.0, (t - lag) / (1 - lag))
                rr = px(6 + 34 * EASE_OUT(tt))
                c.create_oval(a["x"] - rr, a["y"] - rr, a["x"] + rr, a["y"] + rr, width=px(wd),
                              outline=CYAN if tt < 0.5 else DIM)
        # the buddy: a glossy orb with a point. The point is exactly where it acts; the orb sits down-right of it,
        # like a pointer's body, so it never hides what it is clicking
        S = self.s
        R = 15 * S
        cx, cy = x + R * 1.25, y + R * 1.25
        theta = math.atan2(y - cy, x - cx)  # towards the point
        span = math.acos(R / math.hypot(x - cx, y - cy))  # where the point's sides meet the orb (tangents)
        body = [x, y] + [v for k in range(25) for v in (
            cx + R * math.cos(theta + span + k * (2 * math.pi - 2 * span) / 24),
            cy + R * math.sin(theta + span + k * (2 * math.pi - 2 * span) / 24))]
        c.create_polygon([v + 3 * S for v in body], fill="#02060a", outline="")  # soft shadow: lifts it off the page
        if late:  # leaving: one dim shape, no detail
            c.create_polygon(body, fill=DARK, outline=DIM, width=px(1.2))
        else:  # lit from the top left: three shades and a highlight make it read as a little glass sphere
            c.create_polygon(body, fill="#0a93ad", outline="")
            for k, (scale, off, col) in enumerate(((0.86, 0.12, "#17bcd6"), (0.66, 0.24, "#3fe0f5"),
                                                   (0.38, 0.40, "#8ff4ff"))):
                rr, ox, oy = R * scale, cx - R * off, cy - R * off
                c.create_oval(ox - rr, oy - rr, ox + rr, oy + rr, fill=col, outline="")
            hx, hy = cx - R * 0.48, cy - R * 0.52
            c.create_oval(hx - R * 0.2, hy - R * 0.13, hx + R * 0.2, hy + R * 0.13, fill="#effeff", outline="")
            c.create_polygon(body, fill="", outline="#c9fbff", width=max(1, px(1)))
            # the face: it looks where it is heading, squints happily when it clicks, blushes a little, listens with
            # wide eyes, closes them when paused, and moves its mouth while it speaks
            if busy:  # out working: it looks where it is going, then at what it is clicking
                gx, gy = (a["x"] - a["fx"], a["y"] - a["fy"]) if now - a["t0"] < a["dur"] else (x - cx, y - cy)
            else:  # at home: it watches your mouse, like it's keeping you company
                mx, my = getattr(self, "mouse", (x, y))
                gx, gy = mx - cx, my - cy
            g = math.hypot(gx, gy) or 1
            near = min(1.0, g / (R * 6))  # a mouse right next to it gets a smaller glance than one across the screen
            want = (gx / g * R * 0.11 * near, gy / g * R * 0.11 * near)
            self.gaze = tuple(o + (w_ - o) * 0.35 for o, w_ in zip(getattr(self, "gaze", want), want))  # eased
            lx, ly = self.gaze
            happy = (busy and a["click_at"] > 0 and 0 <= now - a["click_at"] < 0.45) or self.held is not None
            wide = 1.18 if mode == "listening" else 1.0
            for ex in (-0.34, 0.30):
                ex, ey = cx + ex * R, cy + 0.04 * R
                if mode == "paused":  # eyes closed: resting
                    c.create_line(ex - R * 0.15, ey, ex + R * 0.15, ey, fill="#06222b", width=max(2, px(1.6)),
                                  capstyle="round")
                elif happy:  # ^ ^
                    c.create_line(ex - R * 0.17, ey + R * 0.07, ex, ey - R * 0.1, ex + R * 0.17, ey + R * 0.07,
                                  fill="#06222b", width=max(2, px(1.8)), capstyle="round", joinstyle="round")
                else:
                    c.create_oval(ex - R * 0.17 * wide, ey - R * 0.23 * wide, ex + R * 0.17 * wide, ey + R * 0.23 * wide,
                                  fill="#ffffff", outline="")
                    c.create_oval(ex + lx - R * 0.1, ey + ly - R * 0.1, ex + lx + R * 0.1, ey + ly + R * 0.1,
                                  fill="#06222b", outline="")
                c.create_oval(ex - R * 0.13, ey + R * 0.3, ex + R * 0.09, ey + R * 0.4, fill="#ff9ec0", outline="")
            if mode == "speaking":  # a small mouth driven by her live speaking audio (falls back to gentle pulse)
                v = self.t.voice
                amp = v.speak_level if (v and getattr(v, "speak_level", 0.0) > 0.01) else (0.5 + 0.5 * math.sin(now * 15)) * 0.4
                open_ = R * (0.04 + 0.14 * amp)
                c.create_oval(cx - R * 0.12, cy + R * 0.36 - open_, cx + R * 0.12, cy + R * 0.36 + open_,
                              fill="#06222b", outline="")
        if self.voice_mode(now) == "working" and not late:  # still busy: an arc runs round the orb
            spin, rr = (0 if reduce_motion() else now * 260 % 360), R + px(5)
            c.create_arc(cx - rr, cy - rr, cx + rr, cy + rr, start=spin, extent=90, style="arc", outline=CYAN,
                         width=px(2))
        if busy and a["label"]:
            tx, ty = cx + R + px(10), cy  # beside the orb, never on top of what it is clicking
            tid = c.create_text(tx + px(22), ty, text=a["label"], anchor="w", fill=SUB if late else TEXT,
                                font=self.font(11, True))
            x0, y0, x1, y1 = c.bbox(tid)
            x0, y0, x1, y1 = tx - px(4), y0 - px(5), x1 + px(11), y1 + px(5)
            r = (y1 - y0) / 2
            pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1,
                   x0, y1 - r, x0, y0 + r, x0, y0]
            body = c.create_polygon(pts, smooth=True, fill=BG, outline=DIM if late else CYAN, width=px(1.4))
            c.tag_lower(body, tid)
            self.draw_icon(c, a["icon"], tx + px(10), ty, DIM if late else CYAN)

    def draw_pointer(self, c, s, now):
        px = self.px
        x, y = s.ptr[0] * self.W, s.ptr[1] * self.H
        grab = s.gesture == "pinch"
        r = px(11 if grab else 18)
        for i, col in enumerate((DARK, DIM)):  # fake glow: tk has no alpha
            rr = r + px(6 - 3 * i)
            c.create_oval(x - rr, y - rr, x + rr, y + rr, outline=col, width=px(3))
        c.create_oval(x - r, y - r, x + r, y + r, outline=CYAN, width=px(2), fill=CYAN if grab else "")
        c.create_oval(x - 3, y - 3, x + 3, y + 3, fill=CYAN, outline="")
        R, spin = px(30), now * 160 % 360
        for k in range(3):  # spinning HUD ticks
            c.create_arc(x - R, y - R, x + R, y + R, start=spin + k * 120, extent=40,
                         style="arc", outline=DIM, width=px(2))
        if s.progress:
            R2 = px(38)
            c.create_arc(x - R2, y - R2, x + R2, y + R2, start=90, extent=-359.9 * s.progress,
                         style="arc", outline=CYAN, width=px(4))
        label = "" if s.mode and s.active in ("point", "pinch") else LABELS.get(s.active, "")
        if label:
            c.create_text(x + px(44), y + px(4), text=label, anchor="w", fill=CYAN, font=self.font(13, True))

    def mono(self, size, bold=False):
        return ("Consolas", self.px(size) * -1, "bold" if bold else "normal")

    def chip(self, x0, y0, x1, y1, r=10, fill=CHIP, outline="", tags=(), width=1, state="normal"):
        """Rounded rectangle on the side panel (a smoothed polygon: tk has no rounded rectangles)."""
        pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
               x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        return self.pc.create_polygon(pts, smooth=True, fill=fill, outline=outline, width=width, tags=tags,
                                      state=state)  # "disabled": for rims and decoration, so clicks reach what's under

    def voice_mode(self, now):
        """What the voice is doing: loading | idle | listening | speaking | working | paused | off."""
        v = self.t.voice
        if self.t.paused:
            return "paused"
        if v and v.enroll_left:
            return "enrolling"
        state = v.state if v else "off"
        if state == "thinking" or (self.t.dl is not None and now - self.t.reply_at < 30):
            return "working"
        if self.t.setup is not None and self.t.setup.running and state in ("loading", "idle", "off"):
            return "working"  # fetching what's missing: the wave ripples
        return state

    def status(self, s, now):
        """What the pill says: (label, detail, colour). Voice first, then what your hand is doing."""
        v, mode = self.t.voice, self.voice_mode(now)
        if mode == "paused":
            return "PAUSED", "fist or the pause button to resume", AMBER
        st = self.t.setup
        if mode == "working" and st is not None and st.running and not (v and v.state == "thinking"):
            done, total, cur = st.progress()
            return "SETTING UP", f"{done}/{total}  {cur['name'] if cur else ''}"[:30], AMBER
        if mode == "working":  # never blank: show live step or "WORKING"
            msg = (self.t.reply or "").strip()
            return (msg[:26] if msg else "WORKING"), ("thinking…" if not msg else ""), AMBER
        if mode == "enrolling":
            return "SAY ZEHEN", f"{4 - v.enroll_left} of 3", CYAN
        if self.t.dictating() and mode != "speaking":
            return "TYPING", 'say "stop typing" to end', GREEN
        if mode in ("listening", "speaking"):
            return mode.upper(), "go ahead" if mode == "listening" else "", GREEN
        if s.mode:
            return {"launcher": "LAUNCHER", "pad": "WRITING PAD", "keyboard": "KEYBOARD"}[s.mode], "open palm closes it", CYAN
        gesture = next((g for g in GUIDE if g[0] == s.active), None)
        if gesture and s.hands:
            return LABELS[s.active], gesture[3], CYAN
        if not self.t.camera_on:
            return "VOICE ONLY", 'say "zehen" to talk', CYAN
        idle = v.error if v and mode == "off" else 'say "zehen" to talk' if mode == "idle" else "waking up"
        return ("TRACKING", idle, GREEN) if s.hands else ("SHOW YOUR HAND", idle, AMBER)

    def draw_wave(self, c, x, cy, mode, now, col, hands=False, tags=()):
        """Five bars that move like the voice: they follow the mic when listening, ripple when working, swell
        when speaking, and just breathe when idle. Each eases toward its target, so nothing ever jumps."""
        px, v = self.px, self.t.voice
        level = v.level if v else 0.0
        speak_lv = getattr(v, "speak_level", 0.0) if v else 0.0
        for i in range(5):
            ph = now * 9 + i * 1.1
            target = {"listening": 4 + 26 * level * (0.55 + 0.45 * math.sin(ph) ** 2),
                      "enrolling": 4 + 26 * level * (0.55 + 0.45 * math.sin(ph) ** 2),
                      "speaking": 5 + 22 * max(0.18, speak_lv) * (0.55 + 0.45 * math.sin(ph) ** 2),
                      "working": 6 + 10 * (0.5 + 0.5 * math.sin(now * 5.5 - i * 0.9))}.get(
                mode, (5, 9, 13, 9, 5)[i] * (0.8 + 0.2 * math.sin(now * 2 + i * .6)) if hands else
                3.5 + 1.8 * math.sin(now * 1.7 + i * .7))
            self.bars[i] += (target - self.bars[i]) * 0.35
            h, bx = self.bars[i] * self.s, x + i * px(7)
            self.chip(bx, cy - h / 2, bx + px(3), cy + h / 2, px(1.5), fill=col, tags=tags, state="disabled")

    def draw_panel(self, s, now):
        c, px = self.pc, self.px
        full = self.tut is not None or (self.open and not s.mode)
        tw = px(316 if full else 248)
        c.delete("all")
        mode = self.voice_mode(now)
        label, detail, col = self.status(s, now)
        # fluid size: the window eases toward its target instead of snapping, so opening and folding flow
        if self.cw is None:
            self.cw, self.ch = tw, px(46)
        self.cw += (tw - self.cw) * 0.34
        w = int(self.cw)
        if full:
            target_h = self.draw_full(c, s, now, w, label, col, mode)
        else:  # the pill: one glass capsule, always there, says what you're showing it
            target_h = px(46)
            self.draw_wave(c, px(16), target_h / 2, mode, now, col, hands=bool(s.hands) or not self.t.camera_on)
            c.create_text(px(58), target_h / 2 - (px(8) if detail else 0), text=label, anchor="w", fill=col,
                          font=self.mono(12, True))
            if detail:
                c.create_text(px(58), target_h / 2 + px(9), text=detail[:24], anchor="w", fill=SUB, font=self.mono(9))
            self.chip(w - px(34), px(11), w - px(10), px(35), px(12), fill=CHIP, outline=HAIR, tags="btn_open_pill")
            c.create_text(w - px(22), px(23), text="⚙", fill=CYAN, font=self.font(12, True), tags="btn_open_pill")
            frac = self.t.dl
            if frac is None and label == "SETTING UP":
                cur = self.t.setup.progress()[2]
                frac = cur["frac"] if cur else None
            if mode == "working" and frac is not None:
                c.create_rectangle(px(58), target_h - px(8), w - px(40), target_h - px(6), fill=DARK, outline="")
                c.create_rectangle(px(58), target_h - px(8), px(58) + (w - px(98)) * frac, target_h - px(6),
                                   fill=AMBER, outline="")
        self.ch += (target_h - self.ch) * 0.34
        h = int(self.ch)
        if self.frosted:  # hairline rim, so the glass has an edge
            self.chip(1, 1, w - 2, h - 2, px(23) if not full else px(16), fill="", outline=HAIR, state="disabled")
        x0, y0 = self.W - w - px(16), px(16)
        self.panel.geometry(f"{w}x{h}+{x0}+{y0}")
        self.pill_bottom = y0 + h
        self.mouse = mx, my = pyautogui.position()
        R = 15 * self.s
        self.dock = (x0 - px(64), y0 + px(2))  # its own place, just left of the pill
        if self.held is not None:  # in your hand: the tip follows your pointer, kept on screen
            AGENT["home"] = rest_spot((mx - self.held[0], my - self.held[1]), (-1e9, -1e9), self.W, self.H, R)
        else:
            AGENT["home"] = rest_spot(self.cfg.get("buddy_at"), self.dock, self.W, self.H, R)
        hx, hy = AGENT["home"]
        a = AGENT
        resting = a["x"] is None or now - a["seen"] > ACTIVE_S + HOME_S
        on_it = resting and math.hypot(mx - hx - R * 1.25, my - hy - R * 1.25) <= R * 1.35
        want = on_it or self.held is not None
        if want != self.grabbable:  # only the buddy's own pixels catch the click; the rest stays click-through
            click_through(self.root, clicks=want)
            self.grabbable = want
        self.c.config(cursor="fleur" if self.held is not None else "hand2" if want else "")
        _hud_boxes[:] = [(x0, y0, x0 + w, y0 + h), (self.W - px(340), y0 + h, self.W, y0 + h + px(90)),
                         (hx - px(6), hy - px(6), hx + px(56), hy + px(56))]  # pill, captions, the resting buddy
        self.dwell(now, w, h, x0, y0)

    def dwell(self, now, w, h, x0, y0):
        """Hands-free open and close: point at the pill for a moment and it opens; leave the open panel
        alone for a few seconds and it folds back. (Glass pixels aren't clickable, so a real click can't open it.)"""
        cx, cy = self.mouse  # the buddy's eyes follow it too
        over = x0 <= cx <= x0 + w and y0 <= cy <= y0 + h
        if self.tut is not None or self.t.state.mode:
            self.over_since = self.left_at = None
            return
        if not self.open:
            self.armed = self.armed or not over
            self.over_since = (self.over_since or now) if over and self.armed else None
            if self.over_since and now - self.over_since > DWELL_S:
                self.open, self.over_since, self.left_at = True, None, None
        else:
            if self.tab != "home":  # keep Settings / Workflows open while configuring until user folds or switches
                self.left_at = None
                return
            self.left_at = None if over else (self.left_at or now)
            if self.left_at and now - self.left_at > CLOSE_S:
                self.open, self.left_at, self.armed = False, None, False

    def draw_full(self, c, s, now, w, label, col, mode):
        px, m = self.px, self.px(14)
        # header: wordmark + live status, then camera, pause, fold and quit
        c.create_oval(m, px(20), m + px(10), px(30), fill=col, outline="")
        c.create_text(m + px(20), px(25), text="ZEHEN", anchor="w", fill=TEXT, font=self.mono(15, True))
        c.create_text(m + px(76), px(26), text="// " + {"show your hand": "no hand", "voice only": "voice"}.get(label.lower(), label.lower())[:9],
                      anchor="w", fill=col, font=self.mono(10, True))
        cam = self.t.camera_on
        x1 = w - m
        for tag, glyph, ww, tint in (("btn_quit", "✕", 24, CYAN), ("btn_min", "–", 24, CYAN),
                                     ("btn_pause", "▶" if self.t.paused else "❚❚", 24, CYAN),
                                     ("btn_cam", "CAM" if cam else "CAM", 40, GREEN if cam else AMBER)):
            self.chip(x1 - px(ww), px(13), x1, px(37), px(12), fill=CHIP, outline=tint if tag == "btn_cam" else HAIR, tags=tag)
            c.create_text(x1 - px(ww) / 2, px(25), text=glyph, fill=tint, font=self.font(9 if tag == "btn_cam" else 11, True),
                          tags=tag)
            if tag == "btn_cam" and not cam:
                c.create_line(x1 - px(ww) + px(6), px(31), x1 - px(6), px(19), fill=AMBER, width=px(2), tags=tag)
            x1 -= px(ww + 6)
        y = px(46)
        if self.tut is None:  # segmented tab bar: HOME | SETTINGS | WORKFLOWS
            tab_w = (w - 2 * m - px(12)) / 3
            for i, (tid, tlabel) in enumerate((("home", "HOME"), ("settings", "SETTINGS"), ("workflows", "WORKFLOWS"))):
                tx0 = m + i * (tab_w + px(6))
                active_t = self.tab == tid
                self.chip(tx0, y, tx0 + tab_w, y + px(24), px(10),
                          fill="#0a2e38" if active_t else CHIP, outline=CYAN if active_t else HAIR, tags=f"tab_{tid}")
                c.create_text(tx0 + tab_w / 2, y + px(12), text=tlabel, fill=CYAN if active_t else SUB,
                              font=self.mono(8, True), tags=f"tab_{tid}")
            y += px(32)
            if self.tab == "settings":
                return self.draw_settings(c, y, w, now)
            if self.tab == "workflows":
                return self.draw_workflows(c, y, w, now)
        if cam or self.tut is not None:  # wireframe hands when camera is active (or during tutorial)
            bx, by, bw, bh = m, y, w - 2 * m, px(78)
            self.chip(bx, by, bx + bw, by + bh, px(12), fill=BG, outline=HAIR)
            fw = bh * 4 / 3  # camera is 4:3
            X = lambda p: bx + (bw - fw) / 2 + p[0] * fw
            Y = lambda p: by + p[1] * bh
            for hand, line, dot in zip(s.hands, (DIM, "#1f8f5a"), (CYAN, GREEN)):
                for a, b in HAND_LINKS:
                    c.create_line(X(hand[a]), Y(hand[a]), X(hand[b]), Y(hand[b]), fill=line, width=px(2))
                for p in hand:
                    c.create_oval(X(p) - 2, Y(p) - 2, X(p) + 2, Y(p) + 2, fill=dot, outline="")
            if not s.hands:
                c.create_text(bx + bw / 2, by + bh / 2, fill=DIM, font=self.mono(9),
                              text="camera off: voice only" if not cam else "raise your hand in front of the camera")
            y = by + bh + px(10)
        y += self.draw_voice(c, y, w, now, mode)
        y += self.draw_setup(c, y, w)
        return self.draw_tutorial(c, y, w, now) if self.tut is not None else self.draw_guide(c, s, y, w)

    def draw_settings(self, c, y, w, now):
        """Interactive Settings tab: Brain & Key, Screen Edge Lights + Preview, Voice/Speed/Mic/Wake, and Controls."""
        px, m = self.px, self.px(14)
        iw = w - 2 * m

        # 1. Brain & API key
        ep, saved = llm_endpoint(self.t.cfg), self.t.cfg.get("llm", {})
        prov = (provider_of(ep[2], saved) or "Custom") if ep else "Offline"
        mdl = ep[1].split("/")[-1][:18] if ep else "Qwen3 1.7B"
        self.chip(m, y, w - m, y + px(54), px(12), fill=CHIP, outline=HAIR)
        c.create_text(m + px(10), y + px(14), text="BRAIN & API KEY", anchor="w", fill=SUB, font=self.mono(8, True))
        c.create_text(m + px(10), y + px(35), text=f"{prov} · {mdl}", anchor="w",
                      fill=GREEN if ep else TEXT, font=self.mono(9, True))
        bx1 = w - m - px(8)
        if not ep:
            self.chip(bx1 - px(52), y + px(24), bx1, y + px(46), px(10), fill="#0a2e38", outline=HAIR, tags="btn_getkey")
            c.create_text(bx1 - px(26), y + px(35), text="Get", fill=CYAN, font=self.font(9, True), tags="btn_getkey")
            bx1 -= px(58)
        kw = px(74 if ep else 64)
        self.chip(bx1 - kw, y + px(24), bx1, y + px(46), px(10), fill="#0a2e38", outline=CYAN, tags="btn_addkey")
        c.create_text(bx1 - kw / 2, y + px(35), text="Change" if ep else "Add key", fill=CYAN,
                      font=self.font(9, True), tags="btn_addkey")
        y += px(62)

        # 2. Screen Edge Lights (EdgeAura)
        glow_on = self.cfg.get("edge_glow", True)
        self.chip(m, y, w - m, y + px(54), px(12), fill=CHIP, outline=HAIR)
        c.create_text(m + px(10), y + px(14), text="SCREEN EDGE LIGHTS", anchor="w", fill=SUB, font=self.mono(8, True))
        bw2 = (iw - px(26)) / 2
        self.chip(m + px(10), y + px(24), m + px(10) + bw2, y + px(46), px(10),
                  fill="#0a2e38" if glow_on else BG, outline=GREEN if glow_on else AMBER, tags="set_glow")
        c.create_text(m + px(10) + bw2 / 2, y + px(35), text="Aura: ON" if glow_on else "Aura: OFF",
                      fill=GREEN if glow_on else AMBER, font=self.font(9, True), tags="set_glow")
        px0 = m + px(16) + bw2
        self.chip(px0, y + px(24), w - m - px(10), y + px(46), px(10), fill="#0a2e38", outline=CYAN, tags="set_glow_preview")
        c.create_text((px0 + w - m - px(10)) / 2, y + px(35), text="Preview Glow", fill=CYAN,
                      font=self.font(9, True), tags="set_glow_preview")
        y += px(62)

        # 3. Voice, Speed, Wake & Mic
        self.chip(m, y, w - m, y + px(112), px(12), fill=CHIP, outline=HAIR)
        c.create_text(m + px(10), y + px(14), text="VOICE & HEARING", anchor="w", fill=SUB, font=self.mono(8, True))
        vspec = self.cfg.get("voice_name", VOICE_NAME)
        vlabel = next((lbl for lbl, sp in VOICE_PRESETS if sp == vspec), vspec[:12])
        self.chip(m + px(10), y + px(24), w - m - px(74), y + px(46), px(10), fill=BG, outline=HAIR, tags="set_voice")
        c.create_text(m + px(18), y + px(35), text=f"Voice: {vlabel} ↻", anchor="w", fill=TEXT,
                      font=self.font(9, True), tags="set_voice")
        self.chip(w - m - px(68), y + px(24), w - m - px(10), y + px(46), px(10), fill="#0a2e38", outline=CYAN, tags="set_voice_test")
        c.create_text(w - m - px(39), y + px(35), text="Test", fill=CYAN, font=self.font(9, True), tags="set_voice_test")

        spd = float(self.cfg.get("voice_speed", 1.02))
        self.chip(m + px(10), y + px(52), m + px(10) + bw2, y + px(74), px(10), fill=BG, outline=HAIR, tags="set_speed")
        c.create_text(m + px(10) + bw2 / 2, y + px(63), text=f"Speed: {spd:.2f}x", fill=TEXT,
                      font=self.font(9, True), tags="set_speed")
        self.chip(px0, y + px(52), w - m - px(10), y + px(74), px(10), fill="#0a2e38", outline=HAIR, tags="set_enroll")
        c.create_text((px0 + w - m - px(10)) / 2, y + px(63), text="Retrain Wake", fill=CYAN,
                      font=self.font(9, True), tags="set_enroll")

        if self._mics is None:
            self._mics = list_input_devices()
        mic_id = self.cfg.get("mic_device")
        mic_name = next((nm for i, nm in self._mics if i == mic_id), "System Default")
        self.chip(m + px(10), y + px(80), w - m - px(10), y + px(102), px(10), fill=BG, outline=HAIR, tags="set_mic")
        c.create_text(m + px(18), y + px(91), text=f"Mic: {mic_name} ↻", anchor="w", fill=TEXT,
                      font=self.font(9, True), tags="set_mic")
        y += px(120)

        # 4. Controls
        cam_on = self.t.camera_on
        scr_on = self.cfg.get("screen", True)
        fup_on = not self.cfg.get("no_follow_up", False)
        self.chip(m, y, w - m, y + px(84), px(12), fill=CHIP, outline=HAIR)
        c.create_text(m + px(10), y + px(14), text="CONTROLS", anchor="w", fill=SUB, font=self.mono(8, True))
        self.chip(m + px(10), y + px(24), m + px(10) + bw2, y + px(46), px(10),
                  fill="#0a2e38" if cam_on else BG, outline=GREEN if cam_on else AMBER, tags="btn_cam")
        c.create_text(m + px(10) + bw2 / 2, y + px(35), text="Camera: ON" if cam_on else "Camera: OFF",
                      fill=GREEN if cam_on else AMBER, font=self.font(9, True), tags="btn_cam")
        self.chip(px0, y + px(24), w - m - px(10), y + px(46), px(10),
                  fill="#0a2e38" if scr_on else BG, outline=GREEN if scr_on else SUB, tags="set_screen")
        c.create_text((px0 + w - m - px(10)) / 2, y + px(35), text="Screen OCR: ON" if scr_on else "Screen OCR: OFF",
                      fill=GREEN if scr_on else SUB, font=self.font(9, True), tags="set_screen")
        self.chip(m + px(10), y + px(52), w - m - px(10), y + px(74), px(10),
                  fill="#0a2e38" if fup_on else BG, outline=GREEN if fup_on else SUB, tags="set_followup")
        c.create_text(w / 2, y + px(63), text="Follow-up Listening: ON" if fup_on else "Follow-up Listening: OFF",
                      fill=GREEN if fup_on else SUB, font=self.font(9, True), tags="set_followup")
        return y + px(94)

    def draw_workflows(self, c, y, w, now):
        """Saved Workflows tab: run or delete reusable routines with one click."""
        px, m = self.px, self.px(14)
        if now - self._wfs_at > 1.0:
            self._wfs_cache = list(load_workflows().items())[:7]
            self._wfs_at = now
        c.create_text(m, y + px(8), text="SAVED WORKFLOWS", anchor="w", fill=SUB, font=self.mono(9, True))
        y += px(22)
        if not self._wfs_cache:
            self.chip(m, y, w - m, y + px(76), px(12), fill=CHIP, outline=HAIR)
            c.create_text(m + px(12), y + px(20), text="No workflows saved yet.", anchor="w", fill=TEXT, font=self.font(11, True))
            c.create_text(m + px(12), y + px(48), text='Do a task, then say:\n"Zehen, save that as chill mode"',
                          anchor="w", fill=SUB, font=self.mono(8), width=w - 2 * m - px(24))
            return y + px(90)
        for i, (_, wf) in enumerate(self._wfs_cache):
            self.chip(m, y, w - m, y + px(34), px(10), fill=CHIP, outline=HAIR)
            n_steps = len(wf.get("steps", []))
            c.create_text(m + px(10), y + px(17), text=f"{wf['name'][:17]} ({n_steps})", anchor="w",
                          fill=TEXT, font=self.font(10, True))
            self.chip(w - m - px(78), y + px(5), w - m - px(34), y + px(29), px(8), fill="#0a2e38", outline=CYAN, tags=f"wf_run_{i}")
            c.create_text(w - m - px(56), y + px(17), text="▶ Run", fill=CYAN, font=self.font(8, True), tags=f"wf_run_{i}")
            self.chip(w - m - px(28), y + px(5), w - m - px(6), y + px(29), px(8), fill=BG, outline=HAIR, tags=f"wf_del_{i}")
            c.create_text(w - m - px(17), y + px(17), text="✕", fill=SUB, font=self.font(9, True), tags=f"wf_del_{i}")
            y += px(40)
        c.create_text(m, y + px(8), text='Tip: say "save that as <name>" after any task', anchor="w", fill=SUB, font=self.mono(8))
        return y + px(26)

    def draw_setup(self, c, y, w):
        """The first-run checklist: each thing ZEHEN needs, whether it was already here, and how far along it is."""
        st = self.t.setup
        if st is None or not (st.running or any(i["state"] == "failed" for i in st.items)):
            return 0
        px, m = self.px, self.px(14)
        rows = st.items
        h = px(32) + len(rows) * px(20)
        self.chip(m, y, w - m, y + h, px(12), fill=CHIP, outline=AMBER if st.running else "#ff6b6b")
        done, total, _ = st.progress()
        c.create_text(m + px(12), y + px(15), text=f"SETUP  {done}/{total}", anchor="w", fill=AMBER, font=self.mono(9, True))
        c.create_text(w - m - px(12), y + px(15), text="what's here is skipped" if st.running else "retries next launch",
                      anchor="e", fill=SUB, font=self.mono(8))
        for i, it in enumerate(rows):
            ry = y + px(32) + i * px(20) + px(9)
            text, col = {"found": ("ready", GREEN), "done": ("ready", GREEN), "skipped": ("skipped", SUB),
                         "pending": ("waiting", SUB), "failed": ((it["msg"] or "failed")[:24], "#ff6b6b"),
                         "working": (f"{int(it['frac'] * 100)}%" if it["frac"] is not None else "...", AMBER)}[it["state"]]
            c.create_text(m + px(12), ry, text=it["name"], anchor="w", fill=TEXT if it["state"] == "working" else SUB,
                          font=self.mono(9))
            c.create_text(w - m - px(12), ry, text=text, anchor="e", fill=col, font=self.mono(9, True))
            if it["state"] == "working" and it["frac"] is not None:
                c.create_rectangle(m + px(12), ry + px(8), m + px(12) + (w - 2 * m - px(24)) * it["frac"], ry + px(10),
                                   fill=AMBER, outline="")
        return h + px(8)

    def draw_voice(self, c, y, w, now, mode):
        """Voice chip: the live wave, what it is doing and a hint. Returns the height used."""
        px, m, v = self.px, self.px(14), self.t.voice
        label, col = {"loading": ("Starting", AMBER), "idle": ('Say "Zehen"', CYAN), "listening": ("Listening", GREEN),
                      "working": ((self.t.reply or "Working").strip()[:26], AMBER), "speaking": ("Speaking", GREEN),
                      "enrolling": ('Say "Zehen"', CYAN),
                      "paused": ("Paused", AMBER), "off": ("Voice off", DIM)}[mode]
        line = ("go ahead" if mode == "listening" else f"{4 - v.enroll_left} of 3" if mode == "enrolling" else
                (v.error if v and mode == "off" else "")
                or ("or point here and tap" if mode == "idle" else ""))
        h = px(50)
        self.chip(m, y, w - m, y + h, px(12), fill="#0a2e38", outline=col, tags="btn_voice")
        self.draw_wave(c, m + px(16), y + h / 2, mode, now, col, tags="btn_voice")
        c.create_text(m + px(58), y + (px(18) if line else h / 2), text=label, anchor="w", fill=col,
                      font=self.font(13, True), tags="btn_voice")
        if line:
            c.create_text(m + px(58), y + px(36), text=line[:40], anchor="w", fill=SUB, font=self.mono(9), tags="btn_voice")
        if mode == "working" and self.t.dl is not None:  # download bar along the bottom of the chip
            c.create_rectangle(m + px(14), y + h - px(7), w - m - px(14), y + h - px(4), fill=DARK, outline="",
                               state="disabled")
            c.create_rectangle(m + px(14), y + h - px(7), m + px(14) + (w - 2 * m - px(28)) * self.t.dl, y + h - px(4),
                               fill=AMBER, outline="", state="disabled")
        used = h + px(8)
        ep, saved = llm_endpoint(self.t.cfg), self.t.cfg.get("llm", {})
        brain = ("Offline brain" if not ep else
                 f"{provider_of(ep[2], saved) or 'Custom'} key" + (" verified" if saved.get("verified") else ""))
        c.create_text(m, y + used + px(11), text=brain[:22], anchor="w", fill=GREEN if ep else SUB, font=self.mono(9))
        x1 = w - m
        for tag, text in ((("btn_addkey", "Change key"),) if ep else (("btn_addkey", "Add key"), ("btn_getkey", "Get key"))):
            ww = px(78 if text == "Change key" else 66)
            self.chip(x1 - ww, y + used, x1, y + used + px(22), px(11), fill=CHIP, outline=HAIR, tags=tag)
            c.create_text(x1 - ww / 2, y + used + px(11), text=text, fill=CYAN, font=self.font(9, True), tags=tag)
            x1 -= ww + px(6)
        used += px(30)
        return used

    def draw_tutorial(self, c, y, w, now):
        px, great, m = self.px, now < self.great_until, self.px(14)
        if self.tut == len(TUTORIAL):
            title, hint = "You're all set 🚀", "Point at the pill to open this panel again."
        else:
            _, _, title, hint = TUTORIAL[self.tut]
        self.chip(m, y, w - m, y + px(124), px(12), fill=CHIP, outline=GREEN if great else HAIR)
        c.create_text(m + px(12), y + px(14), text=f"TUTORIAL {min(self.tut + 1, len(TUTORIAL))}/{len(TUTORIAL)}",
                      anchor="w", fill=SUB, font=self.mono(9, True))
        c.create_text(w - m - px(12), y + px(14), text="skip ›", anchor="e", fill=CYAN, font=self.mono(10, True),
                      tags="btn_skip")
        c.create_text(m + px(12), y + px(30), text="✓ GREAT!" if great and self.tut < len(TUTORIAL) else title,
                      anchor="nw", fill=GREEN if great else CYAN, font=self.font(15, True), width=w - 2 * m - px(24))
        c.create_text(m + px(12), y + px(58), text=hint, anchor="nw", fill="#9fdce6", font=self.font(11),
                      width=w - 2 * m - px(24))
        for i in range(len(TUTORIAL)):  # progress dots
            cx = m + px(16) + i * px(15)
            c.create_oval(cx - 4, y + px(108) - 4, cx + 4, y + px(108) + 4, outline=CYAN,
                          fill=CYAN if i < self.tut else "")
        return y + px(138)

    def draw_guide(self, c, s, y, w):
        px, m = self.px, self.px(14)
        c.create_text(m, y + px(6), text="GESTURES", anchor="w", fill=SUB, font=self.mono(9, True))
        c.create_text(w - m, y + px(6), text="tutorial ↻", anchor="e", fill=CYAN, font=self.mono(9, True),
                      tags="btn_tut")
        y += px(18)
        for g, icon, how, what in GUIDE:
            on = g == s.active
            if on:  # the row you're doing lights up and says what it does
                self.chip(px(8), y, w - px(8), y + px(40), px(10), fill=DARK, outline=CYAN)
            c.create_text(px(22), y + px(12), text=icon, anchor="w", fill=CYAN, font=self.font(13))
            c.create_text(px(48), y + px(12), text=how, anchor="w", fill=CYAN if on else TEXT,
                          font=self.font(11, True))
            if on:
                c.create_text(px(48), y + px(29), text=what, anchor="w", fill="#9fdce6", font=self.mono(9))
            y += px(40 if on else 25)
        return y + px(8)


_cfg_lock = threading.Lock()


def load_config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    with _cfg_lock:
        tmp = CONFIG.with_suffix(f".{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(CONFIG)


def open_camera(index):
    """Open one camera and prove it's live. Virtual cameras (PRISM Lens, OBS, Snap...) and privacy blocks
    open fine but send a black or frozen placeholder; a real sensor always has frame-to-frame noise."""
    cam = cv2.VideoCapture(index)
    if cam.isOpened():
        cam.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cam.set(cv2.CAP_PROP_FPS, 30)
        frames = [f for ok, f in (cam.read() for _ in range(15)) if ok][-8:]  # skip warm-up frames
        changes = [cv2.absdiff(a, b).mean() for a, b in zip(frames, frames[1:])]
        if len(changes) >= 3 and sum(changes) / len(changes) > LIVE_MIN_CHANGE:
            return cam
    cam.release()
    return None


def find_camera(cfg, forced=None):
    """First live camera, trying the forced / last-working one first. Remembers the winner in cfg."""
    order = [forced] if forced is not None else [cfg.get("camera"), *range(5)]
    for i in dict.fromkeys(i for i in order if i is not None):  # dedupe, keep order
        if cam := open_camera(i):
            cfg["camera"] = i
            return cam
    return None


def camera_setup(root, cfg, forced=None):
    """Permission screen on first run, or when no live camera is found. Returns an open camera or None."""
    if cfg.get("camera_ok") and (cam := find_camera(cfg, forced)):
        save_config(cfg)
        return cam  # already allowed and working: straight in, no screen
    got = {}
    win = tk.Toplevel(root, bg=BG, padx=28, pady=24)
    win.title("ZEHEN")
    win.resizable(False, False)
    win.attributes("-topmost", True)
    if (BASE / "zehen.ico").exists():
        win.iconbitmap(BASE / "zehen.ico")
    tk.Label(win, text="◉ ZEHEN", fg=CYAN, bg=BG, font=("Segoe UI", 24, "bold")).pack(anchor="w")
    tk.Label(win, text="Camera permission (optional: voice works without it)", fg=DIM, bg=BG,
             font=("Segoe UI", 11, "bold")).pack(anchor="w")
    body = tk.Label(win, text=CONSENT, fg=TEXT, bg=BG, font=("Segoe UI", 11), wraplength=460, justify="left")
    body.pack(anchor="w", pady=(16, 22))
    row = tk.Frame(win, bg=BG)
    row.pack(fill="x")
    button = lambda text, cmd, primary=False: tk.Button(
        row, text=text, command=cmd, relief="flat", bd=0, cursor="hand2", padx=18, pady=8,
        font=("Segoe UI", 11, "bold"), bg=CYAN if primary else DARK, fg=BG if primary else CYAN,
        activebackground="#7ff2ff" if primary else DIM, activeforeground=BG)

    def blocked():
        body.config(text=CAMERA_HELP, fg=AMBER)
        allow.config(text="Try again")
        if sys.platform == "win32":
            settings.pack(side="left", padx=(10, 0))

    def try_camera():
        body.config(text="Looking for your camera…", fg=CYAN)
        win.update()
        if cam := find_camera(cfg, forced):
            cfg["camera_ok"] = True
            save_config(cfg)
            got["cam"] = cam
            win.destroy()
        else:
            blocked()

    allow = button("Allow camera", try_camera, primary=True)
    allow.pack(side="left")
    settings = button("Open camera settings", lambda: os.startfile("ms-settings:privacy-webcam"))
    def voice_only():  # the camera is optional: everything but the hand gestures works by voice
        cfg["camera_on"] = False
        save_config(cfg)
        win.destroy()

    voice_btn = button("Voice only", voice_only)
    voice_btn.pack(side="left", padx=(10, 0))
    quit_btn = button("Quit", win.destroy)
    quit_btn.config(bg=BG, fg=DIM)  # plain text link, so it doesn't merge with the settings button
    quit_btn.pack(side="right", padx=(12, 0))
    if cfg.get("camera_ok"):
        blocked()  # they allowed before, so the camera itself is the problem: say what to fix
    win.update_idletasks()
    win.geometry(f"+{(win.winfo_screenwidth() - win.winfo_width()) // 2}"
                 f"+{(win.winfo_screenheight() - win.winfo_height()) // 3}")
    win.focus_force()
    win.wait_window()
    return got.get("cam")


def version_tuple(tag):
    """'v0.3.1' -> (0, 3, 1); anything odd -> (0,)."""
    try:
        return tuple(int(x) for x in tag.lstrip("vV").split("."))
    except ValueError:
        return (0,)


def self_update(fetch=None, pip=None):
    """An installed ZEHEN keeps itself current: if GitHub has a newer release, fetch its files, check the new code
    compiles, install any new libraries, then swap the files in. All or nothing: any failure keeps this version.
    The new version runs from the next start. Returns the new tag, or None."""
    if not INSTALLED.exists() or getattr(sys, "frozen", False) or not load_config().get("auto_update", True):
        return None
    get = fetch or (lambda url: urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ZEHEN"}),
                                                       timeout=60).read())
    try:
        tag = json.loads(get(f"https://api.github.com/repos/{REPO}/releases/latest"))["tag_name"]
        if version_tuple(tag) <= version_tuple(VERSION):
            return None
        new = {f: get(f"https://raw.githubusercontent.com/{REPO}/{tag}/{f}") for f in APP_FILES}
        compile(new["zehen.py"], "zehen.py", "exec")  # a broken download never replaces working code
        if new["requirements.txt"] != (BASE / "requirements.txt").read_bytes():
            req = BASE / "requirements.new.txt"
            req.write_bytes(new["requirements.txt"])
            # ponytail: libraries this process has loaded may be locked; then pip fails and we retry next start
            ok = (pip or (lambda r: subprocess.run([sys.executable.replace("pythonw", "python"), "-m", "pip", "install",
                  "-q", "--disable-pip-version-check", "-r", str(r)], creationflags=0x08000000).returncode == 0))(req)
            req.unlink(missing_ok=True)
            if not ok:
                return None
        for f, data in new.items():  # write all, then swap: never half old, half new
            (BASE / (f + ".new")).write_bytes(data)
        for f in new:
            os.replace(BASE / (f + ".new"), BASE / f)
        INSTALLED.write_text(json.dumps({**json.loads(INSTALLED.read_text() or "{}"), "version": tag}))
        return tag
    except (OSError, ValueError, KeyError, SyntaxError, urllib.error.URLError):
        return None  # offline, rate-limited, or a bad release: try again next start


_instance = []  # holds the mutex for as long as ZEHEN runs


def only_one(name="Local\\ZEHEN-running"):
    """True for the first ZEHEN on this desktop. A second launch (a double-clicked shortcut, a restart while the old
    one still runs) must not put a second pill and a second buddy on screen."""
    if sys.platform != "win32":
        return True
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    handle = k32.CreateMutexW(None, False, name)
    _instance.append(handle)
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def main(forced_camera=None):
    root = tk.Tk()
    root.withdraw()
    cfg = load_config()
    if cfg.get("camera_on", True) or forced_camera is not None:
        cam = camera_setup(root, cfg, forced_camera)
        if cam is None and cfg.get("camera_on", True):
            return root.destroy()  # they chose Quit
    else:
        cam = None  # voice only: the camera is never touched, so its light never comes on
    root.deiconify()
    t = Tracker(cam, cfg)
    HUD(root, t, cfg)

    def update_later():
        time.sleep(45)  # after she's up and talking, so the check never slows the start
        if tag := self_update():
            t._say(f"I updated myself to {tag.lstrip('v')}. The new version starts next time you open me.")
    threading.Thread(target=update_later, daemon=True).start()
    root.mainloop()


def run_setup_cli():
    """python zehen.py --setup: fetch everything ZEHEN needs, skipping what is already here, and print the checklist."""
    st = Setup(load_config())
    st.start()
    shown = {}
    while not st.done.is_set() or any(i["state"] != shown.get(i["key"]) for i in st.items):
        for i in st.items:
            line = f"  {i['name']:26} {i['state']:8} {i['msg']}"
            if i["state"] == "working" and i["msg"]:
                print("\r" + line, end="", flush=True)
            elif shown.get(i["key"]) != i["state"] and i["state"] != "pending":
                print("\r" + line + " " * 10, flush=True)
            shown[i["key"]] = i["state"]
        time.sleep(0.3)
    print("Setup finished." if all(i["state"] != "failed" for i in st.items) else "Setup finished with problems (see above).")


def selftest():
    def hand(up, thumb_on_index=False):
        P = lambda x, y: SimpleNamespace(x=x, y=y, z=0.0)
        lm = [P(0.5, 0.5) for _ in range(21)]
        lm[0], lm[4] = P(0.5, 0.9), P(0.15, 0.62)
        for i, (t, u) in enumerate(zip((8, 12, 16, 20), up)):
            fx = 0.4 + i * 0.07
            lm[t - 3], lm[t - 2] = P(fx, 0.6), P(fx, 0.5)        # knuckle, middle joint
            lm[t] = P(fx, 0.3) if u else P(fx, 0.62)             # tip: up, or curled into the palm
        if thumb_on_index:
            lm[4] = P(lm[8].x, lm[8].y)
        return lm

    assert classify(hand((1, 0, 0, 0)), False) == "point"
    assert classify(hand((1, 1, 0, 0)), False) == "scroll"
    assert classify(hand((1, 1, 1, 0)), False) == "three"
    assert classify(hand((1, 1, 1, 1)), False) == "palm"
    assert classify(hand((0, 0, 0, 0)), False) == "fist"
    assert classify(hand((1, 0, 0, 0), thumb_on_index=True), False) == "pinch"
    assert classify(hand((0, 0, 0, 0), thumb_on_index=True), False) == "fist"  # fist must not click
    f = OneEuro()
    assert [round(f(100.0, t / 30)) for t in range(5)] == [100] * 5  # still hand -> no drift
    assert len(KEYS) == sum(len(r) for r in KEY_ROWS)

    import random
    rnd = random.Random(3)
    shake = lambda pts, amount=0.004: [(x + rnd.uniform(-amount, amount), y + rnd.uniform(-amount, amount))
                                       for x, y in pts]
    def hooked(pts):  # the tails a real pinch leaves: ~12% of the stroke's size, at a right angle
        xs, ys = [x for x, _ in pts], [y for _, y in pts]
        h = 0.12 * max(max(xs) - min(xs), max(ys) - min(ys))

        def tail(end, toward):  # a short spur sticking out sideways from the stroke's end
            dx, dy = end[0] - toward[0], end[1] - toward[1]
            n = math.hypot(dx, dy) or 1
            px, py = -dy / n * h, dx / n * h
            return [(end[0] + px * t / 3, end[1] + py * t / 3) for t in range(1, 4)]
        return tail(pts[0], pts[3])[::-1] + pts + tail(pts[-1], pts[-4])
    messy_line = hooked(shake([(0.3 + 0.004 * k, 0.4 + 0.002 * k) for k in range(60)]))
    clean = beautify(messy_line)
    (ax, ay), (bx, by) = clean[0], clean[-1]
    assert all(abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) < 1e-9 for x, y in clean)  # perfectly straight
    messy_o = shake([(0.5 + 0.05 * math.cos(k / 20 * math.tau), 0.5 + 0.09 * math.sin(k / 20 * math.tau))
                     for k in range(21)] * 1, 0.006)
    ring = beautify(messy_o)
    assert max(abs(math.hypot((x - 0.5) / 0.05, (y - 0.5) / 0.09) - 1) for x, y in ring) < 0.25  # a clean oval
    zigzag = [(0.3 + 0.02 * k, 0.4 + (0.05 if k % 2 else 0)) for k in range(8)]
    z = beautify(zigzag)
    assert max(y for _, y in z) - min(y for _, y in z) > 0.02  # a w stays a w, not a line
    assert beautify([(0.1, 0.1), (0.1, 0.1)]) == [(0.1, 0.1), (0.1, 0.1)]  # taps (dots) untouched

    apps = [("Spotify", "a"), ("Settings", "b"), ("Google Chrome", "c"), ("Calculator", "d"),
            ("PostgreSQL documentation", "e"), ("Photos", "f"), ("Paramètres", "g"), ("Caméra", "h")]
    assert search_apps(apps, "spotlfy")[0][0] == "Spotify"  # handwriting typo still finds it
    assert search_apps(apps, "chrome")[0][0] == "Google Chrome"
    assert search_apps(apps, "parametres")[0][0] == "Paramètres"  # unaccented handwriting finds accented app
    assert search_apps(apps, "camera")[0][0] == "Caméra"
    assert search_apps(apps, "zzzz") == []
    assert [n for n, _ in search_apps(apps, "spot")] == ["Spotify"]  # no loose junk like PostgreSQL
    assert window_label("Instagram - Google Chrome") == "Google Chrome\nInstagram"
    assert window_label("Wikipédia — Mozilla Firefox") == "Mozilla Firefox\nWikipédia"

    apps_q = [("Spotify", "a"), ("Notepad", "b")]
    qc = lambda x: quick_command(x, apps_q)
    assert qc("Scroll down") == ("Scrolling down", [{"scroll": "down 6"}])
    assert qc("please scroll up a lot.") == ("Scrolling up", [{"scroll": "up 15"}])
    assert qc("scrawl down")[1] == [{"scroll": "down 6"}] and qc("scroll dawn")[1] == [{"scroll": "down 6"}]
    assert qc("Click.")[1] == [{"mouse": "click"}] and qc("quick")[1] == [{"mouse": "click"}]
    assert qc("double click")[1] == [{"mouse": "double"}] and qc("right click")[1] == [{"mouse": "right"}]
    assert qc("go back")[1] == [{"press": "alt+left"}] and qc("Zoom in")[1] == [{"zoom": "in"}]
    assert qc("down") is None and qc("turn it up")[1] == [{"volume": "up"}]  # a stray "down" is not a command
    assert qc("volume down")[1] == [{"volume": "down"}] and qc("pause")[1] == [{"media": "playpause"}]
    assert qc("open spotify")[1] == [{"open_app": "Spotify"}] and qc("open the unknown thing") is None
    assert qc("open YouTube")[1] == [{"open_url": "https://www.youtube.com"}]  # a site, not an app
    assert qc("open google.com")[1] == [{"open_url": "https://google.com"}] and qc("go to github")[1][0]["open_url"]
    assert qc("click on trending")[1] == [{"click": "trending"}]
    assert qc("open youtube and click on trending")[1] == [{"open_url": "https://www.youtube.com"}, {"wait": "3.5"},
                                                         {"click": "trending"}]
    assert qc("snap left")[1] == [{"press": "win+left"}]
    assert qc("lock screen")[1] == [{"press": "win+l"}]
    assert qc("what is 25 plus 15")[0] == "It's 40." and qc("what is 25 plus 15")[1] == []
    assert qc("calculate 100 divided by 4")[0] == "It's 25."
    assert qc("15 percent of 80")[0] == "15% of 80 is 12."
    assert isinstance(qc("battery")[0], str)
    assert isinstance(qc("memory usage")[0], str)
    assert isinstance(qc("read clipboard")[0], str)
    assert qc("set timer 10 seconds")[0] == "Timer set for 10 seconds." and qc("set timer 10 seconds")[1] == []
    assert _voice_timer.status().startswith("You have")
    assert _voice_timer.cancel() == "Timer cancelled."
    assert isinstance(qc("network status")[0], str)
    assert isinstance(qc("open latest download")[0], str)
    assert qc("type cats and dogs")[1] == [{"type": "cats and dogs"}]
    assert qc("open youtube and click on the first video")[1] == [{"open_url": "https://www.youtube.com"},
                                                                {"wait": "3.5"}, {"play": "first"}]  # not a search  # "and" inside a request stays inside
    assert qc("Type Hello World.")[1] == [{"type": "Hello World"}]
    assert qc("write a note saying buy milk in notepad") is None  # too much for a shortcut: the AI plans it
    assert "NOTFOUND" in qc("open jupyter notebook")[1][0]["powershell"] and qc("jupiter notebook")[1] and qc("install jupyter")[1]
    class Fake429(urllib.error.HTTPError):
        def __init__(self): super().__init__("u", 429, "limit", {}, None)
    real_open, real_local = urllib.request.urlopen, globals()["local_llm"]
    reply_obj = SimpleNamespace(create_chat_completion=lambda **kw: {"choices": [{"message": {"content": "offline answer"}}]})
    def dead(*a, **k): raise Fake429()
    urllib.request.urlopen = dead
    globals()["local_llm"] = lambda note=None, load=True: reply_obj
    try:
        keyed = {"llm": {"api_key": "gsk_" + "x" * 30}}
        assert chat(keyed, [{"role": "user", "content": "hi"}]) == "offline answer"  # rate-limited key: offline takes over
        assert chat({}, [{"role": "user", "content": "hi"}]) == "offline answer"      # no key at all: offline
    finally:
        urllib.request.urlopen, globals()["local_llm"] = real_open, real_local
    import io as _io
    class Resp(_io.BytesIO):
        __enter__ = lambda self: self
        __exit__ = lambda self, *a: False
    seen_urls = []
    def fake_open(req, timeout=0):
        seen_urls.append(req.full_url)
        if "bad" in req.headers.get("Authorization", ""):
            raise urllib.error.HTTPError(req.full_url, 401, "no", {}, None)
        return Resp(b'{"choices": [{"message": {"content": "OK"}}]}')
    urllib.request.urlopen = fake_open
    try:
        good = verify_key("AIza" + "x" * 30)
        assert good["ok"] and good["provider"] == "Gemini" and "generativelanguage" in seen_urls[-1], good
        assert verify_key("sk-" + "x" * 30)["provider"] == "OpenAI" and verify_key("sk-or-" + "x" * 20)["provider"] == "OpenRouter"
        assert verify_key("nvapi-" + "x" * 30)["provider"] == "NVIDIA" and "nvidia.com" in seen_urls[-1]
        assert not verify_key("gsk_bad")["ok"] and "rejected" in verify_key("gsk_bad")["message"]
        unk = verify_key("mystery-key-123")
        assert not unk["ok"] and "Pick one" in unk["message"]  # can't guess: asks, doesn't send the key anywhere
        cust = verify_key("anything", "Custom", "https://api.together.xyz/v1", "meta-llama/Llama-3-8b")
        assert cust["ok"] and seen_urls[-1].startswith("https://api.together.xyz/v1/chat/completions")
        sent = []

        def strict(req, timeout=0):  # like OpenAI's gpt-4o-mini: no reasoning_effort, and here no pictures either
            b = json.loads(req.data)
            sent.append(b)
            if "reasoning_effort" in b or any(isinstance(m["content"], list) for m in b["messages"]):
                raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, None)
            return Resp(b'{"choices": [{"message": {"content": "{\\"say\\": \\"hi\\"}"}}]}')
        urllib.request.urlopen = strict
        pic = [{"role": "user", "content": [{"type": "text", "text": "what's this"},
                                            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AA"}}]}]
        key = {"llm": {"api_key": "sk-" + "x" * 30}}
        assert chat(key, pic) and len(sent) == 3 and "reasoning_effort" not in sent[-1]
        assert isinstance(sent[-1]["messages"][0]["content"], str)  # answered in words when it can't see
        sent.clear()
        assert chat(key, [{"role": "user", "content": "hi"}]) and len(sent) == 1  # remembered: no wasted request
        urllib.request.urlopen = lambda req, timeout=0: Resp(b'{"choices": [{"message": {"content": null}}]}')
        notes = []
        try:
            chat({"llm": {"api_key": "gsk_" + "x" * 30}}, [{"role": "user", "content": "hi"}], lambda m, f=None: notes.append(m))
        except RuntimeError:
            pass
        assert notes and "empty answer" in notes[0]  # an empty reply falls back instead of failing silently
        _NO_EFFORT.clear()
    finally:
        urllib.request.urlopen = real_open
    dt = Tracker(None, {}, start=False)
    typed = []
    real_w, real_p = pyautogui.write, pyautogui.press
    pyautogui.write = lambda text, interval=0: typed.append(text)
    pyautogui.press = lambda k, **kw: typed.append(("press", k))
    try:
        dt.dict_until = time.monotonic() + 25
        assert dt._agent("Hello, how are you today?") == "" and typed == ["Hello, how are you today? "]  # typed as spoken
        assert dt._agent("new line") == "" and typed[-1] == ("press", "enter") and dt.dictating()
        assert dt._agent("send") == "" and not dt.dictating()  # sending ends it
        dt.dict_until = time.monotonic() + 25
        assert dt._agent("stop typing") == "Done typing." and not dt.dictating()
    finally:
        pyautogui.write, pyautogui.press = real_w, real_p
    calls = []
    def item(key, here=False, skip="", boom=False, core=False):
        def run(note):
            calls.append(key)
            note("half way", 0.5)
            if boom:
                raise RuntimeError("no internet")
        return dict(key=key, name=key, core=core, check=lambda: here, run=run, skip=lambda: skip)
    st = Setup({}, [item("a", here=True, core=True), item("b", core=True), item("c", skip="cloud key"), item("d", boom=True)])
    st.start()
    assert st.done.wait(10) and st.core.is_set()
    got = {i["key"]: i["state"] for i in st.items}
    assert got == {"a": "found", "b": "done", "c": "skipped", "d": "failed"}, got  # present: skipped; missing: fetched
    assert calls == ["b", "d"] and st.item("d")["msg"] == "no internet" and st.progress()[:2] == (4, 4)
    hints = ["Alacritty", "Auto-Tune Pro", "Spotify", "YouTube"]
    assert not sane_transcript("Alacritty, Auto-Tune Pro, Auto-Tune Pro, Auto-Tune Pro, Auto-Tune Pro", hints)  # the leak
    assert not sane_transcript("Thank you. Thank you. Thank you. Thank you. Thank you. Thank you.", hints)
    assert not sane_transcript("this is a very long made up sentence about nothing at all", hints, "him")
    assert sane_transcript("Open Spotify and YouTube.", hints) and sane_transcript("What is the capital of France?", hints, "what is")
    ht = Tracker(None, {}, start=False)
    ht.apps = [("Spotify", "s")]
    ht._do = lambda kind, v: ("opened Spotify" if kind == "open_app" and v == "spotify" else f"no app like '{v}'")
    script2 = iter(['{"say": "Done.", "do": [{"open_app": "spotify"}]}', '{"say": "Done.", "do": [{"open_app": "zzz"}]}',
                    '{"say": "Done.", "do": []}'])
    chat_before = globals()["chat"]
    globals()["chat"] = lambda cfg, msgs, note=None: next(script2)
    try:
        assert ht._agent("get my music app going please") == "Opened Spotify."   # not a blind "Done."
        assert ht._agent("get the zzz thing going for me") == "I couldn't find zzz."  # honest when it fails
        assert ht._agent("blah blah more words here") == ""                            # nothing to do: silence
    finally:
        globals()["chat"] = chat_before
    quiet_t = Tracker(None, {}, start=False)
    assert quiet_t._agent("thank you") == "" and quiet_t._agent("okay") == ""  # pleasantries: silence, not a chat
    names = ["SEM7_ML_PB_2026_TEST-2.pdf", "API Keys - GroqCloud", "(908) YouTube"]
    assert [best_match(q, names) for q in ("SAM 7 TFPB", "sam seven", "youtube", "groq", "api keys", "banana")] == [
        0, 0, 2, 1, 1, None], [best_match(q, names) for q in ("SAM 7 TFPB", "sam seven", "youtube", "groq", "banana")]
    assert qc("switch to the SAM 7 TFPB tab")[1] == [{"tab": "sam 7 tfpb"}]
    assert qc("go to youtube tab")[1] == [{"tab": "youtube"}] and qc("switch to tab 2")[1] == [{"press": "ctrl+2"}]
    assert qc("switch to chrome")[1] == [{"switch": "chrome"}] and qc("new tab")[1] == [{"press": "ctrl+t"}]
    assert qc("go to youtube")[1] == [{"open_url": "https://www.youtube.com"}]  # "go to" a site still opens the site
    assert qc("opened Jupyter Notebook")[1] and qc("search for flights to goa")[1] == [{"search_web": "flights to goa"}]
    assert qc("play the first video")[1] == [{"play": "first"}] and qc("play second video")[1] == [{"play": "second"}]
    assert qc("play arijit singh on youtube")[1][0]["open_url"].endswith("arijit%20singh") and qc("play arijit singh on youtube")[1][-1] == {"play": "1"}
    assert qc("play jaan e jaan")[1] == [{"play": "jaan e jaan"}] and qc("play some relaxing music on spotify") is None
    assert qc("click on the search bar")[1] == [{"focus_input": "search"}] and qc("click in the message box")[1] == [{"focus_input": "message"}]
    assert qc("start typing")[1] == [{"dictate": "on"}] and qc("click on trending")[1] == [{"click": "trending"}]
    assert qc("what time is it")[1] == [] and qc("what time is it")[0].startswith("It's ")
    assert qc("what is the weather") is None and qc("move my downloads to d drive") is None  # these need the AI
    say, acts, done = parse_plan('Sure!\n```json\n{"say": "Opening Spotify", "do": [{"open_app": "Spotify"}, {"rm": "x"}, '
                                 '{"type": 5}, {"press": "ctrl+t", "x": "y"}, "junk"]}\n```')
    assert (say, acts, done) == ("Opening Spotify", [{"open_app": "Spotify"}], True), (say, acts)  # bad actions dropped
    assert parse_plan("just chatting") == ("just chatting", [], True)
    bad = '<think>\n\n</think>\n{"say": "Opening the desktop folder...","do":[{"open_app", "File Explorer"}], "done": true}'
    assert parse_plan(bad) == ("Opening the desktop folder...", [{"open_app": "File Explorer"}], True), parse_plan(bad)
    assert parse_plan("{ nonsense }")[0].startswith("Sorry") and "{" not in parse_plan('{"x": [1,')[0]  # never raw JSON
    assert qc("open my desktop folder")[1] == [{"open_folder": "desktop"}] and qc("show downloads")[1][0]["open_folder"]
    assert parse_plan('{"say": "x", "do": [{"powershell": "dir"}], "done": false}')[2] is False
    assert len(parse_plan('{"do": [' + ", ".join(['{"type": "a"}'] * 8) + "]}")[1]) == 5
    assert run_powershell("Write-Output hello") == "hello"
    fake = SimpleNamespace(tokenizer=SimpleNamespace(phonemize=lambda t, lang: f"<{lang}:{t.strip()}>"))
    assert tts_phonemes(fake, "I'm Noor. Say Zehen!") == "<en-us:I'm> <hi:नूर> <en-us:. Say> <hi:ज़ेहेन> <en-us:!>"
    assert run_powershell("Start-Sleep 5", timeout=1).startswith("(timed out")
    assert llm_endpoint({}) is None or os.environ.get("ZEHEN_API_KEY")
    assert llm_endpoint({"llm": {"api_key": "AIza" + "x" * 30}})[0].startswith("https://generativelanguage")
    assert set(PROVIDER_INFO) == {*PROVIDER_NAMES}, "every brain in the list needs its link and its catch"
    assert all(page.startswith("https://") for page, _ in PROVIDER_INFO.values() if page)
    assert llm_endpoint({"llm": {"api_key": "gsk_" + "x" * 30, "model": "m"}})[1] == "m"  # config overrides defaults

    t = Tracker(None, {}, start=False)  # every panel lays out, every tile fits on screen
    t.apps = apps
    sent, real_hot, real_open = [], pyautogui.hotkey, webbrowser.open
    pyautogui.hotkey, webbrowser.open = lambda *k: sent.append(k), lambda u: sent.append(u)
    for kind, v in (("press", "ctrl+t"), ("press", "win+r"), ("press", "rm -rf"), ("open_url", "file:///c:/x"),
                    ("open_url", "https://example.com"), ("window", "format")):
        t._do(kind, v)
    pyautogui.hotkey, webbrowser.open = real_hot, real_open
    assert sent == [("ctrl", "t"), ("win", "r"), "https://example.com"], sent  # no file:// links, no invented keys
    script = iter(['{"say": "Checking", "do": [{"powershell": "Write-Output 42"}], "done": false}',
                   '{"say": "It is 42", "do": [], "done": true}'])
    seen, real_chat = [], chat
    globals()["chat"] = lambda cfg, msgs, note=None: (seen.append(msgs[-1]["content"]), next(script))[1]
    try:
        assert t._agent("what is the answer") == "It is 42"
    finally:
        globals()["chat"] = real_chat
    assert seen[1] == "Output:\n42", seen  # the model got to see what its command printed
    real_save = save_config
    globals()["save_config"] = lambda c: None  # the test must not touch your real settings
    try:
        assert t._agent("turn off the camera").startswith("Camera off") and not t.camera_on
        assert t._agent("camera on").startswith("Camera on") and t.camera_on
        assert audit_action_safety("empty_recycle_bin", "") == ("needs_confirmation", "empty the recycle bin")
        assert audit_action_safety("powershell", "Remove-Item log.txt") == ("needs_confirmation", "delete files or directories")
        assert audit_action_safety("powershell", "Format-Volume D")[0] == "blocked"
        assert audit_action_safety("powershell", "Get-Process") == ("safe", None)
        warn_msg = t._agent("empty the recycle bin")
        assert warn_msg.startswith("Warning: This will empty the recycle bin") and t.pending_action is not None
        assert t._agent("cancel") == "Cancelled. No files or system settings were modified." and t.pending_action is None
    finally:
        globals()["save_config"] = real_save
    tone = lambda f0, f1: (np.sin(np.cumsum(np.linspace(f0, f1, 9600)) * 2 * np.pi / 16000) * 12000).astype(np.int16).tobytes()
    a1, a2, b1 = mfcc(tone(300, 900)), mfcc(tone(310, 880)), mfcc(tone(1500, 400))
    assert dtw(a1, a2)[0] < dtw(a1, b1)[0] * 0.6  # the same sweep matches itself far better than a different one
    assert dtw(a1, a2[:10])[1] < 10  # short audio buffer (< 0.6 * T) must not raise ValueError on argmin
    assert parse_plan('<think>unclosed reasoning {"open_app": "Spotify"}')[1] == []
    assert parse_plan('{"say": "Opened Spotify.", "do": {"open_app": "Spotify"}}')[1] == [{"open_app": "Spotify"}]
    assert unicode_events("é") == [(0x00E9, 0x0004), (0x00E9, 0x0006)]
    if sys.platform == "win32":
        assert ctypes.sizeof(_INPUT) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)
        assert isinstance(clipboard_text(), str)
    sent2 = []
    real_io = pyautogui.scroll, pyautogui.click, pyautogui.press
    pyautogui.scroll, pyautogui.click, pyautogui.press = (lambda n: sent2.append(("scroll", n)),
                                                            lambda: sent2.append("click"),
                                                            lambda k, **kw: sent2.append(("press", k)))
    for kind, v in (("scroll", "down 6"), ("scroll", "up"), ("scroll", "bottom"), ("scroll", "down a lot"),
                    ("volume", "mute"), ("mouse", "click"), ("mouse", "bogus")):
        t._do(kind, v)
    pyautogui.scroll, pyautogui.click, pyautogui.press = real_io
    k = 120 if sys.platform == "win32" else 1
    assert sent2 == [("scroll", -6 * k), ("scroll", 6 * k), ("press", "end"), ("scroll", -15 * k),
                     ("press", "volumemute"), "click"], sent2
    for mode, search in (("launcher", False), ("pad", False), ("pad", True), ("keyboard", False)):
        t.set_mode(mode, search)
        t.query = "spot"
        ui = t._layout()
        assert ui.buttons and all(0 <= v <= 1 for b in ui.buttons for v in b.r), mode
    real = pyautogui.position, pyautogui.mouseDown, pyautogui.doubleClick
    calls = []
    pyautogui.position = lambda: (500, 500)
    pyautogui.mouseDown = lambda *a: calls.append(("down",))
    pyautogui.doubleClick = lambda *a: calls.append(("double", *a))
    t.set_mode(None)
    t._pinch_start(0, 0, both_hands=False)                  # first pinch: a normal press
    t.mouse_down, t.tap_at = False, time.monotonic()        # ...released quickly = a click
    t._pinch_start(0, 0, both_hands=False)                  # second pinch soon after: open it
    assert calls == [("down",), ("double", 500, 500)], calls
    t._pinch_start(0, 0, both_hands=False)                  # a third pinch is a fresh click again
    assert calls[-1] == ("down",), calls
    t.mouse_down = False
    pyautogui.mouseDown, pyautogui.doubleClick = real[1], real[2]
    t.last_set = (500, 503)
    assert not t._mouse_taken(10.0)                         # where we left it (rounding): still ours
    t.last_set = (900, 500)
    assert t._mouse_taken(10.0) and t._mouse_taken(11.0)   # you moved it: hands off...
    assert not t._mouse_taken(10.0 + MOUSE_TAKEOVER_S)      # ...for MOUSE_TAKEOVER_S only
    pyautogui.position = real[0]
    t.set_mode("pad")
    t.alts = ["x"]
    assert any(b.id.startswith("alt") for b in t._layout().buttons)

    if sys.platform == "win32":  # real handwriting recognition, from a worker thread like the pad
        circle = lambda cx, cy, r: [(cx - r * math.sin(a / 10 * math.pi), cy - r * math.cos(a / 10 * math.pi))
                                    for a in range(21)]
        line = lambda x, y0, y1: [(x, y0 + (y1 - y0) * i / 10) for i in range(11)]
        oil = [[(x / 1000, y / 1000) for x, y in s] for s in
               (circle(60, 130, 28), line(130, 100, 160), [(130, 75)], line(180, 40, 160))]
        oil_messy = [beautify(hooked(shake(s, 0.0025)) if len(s) > 1 else s, 1.0) for s in oil]  # shaky + hooks
        got = []
        th = threading.Thread(target=lambda: got.extend(recognize(o, 1000, 1000) for o in (oil, oil, oil_messy)))
        th.start()
        th.join(20)
        assert len(got) == 3 and all("oil" in [c.lower() for c in cands] for cands in got), got
        assert list_windows() is not None
        assert isinstance(ui_list(), str)  # UI Automation answers (whatever window is in front)
    # which one you meant
    accounts = ["Choose an account", "Aarav Mehta aarav.mehta@example.com", "Aarav studio studio1@example.com",
                "Brightline brightline.app@example.com", "Use another account"]
    assert parse_target("first Arav 1") == (1, "arav")  # the stray "1" only echoed "first"
    assert pick_match("arav", accounts, 1) == 1 and pick_match("arav 1", accounts) == 2  # "1" alone: studio1
    assert pick_match("aarav", accounts, 2) == 2 and pick_match("aarav", accounts, -1) == 2
    assert pick_match("aarav", accounts) == 1 and pick_match("bright line", accounts) == 3
    assert pick_match("banana", accounts) is None and pick_match("aarav", accounts, 3) is None
    assert qc("hello click on first arav 1")[1] == [{"click": "first arav 1"}]
    assert qc("move the mouse to the download button")[1] == [{"move": "download button"}]
    assert version_tuple("v99.0.0") > version_tuple(VERSION) > version_tuple("0.2.9") and version_tuple("v0.3.10") > version_tuple("v0.3.9") and version_tuple("x") == (0,)
    setup_src = Path(__file__).parent / "installer" / "zehen_setup.py"
    if setup_src.exists():  # the installer and the updater must agree on what an install holds
        line = next(ln for ln in setup_src.read_text(encoding="utf-8").splitlines() if ln.startswith("APP_FILES ="))
        assert ast.literal_eval(line.split("=", 1)[1].split("#")[0].strip()) == APP_FILES
        sys.path.insert(0, str(setup_src.parent))
        import zehen_setup  # the installer's checks: what's already right gets skipped
        assert zehen_setup.blob_sha(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"  # git's own id
        assert zehen_setup.missing_libs(sys.executable, "pip\nnot-a-real-package-zz==1.0\n# note") == ["not-a-real-package-zz"]
        sys.path.remove(str(setup_src.parent))
    import tempfile
    global BASE, INSTALLED
    real_base, real_inst = BASE, INSTALLED
    with tempfile.TemporaryDirectory() as tmp:
        BASE = Path(tmp)
        INSTALLED = BASE / "installed.json"
        for f in APP_FILES:
            (BASE / f).write_bytes(b"old")
        src = {f: b"new " + f.encode() for f in APP_FILES}
        src["zehen.py"] = b"print('v2')"
        web = {f"https://api.github.com/repos/{REPO}/releases/latest": b'{"tag_name": "v9.0.0"}',
               **{f"https://raw.githubusercontent.com/{REPO}/v9.0.0/{f}": d for f, d in src.items()}}
        assert self_update(web.__getitem__) is None  # not an installed copy: a source checkout never changes itself
        INSTALLED.write_text("{}")
        assert self_update(web.__getitem__, pip=lambda r: False) is None and (BASE / "zehen.py").read_bytes() == b"old"
        bad = {**web, f"https://raw.githubusercontent.com/{REPO}/v9.0.0/zehen.py": b"def broken(:"}
        assert self_update(bad.__getitem__, pip=lambda r: True) is None and (BASE / "zehen.py").read_bytes() == b"old"
        assert self_update(web.__getitem__, pip=lambda r: True) == "v9.0.0"
        assert all((BASE / f).read_bytes() == d for f, d in src.items()) and "v9.0.0" in INSTALLED.read_text()
        assert not list(BASE.glob("*.new"))
        old = {f"https://api.github.com/repos/{REPO}/releases/latest": b'{"tag_name": "v0.1.0"}'}
        assert self_update(old.__getitem__) is None  # older or same: nothing to do
    BASE, INSTALLED = real_base, real_inst
    test_lock = f"Local\\ZEHEN-selftest-{os.getpid()}"
    assert only_one(test_lock) and not only_one(test_lock)  # the second launch is told someone is already here
    assert rest_spot(None, (900, 40), 1920, 1080, 15) == (900, 40)  # never moved: beside the pill
    assert rest_spot([300, 500], (900, 40), 1920, 1080, 15) == (300, 500)  # where you put it
    assert rest_spot([920, 60], (900, 40), 1920, 1080, 15) == (900, 40)  # dropped near the pill: docks again
    assert rest_spot([5000, -20], (900, 40), 1920, 1080, 15) == (1875, 0)  # never off screen
    AGENT["home"] = (900, 40)
    agent_point(120, 80, "Clicking test", glide=False)
    assert agent_where(AGENT["seen"] + 0.5) == (120, 80)  # stays on the spot it acted on for a moment
    assert agent_where(AGENT["seen"] + ACTIVE_S + HOME_S + 0.1) == (900, 40)  # then it is back home by the pill
    assert AGENT["x"] == 120 and AGENT["label"] == "Clicking test" and AGENT["dur"] == 0.0
    steps = [EASE_IN_OUT(i / 20) for i in range(21)]
    assert steps[0] == 0 and steps[-1] == 1 and all(b >= a for a, b in zip(steps, steps[1:]))  # never overshoots back
    assert EASE_IN_OUT(0.1) < 0.02 and 0.5 < EASE_IN_OUT(0.5) < 0.7 and EASE_OUT(0.25) > 0.7  # the curves' shapes
    AGENT.update(fx=0, fy=0, x=100, y=0, t0=5.0, dur=0.3)
    assert agent_pos(5.0)[0] == 0 and agent_pos(5.3)[0] == 100 and 40 < agent_pos(5.15)[0] < 70  # glides, lands on target
    assert latin_script("Open YouTube and click on the first video.") and latin_script("Ouvre l\u00e9cran")
    assert not latin_script("\u0630\u0647\u0646 \u0627\u0641\u062a\u062d \u064a\u0648\u062a\u064a\u0648\u0628")  # Arabic script
    # upgraded voice DSP, Silero VAD, wake parsing, and speech formatting
    hpf = HighPassFilter()
    dc_out = hpf.process(np.ones(2048, dtype=np.float32) * 0.5)
    assert abs(float(dc_out[-1])) < 0.01, dc_out[-1]
    hpf.reset()
    ac_in = (np.sin(2 * np.pi * 1000 * np.arange(1024) / 16000.0) * 0.5).astype(np.float32)
    ac_out = hpf.process(ac_in)
    assert float(np.max(np.abs(ac_out[-512:]))) > 0.40
    quiet_pcm = (np.sin(2 * np.pi * 440 * np.arange(1600) / 16000.0) * 1200).astype(np.int16).tobytes()
    boosted = np.frombuffer(normalize_pcm(quiet_pcm), np.int16)
    assert 9000 < int(np.max(np.abs(boosted))) < 11000  # capped at max_gain=8x
    med_pcm = (np.sin(2 * np.pi * 440 * np.arange(1600) / 16000.0) * 4000).astype(np.int16).tobytes()
    assert int(np.max(np.abs(np.frombuffer(normalize_pcm(med_pcm), np.int16)))) > 25000
    silent_pcm = (np.ones(1600, dtype=np.int16) * 10).tobytes()
    assert normalize_pcm(silent_pcm) == silent_pcm
    r48 = (np.sin(2 * np.pi * 500 * np.arange(4800) / 48000.0) * 10000).astype(np.int16).tobytes()
    r16 = resample_pcm16(r48, 48000, 16000)
    assert len(r16) == 1600 * 2
    svad = SileroStreamVAD()
    assert svad.prob(np.zeros(512, dtype=np.float32)) < 0.25
    svad.reset()
    assert strip_wake_prefix("Hey Zehen, open Spotify") == ("open Spotify", True)
    assert strip_wake_prefix("He's a hen, open Spotify.") == ("open Spotify.", True)
    assert strip_wake_prefix("Zehenclick") == ("click", True)
    assert strip_wake_prefix("Zahan what time is it") == ("what time is it", True)
    assert strip_wake_prefix("the hen scroll down") == ("scroll down", True)
    assert strip_wake_prefix("open notepad") == ("open notepad", False)
    assert strip_wake_prefix("send message") == ("send message", False)
    assert is_hallucination("Thank you for watching.", 0.3) and not is_hallucination("open spotify", 0.6)
    cleaned_say = clean_for_speech("Check **Dr. Smith** at https://example.com/a/b — 50% & more.")
    assert "**" not in cleaned_say and "https://" not in cleaned_say and "50 percent and more" in cleaned_say, cleaned_say
    sents = split_sentences("Dr. Smith arrived at 3.5 p.m. Then we opened Spotify! Ready?")
    assert len(sents) == 3 and "Dr. Smith arrived at 3.5 p.m." in sents[0], sents
    # Skyvern-inspired agent superpowers: SoM rendering/formatting, form parsing, extraction formatting, workflows
    from PIL import Image
    som_elems = [{"id": 1, "kind": "button", "name": "Send", "rect": (10, 10, 90, 40), "cx": 50, "cy": 25},
                 {"id": 2, "kind": "text box", "name": "Email", "rect": (10, 50, 200, 80), "cx": 105, "cy": 65}]
    som_txt = format_som_list(som_elems, (0, 0, 400, 200))
    assert '[1] button "Send" @(12%, 12%)' in som_txt and '[2] text box "Email"' in som_txt, som_txt
    som_pic = render_som_image(Image.new("RGB", (400, 200), "white"), (0, 0, 400, 200), som_elems)
    assert som_pic.size == (400, 200)
    assert parse_form_pairs("Name=Aarav | Email: a@b.com\nAgree=yes") == [("Name", "Aarav"), ("Email", "a@b.com"), ("Agree", "yes")]
    ext = parse_extract_result('```json\n{"summary": "2 items", "rows": [{"item": "Pen", "price": "10"}, {"item": "Book", "price": "50"}]}\n```')
    assert len(ext["rows"]) == 2 and "item,price" in format_extract_output(ext, "csv") and "item\tprice" in format_extract_output(ext, "tsv")
    assert parse_plan('{"say": "Mapping.", "do": [{"ui_map": ""}, {"click_id": "2"}, {"fill_form": "Name=Bob"}, {"extract": "csv"}], "done": false}')[1] == [
        {"ui_map": ""}, {"click_id": "2"}, {"fill_form": "Name=Bob"}, {"extract": "csv"}]
    import tempfile as _tf
    with _tf.TemporaryDirectory() as _td:
        wf_path = Path(_td) / "workflows.json"
        save_workflows({"study": {"name": "Study", "steps": [{"open_app": "Notepad"}]}}, wf_path)
        assert load_workflows(wf_path)["study"]["steps"] == [{"open_app": "Notepad"}]
    # EdgeAura low-light border & corner glow math
    sw, sh, amask, ade, adc, aang = make_aura_grid(1920, 1080)
    asmall = np.zeros((sh, sw, 4), dtype=np.uint8)
    compute_aura_frame(asmall, amask, ade, adc, aang, 1.2, mode="boot", intensity=1.0, energy=0.5)
    assert int(asmall[0, 0, 3]) > 20 and int(asmall[-1, -1, 3]) > 20 and int(asmall[sh // 2, sw // 2, 3]) == 0
    assert np.all(asmall[..., :3] <= asmall[..., 3:4])  # premultiplied alpha invariant for UpdateLayeredWindow
    compute_aura_frame(asmall, amask, ade, adc, aang, 1.2, mode="boot", intensity=0.0, energy=0.0)
    assert int(asmall[..., 3].max()) == 0
    assert list_input_devices()[0] == (None, "System Default")
    # seeing the screen
    if sys.platform == "win32":  # Windows OCR on a picture with known words, and finding them again
        from PIL import ImageDraw, ImageFont
        pic = Image.new("RGB", (900, 220), "white")
        pen = ImageDraw.Draw(pic)
        font = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 30)
        pen.text((40, 40), "Subscribe to the channel", font=font, fill="black")
        pen.text((40, 140), "Settings      Help      Sign out", font=font, fill="black")
        found = ocr(pic)
        spot = locate_text(found, "sign out")
        assert spot and 300 < spot[0] < 430 and 140 < spot[1] < 190, (found, spot)
        assert locate_text(found, "banana") is None
    assert _text_only([{"role": "user", "content": [{"type": "text", "text": "hi"},
                                                     {"type": "image_url", "image_url": {"url": "x"}}]}]) == [
        {"role": "user", "content": "hi"}]
    gem, groq = {"llm": {"api_key": "AIza" + "x" * 30}}, {"llm": {"api_key": "gsk_" + "x" * 30}}
    assert vision_ok(gem) and not vision_ok(groq) and not vision_ok({}) and not vision_ok({**gem, "vision": False})
    fakes = {"screen_shot": lambda rect=None: (Image.new("RGB", (40, 30), "white"), (0, 0, 40, 30)),
             "ocr": lambda img, timeout=6.0: [("Error 404: page not found", (0, 0, 1, 1), [])],
             "selected_text": lambda: "the picked words"}
    real = {k: globals()[k] for k in fakes}
    globals().update(fakes)
    try:
        lt = Tracker(None, gem, start=False)
        screen, image = lt._look("what does this error mean")
        assert "Error 404" in screen and "the picked words" in screen and image.startswith("data:image/jpeg;base64,")
        lt.cfg = groq
        screen, image = lt._look("summarise this page")
        assert "Error 404" in screen and image is None  # Groq's free model can't see: words only, no picture
        screen, image = lt._look("open spotify")
        assert "Error 404" not in screen and image is None  # not about the screen: nothing is read or sent
    finally:
        globals().update(real)
    make_detector()  # model + mediapipe binaries load (catches broken .exe bundles)
    print("selftest ok")


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else None
    if arg == "--test":
        selftest()
    elif arg == "--setup":
        run_setup_cli()
    elif arg is None or arg.isdigit():
        if only_one():
            main(int(arg) if arg else None)
        else:
            tk.Tk().withdraw()
            messagebox.showinfo("ZEHEN", "ZEHEN is already running: look for her pill at the top right of your screen.")
    else:
        sys.exit(__doc__)  # --help or a typo: show usage instead of a traceback

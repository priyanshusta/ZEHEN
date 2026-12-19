r"""ZEHEN: control your PC with hand gestures. Camera runs hidden; a see-through HUD shows feedback.

Install:  python -m pip install -r requirements.txt
Run:      python zehen.py            (finds your real camera; python zehen.py 1 forces camera #1)
Test:     python zehen.py --test
MCP:      python zehen.py --mcp-config   (prints the block that lets Claude, Antigravity, Cursor use ZEHEN)
Build:    double-click build.bat  ->  dist\ZEHEN.exe  (needs ~3 GB free disk space while building)
Quit:     the X on the guide panel. Touch the real mouse/touchpad and ZEHEN lets go of the cursor.
Settings: %USERPROFILE%\.zehen.json  ("main_hand": "Left" for left-handers, "apps": [names for the launcher])
Voice:    say "Zehen, open Spotify". Free cloud key (faster): panel > Get key > Paste key, or env ZEHEN_API_KEY.
          No key: a small offline model downloads on first use (needs ~1.6 GB free disk). "voice": false turns it off

Copyright (C) 2026 priyanshusta. Free software under the GNU Affero General Public License v3.0 only (LICENSE):
use it, change it and share it, but every copy you share or run for others stays under the same licence, with
its source and this notice. The name ZEHEN, its logo and the buddy mascot are not part of the licence (TRADEMARKS.md).
"""
import ast
import collections
import csv
import datetime
import ctypes
import difflib
import hashlib
import io
import atexit
import base64
import contextlib
import faulthandler
import functools
import gc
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
sys.coinit_flags = 0  # COM threads join the shared apartment (comtypes reads this when first imported): see uia_thread

os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")  # else camera open takes ~20 s on Windows
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")  # numpy reserved ~30 MB per CPU thread (364 MB on 12) for maths she never does
import cv2
import numpy as np
import pyautogui  # import before tk: it makes the process DPI-aware so tk and pyautogui agree on pixels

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
CLOSE_S = 5.0                      # the open panel (Home tab) folds back after this long unused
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
VERSION = "0.5.8"  # bump this and push: GitHub builds ZEHEN-Setup.exe, and installed copies update themselves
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
PILL_BG = "#07141b"  # the pill's own capsule: solid (so it catches your click), a shade off the see-through KEY
VIOLET, CARD, CARD_HI = "#9d7bff", "#06161d", "#0b2833"  # panel: the hologram's second colour, cards, a lit row
PINK = "#ff5fae"
# the panel and pill wear "midnight aurora": a soft indigo night (dark, never black), aurora teal into violet into
# pink, warm amber and mint for status. Calm to look at for hours, bright where it matters.
PAPER, INK, LINE_L, SLATE = "#1a1e2b", "#e9ecf5", "#343c52", "#9aa3b9"  # panel ground, text, lines, quiet text
L_CYAN, L_VIOLET, L_PINK = "#5eead4", "#a78bfa", "#f472b6"  # the aurora gradient
PILL_FACE = "#20253a"  # the pill's capsule
_LIGHT = {CYAN: L_CYAN, VIOLET: L_VIOLET, PINK: L_PINK, GREEN: "#4ade80", AMBER: "#fbbf24", "#ff7a8a": "#fb7185",
          DIM: "#7dd3fc", TEXT: INK, "#f2feff": INK, SUB: SLATE, HAIR: LINE_L, CARD: "#232839", CARD_HI: "#2c3248",
          CHIP: "#262c3f", BG: "#1d2232", TILE: "#262c3f", DARK: "#2a3044", PILL_BG: PILL_FACE, KEY: KEY,
          "#00b8d4": "#2dd4bf", **{c: c for c in (PAPER, INK, LINE_L, SLATE, PILL_FACE, "#ffffff")}}


@functools.lru_cache(maxsize=4096)
def light_ink(col):
    """A colour of the old neon HUD, as the panel draws it now: black plates become soft indigo cards, near-white
    text a gentle off-white, quiet greys slate, hairlines muted lines, neon the softer aurora tones."""
    if not isinstance(col, str) or len(col) != 7 or not col.startswith("#"):
        return col
    if col in _LIGHT:
        return _LIGHT[col]
    import colorsys
    r, g, b = (int(col[i:i + 2], 16) / 255 for i in (1, 3, 5))
    hue, lum, sat = colorsys.rgb_to_hls(r, g, b)
    chroma = max(r, g, b) - min(r, g, b)
    if lum < 0.22:
        hue, lum, sat = 0.63 * 0.7 + hue * 0.3, 0.15 + lum * 0.4, 0.24  # a plate: indigo night, lit by its old hue
    elif lum < 0.34 and sat < 0.7:
        return LINE_L
    elif lum > 0.8 and chroma < 0.16:
        return INK
    elif 0.5 <= lum <= 0.8 and chroma < 0.4:
        return SLATE
    else:
        lum, sat = max(0.62, min(lum, 0.74)), min(max(sat, 0.6), 0.85)  # neon, softened: bright but kind
    return "#%02x%02x%02x" % tuple(round(v * 255) for v in colorsys.hls_to_rgb(hue, lum, sat))


class ThemedCanvas(tk.Canvas):
    """The panel's canvas: every colour it is given goes through light_ink on the way in (one place, the whole panel)."""

    def _create(self, itemType, args, kw):
        tags = kw.get("tags") or ()
        if "raw" in (tags.split() if isinstance(tags, str) else tags):  # drawn in the light palette already
            return super()._create(itemType, args, kw)
        for k in ("fill", "outline", "activefill", "activeoutline", "disabledfill", "disabledoutline"):
            if isinstance(kw.get(k), str) and kw[k].startswith("#"):
                kw[k] = light_ink(kw[k])
        return super()._create(itemType, args, kw)
COLORS = {"cyan": CYAN, "dim": DIM, "green": GREEN, "amber": AMBER, "white": TEXT}


@functools.lru_cache(maxsize=4096)
def mix(a, b, f):
    """The colour f of the way from a to b ('#rrggbb'): gradients, for a canvas that has none."""
    f = min(1.0, max(0.0, f))
    ca, cb = (tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) for h in (a, b))
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * f) for x, y in zip(ca, cb))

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
    back = lambda pts: [(x / aspect, y) for x, y in pts]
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
    u32.WindowFromPoint.argtypes, u32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    u32.GetAncestor.argtypes, u32.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    u32.GetClipboardData.restype = u32.SetClipboardData.restype = wintypes.HANDLE
    u32.EmptyClipboard.restype = wintypes.BOOL
    k32.GlobalAlloc.argtypes, k32.GlobalAlloc.restype = [wintypes.UINT, ctypes.c_size_t], wintypes.HGLOBAL
    g32 = ctypes.WinDLL("gdi32")
    g32.CreatePolygonRgn.argtypes, g32.CreatePolygonRgn.restype = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int], wintypes.HANDLE
    u32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE, wintypes.BOOL]
    k32.GlobalLock.argtypes, k32.GlobalLock.restype = [wintypes.HGLOBAL], ctypes.c_void_p
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    k32.OpenProcess.argtypes, k32.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
    k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    k32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    k32.CloseHandle.argtypes, k32.CloseHandle.restype = [wintypes.HANDLE], wintypes.BOOL
    u32.IsWindow.argtypes, u32.IsWindow.restype = [wintypes.HWND], wintypes.BOOL
    u32.IsWindowVisible.argtypes, u32.IsWindowVisible.restype = [wintypes.HWND], wintypes.BOOL
    u32.IsIconic.argtypes, u32.IsIconic.restype = [wintypes.HWND], wintypes.BOOL
    u32.ShowWindow.argtypes, u32.ShowWindow.restype = [wintypes.HWND, ctypes.c_int], wintypes.BOOL
    u32.GetWindowLongW.argtypes, u32.GetWindowLongW.restype = [wintypes.HWND, ctypes.c_int], ctypes.c_long
    u32.SetWindowLongW.argtypes, u32.SetWindowLongW.restype = [wintypes.HWND, ctypes.c_int, ctypes.c_long], ctypes.c_long
    u32.SetWindowPos.argtypes, u32.SetWindowPos.restype = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT], wintypes.BOOL
    u32.SetLayeredWindowAttributes.argtypes, u32.SetLayeredWindowAttributes.restype = [
        wintypes.HWND, wintypes.COLORREF, ctypes.c_byte, wintypes.DWORD], wintypes.BOOL
    u32.GetLayeredWindowAttributes.argtypes, u32.GetLayeredWindowAttributes.restype = [
        wintypes.HWND, ctypes.POINTER(wintypes.COLORREF), ctypes.POINTER(ctypes.c_byte), ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL
    dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t), ("_pad", ctypes.c_ubyte * 8)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("ki", _KEYBDINPUT)]

    u32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _MINPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("mi", _MOUSEINPUT)]

    _send_mouse = ctypes.WINFUNCTYPE(wintypes.UINT, wintypes.UINT, ctypes.POINTER(_MINPUT), ctypes.c_int)(
        ("SendInput", ctypes.windll.user32))

    class SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [("ACLineStatus", wintypes.BYTE), ("BatteryFlag", wintypes.BYTE),
                    ("BatteryLifePercent", wintypes.BYTE), ("SystemStatusFlag", wintypes.BYTE),
                    ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                    ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                    ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                    ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
                    ("ullAvailExtendedVirtual", ctypes.c_uint64)]

    k32.GetSystemPowerStatus.argtypes = [ctypes.POINTER(SYSTEM_POWER_STATUS)]
    k32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MEMORYSTATUSEX)]


def pen(x, y, flags=0):
    """Real mouse input at screen pixel (x, y) through SendInput, the same events a physical mouse makes. Paint's
    pen loses many of pyautogui's cursor jumps (dashed and missing lines); it never loses these.
    flags: 0 to move, 0x0002 to press the left button there, 0x0004 to release it."""
    vx, vy = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)  # the virtual desktop: every monitor
    vw, vh = max(2, u32.GetSystemMetrics(78)), max(2, u32.GetSystemMetrics(79))
    inp = _MINPUT(0, _MOUSEINPUT(round((x - vx) * 65535 / (vw - 1)), round((y - vy) * 65535 / (vh - 1)), 0,
                                 0x0001 | 0x8000 | 0x4000 | flags, 0, 0))  # MOVE | ABSOLUTE | VIRTUALDESK
    _send_mouse(1, ctypes.byref(inp), ctypes.sizeof(_MINPUT))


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
    out, brain = [], web_pid()  # her own browser (Gemini / ChatGPT) is never one of your windows

    def check(h, _):
        if (u32.IsWindowVisible(h) and not u32.GetWindow(h, 4) and u32.GetWindowTextLengthW(h)  # 4 = GW_OWNER
                and not u32.GetWindowLongW(h, -20) & 0x80 and not (brain and window_pid(h) == brain)):  # TOOLWINDOW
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
    fg = u32.GetForegroundWindow()
    if fg != h:  # Windows refused: only the app you're using may hand over the front, so borrow its input queue
        me, them = k32.GetCurrentThreadId(), u32.GetWindowThreadProcessId(fg, None)
        if them and them != me and u32.AttachThreadInput(me, them, True):
            try:
                u32.BringWindowToTop(h)
                u32.SetForegroundWindow(h)
            finally:
                u32.AttachThreadInput(me, them, False)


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
# knowing when you've finished: Smart Turn v3.2 (BSD-2, 8 MB) hears it in how you speak, not only in the silence
# Silero VAD v6.3 (Nov 2026): same inputs, near-zero end-of-speech delay, fewer false "still talking" frames in noise
# (measured against v6 here: 12% vs 17-27% at our 0.25 threshold, and 64 ms vs 1.3 s to notice the end of a sentence
# over fan noise), so the 0.45 / 0.25 thresholds stay. Pinned to the release and checked by its SHA-256.
SILERO_URL = "https://github.com/snakers4/silero-vad/raw/v6.3/src/silero_vad/data/silero_vad_16k_op15.onnx"
SILERO_FILE = DATA / "silero_vad_v6.3_16k.onnx"
SILERO_SHA256 = "59892301a48e373121ff29ef512598b4e5ff7ebba1a461e05d490fb3c21b354b"


def fetch_silero(note=lambda s, frac=None: None):
    """The v6.3 model (1.3 MB), kept only if it is byte for byte the published release."""
    if SILERO_FILE.exists():
        return
    fetch(SILERO_URL, SILERO_FILE)
    if hashlib.sha256(SILERO_FILE.read_bytes()).hexdigest() != SILERO_SHA256:
        SILERO_FILE.unlink(missing_ok=True)
        raise RuntimeError("The speech detector download didn't match the release")


# openWakeWord (Apache 2.0): a small trained detector for "Hey Zehen". Its two shared feature models come from the
# official v0.5.1 release (checked by SHA-256); the "Hey Zehen" model itself is trained in Colab from synthetic voices
# (tools/train_hey_zehen.md) and lives in ~/.zehen. Without it, the Vosk + your-voice + Whisper checks wake her.
OWW_URL = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
OWW_FILES = {"melspectrogram.onnx": "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
             "embedding_model.onnx": "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f"}
WAKE_MODEL_FILE = DATA / "hey_zehen.onnx"


def fetch_oww():
    """openWakeWord's shared feature models (2.4 MB), each kept only if it is byte for byte the release."""
    for name, sha in OWW_FILES.items():
        dest = DATA / ("oww_" + name)
        if dest.exists():
            continue
        fetch(OWW_URL + name, dest)
        if hashlib.sha256(dest.read_bytes()).hexdigest() != sha:
            dest.unlink(missing_ok=True)
            raise RuntimeError("The wake word download didn't match the release")


class WakeNet:
    """openWakeWord's streaming detector on onnxruntime, without its package (which pulls in scikit-learn): every
    80 ms of 16 kHz audio becomes mel frames, the last 76 frames become one 96-number embedding, and the wake model
    scores the last 16 embeddings (~1.3 s). Same transform and warm-up as openWakeWord's own code."""
    CHUNK, CONTEXT = 1280, 480

    def __init__(self, model_path, threshold=0.5):
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.inter_op_num_threads = so.intra_op_num_threads = 1
        load = lambda p: ort.InferenceSession(str(p), so, providers=["CPUExecutionProvider"])
        self.mel, self.emb = load(DATA / "oww_melspectrogram.onnx"), load(DATA / "oww_embedding_model.onnx")
        self.net = load(model_path)
        self.inp, self.n = self.net.get_inputs()[0].name, int(self.net.get_inputs()[0].shape[1] or 16)
        self.threshold = threshold
        noise = np.random.default_rng(0).integers(-1000, 1000, 16000 * 4).astype(np.int16)
        mel = self._melspec(noise)  # like openWakeWord: the history starts as quiet noise, not silence
        self.noise_feats = np.array([self._embed(mel[i:i + 76]) for i in range(0, len(mel) - 75, 8)], np.float32)
        self.reset()

    def _melspec(self, x):
        return np.squeeze(self.mel.run(None, {"input": x.astype(np.float32)[None, :]})[0]) / 10 + 2

    def _embed(self, mel76):
        return self.emb.run(None, {"input_1": mel76.astype(np.float32)[None, :, :, None]})[0].reshape(-1)

    def reset(self):
        self.raw, self.pending = np.zeros(0, np.int16), np.zeros(0, np.int16)
        self.mels, self.feats, self.warm = np.ones((76, 32), np.float32), self.noise_feats.copy(), 5

    def feed(self, pcm):
        """Add int16 audio (bytes or array); the highest wake score among the 80 ms steps it completed."""
        pcm = np.frombuffer(pcm, np.int16) if isinstance(pcm, (bytes, bytearray)) else pcm
        self.pending, best = np.concatenate((self.pending, pcm)), 0.0
        while len(self.pending) >= self.CHUNK:
            chunk, self.pending = self.pending[:self.CHUNK], self.pending[self.CHUNK:]
            self.raw = np.concatenate((self.raw, chunk))[-(self.CHUNK + self.CONTEXT):]
            self.mels = np.vstack((self.mels, self._melspec(self.raw)))[-970:]
            self.feats = np.vstack((self.feats, self._embed(self.mels[-76:])))[-120:]
            score = float(self.net.run(None, {self.inp: self.feats[-self.n:][None]})[0].reshape(-1)[0])
            if self.warm:  # its first few scores come from the noise history: ignored, as openWakeWord does
                self.warm, score = self.warm - 1, 0.0
            best = max(best, score)
        return best


SMART_TURN_URL = "https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/main/smart-turn-v3.2-cpu.onnx"
SMART_TURN_FILE = DATA / "smart-turn-v3.2-cpu.onnx"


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
              "ok zane", "ok zen", "okay zane", "okay zen", "wake up", "hey wake up"]
# her name, written so the voice says it right (in Hindi script); the English spelling stays out of the source
HER_NAME = "नूर"
GREETINGS = ["Good {part}. " + HER_NAME + " online, running on electricity and mild sarcasm. Say Zehen, and I'll handle the rest.",
             "Good {part}. Systems nominal, ego slightly inflated. I'm " + HER_NAME + ". Say Zehen whenever you need me.",
             "Good {part}. I'm " + HER_NAME + ". I do the clicking, you take the credit. Just say Zehen.",
             "Good {part}. " + HER_NAME + " reporting for duty. No coffee break required. Say Zehen.",
             "Online and unreasonably cheerful. I'm " + HER_NAME + ". Say Zehen, and I'll make your computer behave.",
             "Good {part}. " + HER_NAME + " here. Fully charged, vaguely overqualified. Say Zehen."]
# She has one more name, for the people who know it. It is matched by its sound and said from its Hindi spelling.
SECRET_NAME = re.compile(r"\bn(?:oo|ou|u)r\b")
SECRET_REPLIES = ["Yes? नूर here. What can I do for you?",
                  "That's me, नूर. What do you need?",
                  "नूर, at your service. Go ahead."]
WAKE_SPELLINGS = ["zehen", "zen", "zane", "zayn", "zain", "zahen", "zahan", "sehen", "sehan",
                  "zayan", "sen", "zayed", "zhen", "zeen", "jehan", "jayen", "zehn",
                  "zehem", "zahem", "sehem", "zeham", "zaham"]
DEFAULT_WAKE = "Hey Zehen"
WAKE_GREET = {"hey", "hi", "ok", "okay"}
WAKE_CORE = []  # your own wake phrase from Settings without its greeting ("Hey Jarvis" -> ["jarvis"]); [] = "Zehen"


def wake_phrase(cfg):
    """What you say to wake her, written the way you typed it: your own phrase from Settings, else "Hey Zehen"."""
    return " ".join(str(cfg.get("wake_phrase") or "").split()) or DEFAULT_WAKE


def wake_core(phrase):
    """The words that make a wake phrase yours: "Hey Jarvis" -> ["jarvis"]. The greeting in front is optional to say."""
    toks = re.findall(r"[a-z']+", (phrase or "").lower())
    while len(toks) > 1 and toks[0] in WAKE_GREET:
        toks.pop(0)
    return toks


def check_wake_phrase(phrase):
    """None when it can work as a wake phrase, else what to change, in words for the Settings box."""
    p = " ".join((phrase or "").split())
    if not re.fullmatch(r"[A-Za-z' ]{3,40}", p):
        return "Use English letters only, for example: Hey Jarvis."
    if not 1 <= len(p.split()) <= 4:
        return "Keep it to one to four words."
    core = wake_core(p)
    if len("".join(core)) < 4 or core[0] in WAKE_GREET or core[0] in DANGLING_WORDS:
        return "Pick something longer and rarer, like Hey Nova or Okay Jarvis: everyday words would wake her by accident."
    return None


def set_wake(phrase):
    """Every wake check (yours, Vosk's, and the clean-up of what Whisper heard) follows this phrase from now on."""
    core = wake_core(phrase)
    WAKE_CORE[:] = [] if core == ["zehen"] else core


def wake_vosk_words(cfg):
    """Vosk's wake grammar. "Zehen" isn't an English word, so it is the sounds Vosk hears for it; a phrase of real
    English words is itself (a made-up word Vosk doesn't know is left to your three recorded samples)."""
    core = wake_core(wake_phrase(cfg))
    if core == ["zehen"]:
        return cfg.get("wake", WAKE_WORDS)
    forms = [" ".join(core)]
    for k, w in enumerate(core):  # "skydive" isn't in Vosk's words but "sky dive" is: Vosk drops the splits it can't
        if len(w) >= 5:          # say and keeps the real ones, and every later check compares letters without spaces
            forms += [" ".join(core[:k] + [w[:i], w[i:]] + core[k + 1:]) for i in range(2, len(w) - 1)]
    return [f for c in forms for f in (c, *(f"{g} {c}" for g in ("hey", "ok", "okay")))]


def say_wake(text, cfg):
    """Her lines say "Zehen"; with your own phrase they say yours."""
    return text.replace("Zehen", wake_phrase(cfg))


WAKE_STABLE = 2  # Silero VAD gates non-speech, so 2 frames (~0.2 s) is crisp without dropping short wakes
WAKE_LIKE = {"hey", "ok", "okay", "zain", "zayn", "zane", "zen", "the", "then", "this", "he", "him",
             "head", "hen", "sane", "said", "saint", "zayed", "a", "is", "seen", "jane", "shane", "sehen",
             "zehem", "sehem", "wake"}
# Also how free hearing writes the start of "Hey Zehen" ("he's that", "they had", "se han"), but just as much "He's
# going home": a wake through one of these counts only if Whisper then hears the wake word too (tested on 3 voices)
WAKE_MAYBE = {"hes", "they", "se", "san", "han"}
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
ASK_SYSTEM = """You are नूर, the voice assistant inside ZEHEN that runs this Windows PC for its owner, and you also just talk with them.
Your name is नूर: when you say it, always write it exactly as नूर (the voice reads it right). The app is called ZEHEN.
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
{"send": ""} sends what was typed: presses the app's own Send button (any chat or mail app), else Enter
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
{"draw": "<drawing script>"} draws a picture or diagram: in the Excalidraw tab if one is in front, else in Paint (it
opens Paint itself). The script is one shape per line, numbers on a 1600 x 900 canvas (x right, y down):
circle cx cy r | ellipse cx cy rx ry | line x1 y1 x2 y2 | arrow x1 y1 x2 y2 | rect x y w h | poly x1 y1 x2 y2 ...
(open path) | polygon x1 y1 x2 y2 ... (closed) | text x y words (centred). Draw it like a picture-book illustration:
15 to 40 shapes with real details (a house: walls, roof, door and knob, windows with panes, chimney, path), using the
whole canvas, but a simple shape that was asked for ("a perfect circle") is just that shape. "Paint" or "painting":
just draw (it opens Paint itself, no open_app or click needed). Only for Excalidraw, a whiteboard, a diagram or "draw
what we talk about": open_url https://excalidraw.com, wait 3, then draw.
{"click_text": "<words you can see on screen>"} clicks those words wherever they are, even in pictures or apps with no
accessible names.  {"read_screen": ""} returns the visible text of the window in front.
You may be given the user's screen: the front window, any selected text, the visible text, and sometimes a picture.
Use it to answer "what is this", "summarise this", "explain this error", "reply to this". To rewrite, fix or translate
selected text, put the new text in a type action: typing replaces the selection.
To work inside an app: open_app, wait, ui_map (or ui_list), click_id/fill_id/fill_form, press enter.
Set "done": false when you must read an output (powershell, ui_list, ui_map) or see a page that is still loading
before the next step. Keep going until every part of the request is finished; "done": true only when it all is.
At most 5 actions per step.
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


ACTIONS = {"open_app", "focus_window", "open_url", "search_web", "type", "send", "press", "window", "volume", "media",
           "powershell", "wait", "ui_list", "ui_map", "click", "click_id", "fill_id", "fill_form", "extract",
           "workflow", "scroll", "mouse", "zoom", "open_folder", "tab", "switch", "play",
           "focus_input", "dictate", "system_info", "clipboard", "empty_recycle_bin", "timer", "network", "open_download",
           "click_text", "read_screen", "move", "draw", "look", "autoscroll"}
_scroll_stop = None  # set while "keep scrolling" runs: setting it stops the scroll


def auto_scroll(direction):
    """'keep scrolling': one notch every half second, a pace you can read along with, until "stop" (or 3 minutes).
    'off' stops it. Returns what happened."""
    global _scroll_stop
    was, _scroll_stop = _scroll_stop, None
    if was:
        was.set()
    if direction not in ("down", "up"):
        return "stopped scrolling" if was else "not scrolling"
    ev = _scroll_stop = threading.Event()

    def run():
        end = time.monotonic() + 180
        while not ev.wait(0.5) and time.monotonic() < end:
            pyautogui.scroll((1 if direction == "up" else -1) * (120 if sys.platform == "win32" else 1))
    threading.Thread(target=run, daemon=True, name="autoscroll").start()
    return "scrolling " + direction
FOLDERS = {"desktop": "shell:Desktop", "downloads": "shell:Downloads", "documents": "shell:Personal",
           "pictures": "shell:My Pictures", "music": "shell:My Music", "videos": "shell:My Video"}
WORKFLOWS_FILE = DATA / "workflows.json"
MAX_STEPS = 8
_local, _local_lock, _tts, _local_used = None, threading.Lock(), None, 0.0
_stt_lock, _tts_lock = threading.Lock(), threading.Lock()
_espeak_lock = threading.Lock()  # espeak-ng (words to sounds) isn't thread-safe: one sentence at a time, whoever asks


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
                del brain  # its cycles are collected on the Tk thread (HUD.tick)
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


def _whisper_class(note):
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
    return WhisperModel


def fetch_whisper(name, note=lambda s, frac=None: None, label="hearing"):
    """A Whisper model's four files into ~/.zehen/whisper-<name>, each one whole or not at all. Returns its folder."""
    folder = DATA / ("whisper-" + name)
    folder.mkdir(parents=True, exist_ok=True)
    for f in WHISPER_FILES:
        if not (folder / f).exists():
            fetch(WHISPER_URL % name + f, folder / f, progress=lambda d, n: note(
                f"Downloading {label} {d / 1e6:.0f}/{n / 1e6:.0f} MB", d / n if n else None))
    return folder


def stt_engine(cfg, note=lambda s, frac=None: None):
    """Whisper through faster-whisper, int8 on the CPU: about 0.5 s for a spoken command, 145 MB, downloaded once.
    It copes with accents, spells names properly and is told your app and window names, so "Jupyter" stays Jupyter."""
    global _stt, _stt_used
    with _stt_lock:
        _stt_used = time.monotonic()
        if _stt is None:
            WhisperModel = _whisper_class(note)
            folder = fetch_whisper(cfg.get("stt_model", "base.en"), note)  # tiny.en is quicker, small is multilingual
            _stt = WhisperModel(str(folder), device="cpu", compute_type="int8", cpu_threads=min(4, os.cpu_count() or 2))
        return _stt


# Hindi and Hinglish: the quick English ear (base.en) hears them as nonsense, and says so through its own confidence.
# Measured on this pipeline: English, even with an Indian accent, scores above -0.31; Hindi scores below -0.48. Only
# then does the multilingual "small" model (480 MB, ~1.5 s on a laptop CPU) hear it again, so English stays at 0.5 s.
STT_HINDI = "small"
HINDI_DOUBT = -0.42  # below it, not sure it was English: the multilingual model decides and hears it again
_stt_hi, _stt_hi_used, _stt_hi_lock, _stt_hi_fetching = None, 0.0, threading.Lock(), False


def hindi_ready():
    return all((DATA / ("whisper-" + STT_HINDI) / f).exists() for f in WHISPER_FILES)


def fetch_hindi_ear(note=lambda s, frac=None: None):
    """Download the Hindi ear once, in the background, after the app has started (never in the installer)."""
    global _stt_hi_fetching
    if hindi_ready() or _stt_hi_fetching:
        return
    _stt_hi_fetching = True
    try:
        fetch_whisper(STT_HINDI, note, "Hindi hearing")
        note("")
    except Exception:
        pass  # offline or no space: English hearing still works, she tries again next start
    finally:
        _stt_hi_fetching = False


def stt_hindi(note=lambda s, frac=None: None):
    global _stt_hi, _stt_hi_used
    with _stt_hi_lock:
        _stt_hi_used = time.monotonic()
        if _stt_hi is None:
            _stt_hi = _whisper_class(note)(str(DATA / ("whisper-" + STT_HINDI)), device="cpu", compute_type="int8",
                                           cpu_threads=min(4, os.cpu_count() or 2))
        return _stt_hi


def sane_transcript(text, hints=(), other=""):
    """False for what Whisper writes when there is nothing to hear: its hints read back, one phrase on repeat, or a
    long sentence where the other ear heard a word or two."""
    words = re.findall(r"[a-z0-9'\u0900-\u097f]+", text.lower())  # Devanagari counts as words too
    if not words:
        return False
    if len(words) >= 6 and len(set(words)) / len(words) < 0.5:
        return False
    hint_words = {w for h in hints for w in re.findall(r"[a-z0-9']+", h.lower())}
    if len(words) >= 3 and sum(w in hint_words for w in words) / len(words) > 0.6:
        return False
    heard_other = set(re.findall(r"[a-z0-9']+", (other or "").lower()))
    if other and all(w in hint_words for w in words) and not heard_other & set(words):
        return False  # only app names from its hints ("PowerShell Prompt") while the other ear heard "the house"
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
    """Streaming frame-by-frame Silero VAD (512 samples / 32 ms at 16 kHz): v6.3 from ~/.zehen when it is there,
    else v6 as bundled with faster-whisper, else a plain loudness gate."""

    def __init__(self):
        self._model, self._v63 = None, None
        try:
            if SILERO_FILE.exists():
                import onnxruntime as ort
                so = ort.SessionOptions()
                so.inter_op_num_threads = so.intra_op_num_threads = 1
                self._v63 = ort.InferenceSession(str(SILERO_FILE), so, providers=["CPUExecutionProvider"])
        except Exception:
            self._v63 = None
        if self._v63 is None:
            try:
                from faster_whisper.vad import get_vad_model
                self._model = get_vad_model()
            except Exception:
                self._model = None
        self.reset()

    def reset(self):
        self.h = np.zeros((1, 1, 128), dtype=np.float32)
        self.c = np.zeros((1, 1, 128), dtype=np.float32)
        self.state = np.zeros((2, 1, 128), dtype=np.float32)
        self.ctx = np.zeros(64, dtype=np.float32)

    def prob(self, frame_f32):
        x = np.asarray(frame_f32, dtype=np.float32).reshape(-1)
        if not len(x):
            return 0.0
        if self._model is None and self._v63 is None:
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
        if self._v63 is not None:
            out, self.state = self._v63.run(None, {"input": inp, "state": self.state, "sr": np.array(16000, np.int64)})
            self.ctx = x[-64:].copy()
            return float(out.flat[0])
        out, self.h, self.c = self._model.session.run(None, {"input": inp, "h": self.h, "c": self.c})
        self.ctx = x[-64:].copy()
        return float(out.flat[0])


_turn = None  # (onnx session, feature extractor) once loaded; False when this PC can't run it


def end_of_turn(pcm, load=False):
    """Have you finished speaking? Smart Turn v3.2 listens to the last 8 s of your turn (16 kHz int16) and hears
    "open the..." as unfinished and "open Spotify." as done, so she answers after 0.2 s of quiet instead of 0.7 s,
    yet waits while you think mid-sentence. True / False, or None when the model isn't here (silence decides then).
    The model is fetched only when load=True (in the background, never in the middle of your sentence)."""
    global _turn
    if _turn is None:
        if not SMART_TURN_FILE.exists() and not load:
            return None
        try:
            import onnxruntime as ort
            from faster_whisper.feature_extractor import FeatureExtractor
            if not SMART_TURN_FILE.exists():
                fetch(SMART_TURN_URL, SMART_TURN_FILE)
            so = ort.SessionOptions()
            so.inter_op_num_threads, so.intra_op_num_threads = 1, 2
            _turn = (ort.InferenceSession(str(SMART_TURN_FILE), so, providers=["CPUExecutionProvider"]),
                     FeatureExtractor(feature_size=80))
        except Exception:
            _turn = False
    if not _turn or not pcm:
        return None
    x = np.frombuffer(pcm, np.int16)[-128000:].astype(np.float32) / 32768
    x = np.pad(x, (128000 - len(x), 0))  # the model wants exactly 8 s, your words at the end
    x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)  # what Whisper's extractor does with do_normalize
    feats = _turn[1](x, padding=0)[None].astype(np.float32)  # 1 x 80 mel x 800 frames
    return float(_turn[0].run(None, {"input_features": feats})[0].flat[0]) > 0.5


class EchoCanceller:
    """WebRTC's echo canceller (AEC3, through the livekit package): what she plays is subtracted from what the mic
    hears, so her own voice doesn't wake or interrupt her and you can simply talk over her. Both sides run as
    16 kHz int16 in 10 ms frames; the mic side comes back the same length, at most 10 ms late."""

    def __init__(self):
        from livekit import rtc  # 26 MB; without it she still hears you, only talking over her needs "Zehen"
        self.rtc, self.delay_ms = rtc, 80
        self.apm = rtc.AudioProcessingModule(echo_cancellation=True)
        self.far, self.near, self.out = bytearray(), bytearray(), bytearray()
        self.lock = threading.Lock()  # the speaker and the mic call in from their own audio threads

    def played(self, f32, rate):
        """The speaker side: every block she is about to play (float32 at the voice's own rate)."""
        pcm = (np.clip(np.asarray(f32, np.float32), -1, 1) * 32767).astype(np.int16).tobytes()
        pcm = resample_pcm16(pcm, rate, 16000)
        with self.lock:
            self.far.extend(pcm)
            while len(self.far) >= 320:
                frame = self.rtc.AudioFrame(bytes(self.far[:320]), 16000, 1, 160)
                del self.far[:320]
                self.apm.process_reverse_stream(frame)

    def reset_far(self):
        """Drop any sub-10 ms speaker tail when playback ends so stale samples don't bleed into the next utterance."""
        with self.lock:
            self.far.clear()

    def clean(self, pcm):
        """The mic side: the same bytes with her voice taken out."""
        with self.lock:
            self.near.extend(pcm)
            while len(self.near) >= 320:
                frame = self.rtc.AudioFrame(bytes(self.near[:320]), 16000, 1, 160)
                del self.near[:320]
                self.apm.set_stream_delay_ms(self.delay_ms)
                self.apm.process_stream(frame)
                self.out.extend(bytes(frame.data))
            n = len(pcm)
            got = bytes(self.out[:n])
            del self.out[:n]
        return bytes(n - len(got)) + got  # only the very first block is short: pad it with silence


def strip_wake_prefix(text):
    """Remove leading wake-word forms ('Hey Zehen,', 'Zehenclick', 'the hen', 'He's a hen', etc.). Returns (cleaned, matched_wake)."""
    s = (text or "").strip()
    if not s:
        return "", False
    if WAKE_CORE:
        return _strip_custom_wake(s)
    if m_dev := WAKE_DEVANAGARI.match(unicodedata.normalize("NFC", s)):  # the Hindi ear writes "हे ज़ेहन, ..."
        return unicodedata.normalize("NFC", s)[m_dev.end():].strip(), True
    matched = False
    # Fused forms like "Zehenclick" or "Hey Zehenopen"
    m_fused = re.match(r"^(?:(?:hey|ok|okay)[\s,]+)?(?:zehen|zehn|zahen|zahan|sehen|sehan|zehem|zahem|sehem|zeham|zaham)"
                       r"([a-z]{2,}.*)$", s, flags=re.I)
    if m_fused:
        return m_fused.group(1).lstrip(" ,.:!-"), True
    # Multi-word Whisper homophones for "Hey Zehen" / "Zehen"
    m_hom = re.match(r"^(?:(?:hey|hi|ok|okay)[\s,]+)?(?:he's\s+a\s+hen|he\s+is\s+a\s+hen|is\s+a\s+hen|his\s+hen|the\s+hen|the\s+him|a\s+hen|as\s+a\s+(?:hen|hand|head))(?:[\s,.:!-]+(.*))?$",
                     s, flags=re.I)
    if m_hom:
        return (m_hom.group(1) or "").strip(), True
    # Optional greeting or conjunction word before wake word (e.g. "Hey Zehen", "and Zehen.")
    greetings = {"hey", "hi", "he", "ok", "okay", "and", "so", "uh", "um", "oh", "well"}  # Whisper: "He Zehen, ..."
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
    # "Wake up" wakes her too: "Wake up, open Notepad", "Hey Zehen, wake up.", "Hey wake up"
    if m_wu := re.match(r"^(?:(?:hey|hi|ok|okay)[\s,]+)?wake\s+up\b[\s,.:;!?-]*(?:and\s+|then\s+)?(.*)$", s, flags=re.I):
        return m_wu.group(1).strip(), True
    return s.strip(), matched


WAKE_DEVANAGARI = re.compile(unicodedata.normalize("NFC", r"(?:(?:हे|है|हेय|ओके)[\s,]*)?(?:ज़ेहेन|ज़ेहन|जेहेन|जेहन|ज़हन|जहन|ज़ेन|जेन|ज़ैन|जैन|सेहन|ज़ेहेंन)[\s,।.!-]*"))


def _strip_custom_wake(s):
    """Your own wake phrase off the front of what was heard: "Hey, Jarvis. Open Notepad" -> ("Open Notepad", True).
    Said twice ("Skydive, hey Skydive") both come off: what's left is the request, or nothing (just woken)."""
    matched = False
    for _ in range(3):
        rest, hit = _strip_custom_once(s)
        if not hit:
            break
        s, matched = rest, True
    return s, matched


def _strip_custom_once(s):
    """One wake phrase off the front. Whisper spells a name its own way ("Jarvis" / "Jervis", "Nova," / "No va"), so
    it is matched by sound-alike letters."""
    toks = s.split()
    norm = [re.sub(r"[^a-z0-9']", "", t.lower()) for t in toks]
    target, n0 = "".join(WAKE_CORE), len(WAKE_CORE)
    best = (0.0, 0, 0)
    greet = bool(norm) and norm[0] in WAKE_GREET | {"and", "so", "uh", "um", "oh", "well"}
    for i in (0, 1):  # after a word Whisper made of "hey" ("Space Skydive"), only a near-exact name counts
        for n in {n0, n0 + 1, max(1, n0 - 1)}:
            cand = "".join(norm[i:i + n])
            if cand:
                r = difflib.SequenceMatcher(None, cand, target).ratio()
                if i == 1 and not greet and (r < 0.9 or len(norm[0]) > 6):
                    continue
                if (r, -n) > (best[0], -best[2]):
                    best = (r, i, n)
    if best[0] >= 0.75:
        return " ".join(toks[best[1] + best[2]:]).lstrip(" ,.:;!?-").strip(), True
    return s, False


def is_hallucination(text, speech_s=1.0):
    """True when Whisper emitted a known phantom silence phrase instead of real user speech."""
    norm = " ".join(re.sub(r"[^\w\s']", " ", (text or "").lower()).split())
    if not norm:
        return True
    if any(h in norm for h in HALLUCINATIONS):
        return True
    if speech_s < 0.45 and norm in {"thank you", "thanks", "you", "bye", "mbc", "peace"}:
        return True
    parts = [" ".join(re.sub(r"[^\w\s']", " ", c.lower()).split()) for c in re.split(r"[.?!,;।]+", text or "")]
    parts = [c for c in parts if len(c.split()) >= 4]  # "make it bigger, make it bigger" is still you
    if any(len(re.findall(rf"(?<!\w){re.escape(c)}(?!\w)", norm)) >= 2 for c in parts):  # "I'm not going to be. I'm not going to be.": a loop
        return True
    return False


PROMPT_ECHO = {"zehen", "zehem", "claude", "antigravity", "voice", "commands", "for", "a", "pc", "assistant", "hey",
               "hi", "ok", "okay"}


def is_prompt_echo(text, vosk_text=""):
    """True when Whisper just read its own spelling prompt back ("Zehen, Claude, Antigravity.") instead of you: fed a
    short "Hey Zehen" and silence, it finishes the prompt. Real only if Vosk also heard Claude or Antigravity."""
    cleaned = strip_wake_prefix(text or "")[0]
    w = re.findall(r"[a-z]+", (cleaned or text or "").lower())
    if not w or not set(w) <= PROMPT_ECHO or not any(x in w for x in ("claude", "antigravity", "commands", "assistant")):
        return False
    vw = set(re.findall(r"[a-z]+", (vosk_text or "").lower()))
    return not vw & {"claude", "claud", "cloud", "clawd", "antigravity", "anti", "gravity"}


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
    """What was said, from 16 kHz int16 audio. Segments Whisper itself doubts are dropped. With "language": "auto"
    (the default) English is heard by the quick English model, and Hindi or Hinglish it can't make sense of is heard
    again by the multilingual one, in Devanagari; "en" never does that, "hi" always uses the multilingual model."""
    pcm = normalize_pcm(pcm)
    x = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
    if len(x) < 3200:
        return ""
    names = ", ".join(h for h in list(hints)[:14] if h)[:240]
    prompt = "Zehen, Claude, Antigravity, voice commands for a PC assistant. " + names
    lang = cfg.get("language", "auto")
    opts = dict(beam_size=2, temperature=0, without_timestamps=True, vad_filter=False, condition_on_previous_text=False)
    join = lambda segs: " ".join(g.text.strip() for g in segs if g.no_speech_prob < 0.65 and g.avg_logprob > -1.35).strip()
    if lang == "hi" and hindi_ready():
        return join(stt_hindi().transcribe(x, language="hi", initial_prompt="ज़ेहेन, यूट्यूब खोलो। " + names, **opts)[0])
    segs = list(stt_engine(cfg).transcribe(x, language="en", initial_prompt=prompt, **opts)[0])
    worst = min((g.avg_logprob for g in segs), default=0.0)
    if lang != "auto" or worst >= HINDI_DOUBT or not hindi_ready():
        return join(segs)
    hm = stt_hindi()  # the multilingual model decides English or Hindi first: unclear English stays English
    d = dict(hm.detect_language(audio=x)[2])
    hindi = d.get("hi", 0) + d.get("ur", 0)
    pick = "hi" if hindi > d.get("en", 0) and hindi >= 0.5 else "en"  # noise is "a little Hindi": stays English
    hsegs = list(hm.transcribe(x, language=pick, initial_prompt=prompt if pick == "en" else "ज़ेहेन, यूट्यूब खोलो। " + names,
                               **opts)[0])
    if pick == "hi" and min((g.avg_logprob for g in hsegs), default=-9) < -0.9:
        return join(segs)  # made-up Hindi from a mumble or noise: not something you said
    return join(hsegs) or join(segs)


_tts_used = _stt_used = 0.0


def trim_memory():
    """Hand idle pages back to Windows so Task Manager shows what ZEHEN really needs right now."""
    if sys.platform == "win32":
        k = ctypes.windll.kernel32
        k.SetProcessWorkingSetSize(k.GetCurrentProcess(), ctypes.c_size_t(-1), ctypes.c_size_t(-1))


def memory_keeper():
    """Runs for the life of the app: her voice and ear (about 300 MB between them) are dropped after two idle minutes
    and reload in 1 to 2 s, which is hidden behind you speaking; after a quiet minute the working set is trimmed."""
    global _tts, _stt, _stt_hi
    while True:
        time.sleep(20)
        now = time.monotonic()
        if _tts is not None and now - _tts_used > 900 and _tts_lock.acquire(blocking=False):
            try:
                _tts = None
            finally:
                _tts_lock.release()
        if _stt is not None and now - _stt_used > 900 and _stt_lock.acquire(blocking=False):
            try:
                _stt = None
            finally:
                _stt_lock.release()
        if _stt_hi is not None and now - _stt_hi_used > 900 and _stt_hi_lock.acquire(blocking=False):
            try:
                _stt_hi = None
            finally:
                _stt_hi_lock.release()
        if now - max(_tts_used, _stt_used, _stt_hi_used, _local_used) > 60:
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
            tts = Kokoro(str(DATA / KOKORO_FILES[0]), str(DATA / KOKORO_FILES[1]))
            tts_phonemes(tts, "Hello, ज़ेहेन.")  # both languages' espeak set up now, once, not halfway through a reply
            _tts = tts
        return _tts


NAMES = {"zehen": "ज़ेहेन"}  # an English voice reads "Zehen" as "zee-hen": say it from its Hindi spelling instead


def tts_phonemes(tts, text):
    """Phonemes for the voice: Devanagari runs (and our names, swapped to Devanagari) are read as Hindi, the rest
    as English, so a Hindi name comes out the way it is said at home, not spelled out in English sounds."""
    for en, hi in NAMES.items():
        text = re.sub(rf"\b{en}\b", hi, text, flags=re.I)
    with _espeak_lock:  # a reply you talked over can still be finishing its sentence on another thread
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


NOT_CHAT = re.compile(r"whisper|embed|tts|guard|moderation|audio|image|dall-?e|transcri|rerank|clip|playai|orpheus|"
                      r"imagen|veo|aqa|lyria|search-preview|realtime|computer-use|babbage|davinci|-instruct\b", re.I)


def list_models(url, key):
    """The chat models a service offers this key, read live from its /models list (every OpenAI-compatible service
    has one: Groq, Gemini, OpenRouter, NVIDIA, OpenAI, Ollama on this PC). [] when it can't be reached."""
    req = urllib.request.Request(url.rstrip("/") + "/models", headers={"Authorization": "Bearer " + key,
                                                                       "User-Agent": "ZEHEN"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.load(r).get("data", [])
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, AttributeError):
        return []
    ids = {str(m.get("id", "")).removeprefix("models/") for m in data if isinstance(m, dict)}
    ids = sorted(i for i in ids if i and not NOT_CHAT.search(i))
    free = [i for i in ids if i.endswith(":free")]
    return free if len(ids) > 40 and free else ids  # OpenRouter lists hundreds: the free ones are the point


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


_ACT_RX = re.compile(r"(?i)(" + "|".join(a.replace("_", r"[_ ]?") for a in sorted(ACTIONS, key=len, reverse=True))
                     + r")\b[\s:=,`*-]*(.*)$")


def parse_plan_lines(text):
    """The plan as lines, the way Claude and Antigravity write it in brain mode (it survives being read by OCR):
    SAY: <a short line>  /  DO: <action> <value>  (one per line)  /  DONE: yes|no. OCR slips are forgiven:
    "D0:" for "DO:", "open app" for "open_app", stray quotes and backticks."""
    say = " ".join(m.strip() for m in re.findall(r"(?mi)^\W*SAY\s*[:\-]\s*(.+)$", text))
    acts = []
    for line in re.findall(r"(?mi)^\W*D[O0]\s*[:\-]\s*(.+)$", text):
        if m := _ACT_RX.match(line.strip().strip("`*")):
            acts.append({m[1].lower().replace(" ", "_") if m[1].lower().replace(" ", "_") in ACTIONS else
                         next(a for a in ACTIONS if a.replace("_", "") == m[1].lower().replace(" ", "").replace("_", "")):
                         m[2].strip().strip("`'\"").strip()})
    done = not re.search(r"(?mi)^\W*DONE\s*[:\-]\s*(?:no|false|not yet|n)\b", text)
    return say.strip("`'\" ")[:200], acts[:5], done


def parse_plan(text):
    """Model reply -> (say, actions, done). Only known actions with plain string values survive. Small models
    wrap JSON in <think> tags or write {"open_app", "x"} for {"open_app": "x"}: both are repaired, and raw model
    text is never shown or spoken."""
    text = re.sub(r"<think>.*?(?:</think>|$)", "", text, flags=re.S).strip()
    if re.search(r"(?i)\b(?:SAY|D[O0])\s*:", text) and "{" not in text[:20]:  # Antigravity's reply arrives as one line
        text = re.sub(r"\s+(?=(?:SAY|D[O0]|DONE)\s*:)", "\n", text)
    if re.search(r"(?mi)^\W*(?:SAY|D[O0]|DONE)\s*[:\-]", text):
        return parse_plan_lines(text)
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
SEARCH_SITES = {"youtube": "https://www.youtube.com/results?search_query=", "amazon": "https://www.amazon.com/s?k=",
                "flipkart": "https://www.flipkart.com/search?q=", "github": "https://github.com/search?q=",
                "wikipedia": "https://en.wikipedia.org/wiki/Special:Search?search=", "reddit": "https://www.reddit.com/search/?q=",
                "google maps": "https://www.google.com/maps/search/", "maps": "https://www.google.com/maps/search/",
                "google images": "https://www.google.com/search?tbm=isch&q=", "spotify": "https://open.spotify.com/search/",
                "stack overflow": "https://stackoverflow.com/search?q=", "linkedin": "https://www.linkedin.com/search/results/all/?keywords=",
                "twitter": "https://x.com/search?q=", "pinterest": "https://www.pinterest.com/search/pins/?q=",
                "netflix": "https://www.netflix.com/search?q=", "google drive": "https://drive.google.com/drive/search?q="}
_SITE = "|".join(sorted(map(re.escape, SEARCH_SITES), key=len, reverse=True))
_FIND = r"(?:search|find|look up|look for|look|show me|show|find me|search up|get me)"
SITE_SEARCH = [  # (pattern, site group, topic group)
    (re.compile(rf"{_FIND}(?: for| up)? (.+?) (?:on|in|at|from|using|over)(?: the)? ({_SITE})(?: website| site| app)?"), 2, 1),
    (re.compile(rf"{_FIND}(?: up)?(?: me)?(?: for)?(?: on| in| at| into)?(?: the)? ({_SITE})(?: website| site| app)?"
                rf"(?: and| then)?(?: (?:search|find|look up|look for))?(?: for| about| on| regarding| of)? (.+)"), 1, 2),
    (re.compile(rf"(?:on|in|at)(?: the)? ({_SITE})(?: and)?(?: {_FIND})?(?: for| about| on| regarding| of)? (.+)"), 1, 2),
    (re.compile(rf"(?:the )?({_SITE}) (?:search|find|look up)(?: for| about)? (.+)"), 1, 2),
    (re.compile(rf"(?:open|go to|launch|start|visit|go on|pull up|bring up)(?: the)? ({_SITE})(?: website| site| app)?"
                rf"(?:(?: and| then| and then)? {_FIND}(?: me)?(?: for| about| on| regarding)?| (?:for|about|regarding)) (.+)"), 1, 2)]


def _topic(s):
    """'about how jarvis works' -> 'how jarvis works': what to search for, without the words around it."""
    s = re.sub(r"^(?:(?:about|for|regarding|some|me|videos?|songs?|clips?|results?|products?|articles?|posts?)\s+)+", "", s)
    return re.sub(r"\s+(?:videos?|please|for me)$", "", s).strip()


def site_search(t, apps):
    """'search on the youtube about how jarvis works', 'search youtube for cats', 'open amazon and search for shoes',
    'find lofi music on spotify' -> (what to show, [actions]); None when no site is being searched."""
    for rx, gs, gt in SITE_SEARCH:
        if (m := rx.fullmatch(t)) and (q := _topic(m[gt])) and not re.fullmatch(
                r"(?:the )?(?:tab|window|app|page|home ?page|website|site|home)s?", q):  # "show me the youtube tab"
            site = m[gs]
            if site == "spotify" and any(fold(a[0]) == "spotify" for a in apps):  # the app, not the web player
                return f"Searching Spotify for {q}", [{"open_url": "spotify:search:" + urllib.parse.quote(q)}]
            name = {"youtube": "YouTube", "github": "GitHub", "linkedin": "LinkedIn"}.get(site, site.title())
            return f"Searching {name} for {q}", [{"open_url": SEARCH_SITES[site] + urllib.parse.quote(q)}]
    return None


SETTINGS_PAGES = {"wifi": "network-wifi", "wi fi": "network-wifi", "wireless": "network-wifi", "network": "network",
                  "internet": "network", "bluetooth": "bluetooth", "display": "display", "screen": "display",
                  "brightness": "display", "sound": "sound", "audio": "sound", "volume": "sound", "battery": "batterysaver",
                  "power": "powersleep", "sleep": "powersleep", "update": "windowsupdate", "updates": "windowsupdate",
                  "windows update": "windowsupdate", "apps": "appsfeatures", "default apps": "defaultapps",
                  "storage": "storagesense", "notification": "notifications", "notifications": "notifications",
                  "wallpaper": "personalization-background", "background": "personalization-background",
                  "personalization": "personalization", "theme": "themes", "themes": "themes", "colors": "colors",
                  "dark mode": "colors", "night light": "nightlight", "mouse": "mousetouchpad", "touchpad": "devices-touchpad",
                  "keyboard": "typing", "typing": "typing", "printer": "printers", "printers": "printers", "privacy": "privacy",
                  "camera": "privacy-webcam", "webcam": "privacy-webcam", "microphone": "privacy-microphone",
                  "mic": "privacy-microphone", "date and time": "dateandtime", "date": "dateandtime", "time": "dateandtime",
                  "language": "regionlanguage", "account": "yourinfo", "accounts": "yourinfo", "vpn": "network-vpn",
                  "hotspot": "network-mobilehotspot", "mobile hotspot": "network-mobilehotspot",
                  "airplane mode": "network-airplanemode", "focus": "quiethours", "do not disturb": "quiethours",
                  "taskbar": "taskbar", "lock screen": "lockscreen", "fonts": "fonts", "accessibility": "easeofaccess",
                  "clipboard": "clipboard", "multitasking": "multitasking", "about": "about", "system": "system",
                  "gaming": "gaming", "game mode": "gaming-gamemode", "startup": "startupapps", "startup apps": "startupapps",
                  "recovery": "recovery", "activation": "activation", "troubleshoot": "troubleshoot",
                  "security": "windowsdefender", "windows security": "windowsdefender", "projector": "project",
                  "second screen": "project", "remote desktop": "remotedesktop", "proxy": "network-proxy",
                  "ethernet": "network-ethernet", "location": "privacy-location", "nearby sharing": "crossdevice"}

# kind -> (Office app, COM program, what makes a blank one, Google "new" link, Google home, the word for it)
OFFICE = {"sheet": ("Excel", "Excel.Application", "$a.UserControl = $true; $null = $a.Workbooks.Add(); $a.WindowState = -4137",
                    "https://docs.google.com/spreadsheets/create", "https://docs.google.com/spreadsheets/", "spreadsheet"),
          "doc": ("Word", "Word.Application", "$null = $a.Documents.Add(); $a.WindowState = 1",
                  "https://docs.google.com/document/create", "https://docs.google.com/document/", "document"),
          "slides": ("PowerPoint", "PowerPoint.Application",
                     "$p = $a.Presentations.Add(); $null = $p.Slides.Add(1, 1); $a.WindowState = 3",
                     "https://docs.google.com/presentation/create", "https://docs.google.com/presentation/", "presentation")}
OFFICE_RX = re.compile(r"(?:(open|create|make|start|launch|get|give me|i want|i need|bring up|pull up)(?: up)?(?: me)? )?"
                       r"(?:a |an |the |my |one )?((?:brand new|new|blank|empty|fresh|clean)(?: (?:new|blank|empty))? )?"
                       r"(google |microsoft |ms )?(excel|spreadsheet|sheets?|workbook|word|document|docs?|power ?point|"
                       r"presentation|slides?|slide deck|deck|ppt)(?: (sheet|spreadsheet|file|workbook|document|doc|"
                       r"presentation|deck|slides?))?(?: file)?")


def office_command(t, apps):
    """'open excel', 'open the spreadsheet', 'open a blank spreadsheet', 'create a new word document',
    'new google doc', 'make a presentation': Office when it is installed (a blank one made through its own COM,
    so it is ready to type in), else Google Sheets / Docs / Slides in the browser."""
    m = OFFICE_RX.fullmatch(t)
    if not m or not (m[1] or m[2] or m[3]):
        return None  # a stray "deck" or "word" is not a command
    word = m[4].replace(" ", "")
    kind = ("sheet" if word in ("excel", "spreadsheet", "sheet", "sheets", "workbook") else
            "doc" if word in ("word", "document", "doc", "docs") else "slides")
    app, prog, add, new_url, home_url, what = OFFICE[kind]
    blank = bool(m[2]) or m[1] in ("create", "make", "give me", "i want", "i need")
    web = (m[3] or "").strip() == "google" or word in ("docs", "sheets") or not any(fold(a[0]) == fold(app) for a in apps)
    if web:
        return (f"Opening a blank Google {what}", [{"open_url": new_url}]) if blank else \
            (f"Opening Google {what}s", [{"open_url": home_url}])
    if not blank:
        return "Opening " + app, [{"open_app": app}]
    return f"Opening a blank {what} in {app}", [{"powershell": (
        f"$a = try {{ [Runtime.InteropServices.Marshal]::GetActiveObject('{prog}') }} catch {{ New-Object -ComObject {prog} }}; "
        f"$a.Visible = $true; {add}; 'opened a blank {what}'")}, {"switch": app}]


def _quick_one(t, text, apps):
    """One everyday command, already lower-cased and cleaned: (what to show, [actions]) or None."""
    if t in QUICK_KEYS:
        return t.capitalize(), [{"press": QUICK_KEYS[t]}]
    if t in QUICK_WORDS:
        return "Media: " + t, [{"media": QUICK_WORDS[t]}]
    if m := re.fullmatch(r"(?:keep|continue|go on|carry on|start|auto)(?: on)? scroll(?:ing)?(?: (down|up))?(?: slowly)?|"
                         r"auto ?scroll(?: (down|up))?", t):  # "keep scrolling": hands-free, till you say stop
        d = m[1] or m[2] or "down"
        return f"Scrolling {d} till you say stop", [{"autoscroll": d}]
    if re.fullmatch(r"(?:stop|skip|end|no more|enough|pause|quit)(?: the)? (?:scroll|scrolling|auto ?scroll)(?: now)?", t):
        return "Stopped scrolling", [{"autoscroll": "off"}]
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
    if SEND_ONLY.fullmatch(t):  # "send it": the message already in the box
        return "Sending", [{"send": ""}]
    if (m := re.fullmatch(r"(?:type|write|dictate) (.+)", text.strip(" .,!?"), re.I)) and not re.match(
            r"(?:a|an|the|my|me|to|about|something|some|note|email|letter|message|story|poem)\b|.*\b(?:in|on|into|using) \w+$",
            m[1], re.I):  # "type hello" is quick; "write a note in notepad" needs the AI
        words, send = split_send(m[1])
        return ("Typing and sending", [{"type": words}, {"send": ""}]) if send else ("Typing", [{"type": words}])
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
    if got := site_search(t, apps):  # before the plain search: "search on youtube about X" is a YouTube search
        return got
    if m := re.fullmatch(r"(?:what is |what's |whats |how is |how's |hows |tell me |show me |check |get )?(?:the )?"
                         r"(?:today's |todays |current )?weather(?: like| forecast| report| update)?(?: (?:for|in|at) (.+?))?"
                         r"(?: (today|now|right now|tomorrow|this week))?", t):
        q = "weather" + (" in " + m[1] if m[1] else "") + (" " + m[2] if m[2] in ("tomorrow", "this week") else "")
        return "Checking the weather", [{"search_web": q}]
    if m := re.fullmatch(r"(?:search google for|search for|google search|look up|search|google) (.+?)"
                         r"(?: on google| in google| on the internet| on internet| on the web| online)?", t):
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
    if re.fullmatch(r"(?:please |can you |now )?skip(?: the| this| that)? (?:ad|ads|advert|advertisement)s?", t):
        return "Skipping the ad", [{"click": "Skip"}]  # YouTube's "Skip" / "Skip Ad" button
    if m := re.fullmatch(r"(?:play|open|watch|click|start)(?: on)?(?: the)? (first|second|third|fourth|fifth|top|1st|2nd|3rd|4th|5th|\d)"
                         r"(?: video| one| result| link| song)?", t):
        return "Playing video " + m[1], [{"play": m[1]}]
    if m := re.fullmatch(r"(?:play|watch|open)(?: the)?(?: video| song)? (.+?) (?:on youtube|video|video on youtube)", t):
        return "Playing " + m[1], [{"open_url": YT_SEARCH + urllib.parse.quote(m[1])}, {"wait": "4.5"}, {"play": "1"}]
    if m := re.fullmatch(r"(?:click|select|focus|go to|open|use|put the cursor in)(?: on| in)?(?: the)? "
                         r"(search|type|text|message|chat|address|url|comment|input|reply|prompt)(?: bar| box| field| area| input)?", t):
        return "Text box", [{"focus_input": m[1]}]
    if re.fullmatch(r"(?:start )?(?:dictate|dictation|dictation mode|typing mode|start typing|type for me|take dictation)", t):
        return "Ready to type", [{"dictate": "on"}]
    if (m := re.fullmatch(r"(?:play|watch) (.+)", t)) and not re.search(r" on (?!youtube)\w+$", t):
        return "Playing " + m[1], [{"play": m[1]}]  # on the page, else found on YouTube
    if m := re.fullmatch(r"(?:switch|go|jump|change|move) (?:back )?to (?:the )?tab (\d)", t):
        return "Tab " + m[1], [{"press": "ctrl+" + m[1]}]
    if m := re.fullmatch(r"(?:(?:switch|go|jump|change|move)(?: back)? to|(?:open|show(?: me)?|select|find|focus))(?: the| my)? (.+?) tab", t):
        return "Switching to the " + m[1] + " tab", [{"tab": m[1]}]
    if m := re.fullmatch(r"(?:switch|jump|change|move|alt tab)(?: back)? to (?:the )?(.+?)(?: window| app)?", t):
        return "Switching to " + m[1], [{"switch": m[1]}]
    if m := re.fullmatch(r"(?:open|show|go to)(?: me)?(?: my| the)? (desktop|downloads|documents|pictures|music|videos)(?: folder)?", t):
        return "Opening " + m[1], [{"open_folder": m[1]}]
    if got := office_command(t, apps):
        return got
    if (m := re.fullmatch(r"(?:open |show |go to |launch |take me to |show me |change )?(?:the |my )?(?:windows )?(.+?) "
                          r"(?:settings?|options|preferences)(?: page)?", t)) and m[1] in SETTINGS_PAGES:
        return f"Opening {m[1]} settings", [{"open_url": "ms-settings:" + SETTINGS_PAGES[m[1]]}]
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


SEND_ONLY = re.compile(r"(?:(?:now|ok|okay|and|then|please)\s+)*(?:send|submit|hit send|click send|press send)"
                       r"(?: it| this| that| the message| now| it now)?")
_SEND_TAIL = re.compile(r"(?:\s*[,.;]\s*(?:(?:and|then)\s+)?|\s+(?:and|then|and then)\s+)(?:send|submit|hit send|click send|press send|press enter|hit enter)"
                        r"(?: it| this| that| the message| now| it now)?[\s.!]*$", re.I)


def split_send(words):
    """'hi how are you and send it' -> ('hi how are you', True): what to type, and whether to send it after."""
    m = _SEND_TAIL.search(words)
    return (words[:m.start()].strip(" ,"), True) if m and words[:m.start()].strip(" ,") else (words, False)


SEND_BUTTON = re.compile(r"(?:send|send message|send now|send reply|submit|post|reply|tweet)(?:\s*[\u202a(].*)?", re.I)


def send_now():
    """Send what's in the box, in whatever app is in front: its own Send button (pressed through accessibility, no
    pointer), else Enter. Never "Send document" or "Send media": only a button that is plainly Send."""
    btns = [c for k, n, c in ui_controls() if k == "button" and SEND_BUTTON.fullmatch(n.strip())]
    if btns:
        c = btns[-1]  # the last one on the page: the composer's, under the conversation
        agent_at(c, "Sending")
        if not ui_press(c):
            c.Click()
        return "sent"
    pyautogui.press("enter")
    return "sent (Enter)"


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
    if got and got[1] and (next(iter(got[1][0])) in ("type", "search_web") or got[0].startswith("Searching")):
        return got  # "type cats and dogs", "search youtube for salt and pepper": the "and" belongs to what you said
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
    seer = VISION_MODELS.get(provider_of(key, cfg.get("llm", {})))
    if seer and seer != model and _has_image(messages):  # a screenshot: the model that can see it reads it
        try:
            req = urllib.request.Request(url.rstrip("/") + "/chat/completions", json.dumps(
                {"model": seer, "temperature": 0.1, "max_tokens": 1200, "reasoning_effort": "none",
                 "messages": messages}).encode(),
                {"Content-Type": "application/json", "Authorization": "Bearer " + key, "User-Agent": "ZEHEN"})
            with urllib.request.urlopen(req, timeout=30) as r:
                text = re.sub(r"<think>.*?</think>", "", json.load(r)["choices"][0]["message"].get("content") or "",
                              flags=re.S).strip()
            if text:
                return text
        except Exception:
            pass  # busy (a free minute holds about 8 screenshots), or retired: the words still go to the main model
        messages = _text_only(messages)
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
        except Exception:  # no offline brain either (missing, or it failed to load or crashed): say what went wrong
            raise cloud_error  # with the key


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


_UIA = threading.local()
_MTA = []  # the cookie that keeps the shared COM apartment alive for as long as ZEHEN runs


def com_start():
    """Once: the shared apartment pinned for ZEHEN's life, and comtypes imported in a thread of its own inside it.
    comtypes sets COM up in whichever thread first imports it, and Tk's thread already has the other kind."""
    if _MTA or sys.platform != "win32":
        return

    def go():
        cookie = ctypes.c_void_p()
        if ctypes.windll.ole32.CoIncrementMTAUsage(ctypes.byref(cookie)) == 0:
            _MTA.append(cookie)
        with contextlib.suppress(Exception):
            import comtypes  # noqa: F401
        _clicks_clear()  # imports UI Automation: here, inside the shared apartment
    t = threading.Thread(target=go, name="com")
    t.start()
    t.join()


def uia_thread():
    """COM for UI Automation in this thread. Every thread joins the one shared, multithreaded apartment (what
    Microsoft says UI Automation clients should use), and it is kept alive for good: Windows tears a single-threaded
    apartment down when its thread ends, and the UI Automation objects made in a finished hand-off thread went dead
    with it ("object disconnected", 0x80010108); the next touch broke memory: the random 'alloc: invalid block'
    crash. A `with` block, like the library's own."""
    if not getattr(_UIA, "on", False):
        com_start()
        import comtypes
        import uiautomation
        uiautomation.Logger.SetLogFile(str(DATA / "uia.log"))  # not "@AutomationLog.txt" in whatever folder ZEHEN runs in
        try:
            comtypes.CoInitializeEx()  # the shared apartment (sys.coinit_flags)
        except OSError:
            pass  # already on in this thread: Tk's own thread keeps the single-threaded one it made
        _UIA.on = True
    return contextlib.nullcontext()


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
        with uia_thread():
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
        with uia_thread():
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


BROWSERS = {"msedge.exe", "chrome.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "arc.exe"}


def site_word(url):
    """The name a site's tabs carry in their titles: 'https://www.youtube.com/...' -> 'youtube',
    'en.wikipedia.org' -> 'wikipedia'. ponytail: a site whose tab titles don't say its name gets a new tab."""
    parts = urllib.parse.urlparse(url).netloc.lower().split(":")[0].split(".")
    parts = [x for x in parts if x not in ("www", "m", "com", "org", "net", "co", "gov", "edu", "ac", "in", "uk", "io")]
    return parts[-1] if parts else ""


def select_tab(c):
    """Bring a browser tab to the front through UI Automation (no pointer); a click if that's refused."""
    try:
        c.GetSelectionItemPattern().Select()
        return
    except Exception:
        pass
    if not ui_press(c):
        c.Click()


def go_url(url, load=True):
    """Open a page in the browser you use, in the tab already on that site if there is one: no second YouTube tab
    for every request. load=False only switches to it (a video there keeps playing). Else a new tab."""
    import uiautomation as auto
    word = site_word(url)
    for h, title in list_windows() if word else []:
        if process_exe(h) not in BROWSERS:
            continue
        uia_thread()
        tab = next((c for t, c in ui_tabs(auto.ControlFromHandle(h)) if re.search(rf"\b{word}\b", fold(t))), None)
        if tab is None:
            continue
        focus_window(h)
        select_tab(tab)
        trace("tab reused:", word, "| load:", load)
        if not load:
            return "reused"
        for _ in range(10):  # typing goes to the window in front: make sure it's this one
            if u32.GetForegroundWindow() == h:
                break
            time.sleep(0.05)
        else:
            break  # Windows wouldn't hand it over: a new tab rather than typing into the wrong window
        old = clipboard_text()
        set_clipboard_text(url)
        pyautogui.hotkey("ctrl", "l")
        time.sleep(0.12)
        pyautogui.hotkey("ctrl", "v")
        pyautogui.press("enter")
        time.sleep(0.2)
        set_clipboard_text(old or "")
        return "reused"
    trace("new tab:", url[:60])
    webbrowser.open(url)
    return "new"


def switch_tab(query, top=None):
    tabs = ui_tabs(top)
    i = best_match(query, [n for n, _ in tabs])
    if i is None:
        seen = ", ".join(n[:25] for n, _ in tabs[:4])
        return f"no tab like '{query}'." + (f" I can see: {seen}" if seen else " I don't see any tabs here.")
    select_tab(tabs[i][1])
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
        with uia_thread():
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
        with uia_thread():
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


@functools.lru_cache(maxsize=2048)
def round_pts(x0, y0, x1, y1, r):
    """A rounded rectangle's outline with truly circular corners, as polygon points (tk has no rounded shapes)."""
    r = max(0.0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for k in range(9):
            a = math.radians(a0 + k * 11.25)
            pts += (cx + r * math.cos(a), cy + r * math.sin(a))
    return tuple(pts)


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
_agent_box = []  # and where the buddy is drawn (its own window, its things about it): ignored when she checks a fill
SCREEN_ASK = re.compile(r"\b(?:screen|this|that|these|those|here|selected|selection|highlighted|page|window|article|"
                        r"email|mail|message|chat|error|code|document|pdf|says?|read|summari[sz]e|explain|translate|"
                        r"rewrite|reply|respond|answer|look|see|showing|what am i|extract|scrape|pull|table|csv|excel|"
                        r"spreadsheet|prices?|invoice|emails?|links?|form|fill|button|icon)\b")
READ_ALOUD = {"read this", "read it", "read that", "read this out", "read it out", "read that out", "read the screen",
              "read my screen", "read it to me", "read this to me", "read the selection", "read selected text"}


def front_window_rect(h=None):
    """(left, top, right, bottom) of the window in front (or of window h), clamped to the main screen; the whole
    screen otherwise."""
    sw, sh = pyautogui.size()
    if sys.platform == "win32":
        h = h or u32.GetForegroundWindow()
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if h and pid.value == os.getpid():  # her own panel is in front: you mean your window behind it
            h = next((w for w, _ in list_windows()), None)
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
        uia_thread()
        c = auto.GetFocusedControl()
        p = c.GetTextPattern() if c else None
        if p:
            return "".join(r.GetText(-1) for r in p.GetSelection()).strip()[:4000]
    except Exception:
        pass
    return ""


VISION_MODELS = {"Groq": "qwen/qwen3.8-27b"}  # the service's own picture model, when its main one can't see


def vision_ok(cfg):
    """True when the saved key's service can look at pictures: Gemini and OpenAI, and Groq through its picture model."""
    ep = llm_endpoint(cfg)
    if not ep or not cfg.get("vision", True):
        return False
    who = provider_of(ep[2], cfg.get("llm", {}))
    return cfg.get("llm", {}).get("vision", who in ("Gemini", "OpenAI") or who in VISION_MODELS)


def _has_image(messages):
    return any(isinstance(m.get("content"), list) and any(p.get("type") == "image_url" for p in m["content"])
               for m in messages)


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
YT_SEARCH = SEARCH_SITES["youtube"]


def video_links(top=None):
    """Videos on the page in front, in reading order: YouTube and most video sites name a video's link with its title and
    length ("... 7 minutes, 6 seconds"). Ads are skipped."""
    import uiautomation as auto
    found, t0 = [], time.monotonic()
    try:
        with uia_thread():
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


def video_title(name):
    """How a video link is said: 'close call (freestyle) by JANI 135K views 5 days ago 4 minutes...' -> its title."""
    return re.split(r" by | \d[\d,.]*\s*[KMB]? views\b| \d+ (?:second|minute|hour)", name)[0].strip(" -|")[:80]


NUM_WORDS = {"one": 1, "won": 1, "two": 2, "to": 2, "too": 2, "three": 3, "tree": 3, "four": 4, "for": 4, "five": 5}


def video_pick(said, names):
    """Which of the offered videos you meant: "2", "the second one", "number three", or words from its title."""
    words = re.findall(r"[a-z0-9]+", fold(said))
    if len(words) <= 4:  # a short answer is a number; a long one is a title ("one for kids" isn't "1")
        for w in words:
            n = int(w) if w.isdigit() else ORDINALS.get(w) or NUM_WORDS.get(w)
            if n and 1 <= n <= len(names):
                return n - 1
    return best_match(said, [video_title(n) for n in names], need=0.5)


def choice_question(names):
    """Read out the videos she found and ask which one."""
    said = " ".join(f"{w}: {video_title(n)}." for w, n in zip(("One", "Two", "Three"), names))
    return f"I found these. {said} Which one?"


def play_video(query, top=None):
    """"1" (the first), "3", or words from a title. Words that match nothing on the page search YouTube in the
    YouTube tab you have, and offer the top three ("choose:..."); you pick by number or name."""
    q = query.strip().lower()
    vids = video_links(top)
    trace("play", repr(query[:40]), "| videos on the page:", len(vids), "| page:", window_text(u32.GetForegroundWindow())[:40])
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
    before = window_text(u32.GetForegroundWindow())
    go_url(YT_SEARCH + urllib.parse.quote(query))  # not on this page: search YouTube, in the same tab
    t0 = time.monotonic()
    while time.monotonic() - t0 < 14:
        time.sleep(1.0)
        if window_text(u32.GetForegroundWindow()) == before and time.monotonic() - t0 < 4:
            continue  # still the old page: its videos aren't the results
        if vids := video_links():
            if len(vids) == 1:
                agent_at(vids[0][1], "Playing", icon="play")
                vids[0][1].Click()
                return "playing " + video_title(vids[0][0])
            return "choose:" + "|".join(n for n, _ in vids[:3])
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


# --- Your AI apps: big jobs go to the Claude or Antigravity app you already use, on the plan you already pay for ---

AI_APPS = {  # exe: how her windows are found (Antigravity titles its window after the chat, so titles won't do)
    "claude": {"name": "Claude", "exe": "claude.exe", "for": "writing & thinking", "get": "https://claude.com/download",
               "tint": "#ff9e6b",
               "new": "claude://claude.ai/new?surface=chat&source=desktop_action"},  # the app's own "New Chat" link
    "antigravity": {"name": "Antigravity", "exe": "antigravity.exe", "for": "coding", "tint": "#7aa7ff",
                    "get": "https://antigravity.google/download"},
}
AI_ROUTES = (("hybrid", "Hybrid"), ("claude", "Claude"), ("antigravity", "Antigravity"), ("chatgpt", "ChatGPT"),
             ("gemini", "Gemini"), ("zehen", "ZEHEN only"))


# --- AI in your browser: ChatGPT and Gemini in ZEHEN's own Chrome/Edge window, on your own (free) sign-in ---
# She starts the browser with its own profile (~/.zehen/browser, so you sign in once and stay signed in) and drives it
# through the browser's built-in DevTools port on 127.0.0.1: no extension, nothing to install, and she reads the
# answer from the page itself, exactly, instead of from a picture of it.

WEB_AI = {  # reply: one finished answer each; text: its words inside it; signin: the button a signed-out page shows
    "chatgpt": {"name": "ChatGPT", "url": "https://chatgpt.com/", "host": "chatgpt.com", "tint": "#74d6b0",
                "reply": "[data-message-author-role=assistant], [data-message-role=assistant]",
                "text": ".markdown, [data-assistant-markdown-root]",
                "signin": r"^(?:log ?in|sign up(?: for free)?)$"},
    "gemini": {"name": "Gemini", "url": "https://gemini.google.com/app", "host": "gemini.google.com", "tint": "#8ab4ff",
               "reply": "model-response", "text": "message-content", "signin": r"^sign in$"},
}
BRAIN_NAMES = {**{k: a["name"] for k, a in AI_APPS.items()}, **{k: s["name"] for k, s in WEB_AI.items()}}
BROWSER_DIR = DATA / "browser"
WEB_TABS = {}  # site -> the tab (DevTools target id) her chat is in
_web_lock = threading.Lock()  # one message at a time into her browser
_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 127.0.0.1 never goes through a proxy
# The page side, sent with every call (a page that navigated has forgotten it). It finds the chat box, Send and Stop by
# what they are (the lowest text box; the buttons labelled send/stop next to it), not by ids that change every month.
WEB_JS = r"""var __z = (() => {
  const vis = e => !!(e && e.isConnected && e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden');
  const label = e => [e.getAttribute('aria-label'), e.getAttribute('title'), e.getAttribute('data-testid'),
                      typeof e.className === 'string' ? e.className : ''].join(' ');
  const flat = s => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const box = () => {
    const c = [...document.querySelectorAll('textarea, [contenteditable="true"]')].filter(e => vis(e) && !e.disabled
      && !e.readOnly && !/clipboard/.test(e.className) && !e.closest('[aria-hidden="true"]'));
    c.sort((a, b) => a.getBoundingClientRect().bottom - b.getBoundingClientRect().bottom);
    return c.pop() || null;
  };
  const boxText = b => (b ? (b.tagName === 'TEXTAREA' ? b.value : b.innerText) : '') || '';
  const near = (re, b) => {  // the button labelled re that sits next to the chat box
    if (!b) return null;
    const r = b.getBoundingClientRect();
    const d = e => { const q = e.getBoundingClientRect();
      return Math.hypot(Math.max(0, q.left - r.right, r.left - q.right), Math.max(0, q.top - r.bottom, r.top - q.bottom)); };
    const all = [...document.querySelectorAll('button, [role="button"]')].filter(e => vis(e) && re.test(label(e)) && d(e) < 240);
    all.sort((x, y) => d(x) - d(y));
    return all[0] || null;
  };
  const SEND = /\bsend\b|submit/i, STOP = /\bstop\b/i;
  const off = e => e.disabled || e.getAttribute('aria-disabled') === 'true';
  const selectBox = b => { b.focus(); if (b.tagName === 'TEXTAREA') { b.select(); return; }
    const s = getSelection(), r = document.createRange(); r.selectNodeContents(b); s.removeAllRanges(); s.addRange(r); };
  const paste = (b, dt) => b.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
  const after = probe => {  // no reply element known: the words after your message, up to the chat box
    const p = flat(probe).slice(0, 40), root = document.querySelector('main') || document.body;
    if (!p) return '';
    let mine = null;
    for (const e of root.querySelectorAll('*'))
      if (!e.matches('textarea, [contenteditable="true"], form, form *') && flat(e.textContent).includes(p)) mine = e;
    if (!mine) return '';
    while (mine.parentElement && mine.parentElement !== root && flat(mine.parentElement.textContent).length < p.length + 2000
           && flat(probe).includes(flat(mine.parentElement.textContent).slice(0, 200))) mine = mine.parentElement;
    // the whole of your message, never part way: Gemini shows it twice ("You said ..." and again), and the second
    // copy once came back as Gemini's answer
    mine = mine.closest('user-query, [data-message-author-role="user"], [data-message-role="user"]') || mine;
    const rg = document.createRange(); rg.setStartAfter(mine); rg.setEnd(root, root.childNodes.length);
    const tmp = document.createElement('div'); tmp.style.cssText = 'position:fixed;left:-99999px;top:0;width:800px';
    tmp.appendChild(rg.cloneContents());
    tmp.querySelectorAll('button,[role="button"],svg,form,textarea,[contenteditable],nav,[aria-hidden="true"],.sr-only,script,style')
       .forEach(x => x.remove());
    document.body.appendChild(tmp); const t = tmp.innerText; tmp.remove();
    return t.split('\n').filter(l => !/can make mistakes|you agree to our|privacy policy/i.test(l)).join('\n');
  };
  const seen = e => {  // the words a reader sees: no hidden labels ("Opens in a new window"), buttons or citations
    const tmp = document.createElement('div'); tmp.style.cssText = 'position:fixed;left:-99999px;top:0;width:800px';
    tmp.appendChild(e.cloneNode(true));
    tmp.querySelectorAll('button,[role="button"],svg,[aria-hidden="true"],.sr-only,.cdk-visually-hidden,' +
      '[class*="visually-hidden"],script,style,sup,source-footnote,sources-carousel-inline').forEach(x => x.remove());
    document.body.appendChild(tmp); const t = tmp.innerText; tmp.remove(); return t; };
  const at = e => { if (!e || off(e)) return null; const q = e.getBoundingClientRect();
    return {x: q.left + q.width / 2, y: q.top + q.height / 2}; };
  return {
    status(signin) { const b = box(), re = new RegExp(signin, 'i');
      const guest = [...document.querySelectorAll('button, a')].some(e => vis(e) && re.test(flat(e.innerText || e.getAttribute('aria-label'))));
      return {box: !!b, guest, busy: !!near(STOP, b), url: location.href}; },
    put(text) { const b = box(); if (!b) return '';
      selectBox(b);
      if (b.tagName === 'TEXTAREA') {
        Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(b, text);
        b.dispatchEvent(new Event('input', {bubbles: true}));
      } else { const dt = new DataTransfer(); dt.setData('text/plain', text); paste(b, dt); }
      return boxText(box()); },
    select() { const b = box(); if (b) selectBox(b); return !!b; },
    boxText() { return boxText(box()); },
    image(b64) { const b = box(); if (!b) return false;
      const bin = atob(b64), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
      const dt = new DataTransfer(); dt.items.add(new File([u], 'screen.png', {type: 'image/png'}));
      b.focus(); paste(b, dt); return true; },
    sendAt() { return at(near(SEND, box())); },  // clicked by the browser itself: some sites ignore a script's click
    stopAt() { return at(near(STOP, box())); },
    click(which) { const e = near(which === 'stop' ? STOP : SEND, box()); if (!e || off(e)) return false; e.click(); return true; },
    focus() { const b = box(); if (!b) return false; b.focus();
      if (b.tagName !== 'TEXTAREA') { const s = getSelection(); s.selectAllChildren(b); s.collapseToEnd(); }
      return true; },
    read(sel, textSel, before, probe) {
      const rs = [...document.querySelectorAll(sel)].filter(e => !(e.parentElement && e.parentElement.closest(sel)));
      let text = '';
      if (rs.length > before) { const r = rs[rs.length - 1], t = textSel ? [...r.querySelectorAll(textSel)] : [];
        text = t.length ? t.map(seen).join('\n') : seen(r); }
      else if (probe) text = after(probe);
      const last = rs[rs.length - 1];
      return {n: rs.length, text, busy: !!near(STOP, box()),
              complete: !!(rs.length > before && last.hasAttribute('data-message-complete'))}; }
  };
})();
"""
# status-only words a reply shows before the answer: not the answer yet
WEB_WAIT = re.compile(r"(?:(?:chatgpt|gemini) said:?\s*)?(?:thinking|searching(?: the web)?|reasoning|analy[sz]ing|"
                      r"working|show thinking|just a sec(?:ond)?|one moment)?[\s.…]*", re.I)


# --- Mail, meetings, WhatsApp and reminders: each opens the real app or site already filled in (a link, so no
# hunting for buttons), and nothing goes out until you say yes.
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_AMOUNT = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10, "fifteen": 15,
           "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45, "half an": 0.5, "half a": 0.5}
_SPAN = r"(\d+|an?|one|two|three|four|five|ten|fifteen|twenty|thirty|forty(?: five)?|half an?) (minutes?|mins?|hours?|hrs?)"


def _minutes(n, unit):
    return (_AMOUNT[n] if n in _AMOUNT else int(n)) * (60 if unit.startswith("h") else 1)


def parse_when(s, now=None):
    """When something is, in plain words: 'tomorrow at 4 pm for 30 minutes' -> (start datetime or None, minutes or
    None, the words left over). 'at 4' means 4 pm; a time already gone today means tomorrow."""
    import datetime as dt
    now = now or dt.datetime.now()
    s = " " + re.sub(r"(\d)\s*([ap])\.?\s*m\b\.?", r"\1 \2m", s.lower()) + " "  # "4 p.m." / "4pm" -> "4 pm"
    start, day, hm, dur, said_day = None, None, None, None, False

    def cut(m):
        nonlocal s
        s = s[:m.start()] + " " + s[m.end():]
    if m := re.search(rf"\bfor {_SPAN}\b", s):
        dur = _minutes(m[1], m[2])
        cut(m)
    if m := re.search(rf"\b(?:in|after) {_SPAN}\b", s):  # "in 10 minutes": from now, to the minute
        start = now + dt.timedelta(minutes=_minutes(m[1], m[2]))
        cut(m)
        return start, dur, " ".join(s.split())
    if m := re.search(r"\b(day after tomorrow|today|tonight|tomorrow)\b", s):
        day = now.date() + dt.timedelta(days={"today": 0, "tonight": 0, "tomorrow": 1}.get(m[1], 2))
        hm = (20, 0) if m[1] == "tonight" else None
        said_day = True
        cut(m)
    elif m := re.search(rf"\b(?:on |this |next |coming )?({'|'.join(WEEKDAYS)})\b", s):
        ahead = (WEEKDAYS.index(m[1]) - now.weekday()) % 7 or 7
        day, said_day = now.date() + dt.timedelta(days=ahead), True
        cut(m)
    elif m := (re.search(rf"\b(?:on )?(?:the )?(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({'|'.join(MONTHS)})\b", s)
               or re.search(rf"\b(?:on )?({'|'.join(MONTHS)}) (?:the )?(\d{{1,2}})(?:st|nd|rd|th)?\b", s)):
        d, mo = (m[1], m[2]) if m[1].isdigit() else (m[2], m[1])
        with contextlib.suppress(ValueError):
            day = dt.date(now.year, MONTHS.index(mo) + 1, int(d))
            day = day if day >= now.date() else day.replace(year=now.year + 1)
            said_day = True
        cut(m)
    if m := re.search(r"\b(?:at |by |around )?(\d{1,2})(?:[:.](\d{2}))? ?(am|pm)\b", s):
        h = int(m[1]) % 12 + (12 if m[3] == "pm" else 0)
        hm = (h, int(m[2] or 0))
        cut(m)
    elif m := re.search(r"\bat (\d{1,2})(?:[:.](\d{2}))?\b(?! ?(?:minutes?|mins?|hours?|%))", s):
        h = int(m[1])
        hm = (h + 12 if 1 <= h <= 7 else h, int(m[2] or 0))  # "at 4": afternoon, as people mean it
        cut(m)
    elif m := re.search(r"\b(?:at |in the |this )?(noon|midday|midnight|morning|afternoon|evening)\b", s):
        hm = {"noon": (12, 0), "midday": (12, 0), "midnight": (0, 0), "morning": (9, 0), "afternoon": (15, 0),
              "evening": (18, 0)}[m[1]]
        cut(m)
    if day is None and hm is None:
        return None, dur, " ".join(s.split())
    start = dt.datetime.combine(day or now.date(), dt.time(*(hm or (10, 0))))
    if start <= now and not said_day:
        start += dt.timedelta(days=1)
    return start, dur, " ".join(s.split())


def spoken_email(s):
    """'rahul dot sharma at gmail dot com' -> 'rahul.sharma@gmail.com'; None if it isn't an address."""
    s = re.sub(r"\s+dot\s+", ".", re.sub(r"\s+at(?: the rate)?\s+", "@", " " + (s or "").lower().strip() + " "))
    s = s.replace(" ", "").strip(".,")
    return s if re.fullmatch(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", s) else None


def phone_digits(s, country="91"):
    """A phone number for WhatsApp links: digits with the country code ('98765 43210' -> '919876543210')."""
    d = re.sub(r"\D", "", s or "")
    d = country + d if len(d) == 10 else d
    return d if 11 <= len(d) <= 15 else None


def contact_key(name):
    """How a contact is filed: 'My Mom' -> 'mom'."""
    return " ".join(re.sub(r"^(?:my|the|to)\s+", "", (name or "").lower().strip(" .,'\"")).split())


_THEN = r"(?:,?\s+(?:saying|that says|that|about|to say|and say|and tell (?:him|her|them)|telling (?:him|her|them)|with the message)\s+|\s*:\s*)"
_MAIL = r"(?:e-?mail|mail)"
_WA = r"(?:the )?what'?s ?app"  # "call mom on the whatsapp"
COMMS = [  # (kind, pattern): matched whole, on what you said (wake words already off)
    ("save", rf"(?:save |remember |add |note )?(?:that )?(?P<who>[\w ]{{1,30}}?)(?:'s| s|s)\s+{_MAIL}(?: address| id)?\s+(?:is\s+)?(?P<v>.+)"),
    ("save", rf"(?:save |remember |add |note )?(?:that )?(?P<who>[\w ]{{1,30}}?)(?:'s| s|s)\s+(?:phone |mobile |{_WA} |contact )?(?:number|no)\s+(?:is\s+)?(?P<v>[\d\s()+-]{{7,}})"),
    ("remind", r"(?:please |can you )?(?:remind me|set (?:a |an )?(?:reminder|alarm)(?: for me)?|add a reminder)\b(?P<rest>.*)"),
    ("reminders", r"(?:what are |show |list |read |tell me )?(?:my |all )?reminders(?: (?:for )?today)?|what (?:reminders )?do i have"),
    ("unremind", r"(?:cancel|clear|delete|remove) (?:all )?(?:my |the )?reminders?"),
    ("hangup", r"(?:cut|end|stop|drop|disconnect|finish|close|hang up)(?: the| this| my)?(?: whatsapp)? (?:call|phone)"
               r"(?: now)?|hang up(?: now)?"),
    ("forget", r"(?:forget everything|(?:delete|clear|erase|wipe|reset|forget) (?:all )?(?:of )?(?:your |my |the |zehen'?s? )?"
               r"(?:saved |old |chat |conversation )?(?:memory|memories|history|conversations?)(?: of (?:me|us))?)"),
    ("meet", r"(?:please |can you )?(?:book|schedule|set up|arrange|create|add|plan|fix)\s+(?:a |an |the )?(?:quick )?(?P<what>call|meeting|meet|video call|event|appointment)\b(?P<rest>.*)"),
    ("wcall", rf"(?:open {_WA},? (?:and |then )?)?(?P<video>video )?call (?P<who>[\w ]{{1,30}}?)(?: on {_WA})?"),
    ("wcall", rf"(?:{_WA}|make a {_WA}) (?P<video>video )?call (?:to )?(?P<who>[\w ]{{1,30}}?)"),
    ("wmsg", rf"(?:send |open {_WA},? (?:and |then )?send )?(?:a )?(?:{_WA} )?(?:message|text|msg)\s+(?:to )?(?P<who>[\w ]{{1,30}}?)\s+on {_WA}{_THEN}?(?P<msg>.+)"),
    ("wmsg", rf"(?:send |open {_WA},? (?:and |then )?send )?(?:a )?(?:{_WA} )?(?:message|text|msg) (?:to )?(?P<who>[\w ]{{1,30}}?)(?: on {_WA})?{_THEN}(?P<msg>.+)"),
    ("wmsg", rf"(?:send )?(?P<who>[\w ]{{1,30}}?) an? {_WA}(?: message)?{_THEN}(?P<msg>.+)"),
    ("wmsg", rf"(?:send an? )?{_WA}(?: message)? (?:to )?(?P<who>[\w ]{{1,30}}?){_THEN}(?P<msg>.+)"),
    ("mail", rf"(?:please |can you )?(?:send|write|compose|draft)\s+(?:an? )?{_MAIL}\s+to\s+(?P<who>[\w.@ ]+?)(?:{_THEN}(?P<msg>.+))?"),
    ("mail", rf"(?:please |can you )?(?:send|write) (?P<who>[\w.@ ]{{1,40}}?) an? {_MAIL}(?:{_THEN}(?P<msg>.+))?"),
    ("mail", rf"(?:please |can you )?{_MAIL} (?:to )?(?P<who>[\w.@ ]{{1,40}}?)(?:{_THEN}(?P<msg>.+))?"),
]
COMMS = [(k, re.compile(p, re.I)) for k, p in COMMS]


def parse_comm(text):
    """What a mail / meeting / WhatsApp / reminder request asks for: {"kind": ..., fields}, or None."""
    s = " ".join((text or "").strip().rstrip(".!?").split())
    s = re.sub(r"^(?:(?:hey|hi|hello|ok|okay|please|so|uh|um|and|now|[a-z])[,.!]?\s+)+", "", s, flags=re.I)  # "C Call Mom": a stutter
    first = re.split(r"(?<=[.!?])\s+", s, maxsplit=1)[0].rstrip(".!?")  # "Call Mom. Thank you Mom.": the ear added one
    verbs = list(re.finditer(r"\b(?:video call|call|message|text|e-?mail|remind me)\b", s, re.I))
    tail = s[verbs[-1].start():] if verbs else s  # "call on open whatsapp and call mom": the ear doubled the start
    for said in dict.fromkeys((s, first, tail)):
        for kind, rx in COMMS:
            if m := rx.fullmatch(said):
                d = {k: (v or "").strip(" ,.") for k, v in m.groupdict().items()}
                if "who" in d and (len(d["who"].split()) > 4 or not d["who"] or contact_key(d["who"]).split()[0] in
                                   ("me", "it", "this", "that", "back", "him", "her", "them", "us", "you", "here", "there", "now")):
                    continue
                if kind == "remind" and said == tail and verbs:  # "mom said call her, and remind me at 6": the what
                    d["before"] = re.sub(r"^(?:what'?s up|so|ok(?:ay)?|listen|also)[,\s]+|[,\s]+(?:and|also|then|so)$", "",
                                         s[:verbs[-1].start()].strip(" ,."), flags=re.I).strip(" ,.")
                return {"kind": kind, **d}
    return None


def calendar_link(title, start, minutes=30, details="", guests=()):
    """A Google Calendar event, filled in and waiting for Save (times in your calendar's own time zone)."""
    import datetime as dt
    f = "%Y%m%dT%H%M%S"
    q = {"action": "TEMPLATE", "text": title, "dates": f"{start:{f}}/{start + dt.timedelta(minutes=minutes):{f}}"}
    if details:
        q["details"] = details
    if guests:
        q["add"] = ",".join(guests)
    return "https://calendar.google.com/calendar/render?" + urllib.parse.urlencode(q)


def mail_link(to, subject, body, app="gmail"):
    """A new email, filled in and waiting for Send: Gmail by default, Outlook if you use that ("mail": "outlook")."""
    if app == "outlook":
        return "https://outlook.live.com/mail/0/deeplink/compose?" + urllib.parse.urlencode(
            {"to": to, "subject": subject, "body": body}, quote_via=urllib.parse.quote)
    return "https://mail.google.com/mail/?" + urllib.parse.urlencode(
        {"view": "cm", "fs": "1", "to": to, "su": subject, "body": body}, quote_via=urllib.parse.quote)


def mail_subject(body):
    """A short subject from the message itself: its first sentence, cut at a word."""
    first = re.split(r"(?<=[.!?])\s", body.strip(), maxsplit=1)[0].rstrip(".!?")
    if len(first) > 60:
        first = first[:57].rsplit(" ", 1)[0] + "…"
    return first[:1].upper() + first[1:]


YES_GO = {"yes", "yeah", "yep", "ok", "okay", "sure", "confirm", "go ahead", "do it", "yes do it", "yes please",
          "send", "send it", "yes send", "yes send it", "send now", "send it now", "save", "save it", "yes save it",
          "book it", "yes book it", "call", "call now", "call him", "call her", "yes call", "call them"}
NO_GO = {"no", "nope", "cancel", "cancel it", "stop", "don't", "dont", "don t", "don't send", "don t send", "no thanks",
         "leave it", "not now", "wait"}


def hang_up():
    """End the call in progress: the End call button of WhatsApp's call window (pressed through accessibility, no
    pointer). Its call window is a window of its own, so every WhatsApp window is looked through."""
    import uiautomation as auto
    want = re.compile(r"(?:end call|hang up|leave call|end)", re.I)
    for h, _ in list_windows():
        if "whatsapp" not in process_exe(h):
            continue
        with contextlib.suppress(Exception), uia_thread():
            top = auto.ControlFromHandle(h)
            for k, n, ctl in ui_controls(top=top):
                if k == "button" and want.fullmatch(n.strip()):
                    if not ui_press(ctl):
                        ctl.Click()
                    return "Call ended."
    return "There's no call going on."


def wa_top_result(who):
    """Is WhatsApp's first search result the chat called who? Its rows read "[View status] [N unread messages] Mom
    9:34 pm ..."; a group that only mentions Mom has its own name first."""
    import uiautomation as auto
    first, t0 = "", time.monotonic()
    with contextlib.suppress(Exception), uia_thread():
        for c, _ in auto.WalkControl(_uia_top(auto, None), maxDepth=45):
            if time.monotonic() - t0 > 4:
                break
            if c.ControlTypeName == "DataItemControl" and c.Name and c.Name.strip().lower() not in (
                    "chats", "contacts", "messages", "groups", "groups in common", "calls"):  # section headings
                first = c.Name
                break
    return wa_row_is(first, who)


def wa_row_is(row, who):
    row = re.sub(r"^(?:view status |\d+ unread messages? )+", "", " ".join(row.lower().split()))
    return bool(who.strip()) and re.match(re.escape(contact_key(who)) + r"\b", row) is not None


def yes_no(t):
    """Your answer to "send it?": "yes", "no" or "" (something else). Short, and may carry a greeting or a stray word
    the ear added ("hello call here")."""
    w = re.sub(r"^(?:(?:hello|hi|hey)\s+)+", "", t.lower()).split()
    if not w or len(w) > 4:
        return ""
    if " ".join(w) in YES_GO or (w[0] in ("send", "call", "save", "book", "yes", "yeah", "yep", "confirm") and len(w) <= 3):
        return "yes"
    if " ".join(w) in NO_GO or w[0] in ("no", "nope", "cancel", "don't", "dont", "stop"):
        return "no"
    return ""


CLEAR_DRAWING = re.compile(r"(?:please |now |just |can you |okay |ok )*(?:delete|delet|clear|erase|wipe|remove|clean)"
                           r"(?: out| off)? (?:this |the |that |my |your |her )?(?:whole |entire |full )?"
                           r"(?:painting|drawing|picture|canvas|paint|image|art)(?: please| now)?")  # all of it, not "delete the sun"
CONNECT_BROWSER = re.compile(r"(?:please |zehen |hey zehen )*(?:connect|link|hook up|set up)(?: to| with)? "
                             r"(?:my |the |your )?(?:browser|chrome|edge|chat ?gpt|gemini)(?: please| now)?")


WEB_FAIL = re.compile(r"\b(?:having a hard time fulfilling|encounter(?:ed|ing)? an error|something went wrong|"
                      r"an error (?:occurred|has occurred)|error generating|seems to have gone wrong)\b", re.I)  # the site's own stock error, not an answer
WEB_LABEL = re.compile(r"[ \t]*\(?opens? in a new (?:window|tab)\)?", re.I)  # a link's hidden label, not words
WEB_EMPTY = "\x00empty"  # what web_wait returns when the site finished with no words: it refused this one


class WebError(Exception):
    """Something she says out loud when the browser part can't go on ("Sign in to ChatGPT in my browser first.")."""


def browser_exe():
    """Chrome, else Edge (on every Windows 10/11): the browser her own window runs in."""
    roots = [os.environ.get(v, "") for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    for rel in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
        for r in roots:
            if r and os.path.isfile(p := os.path.join(r, rel)):
                return p
    return None


def _local_json(port, path, timeout=2.0):
    with _LOCAL.open(f"http://127.0.0.1:{port}{path}", timeout=timeout) as r:
        return json.loads(r.read() or b"null")


def web_port():
    """The DevTools port of her browser (127.0.0.1 only), or None when it isn't running."""
    for f in BROWSER_DIR.glob("*/DevToolsActivePort"):
        try:
            port = int(f.read_text().split()[0])
            _local_json(port, "/json/version", timeout=0.8)
            return port
        except Exception:
            continue
    return None


_WEB_PID = {"at": -9.0, "pid": None}


_SELF_POINTER = [0.0]  # until when the pointer is hers (a click she's making): her pill doesn't open for it


@contextlib.contextmanager
def clear_of_me(x, y):
    """A click at x, y never lands on ZEHEN herself: her panel or pill, if it's the window under that point, steps
    aside for the click and comes straight back. (Her buddy lets clicks through, so it never needs to.)"""
    hidden = []
    _SELF_POINTER[0] = time.monotonic() + 2.5
    try:
        for _ in range(4):  # her windows can sit on top of each other
            h = u32.WindowFromPoint(wintypes.POINT(int(x), int(y))) if sys.platform == "win32" else None
            root = u32.GetAncestor(h, 2) if h else None  # GA_ROOT: the top window, not a button inside it
            if not root or window_pid(root) != os.getpid():
                break
            u32.ShowWindow(root, 0)  # SW_HIDE
            hidden.append(root)
        if hidden:
            time.sleep(0.05)
        yield
    finally:
        if hidden:
            time.sleep(0.15)  # Windows hit-tests the click after it's sent: she comes back once it has landed
        for h in reversed(hidden):
            u32.ShowWindow(h, 8)  # SW_SHOWNA: back, without taking the keyboard
        _SELF_POINTER[0] = time.monotonic() + 2.5


def _clicks_clear():
    """Every click ZEHEN makes, pyautogui's and UI Automation's alike, goes through clear_of_me."""
    if getattr(pyautogui.click, "_clear", False):
        return
    pg_click = pyautogui.click

    def click(x=None, y=None, *a, **k):
        if isinstance(x, (tuple, list)):
            pos = x[:2]
        elif x is not None and y is not None:
            pos = (x, y)
        else:
            pos = pyautogui.position()
        with clear_of_me(*pos):
            return pg_click(x, y, *a, **k)
    click._clear = True
    pyautogui.click = click
    with contextlib.suppress(Exception):
        import uiautomation.uiautomation as ua
        ua_click = ua.Click

        def uclick(x, y, *a, **k):
            with clear_of_me(x, y):
                return ua_click(x, y, *a, **k)
        ua.Click = uclick
        ua_move = ua.Control.MoveCursorToInnerPos

        def umove(self, *a, **k):  # the pointer travels to the control first: hers, from that moment
            _SELF_POINTER[0] = time.monotonic() + 2.5
            return ua_move(self, *a, **k)
        ua.Control.MoveCursorToInnerPos = umove


def window_pid(h):
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    return pid.value


def web_pid():
    """The process id of her running browser (its windows are hers, not yours), or None. Cached 5 s: list_windows
    asks often."""
    now = time.monotonic()
    if now - _WEB_PID["at"] > 5:
        pid = None
        with contextlib.suppress(Exception):
            if port := web_port():
                info = cdp(_local_json(port, "/json/version")["webSocketDebuggerUrl"],
                           ("SystemInfo.getProcessInfo", {}), timeout=2)[0]["processInfo"]
                pid = next((p["id"] for p in info if p["type"] == "browser"), None)
        _WEB_PID.update(at=now, pid=pid)
    return _WEB_PID["pid"]


def web_profile():
    """(browser, her profile folder for it): your sign-ins live in the folder, so they stay."""
    exe = browser_exe()
    if not exe:
        raise WebError("I need Chrome or Edge for this, and neither is on this PC.")
    prof = BROWSER_DIR / ("edge" if exe.lower().endswith("msedge.exe") else "chrome")
    prof.mkdir(parents=True, exist_ok=True)
    return exe, prof


WEB_FLAGS = ["--no-first-run", "--no-default-browser-check", "--hide-crash-restore-bubble"]


def web_profile_open(prof=None):
    """Is her browser profile open right now (in any window)? Chrome and Edge hold its lockfile while it runs; a
    leftover one from a closed browser can simply be removed."""
    try:
        lock = (prof or web_profile()[1]) / "lockfile"
        lock.unlink()
        return False
    except FileNotFoundError:
        return False
    except WebError:
        return False
    except OSError:
        return True  # held: running


def web_signing():
    """Is her sign-in window open (her profile running as a plain window, not driven)? She waits for you to close
    it before she drives the browser."""
    return web_profile_open() and not web_port()


def _front_signin():
    """Her sign-in window, brought to the front, instead of opening another one."""
    for hw, title in list_windows():
        if process_exe(hw) in ("chrome.exe", "msedge.exe") and re.search(r"gemini|chatgpt|sign in|google account", title, re.I):
            focus_window(hw)
            return True
    return False


def web_close_signin():
    """DONE: her sign-in window closes the way its X does (so Chrome saves the sign-in), never killed. True once
    it's closed."""
    exe, prof = web_profile()
    ps = (f"Get-CimInstance Win32_Process -Filter \"Name='{os.path.basename(exe)}'\" | Where-Object {{ "
          f"$_.CommandLine -like '*{prof}*' -and $_.CommandLine -notlike '*--type=*' }} | "
          "Select-Object -ExpandProperty ProcessId")
    with contextlib.suppress(Exception):
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             timeout=20, creationflags=0x08000000).stdout.split()
        pids = {int(x) for x in out if x.isdigit()}
        for hw, _ in list_windows():
            if window_pid(hw) in pids:
                u32.PostMessageW(hw, 0x0010, 0, 0)  # WM_CLOSE
    t_end = time.monotonic() + 15
    while web_profile_open(prof) and time.monotonic() < t_end:
        time.sleep(0.3)
    return not web_profile_open(prof)


def web_signin(urls):
    """Open her browser profile as a plain window, with no DevTools port, so Google and OpenAI let you sign in
    (they refuse a browser that's being driven). Once you close it, she drives the same, signed-in profile.
    Already open for signing in: that window comes to the front, no second one."""
    exe, prof = web_profile()
    if web_signing():
        _front_signin()
        return
    if port := web_port():  # her driven window is open: closed first, a profile runs once
        with contextlib.suppress(Exception):
            cdp(_local_json(port, "/json/version")["webSocketDebuggerUrl"], ("Browser.close", {}))
        t_end = time.monotonic() + 10
        while web_profile_open(prof) and time.monotonic() < t_end:
            time.sleep(0.3)
    subprocess.Popen([exe, f"--user-data-dir={prof}", *WEB_FLAGS, *urls])


def web_launch(urls):
    """Start her browser window on these pages, with its own profile (your sign-ins stay there). Its port."""
    if web_signing():
        raise WebError("Finish signing in, then close my browser window, and ask me again.")
    exe, prof = web_profile()
    with contextlib.suppress(OSError):
        (prof / "DevToolsActivePort").unlink()  # a stale one from last time would point at nothing
    subprocess.Popen([exe, f"--user-data-dir={prof}", "--remote-debugging-port=0", *WEB_FLAGS,
                      "--disable-background-timer-throttling",
                      "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding", *urls])
    t_end = time.monotonic() + 25
    while time.monotonic() < t_end:
        if port := web_port():
            return port
        time.sleep(0.25)
    raise WebError("My browser didn't start. Close any stuck Chrome or Edge window and try again.")


def cdp(ws_url, *calls, timeout=30):
    """Run DevTools calls [(method, params), ...] in order on one tab (or the browser); their results."""
    from websockets.sync.client import connect
    out = []
    with connect(ws_url, max_size=None, open_timeout=5, close_timeout=1) as ws:
        for i, (method, params) in enumerate(calls, 1):
            ws.send(json.dumps({"id": i, "method": method, "params": params or {}}))
            while (msg := json.loads(ws.recv(timeout=timeout))).get("id") != i:
                pass  # events we didn't ask for
            if "error" in msg:
                raise WebError(f"browser: {msg['error'].get('message', 'error')}")
            out.append(msg.get("result", {}))
    return out


def _page_ws(port, page):
    return page.get("webSocketDebuggerUrl") or f"ws://127.0.0.1:{port}/devtools/page/{page['id']}"


def web_eval(port, page, js, timeout=30):
    """Run JavaScript (with her page helpers, __z) in a tab; its value."""
    r = cdp(_page_ws(port, page), ("Runtime.evaluate", {"expression": WEB_JS + js, "awaitPromise": True,
                                                         "returnByValue": True}), timeout=timeout)[0]
    if "exceptionDetails" in r:
        raise WebError("page: " + str(r["exceptionDetails"].get("exception", {}).get("description", "script failed"))[:160])
    return r.get("result", {}).get("value")


def web_click(port, page, xy):
    """A real click (trusted, like your mouse's) at a point in the tab, without moving your mouse."""
    cdp(_page_ws(port, page), *[("Input.dispatchMouseEvent", {"type": t, "x": xy["x"], "y": xy["y"], "button": "left",
                                                               "buttons": 1, "clickCount": 1})
                                for t in ("mouseMoved", "mousePressed", "mouseReleased")])


def _web_enter(port, page):
    web_eval(port, page, "__z.focus()")
    cdp(_page_ws(port, page), ("Emulation.setFocusEmulationEnabled", {"enabled": True}), *[("Input.dispatchKeyEvent", {"type": t, "key": "Enter", "code": "Enter",
                                                             "windowsVirtualKeyCode": 13, "text": "\r"})
                                for t in ("keyDown", "keyUp")])


def _web_window(port, page, state):
    """Her browser window minimized (out of your way) or normal and in front (to sign in)."""
    bws = _local_json(port, "/json/version")["webSocketDebuggerUrl"]
    win = cdp(bws, ("Browser.getWindowForTarget", {"targetId": page["id"]}))[0]["windowId"]
    cdp(bws, ("Browser.setWindowBounds", {"windowId": win, "bounds": {"windowState": state}}))
    if state == "normal":
        cdp(bws, ("Target.activateTarget", {"targetId": page["id"]}))


def web_tab(key, fresh=False, show=False):
    """(port, her tab for this site): the browser is started and the tab opened when needed; fresh = a new chat."""
    site = WEB_AI[key]
    port = web_port()
    launched = not port
    prev = u32.GetForegroundWindow() if sys.platform == "win32" else None
    if launched:
        port = web_launch([site["url"]])

    def find():
        mine = [p for p in _local_json(port, "/json/list") if p.get("type") == "page"
                and urllib.parse.urlparse(p.get("url", "")).hostname == site["host"]]
        return next((p for p in mine if p["id"] == WEB_TABS.get(key)), mine[0] if mine else None)
    opened, t_end = launched, time.monotonic() + 10
    while (page := find()) is None and time.monotonic() < t_end:
        if not opened:  # running, but this site's tab is closed: a new one, behind your current tab
            cdp(_local_json(port, "/json/version")["webSocketDebuggerUrl"],
                ("Target.createTarget", {"url": site["url"], "background": True}))
            opened = True
        time.sleep(0.3)
    if page is None:
        raise WebError(f"I couldn't open {site['name']} in my browser.")
    if fresh and urllib.parse.urlparse(page.get("url", "")).path.strip("/") not in ("", "app"):
        cdp(_page_ws(port, page), ("Page.navigate", {"url": site["url"]}))
        t_end = time.monotonic() + 10  # until the new chat is really there: replies counted on the old one, still
        time.sleep(0.5)                # showing, made the new chat's first answer look old
        while time.monotonic() < t_end:
            with contextlib.suppress(Exception):
                if (web_eval(port, page, "location.pathname", timeout=3) or "x").strip("/") in ("", "app"):
                    break
            time.sleep(0.3)
    WEB_TABS[key] = page["id"]
    with contextlib.suppress(Exception):
        if show:
            _web_window(port, page, "normal")
        elif launched:  # started just for this: kept out of your way, and your window keeps the keyboard
            _web_window(port, page, "minimized")
            if prev and u32.IsWindow(prev):
                focus_window(prev)
    return port, page


def web_connect():
    """The CONNECT / SIGN IN button: her browser opens plainly on Gemini and ChatGPT so you can sign in once."""
    web_signin([WEB_AI["gemini"]["url"], WEB_AI["chatgpt"]["url"]])


def web_status():
    """For the AI APPS tab, per site: off (browser closed) | closed (no tab) | loading | guest (signed out) | ready."""
    port = web_port()
    if not port:
        return {k: "off" for k in WEB_AI}
    pages = [p for p in _local_json(port, "/json/list") if p.get("type") == "page"]
    out = {}
    for k, s in WEB_AI.items():
        page = next((p for p in pages if urllib.parse.urlparse(p.get("url", "")).hostname == s["host"]), None)
        try:
            st = web_eval(port, page, f"__z.status({json.dumps(s['signin'])})", timeout=3) if page else None
        except Exception:
            st = {}
        out[k] = ("closed" if st is None else "guest" if st.get("guest") else "ready" if st.get("box") else "loading")
    return out


class WebLost(WebError):
    """The box emptied but the message never showed up in the chat (a page still loading wipes what was typed)."""


def web_send(key, prompt, new_chat=False, image=None):
    """Put the request in the site's chat box in her browser and send it, without ever taking the front. A handle
    for web_wait. Raises WebError with what to say when it can't. A message that got lost is typed once more."""
    try:
        return _web_send_once(key, prompt, new_chat, image)
    except WebLost:
        trace(f"{WEB_AI[key]['name']}: the message never showed in the chat, typing it again")
        return _web_send_once(key, prompt, new_chat, image)


def _web_send_once(key, prompt, new_chat=False, image=None):
    site = WEB_AI[key]
    with _web_lock:
        port, page = web_tab(key, fresh=new_chat)
        st, t0, kicked = {}, time.monotonic(), 0
        while (waited := time.monotonic() - t0) < 30:  # loaded, and not still answering something else
            with contextlib.suppress(WebError, OSError):
                st = web_eval(port, page, f"__z.status({json.dumps(site['signin'])})", timeout=5) or {}
            if st.get("box") and not st.get("busy"):
                break
            if st.get("busy") and kicked == 0 and waited > 8:  # an old answer nobody waits for now, or a hung one
                _web_stop(port, page)
                kicked = 1
            elif kicked < 2 and waited > 16 and not st.get("guest"):  # still stuck or never loaded: a fresh chat
                with contextlib.suppress(Exception):
                    cdp(_page_ws(port, page), ("Page.navigate", {"url": site["url"]}))
                trace(f"{site['name']}: tab stuck ({'busy' if st.get('busy') else 'not loaded'}), opened a new chat")
                kicked = 2
            time.sleep(0.5)
        else:
            raise WebError(f"{site['name']} is still busy with the last answer." if st.get("busy") else
                           f"Sign in to {site['name']} in my browser window first." if st.get("guest") else
                           f"{site['name']} didn't load. Is the internet on?")
        read = f"__z.read({json.dumps(site['reply'])}, {json.dumps(site['text'])}, 1e9, '')"
        before = (web_eval(port, page, read) or {}).get("n", 0)
        probe = " ".join(prompt.split())[:30].lower()
        # typed the way a keyboard types (trusted input; Shift+Enter between lines): Google rejects words a
        # script pasted in. Pasted only if a box ignores typing.
        def clear():  # select all, then a real Backspace: what a failed try left behind is never sent along
            for _ in range(3):
                web_eval(port, page, "__z.select()")
                cdp(_page_ws(port, page), ("Emulation.setFocusEmulationEnabled", {"enabled": True}),
                    *[("Input.dispatchKeyEvent", {"type": t, "key": "Backspace", "code": "Backspace",
                                                  "windowsVirtualKeyCode": 8}) for t in ("keyDown", "keyUp")])
                time.sleep(0.2)
                if not (web_eval(port, page, "__z.boxText()") or "").strip():
                    return

        def landed(wait=0.0):  # the box shows the words a moment late (and redraws while a picture uploads)
            t_end = time.monotonic() + wait
            while True:
                if probe in " ".join((web_eval(port, page, "__z.boxText()") or "").split()).lower():
                    return True
                if time.monotonic() >= t_end:
                    return False
                time.sleep(0.25)
        clear()  # first: the picture goes in after, so it's never wiped
        if image is not None:
            buf = io.BytesIO()
            image.convert("RGB").save(buf, "PNG")
            with contextlib.suppress(WebError, OSError):
                web_eval(port, page, f"__z.image({json.dumps(base64.b64encode(buf.getvalue()).decode())})")
                time.sleep(1.2)  # the picture uploads before Send works
        calls = [("Emulation.setFocusEmulationEnabled", {"enabled": True})]
        for i, line in enumerate(prompt.split("\n")):
            if i:
                calls += [("Input.dispatchKeyEvent", {"type": t, "key": "Enter", "code": "Enter", "modifiers": 8,
                                                      "windowsVirtualKeyCode": 13, **({"text": "\r"} if t == "keyDown" else {})})
                          for t in ("keyDown", "keyUp")]
            if line:
                calls.append(("Input.insertText", {"text": line}))
        cdp(_page_ws(port, page), *calls, timeout=60)
        if not landed(3.0):
            clear()
            web_eval(port, page, f"__z.put({json.dumps(prompt)})")
            if not landed(3.0):
                clear()
                raise WebError(f"{site['name']} didn't take the message.")
        t_end = time.monotonic() + 10
        while not (xy := web_eval(port, page, "__z.sendAt()")):  # Send stays greyed while a picture uploads
            if time.monotonic() > t_end:
                break  # no Send button we know: Enter sends on both sites
            time.sleep(0.3)
        # a real click (some sites ignore a script's), a script's click (a minimized window can drop a real one),
        # then Enter: the first that empties the box sent it
        for way in ((lambda: web_click(port, page, xy)) if xy else None,
                    lambda: web_eval(port, page, "__z.click('send')"), lambda: _web_enter(port, page)):
            if way is None:
                continue
            way()
            t_end = time.monotonic() + 3
            while landed() and time.monotonic() < t_end:
                time.sleep(0.3)
            if not landed():
                time.sleep(1.5)  # a site that refuses it puts your words back in the box
                if not landed():
                    break
        else:
            clear()
            raise WebError(f"{site['name']} didn't send the message.")
        # really sent: the page is answering, or your words are in the chat (the box emptying alone can be a page
        # that was still loading and wiped them)
        tail = json.dumps(" ".join(prompt.split())[-40:].lower())
        sent = (f"__z.status({json.dumps(site['signin'])}).busy || ({tail} && document.body.innerText"
                f".replace(/\\s+/g, ' ').toLowerCase().includes({tail}))")
        t_end = time.monotonic() + 8
        while not web_eval(port, page, sent):
            if time.monotonic() > t_end:
                raise WebLost(f"{site['name']} didn't take the message.")
            time.sleep(0.4)
        trace(f"{site['name']}: sent {len(prompt)} chars | new chat: {new_chat} | tab: {page.get('url', '')[:60]}")
        return {"key": key, "port": port, "page": page, "before": before, "probe": " ".join(prompt.split())[:60]}


def web_settled(text, busy, last, same, busy_seen):
    """One poll of an answer being written: (finished?, same-count). Finished once Stop is gone and the words stopped
    changing (two polls in a row; four when this site never showed a Stop button, so a pause can't end it). A tab
    kept minimized can leave its Stop button up long after the answer is done (Gemini redraws it only when shown):
    words that haven't moved for 20 polls are finished anyway."""
    if not text or WEB_WAIT.fullmatch(text):
        return False, 0
    same = same + 1 if text == last else 0
    if busy:
        return same >= 20, same
    return same >= (1 if busy_seen else 3), same


def _web_stop(port, page):
    """The site's Stop button, clicked the way your mouse would (then by script, in case the click missed)."""
    with contextlib.suppress(Exception):
        if xy := web_eval(port, page, "__z.stopAt()", timeout=3):
            web_click(port, page, xy)
        web_eval(port, page, "__z.click('stop')", timeout=3)


def web_wait(h, cancel=None, step=lambda s: None, timeout=600):
    """Wait for the answer to the message web_send sent: (finished?, the answer). cancel (an Event) stops it, in the
    page too."""
    site, port, page = WEB_AI[h["key"]], h["port"], h["page"]
    read = (f"__z.read({json.dumps(site['reply'])}, {json.dumps(site['text'])}, {int(h['before'])}, "
            f"{json.dumps(h['probe'])})")
    last, same, busy_seen, fails, t_end = "", 0, False, 0, time.monotonic() + timeout
    silent_until = time.monotonic() + 90  # a reply that shows no words for this long has hung
    empty_since = None  # the page marked its reply finished, with no words in it: the site failed this one
    while time.monotonic() < t_end:
        if cancel is not None and cancel.wait(0.7):
            _web_stop(port, page)
            return False, ""
        if cancel is None:
            time.sleep(0.7)
        try:
            r, fails = web_eval(port, page, read, timeout=8) or {}, 0
        except Exception:
            fails += 1
            if fails > 6:  # the tab or the browser was closed
                return False, ""
            continue
        text = "\n".join(" ".join(ln.split()) for ln in WEB_LABEL.sub("", r.get("text") or "").splitlines()
                         if ln.strip())  # lines kept: a drawing is one shape a line
        busy_seen = busy_seen or bool(r.get("busy") or r.get("complete"))  # the page says when it's done
        if r.get("complete") and not text and not r.get("busy"):
            empty_since = empty_since or time.monotonic()
            if time.monotonic() - empty_since > 12:
                return True, WEB_EMPTY
        else:
            empty_since = None
        if text:
            silent_until = float("inf")
        elif time.monotonic() > silent_until:
            _web_stop(port, page)
            trace(f"{site['name']}: no words after 90 s, stopped it")
            return False, ""
        done, same = web_settled(text, r.get("busy"), last, same, busy_seen)
        step("Writing answer…" if text and not WEB_WAIT.fullmatch(text) else "Thinking…")
        last = text
        if done:
            trace(f"{site['name']}: answered, {len(text)} chars")
            return True, text
    trace(f"{site['name']}: no finished answer after {timeout}s")
    return bool(last), last
# what counts as a big job; everything else (open, click, scroll, type, quick questions) stays with ZEHEN, instantly
CODE_JOB = re.compile(
    r"\b(?:fix|debug|build|create|make|write|code|refactor|implement|develop|add|deploy|optimi[sz]e|review)\b.*\b(?:bugs?|"
    r"errors?|crash(?:es)?|app|application|website|web ?app|landing page|function|script|program|code|api|feature|tests?|"
    r"repo|repository|game|component|database|backend|frontend|server|extension|bot|class|endpoint|pull request)\b")
THINK_JOB = re.compile(
    r"^(?:please |can you |could you )?(?:write|draft|compose|rewrite|brainstorm|outline|plan|analy[sz]e|research|"
    r"compare|summari[sz]e|proofread|critique)\b.*\b(?:email|mail|letter|essay|story|poem|blog|post|article|report|"
    r"proposal|cover letter|speech|ideas|plan|outline|pros and cons|strategy|summary|caption|bio|resume|cv|tweet|thread|"
    r"lyrics|script|review|document|paper|pdf|options)\b")
ON_SCREEN = re.compile(r"\b(?:this|these|selected|selection|highlighted|on (?:my|the) screen)\b")  # not "like that"
# in Claude-only or Antigravity-only mode these stay with ZEHEN (she works the PC); everything else goes to the app
PC_JOB = re.compile(
    r"^(?:(?:please|can you|could you|now|then|and|ok|okay|just|hello|hi|hey|so|uh|um|[a-z])\s+)*"  # "hello c call mom"
    r"(?:open|close|launch|start|quit|exit|click|call|video call|dial|ring|message|text|send|reply|email|mail|book|schedule|"
    r"double click|right click|tap|play|pause|resume|stop|skip|scroll|type|press|hit|search|google|go|switch|"
    r"minimi[sz]e|maximi[sz]e|mute|unmute|volume|turn|set|show|hide|take|copy|paste|select|save|delete|move|drag|"
    r"zoom|refresh|reload|lock|shut ?down|restart|remind|download|install|uninstall|empty|read|fill|log ?in|sign ?in)\b"
    r"|\b(?:in|into|on) (?:the )?(?:notepad|word|excel|chrome|edge|firefox|brave|browser|youtube|spotify|whatsapp|gmail)\b"
    r"|\b(?:call|ring|dial) (?:my |the )?\w+$"  # "...so call the mom": a call is always her hands
    r"|\b(?:want to|wanna|let me) (?:watch|play|listen to|open)\b"  # "find the perfect reel i want to watch"
    r"|\b(?:open|opening|close|closing|play|playing|pause|click|clicking|switch|mute|scroll|skip)\b.*"
    r"\b(?:tabs?|windows?|videos?|songs?|youtube|browser|volume)\b")  # "I'm closing the tab"; not "what video do you see"
# "how are you" / "hi, how are you?": ZEHEN answers at once herself; an app would take ten seconds to say hello
SMALL_TALK = re.compile(
    r"(?:(?:hi|hello|hey|yo|good (?:morning|afternoon|evening))(?:\s+(?:there|zehen|buddy))?\s+)?"
    r"(?:hi|hello|hey|yo|how are you|how are you doing|how's it going|how are things|what's up|who are you|"
    r"what's your name|good (?:morning|afternoon|evening|night)|thank you|thanks|i love you|you're (?:great|awesome|the best))"
    r"(?:\s+(?:today|there|doing|buddy|man|zehen|so much|a lot))*")
# Speak back: when she says her reply out loud. Smart (the default) answers questions and talks when something needs
# you; a task that simply worked is done in silence, with a tick in the pill.
SPEAK_MODES = (("off", "Off"), ("smart", "Smart"), ("always", "Always"))
ASKS = re.compile(
    r"\?\s*$|^(?:(?:hey|hi|ok|okay|so|and|please|zehen)[\s,]+)*(?:what|what's|whats|who|who's|whose|when|where|"
    r"where's|why|how|how's|which|is|are|am|was|were|do|does|did|can|could|will|would|should|shall|may|have|has|"
    r"tell me|explain|describe|define|read|summari[sz]e|translate|compare|calculate)\b"
    r"|\b(?:kya|kaun|kab|kahan|kyun|kyon|kaise|kitna|kitne|kitni|batao|bataiye|bata do)\b"
    r"|(?:^|\s)(?:क्या|कौन|कब|कहाँ|कहां|क्यों|कैसे|कितना|कितने|कितनी|बताओ|बताइए|बताइये)(?:\s|$|[?।])")
DESI_TASK = re.compile(  # Hindi / Hinglish commands: "YouTube kholo", "gaana chalao", "ये बंद करो"
    r"\b(?:kholo|khol do|band karo|band kar do|chalao|chala do|bajao|baja do|likho|likh do|bhejo|bhej do|hatao|"
    r"hata do|roko|rok do|dhundo|dhoondo|search karo|kar do|karo)\b"
    r"|(?:खोलो|खोल दो|बंद करो|बंद कर दो|चलाओ|चला दो|बजाओ|बजा दो|लिखो|लिख दो|भेजो|भेज दो|हटाओ|रोको|रोक दो|ढूंढो|कर दो|करो)")
TROUBLE = re.compile(r"\b(?:couldn't|could not|can't|cannot|didn't|not found|isn't|wasn't|failed|error|sorry|no such|"
                     r"unable|out of|don't have|nothing|lost track|not sure|confirm|cancel)\b", re.I)


def speak_back(mode, request, reply):
    """Say this reply out loud? Always: yes. Off: only a question that blocks a risky action. Smart: answers to your
    questions and chat, her own questions back to you, and anything that went wrong; a PC task that just worked is
    silent ("open Spotify" opens it, no "Opened Spotify" read out), even asked politely ("can you open Notepad")."""
    reply = (reply or "").strip()
    if not reply:
        return False
    if mode == "always":
        return True
    if "confirm" in reply.lower():  # a delete or shutdown waits on your "confirm": never silently
        return True
    if mode == "off":
        return False
    if re.match(r"ready to type", reply, re.I):  # dictation has started: you need to hear when to speak
        return True
    req = (request or "").lower().strip()
    latin = " ".join(re.sub(r"[^a-z0-9'?\s]", " ", req).split())
    task = bool(PC_JOB.search(latin) or DESI_TASK.search(req)) and not re.match(
        r"(?:(?:please|now|ok|okay|just)\s+)*(?:read|tell|explain|summari[sz]e|translate)\b", latin)
    polite = task and re.match(r"(?:(?:hey|ok|okay|so|please)\s+)*(?:can|could|would|will) (?:you|u)\b", latin)
    asked = bool(ASKS.search(req)) and not polite
    return asked or not task or reply.endswith("?") or bool(TROUBLE.search(reply))


# "use Antigravity", "now let's use anti-gravity, right?", "switch to Claude", "back to hybrid": who does the work now
AI_SWITCH = re.compile(
    r"(?:(?:ok|okay|so|now|hey|please|alright|then)\s+)*(?:let's\s+|let us\s+|lets\s+|i want to\s+|we'll\s+|can we\s+)?"
    r"(?:use|switch to|switch over to|go with|go back to|back to|move to|change to|stick with|work (?:in|with))\s+"
    r"(?:the\s+)?(claude|claud|clawd|cloud\s+(?:ai|app)|antigravity|chat\s?gpt|chat\s?g\s?p\s?t|gemini|hybrid|auto|zehen|yourself)(?:\s+(?:ai\s+)?(?:app|mode))?"
    r"(?:\s+(?:now|then|instead|from now on|for everything|for now|please|right|okay|ok|again))*")


STEP_FAILS = ("no ", "invalid id", "Warning:", "Action blocked:")  # what a step says when it didn't work


def fit(text, n):
    """Text cut to n characters at a word, with an ellipsis: "Opening youtube.com, then…", never "then pla"."""
    text = " ".join(str(text).split())
    if len(text) <= n:
        return text
    return (text[:n - 1].rsplit(" ", 1)[0].rstrip(",;:-") or text[:n - 1]) + "…"


def process_exe(h):
    """'claude.exe': the program a window belongs to, lowercase."""
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    hp = k32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION: no admin needed
    if not hp:
        return ""
    try:
        buf, n = ctypes.create_unicode_buffer(520), wintypes.DWORD(520)
        return Path(buf.value).name.lower() if k32.QueryFullProcessImageNameW(hp, 0, buf, ctypes.byref(n)) else ""
    finally:
        k32.CloseHandle(hp)


def app_windows(exe):
    """All open main windows of a program (e.g. when two Antigravity projects are open at once)."""
    return [h for h, _ in list_windows() if process_exe(h) == exe]


def app_window(exe):
    """The frontmost open main window of a program, or None."""
    return next(iter(app_windows(exe)), None)


def app_any_window(exe):
    """Find an open window OR a hidden system-tray main window (e.g. Claude sitting at vis=0 in tray) so we can work
    100% invisibly in the background without launching a claude:// link or flashing a window."""
    if h := app_window(exe):
        return h
    if sys.platform != "win32":
        return None
    cands = []

    def check(hw, _):
        if process_exe(hw) == exe and window_text(hw, "GetClassNameW") == "Chrome_WidgetWin_1":
            t = window_text(hw)
            r = wintypes.RECT()
            u32.GetWindowRect(hw, ctypes.byref(r))
            area = max(0, r.right - r.left) * max(0, r.bottom - r.top)
            if t or area > 40000:
                cands.append((bool(t), area, hw))
        return True

    u32.EnumWindows(WNDENUMPROC(check), 0)
    return max(cands)[2] if cands else None


def ai_apps(apps):
    """The AI apps on this PC, from the Start menu: {"claude": app_id, "antigravity": app_id} (only those found)."""
    found = {}
    for name, app_id in apps:
        key = {"claude": "claude", "antigravity": "antigravity"}.get(fold(name))  # not "Antigravity IDE"
        if key and (key not in found or found[key].startswith("electron.")):  # Google's own entry over Electron's
            found[key] = app_id
    return found


def ai_switch(text):
    """"Use Antigravity" said on its own: the route to switch to (hybrid|claude|antigravity|zehen), else None."""
    t = " ".join(re.sub(r"[^\w\s']", " ", re.sub(r"\banti[\s-]?gravity\b", "antigravity", fold(text))).split())
    m = AI_SWITCH.fullmatch(t)
    if not m:
        return None
    raw = m[1]
    if raw.startswith(("claud", "clawd", "cloud")):
        return "claude"
    if raw.startswith("chat"):
        return "chatgpt"
    return {"auto": "hybrid", "yourself": "zehen"}.get(raw, raw)


_CLAUDE_REF = r"(?:claude|claud|clawd|cloud\s+(?:ai(?:\s+app)?|app))"


def ai_route(text, mode="hybrid", have=("claude", "antigravity"), drew_recently=False):
    """Who does this request: (app, what to send it, said out loud?), or None for ZEHEN herself.
    Said out loud always wins ("ask Claude to...", "tell Antigravity...", "Claude, ..."). In Hybrid only a big job
    moves (code to Antigravity, writing and thinking to Claude); with one app picked, everything but working the PC
    goes to it, so your own plan answers and does the work."""
    s = re.sub(r"\banti[\s-]?gravity\b", "Antigravity", text.strip(), flags=re.I)
    s = re.sub(r"\bchat\s*-?\s*g\.?\s*p\.?\s*t\b\.?", "ChatGPT", re.sub(r"\bjemini\b", "Gemini", s, flags=re.I), flags=re.I)
    sep, then = r"[\s,.:;!-]+", r"(?:[\s,]+(?:to|and|for|about|if|whether)\b)?[\s,.:;!-]+(.+)"
    m = (re.match(rf"(?:(?:hey|ok|okay|please){sep})?(?:ask|tell){sep}(?:the{sep})?(claude|claud|clawd|cloud|antigravity|chatgpt|gemini)(?:{sep}(?:ai{sep})?app)?{then}", s, re.I)
         or re.match(rf"(?:(?:hey|ok|okay|please){sep})?(?:have|get|let|use|open|in|on|with|using|send (?:it |this |that )?to)"
                     rf"{sep}(?:my{sep}|the{sep})?({_CLAUDE_REF}|antigravity|chatgpt|gemini)(?:{sep}(?:ai{sep})?app)?{then}", s, re.I)
         or re.match(rf"(claude|claud|clawd|antigravity|chatgpt|gemini){then}", s, re.I))  # "Claude, write me..."
    if m and len(m[2].split()) >= 2:  # "open Claude" alone just opens it
        key = m[1].lower() if m[1].lower() in ("antigravity", "chatgpt", "gemini") else "claude"
        if key not in WEB_AI or key in have:  # not connected: "ask Gemini..." stays with ZEHEN, as before
            return key, m[2].strip(" ,."), True
    t = " ".join(re.sub(r"[^\w\s']", " ", fold(s)).split())
    if mode == "zehen" or len(t.split()) < 3:
        return None
    # If the user explicitly talks about "Claude / Cloud AI app" + a follow-up request ("open it and tell me..."), honour that app
    named = [k for k, pat in (("claude", rf"\b{_CLAUDE_REF}\b"), ("antigravity", r"\bantigravity\b"),
                              ("chatgpt", r"\bchatgpt\b"), ("gemini", r"\bgemini\b")) if re.search(pat, t)]
    if len(named) == 1 and len(t.split()) >= 6 and named[0] in have:  # "...and send it to Gemini in the browser"
        return named[0], text, True
    if mode in BRAIN_NAMES:
        picture = DRAW_JOB.search(t) and not BASIC_SHAPE.search(t)  # a scene or chart: your app plans it
        picture = picture or (drew_recently and DRAW_EDIT.search(t))  # "make the sun bigger": same app, same picture
        kind = (None if (PC_JOB.search(t) and not picture) or SMALL_TALK.fullmatch(t) or SELF_Q.search(t) or PC_STATE.search(t)
                or (DRAW_JOB.search(t) and not picture) or len(set(t.split())) < 3 else mode)
    else:
        kind = "antigravity" if CODE_JOB.search(t) else "claude" if THINK_JOB.search(t) else None
    if not kind:
        return None
    if kind not in have:  # the other one does both, if it's here (or ChatGPT/Gemini in her browser)
        kind = next((k for k in BRAIN_APPS if k in have), None)
    return (kind, text, False) if kind else None


def window_image(h):
    """A picture of one window even while others cover it (PrintWindow, PW_RENDERFULLCONTENT: Chromium apps draw
    into it). None when it's minimised. Pixels, like the rest of ZEHEN (the process is DPI-aware)."""
    from PIL import Image
    r = wintypes.RECT()
    if u32.IsIconic(h) or not ctypes.windll.user32.GetWindowRect(wintypes.HWND(h), ctypes.byref(r)):
        return None
    w, ht = r.right - r.left, r.bottom - r.top
    if w < 80 or ht < 80:
        return None
    gdi, user = ctypes.WinDLL("gdi32"), ctypes.WinDLL("user32")
    for f in (user.GetWindowDC, gdi.CreateCompatibleDC, gdi.CreateCompatibleBitmap, gdi.SelectObject):
        f.restype = ctypes.c_void_p  # handles are 64-bit: the default int would cut them
    user.GetWindowDC.argtypes = [wintypes.HWND]
    gdi.CreateCompatibleDC.argtypes = gdi.DeleteObject.argtypes = gdi.DeleteDC.argtypes = [ctypes.c_void_p]
    gdi.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    gdi.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user.PrintWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.UINT]
    user.ReleaseDC.argtypes = [wintypes.HWND, ctypes.c_void_p]
    gdi.GetDIBits.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                              ctypes.c_void_p, wintypes.UINT]
    hdc = user.GetWindowDC(h)
    mdc, bmp = gdi.CreateCompatibleDC(hdc), gdi.CreateCompatibleBitmap(hdc, w, ht)
    gdi.SelectObject(mdc, bmp)
    try:
        if not user.PrintWindow(h, mdc, 2):
            return None
        info = (ctypes.c_byte * 44)()  # BITMAPINFOHEADER (+ room for one colour): 32-bit, top-down
        ctypes.memmove(info, (ctypes.c_int32 * 5)(40, w, -ht, 1 | (32 << 16), 0), 20)
        buf = ctypes.create_string_buffer(w * ht * 4)
        if not gdi.GetDIBits(mdc, bmp, 0, ht, buf, info, 0):
            return None
        return Image.frombuffer("RGB", (w, ht), buf, "raw", "BGRX", 0, 1)
    finally:
        gdi.DeleteObject(bmp)
        gdi.DeleteDC(mdc)
        user.ReleaseDC(h, hdc)


def image_change(a, b):
    """How different two pictures of a window are, 0..255 per pixel on average, on a small grey copy: a blinking
    text cursor is ~0, a streaming answer adds whole words."""
    if a is None or b is None or a.size != b.size:
        return 255.0
    small = lambda im: np.asarray(im.convert("L").resize((160, 90)), np.float32)
    return float(np.abs(small(a) - small(b)).mean())


def _ag_controls(h):
    """Antigravity's chat, read through UI Automation: [(kind, name, control)] in reading order."""
    import uiautomation as auto
    out, t0 = [], time.monotonic()
    with uia_thread():
        for c, _ in auto.WalkControl(auto.ControlFromHandle(h), maxDepth=60):
            if time.monotonic() - t0 > 15:  # slower while she's busy talking: a cut-off read counts as unfinished
                break
            try:
                out.append((c.ControlTypeName, (c.Name or "").strip(), c))
            except Exception:
                continue
    return out


def ag_select_chat(h, title, items=None):
    """If Antigravity is showing another conversation, silently select ZEHEN's own thread in the sidebar."""
    if not title:
        return False
    cur = window_text(h)
    want = title.split(" / ")[-1].strip()
    if want and (want in cur or cur in title):
        return True
    items = items if items is not None else _ag_controls(h)
    link = next((c for k, n, c in items if k == "HyperlinkControl" and n and (n == want or want.startswith(n[:22]) or n.startswith(want[:22]))), None)
    if link is not None and ui_press(link):
        time.sleep(0.6)
        return True
    return False


def ag_send_box(h, new_chat=False, chat_title=None):
    """Antigravity's message box ("Message input"), after starting a new conversation (or returning to ZEHEN's thread); or None."""
    items = _ag_controls(h)
    if new_chat:
        trace("new chat pressed:", any(n == "New Conversation" for k, n, c in items))
        if any(ui_press(c) for k, n, c in items if n == "New Conversation"):  # the sidebar link; its label can't
            time.sleep(1.0)
            items = _ag_controls(h)
    elif chat_title and ag_select_chat(h, chat_title, items):
        items = _ag_controls(h)
    find = lambda its: next((c for k, n, c in its if k in ("ComboBoxControl", "EditControl") and "message" in n.lower()), None)
    for _ in range(6):  # a chat that was just opened draws its box a moment later: look again for up to 3 s
        if box := find(items):
            return box
        time.sleep(0.5)
        items = _ag_controls(h)
    if not new_chat and any(ui_press(c) for k, n, c in items if n == "New Conversation"):  # still none: a fresh chat
        trace("message box missing: started a new conversation instead")
        time.sleep(1.0)
        return find(_ag_controls(h))
    return None


# Drawing: one shape per line on a 1600 x 900 canvas (the shape of a screen), so any brain can write it (ZEHEN's own, Claude or Antigravity) and
# it survives being read back by OCR. ZEHEN draws it in Paint with real strokes, or pastes it into Excalidraw at once.
# Brain mode: Claude or Antigravity plans a task on your PC and ZEHEN does it, sending a screenshot after every round
# so the app sees what happened and decides what is next, until it is done (the same loop as ZEHEN's own planner).
# Token diet (audited: a 5-round task fell from ~32k to ~4k input tokens): no screenshot unless the app asks with
# "look" or a step failed, pictures at 1024 px (~790 tokens, not 1,844), only the installed apps that match the task,
# a short brief, up to 5 actions per reply, at most 5 rounds, and a repeated plan ends the task.
BRAIN_BRIEF = ("You plan, my PC assistant ZEHEN acts. Reply ONLY:\nSAY: <short line>\nDO: <action> <value> (one per "
               "line, up to 5: plan every step you can)\nDONE: yes|no\nActions: open_app, focus_window, open_url, "
               "search_web, type, press <keys>, window max|min|close, click <control name>, click_text <visible words>, "
               "ui_map, click_id <n>, fill_id <n>: <text>, scroll down|up <n>, wait <s>, tab, switch, play, read_screen, "
               "look (a screenshot comes next round: only when you must see), draw <a whole drawing: shapes separated by ; on "
               "a 1600 x 900 canvas, e.g. circle 800 450 200; rect 100 100 300 200; line 0 0 100 100; text 800 50 Hi. It "
               "replaces ZEHEN's last drawing in Paint, so to improve a drawing send the full better one>, powershell <cmd>. "
               "Never sign in, pay or delete without asking in SAY.\n")
BRAIN_NEXT = "\n(Result above. Next actions, or DONE: yes.)"
BRAIN_ROUNDS, BRAIN_SHOT = 5, 1024
BRAIN_STOP = {"open", "close", "play", "start", "launch", "click", "type", "search", "find", "show", "make", "with", "from",
              "into", "this", "that", "then", "some", "song", "songs", "music", "video", "videos", "please", "file",
              "files", "folder", "window", "page", "tab", "new", "and", "the", "for", "my", "app", "apps"}


def brain_apps(apps, text, n=12):
    """The installed apps whose names share a real word with the task ("Spotify", not "and" or "play")."""
    words = {w for w in re.findall(r"[a-z0-9]{3,}", fold(text)) if w not in BRAIN_STOP}
    return [name for name, _ in apps if words & set(re.findall(r"[a-z0-9]{3,}", fold(name)))][:n]
BRAIN_APPS = ("claude", "antigravity", "chatgpt", "gemini")
WAIT_LINES = ("Working it out…", "Still on it…", "Checking the details…", "Putting it together…")
MODEL_MODES = (("auto", "Auto"), ("fast", "Low"), ("best", "High"))  # which of the app's models: by job / quickest / strongest
BRAIN_MODES = (("off", "Off"), ("asked", "Asked"), ("always", "Always"))  # who plans PC tasks: never / "ask Claude to..." / all


DRAW_CW, DRAW_CH = 1600, 900  # the drawing canvas: as wide as a screen, so a picture fills Paint's whole page
DRAW_HELP = ("one shape per line, numbers on a 1600 x 900 canvas (x right 0-1600, y down 0-900): circle cx cy r | "
             "ellipse cx cy rx ry | "
             "line x1 y1 x2 y2 | arrow x1 y1 x2 y2 | rect x y w h | poly x1 y1 x2 y2 x3 y3 ... (open path) | "
             "polygon x1 y1 x2 y2 x3 y3 ... (closed) | curve x1 y1 x2 y2 x3 y3 ... (a smooth line through the points) | "
             "blob x1 y1 x2 y2 x3 y3 ... (a smooth closed shape through the points) | text x y words (centred on x y). "
             "Colour, only when asked for colour or a painting: end a shape with fill <colour> and/or color <colour> "
             "(CSS colour names or #hex), and list shapes back to front, as fills cover what's behind. Paint has a box "
             "of about 20 basic colours, so use bright, clearly different ones (sky blue, gold, orange, green, brown, "
             "pink...): never a near-black or very dark background or large dark area, it comes out solid black")
DRAW_BRIEF = ("\n\n(ZEHEN, my assistant, will draw your answer for me in Paint. Never create or generate an image, and "
              "don't use an image tool: reply in plain text with ONLY a drawing script, no other words: "
              + DRAW_HELP + ". Separate shapes with ; or new lines. Draw it like a picture-book illustration: 15 to 40 "
              "shapes with real details (a house: walls, roof, door and knob, windows with panes, chimney, path), using "
              "the whole canvas. To change an earlier drawing, send the whole new version: it's repainted. Sketch like a person: curve and blob for anything natural or soft (clouds, trees, bushes, "
              "hills, smoke, faces, hair, animals, petals, water), straight lines and rects only for built things. "
              "A scene fills the canvas edge to edge, its background first. Lines show through fills: no hill or ground line drawn across the house, and a full-canvas "
              "sky or ground box only when it's filled with colour.)")
DRAW_SYSTEM = ("You are an illustrator for a drawing robot. Reply with ONLY a drawing script, nothing else: " + DRAW_HELP
               + ". Draw like a picture-book illustration with 20 to 40 shapes and real details, using the whole canvas. "
               "Never draw a shape across another (a full-canvas box behind things only when it's filled with colour). "
               "Sketch like a person: curve and blob for anything natural or soft, straight lines only for built things. "
               "Example, a house:\nline 64 792 1536 792\nrect 400 423 800 369\npolygon 320 432 800 198 1280 432\n"
               "rect 992 243 96 117\ncurve 1040 230 1008 194 1080 166 1040 126 1104 86\nrect 720 612 160 180\n"
               "circle 851 702 8\nrect 480 486 176 90\nline 568 486 568 576\nline 480 531 656 531\nrect 944 486 176 90\n"
               "line 1032 486 1032 576\nline 944 531 1120 531\npoly 752 792 688 891\npoly 848 792 912 891\ncircle 240 135 57\n"
               "line 240 54 240 27\nline 384 135 432 135\nline 344 76 384 54\npoly 1376 792 1384 630\npoly 1416 792 1408 630\n"
               "blob 1392 468 1504 504 1536 576 1440 630 1328 621 1264 558 1304 495\n"
               "curve 0 792 192 774 400 788\ncurve 1200 788 1408 774 1600 792")
CAN_DO = ("I run your PC by voice. I open apps and websites, click, type, fill in forms, read your screen, manage "
          "windows and files, play music and videos, and do whole tasks step by step. Bigger jobs, like writing, research "
          "or code, I hand to your own Claude or Antigravity and do the steps on your PC. I can paint and draw diagrams too, "
          "in English or Hindi. Just tell me what you need.")
# the follow-up brief: short, yet whole on its own. Claude keeps whatever chat you last opened, so "same format as
# before" could land in a chat that never saw the format (it answered "paste it once"): the grammar always goes along
DRAW_SHORT = ("\n\n(ZEHEN draws your reply in Paint: no image generation, plain text with ONLY a drawing script, one shape per line, on a 1600 x 900 canvas: "
              "circle cx cy r | ellipse cx cy rx ry | line x1 y1 x2 y2 | rect x y w h | polygon, curve or blob x1 y1 x2 y2 "
              "x3 y3 ... | text x y words. Colour: end a shape with fill <colour> and/or color <colour>; list shapes back "
              "to front; bright, clearly different colours, never a dark background (Paint turns it solid black). "
              "To change your last drawing, send the whole new version: I repaint it.)")
NEW_PICTURE = re.compile(r"\b(?:new|another|fresh|blank|separate|second)\s+(?:painting|picture|drawing|canvas|page|"
                         r"paint|one|sketch|image)\b")
DRAW_EDIT = re.compile(r"\b(?:make|change|add|remove|erase|delete|move|put|replace|recolou?r|colou?r|fill|bigger|"
                       r"smaller|larger|darker|brighter|redraw|fix|improve|better|more|less|instead|without)\b")
BASIC_SHAPE = re.compile(r"\b(?:circle|circles|square|squares|rectangle|triangle|line|lines|arrow|star|oval|ellipse|"
                         r"box|dot|spiral|hexagon|pentagon)\b")
DRAW_JOB = re.compile(r"\b(?:draw|drawing|sketch|diagram|illustrat\w*|doodle|paint (?:a|an|me))\b|\bdraw(?!er|n\b|s\b)[a-z]{3,}"
                      r"|\b(?:make|create|put|add)\b.*\b(?:circle|square|triangle|star|clock|house|tree|shape|picture|"
                      r"smiley|face|flower|car|cat|dog|sun|heart|arrow|box)\b.*\b(?:paint|painting|canvas|excalidraw|whiteboard)\b"
                      r"|\b(?:in|on|open|opening) (?:ms |microsoft )?(?:paint|painting|excalidraw|the canvas|the whiteboard)\b.*\b(?:make|create|add)\b"
                      r"|\b(?:make|create|add|put)\s+(?:a|an|another|one|two|three|some)?\s*(?:perfect\s+|big\s+|small\s+)?"
                      r"(?:circles?|squares?|triangles?|stars?|rectangles?|ovals?|lines?|arrows?|boxes|box|hearts?)\b")
_DRAW_NAMES = {"rectangle": "rect", "box": "rect", "square": "rect", "polyline": "poly", "path": "poly",
               "label": "text", "write": "text"}
_DRAW_NEED = {"circle": 3, "ellipse": 4, "line": 4, "arrow": 4, "rect": 4}
_DRAW_STYLE = re.compile(r"\b(fill|colou?r|stroke|outline)\s*[:=]?\s*(#[0-9a-f]{6}\b|#[0-9a-f]{3}\b|[a-z]+"
                         r"(?:[ -](?!fill\b|colou?r\b|stroke\b|outline\b)[a-z]+)?)", re.I)


def css_color(name):
    """'dark green', 'skyblue', '#FA0' -> '#rrggbb' (None if it isn't a colour)."""
    from PIL import ImageColor
    words = name.strip().lower()
    for cand in (re.sub(r"[\s-]+", "", words), words.split()[0] if words.split() else ""):
        try:
            return "#%02x%02x%02x" % ImageColor.getrgb(cand)[:3]
        except ValueError:
            continue
    return None


def draw_style(words):
    """A shape's (outline, fill) colours as '#rrggbb' or None."""
    get = lambda k: (re.search(k + r"=(#[0-9a-f]{6})", words or "") or [None, None])[1]
    return get("color"), get("fill")


def parse_draw(script):
    """A drawing script -> [(kind, numbers, words)]. Forgiving: shapes split by new lines or ';', commas and
    brackets ignored, words before the shape name skipped, and O / l read as 0 / 1 in numbers (OCR)."""
    shapes = []
    script = re.sub(r"\s+(?=(?:circle|ellipse|line|arrow|rect|rectangle|box|square|poly|polyline|path|curve|blob|"
                    r"polygon|text|label)\s+-?\d)", "\n", str(script or ""), flags=re.I)  # an app's answer read as one line
    for raw in re.split(r"[\n;]+|\s\|\s", script):  # " | " between shapes, as Groq writes it
        m = re.search(r"\b(circle|ellipse|line|arrow|rect|rectangle|box|square|poly|polyline|path|curve|blob|polygon|"
                      r"text|label|write)\b(.*)", raw, re.I)
        if not m:
            continue
        kind, rest = _DRAW_NAMES.get(m[1].lower(), m[1].lower()), m[2]
        style = {}
        for k, c in _DRAW_STYLE.findall(rest):
            if hx := css_color(c):
                style["fill" if k.lower() == "fill" else "color"] = hx
        rest = _DRAW_STYLE.sub(" ", rest)  # colour names hold letters read as numbers (O, l)
        look = " ".join(f"{k}={v}" for k, v in sorted(style.items()))
        if kind == "text":
            mm = re.match(r"[\s,:(\[]*(-?\d+(?:\.\d+)?)[\s,]+(-?\d+(?:\.\d+)?)[\s,:)\]]+(.+)", rest)
            words = mm and mm[3].strip(" \"'`")
            if words:
                shapes.append(("text", [float(mm[1]), float(mm[2])], words[:60]))
            continue
        nums = [min(1700.0, max(-100.0, float(n))) for n in re.findall(r"-?\d+(?:\.\d+)?",
                                                                        re.sub(r"[Oo]", "0", re.sub(r"[lI|]", "1", rest)))]
        if kind in _DRAW_NEED and len(nums) >= _DRAW_NEED[kind]:
            shapes.append((kind, nums[:_DRAW_NEED[kind]], look))
        elif kind in ("poly", "polygon", "curve", "blob") and len(nums) >= 4:
            shapes.append((kind, nums[:len(nums) // 2 * 2][:80], look))
    return shapes[:200]


def draw_bounds(shapes):
    """Every x and every y a drawing reaches: ([xs], [ys])."""
    xs, ys = [], []
    for kind, n, _ in shapes:
        if kind in ("circle", "ellipse"):
            rx, ry = (n[2], n[2]) if kind == "circle" else (n[2], n[3])
            xs += [n[0] - rx, n[0] + rx]; ys += [n[1] - ry, n[1] + ry]
        elif kind == "rect":
            xs += [n[0], n[0] + n[2]]; ys += [n[1], n[1] + n[3]]
        else:
            xs += n[0::2]; ys += n[1::2]
    return xs, ys


def hotkey_code(*vks):
    """Press keys (virtual-key codes) with their real scan codes: web apps read the physical key (event.code), so
    Excalidraw's Shift+1 needs it where Ctrl+V doesn't."""
    for vk in vks:
        u32.keybd_event(vk, u32.MapVirtualKeyW(vk, 0), 0, 0)
    for vk in reversed(vks):
        u32.keybd_event(vk, u32.MapVirtualKeyW(vk, 0), 2, 0)  # KEYEVENTF_KEYUP


def real_escape(vk, flags):
    """Is this key event you pressing Esc? Windows marks keys a program sends (hers too) as injected."""
    return vk == 0x1B and not flags & 0x10  # LLKHF_INJECTED


def watch_escape(on_escape):
    """Call on_escape() whenever you press Esc on your keyboard (her own Esc presses don't count)."""
    if sys.platform != "win32":
        return
    def run():
        lresult = ctypes.c_ssize_t
        proc_t = ctypes.WINFUNCTYPE(lresult, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

        class KBD(ctypes.Structure):
            _fields_ = [("vk", wintypes.DWORD), ("scan", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]
        user = ctypes.WinDLL("user32", use_last_error=True)  # its own handle: the hook's signatures stay here
        user.SetWindowsHookExW.argtypes = [ctypes.c_int, proc_t, wintypes.HINSTANCE, wintypes.DWORD]
        user.SetWindowsHookExW.restype = wintypes.HHOOK
        user.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user.CallNextHookEx.restype = lresult

        def proc(code, wparam, lparam):
            if code == 0 and wparam in (0x100, 0x104):  # WM_KEYDOWN, WM_SYSKEYDOWN
                k = ctypes.cast(lparam, ctypes.POINTER(KBD)).contents
                if real_escape(k.vk, k.flags):
                    threading.Thread(target=on_escape, daemon=True).start()  # the hook returns at once
            return user.CallNextHookEx(None, code, wparam, lparam)
        cb = proc_t(proc)
        if not user.SetWindowsHookExW(13, cb, None, 0):  # WH_KEYBOARD_LL; Esc still reaches your app as usual
            return
        msg = wintypes.MSG()
        while user.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
    threading.Thread(target=run, daemon=True, name="escape").start()


def board_spot(img, new_wh, old_h, ui=(70, 165, 70, 80), gap=60):
    """Where the next drawing goes on an Excalidraw board (pixels in img, the board's window): to the right of
    everything on it, level with it. new_wh is the new drawing's size and old_h the tallest earlier one's, in the
    board's own units, so their sizes on screen compare. None when there's no room: zoom out and look again."""
    a = np.asarray(img.convert("RGB")).astype(np.int16)
    l, t, r, b = ui[0], ui[1], a.shape[1] - ui[2], a.shape[0] - ui[3]  # past its toolbars and corner buttons
    area = a[t:b, l:r]
    corners = np.concatenate([c.reshape(-1, 3) for c in (area[:24, :24], area[:24, -24:], area[-24:, :24], area[-24:, -24:])])
    vals, counts = np.unique(corners, axis=0, return_counts=True)
    bg = vals[counts.argmax()]  # the board's own colour from its empty corners (a drawing may have a backdrop)
    ys, xs = np.nonzero(np.abs(area - bg).sum(axis=2) > 40)  # the board's own colour, light or dark theme
    if not len(xs):
        return (l + r) // 2, (t + b) // 2
    zoom = (ys.max() - ys.min() + 1) / max(old_h, 1.0)
    w = new_wh[0] * zoom
    cx = l + xs.max() + gap + w / 2
    if cx + w / 2 > r or new_wh[1] * zoom > b - t:
        return None
    return int(cx), int(t + (ys.min() + ys.max()) / 2)


def fit_drawing(shapes, margin=60):
    """Scale and centre the whole drawing to fill the 1600 x 900 canvas (keeping its shape), so "a house" drawn small
    in a corner comes out big in the middle, and a scene drawn edge to edge stays edge to edge. Text keeps its size."""
    xs, ys = draw_bounds(shapes)
    if not xs:
        return shapes
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    if w >= DRAW_CW * 0.9 and h >= DRAW_CH * 0.9:
        margin = 0  # a whole scene, background and all: the whole page
    k = min((DRAW_CW - 2 * margin) / max(w, 1.0), (DRAW_CH - 2 * margin) / max(h, 1.0))
    ox, oy = DRAW_CW / 2 - (min(xs) + w / 2) * k, DRAW_CH / 2 - (min(ys) + h / 2) * k
    X, Y = (lambda v: v * k + ox), (lambda v: v * k + oy)
    out = []
    for kind, n, words in shapes:
        if kind == "circle":
            out.append((kind, [X(n[0]), Y(n[1]), n[2] * k], words))
        elif kind == "ellipse":
            out.append((kind, [X(n[0]), Y(n[1]), n[2] * k, n[3] * k], words))
        elif kind == "rect":
            out.append((kind, [X(n[0]), Y(n[1]), n[2] * k, n[3] * k], words))
        else:
            out.append((kind, [X(v) if i % 2 == 0 else Y(v) for i, v in enumerate(n)], words))
    return out


def smooth_path(pts, closed=False, steps=10):
    """A smooth curve through every point (Catmull-Rom), the way a hand sketches it: no corners."""
    if len(pts) < 3:
        return list(pts)
    ring = [pts[-1]] + pts + pts[:2] if closed else [pts[0]] + pts + [pts[-1]]
    out = []
    for i in range(1, len(ring) - 2):
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = ring[i - 1:i + 3]
        for s in range(steps):
            t = s / steps
            out.append(tuple(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t
                                    + (3 * b - a - 3 * c + d) * t ** 3) for a, b, c, d in ((x0, x1, x2, x3), (y0, y1, y2, y3))))
    return out + [pts[0] if closed else pts[-1]]


def draw_paths(shapes):
    """Every shape as stroke(s) of canvas points, plus the texts: ([[(x, y), ...], ...], [(x, y, words)])."""
    strokes, texts = [], []
    for kind, n, words in shapes:
        if kind in ("circle", "ellipse"):
            rx, ry = (n[2], n[2]) if kind == "circle" else (n[2], n[3])
            strokes.append([(n[0] + rx * math.cos(a / 36 * math.pi), n[1] + ry * math.sin(a / 36 * math.pi))
                            for a in range(73)])
        elif kind == "rect":
            x, y, w, h = n
            strokes.append([(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)])
        elif kind in ("line", "arrow", "poly", "polygon"):
            pts = list(zip(n[0::2], n[1::2]))
            strokes.append(pts + [pts[0]] if kind == "polygon" else pts)
            if kind == "arrow":  # two short strokes for the head
                (x1, y1), (x2, y2) = pts[0], pts[-1]
                a, k = math.atan2(y2 - y1, x2 - x1), min(30.0, math.hypot(x2 - x1, y2 - y1) / 3)
                for d in (2.6, -2.6):
                    strokes.append([(x2, y2), (x2 + k * math.cos(a + d), y2 + k * math.sin(a + d))])
        elif kind in ("curve", "blob"):
            strokes.append(smooth_path(list(zip(n[0::2], n[1::2])), kind == "blob"))
        elif kind == "text":
            texts.append((n[0], n[1], words))
    return strokes, texts


def excalidraw_clip(shapes, scale=0.8):
    """The shapes as Excalidraw's own clipboard JSON (tested on excalidraw.com: Ctrl+V draws them all at once)."""
    els, S = [], (lambda v: round(v * scale, 1))
    for i, (kind, n, words) in enumerate(shapes):
        line, fill = draw_style(words) if kind != "text" else (None, None)
        base = {"id": f"zehen{i}x{random.randrange(1 << 30)}", "seed": random.randrange(1 << 30),
                "strokeColor": line or "#1e1e1e", "backgroundColor": fill or "transparent", "fillStyle": "solid",
                "strokeWidth": 2, "roughness": 1}
        if kind in ("circle", "ellipse"):
            rx, ry = (n[2], n[2]) if kind == "circle" else (n[2], n[3])
            els.append({**base, "type": "ellipse", "x": S(n[0] - rx), "y": S(n[1] - ry), "width": S(2 * rx),
                        "height": S(2 * ry)})
        elif kind == "rect":
            x, y, w, h = n
            els.append({**base, "type": "rectangle", "x": S(min(x, x + w)), "y": S(min(y, y + h)), "width": S(abs(w)),
                        "height": S(abs(h))})
        elif kind == "text":
            fs = 20
            w = round(fs * sum(0.36 if c == " " else 0.74 if c.isupper() or c.isdigit() else 0.6 for c in words), 1)
            h = fs * 1.25  # wide enough for capitals, or Excalidraw cuts the ends off
            els.append({**base, "type": "text", "x": round(S(n[0]) - w / 2, 1), "y": round(S(n[1]) - h / 2, 1),
                        "width": w, "height": h, "text": words, "originalText": words, "fontSize": fs, "fontFamily": 5,
                        "textAlign": "center", "verticalAlign": "middle", "lineHeight": 1.25, "autoResize": True})
        else:
            pts = list(zip(n[0::2], n[1::2])) + ([(n[0], n[1])] if kind in ("polygon", "blob") else [])
            rel = [[S(x - pts[0][0]), S(y - pts[0][1])] for x, y in pts]
            xs, ys = [p[0] for p in rel], [p[1] for p in rel]
            els.append({**base, "type": "arrow" if kind == "arrow" else "line", "x": S(pts[0][0]), "y": S(pts[0][1]),
                        "width": max(xs) - min(xs), "height": max(ys) - min(ys), "points": rel,
                        **({"endArrowhead": "arrow", "startArrowhead": None} if kind == "arrow" else {}),
                        **({"roundness": {"type": 2}} if kind in ("curve", "blob") else {}),
                        **({"polygon": True} if kind in ("polygon", "blob") else {})})  # closed, so its fill shows
    return json.dumps({"type": "excalidraw/clipboard", "elements": els, "files": {}})


def paint_tools(h):
    """Paint's Pencil, Fill and Text buttons and its palette, read once: ({name: (x, y)}, [((r, g, b), (x, y))])."""
    import uiautomation as auto
    tools, items, picks = {}, [], []
    with uia_thread():
        for c, _ in auto.WalkControl(auto.ControlFromHandle(h), maxDepth=30):
            try:
                k, n, r = c.ControlTypeName, c.Name or "", c.BoundingRectangle
            except Exception:
                continue
            mid = ((r.left + r.right) // 2, (r.top + r.bottom) // 2)
            if k == "ButtonControl" and n in ("Pencil", "Fill", "Text"):
                tools.setdefault(n, mid)
            elif k == "RadioButtonControl" and re.match(r"colou?r [12]\b", n, re.I):
                picks.append(r)  # "Colour 1: Black", "Colour 2: White": the palette sits right beside them
            elif k == "ListItemControl" and n and n != "Empty":
                items.append((r.left, r.top, r.bottom, mid))
    if not picks:
        return tools, []  # the Shapes gallery is list items too: without the colour pickers, no guessing
    right, top, bottom = max(r.right for r in picks), min(r.top for r in picks), max(r.bottom for r in picks)
    found = [mid for l, t, b, mid in items if right <= l <= right + 60 * 12 and t >= top - 8 and b <= bottom + 8]
    if not found:
        return tools, []
    img, (l, t, _, _) = screen_shot(front_window_rect())
    return tools, [(img.getpixel((x - l, y - t))[:3], (x, y)) for x, y in found]  # the swatch's real colour


def nearest_color(want, colors):
    """Index of the colour in colors that looks closest to want (RGB tuples), judged in Lab, as eyes see it. A real
    colour, however dark, keeps its hue: Paint's 20 have no forest green, and black would turn every tree black."""
    lab = cv2.cvtColor(np.array([[want] + list(colors)], np.float32) / 255, cv2.COLOR_RGB2LAB)[0]  # true L*a*b*
    d = ((lab[1:] - lab[0]) ** 2).sum(axis=1)
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    if chroma[0] > 15 and (chroma[1:] > 15).any():
        hue = np.arctan2(lab[:, 2], lab[:, 1])
        dh = np.abs((hue[1:] - hue[0] + np.pi) % (2 * np.pi) - np.pi)  # radians apart on the colour wheel
        d = np.where(chroma[1:] > 15, dh * 100 + np.abs(lab[1:, 0] - lab[0, 0]) * 0.5, np.inf)
    return int(np.argmin(d))


def paint_fill_seeds(img, outline, origin=(0, 0)):
    """Where to pour Paint's Fill so it colours inside the outline and never spills: one point per piece of the
    inside that other lines cut it into. img is the canvas as it looks now; outline in the same pixels + origin."""
    arr = np.ascontiguousarray(np.asarray(img.convert("RGB")))
    H, W = arr.shape[:2]
    inside = np.zeros((H, W), np.uint8)
    cv2.fillPoly(inside, [np.array([(x - origin[0], y - origin[1]) for x, y in outline], np.int32)], 1)
    area = int(inside.sum())
    inner = cv2.erode(inside, np.ones((5, 5), np.uint8)) > 0
    if not inner.any():
        return []
    vals, counts = np.unique(arr[inner].reshape(-1, 3), axis=0, return_counts=True)
    free = inner & (arr == vals[counts.argmax()]).all(axis=2)  # what fills most of it (white page, black sky...): not lines
    seen, seeds = np.zeros((H + 2, W + 2), np.uint8), []
    for _ in range(12):
        left = np.argwhere(free & (seen[1:-1, 1:-1] == 0))
        if not len(left):
            break
        y, x = left[len(left) // 2]
        mask = np.zeros((H + 2, W + 2), np.uint8)
        cv2.floodFill(arr.copy(), mask, (int(x), int(y)), (0, 0, 0), (0, 0, 0), (0, 0, 0),
                      8 | cv2.FLOODFILL_MASK_ONLY | (1 << 8))  # 8-way and exact, as Paint pours (it slips through
        # the diagonal steps of a line one pixel wide)
        seen |= mask
        piece = mask[1:-1, 1:-1] > 0
        n = int(piece.sum())
        if n >= max(12, area * 0.004) and (piece & (inside == 0)).sum() <= n * 0.02:  # a gap would spill out
            seeds.append((int(x) + origin[0], int(y) + origin[1]))
    return seeds


def fill_spilled(before, after, outline, origin=(0, 0)):
    """True when a fill coloured the canvas outside its shape (a gap Paint found): before/after screenshots."""
    a, b = np.asarray(before.convert("RGB")), np.asarray(after.convert("RGB"))
    if a.shape != b.shape:
        return True
    inside = np.zeros(a.shape[:2], np.uint8)
    cv2.fillPoly(inside, [np.array([(x - origin[0], y - origin[1]) for x, y in outline], np.int32)], 1)
    inside = cv2.dilate(inside, np.ones((7, 7), np.uint8))
    out = (np.abs(a.astype(np.int16) - b) > 32).any(axis=2) & (inside == 0)  # a real spill is a new colour,
    # not a glow or a shadow shifting a little
    for x0, y0, x1, y1 in list(_hud_boxes) + ([tuple(_agent_box)] if _agent_box else []):  # her own pill, captions
        out[max(0, int(y0 - origin[1])):max(0, int(y1 - origin[1])),  # and cursor move on their own: not a spill
            max(0, int(x0 - origin[0])):max(0, int(x1 - origin[0]))] = False
    return int(out.sum()) > max(40, a.shape[0] * a.shape[1] // 400)


def paint_canvas(rect):
    """The white drawing area inside Paint's window (screen pixels), found in a screenshot: Paint's canvas is the
    one large pure-white block; its toolbars and background are tinted."""
    from PIL import ImageGrab
    l, t = rect[:2]
    white = np.asarray(ImageGrab.grab(bbox=rect).convert("RGB")).min(axis=2) >= 251
    seen = np.ones_like(white)  # her own pill, captions and task card over the page: not counted either way
    for x0, y0, x1, y1 in list(_hud_boxes):  # (screen_shot paints them black: the card read as the page's edge)
        seen[max(0, y0 - t):max(0, y1 - t), max(0, x0 - l):max(0, x1 - l)] = False
    def share(rows=None, axis=1):  # the white share of what can be seen, per row (axis=1) or column (axis=0)
        w, s_ = (white, seen) if rows is None else (white[rows], seen[rows])
        vis = s_.sum(axis=axis)
        return np.where(vis > 0, (w & s_).sum(axis=axis) / np.maximum(vis, 1), 1.0)
    def longest(flags):
        best, start = (0, 0), None
        for i, f in enumerate(list(flags) + [False]):
            if f and start is None:
                start = i
            elif not f and start is not None:
                best, start = max(best, (i - start, start)), None
        return best[1], best[1] + best[0]
    y0, y1 = longest(share(axis=1) > 0.3)
    x0, x1 = longest(share(slice(y0, y1), axis=0) > 0.9) if y1 > y0 else (0, 0)
    if x1 - x0 < 120 or y1 - y0 < 120:
        return None
    return l + x0 + 4, t + y0 + 4, l + x1 - 4, t + y1 - 4


AI_BRIEF = ("\n\n(Asked by voice through ZEHEN, my assistant, who says your reply aloud as her own. Answer as her: never "
            "say you are Antigravity, Claude, ChatGPT, Gemini or an AI model. Be fast: the answer first, in one to three "
            "short plain sentences, no markdown or lists unless I ask. A question gets answered straight from what you know: "
            "don't open files, run tools or search unless I ask for real work. A picture I attach is my screen right now. "
            "For real work, do it, then say in one line what you did.)")
# what is open on this PC: she can read it, an app in the browser can't ("I can't see any tabs")
PC_STATE = re.compile(r"\b(?:which|what|how many|list|name|tell me)\b.*\b(?:tabs?|windows?|apps?|programs?)\b.*"
                      r"\b(?:open|opened|running)\b|\b(?:can|do) you see (?:my|the|what)\b|"
                      r"\bwhat(?:'s| is) (?:open |up )?on (?:my|the) (?:screen|desktop|taskbar)\b")
LOOK_Q = re.compile(r"\b(?:see|look|looking|screen|showing|display(?:ed)?|visible|picture|image)\b")
APP_WORDS = re.compile(r"\b(?:antigravity|claude|gemini|chatgpt|openai|anthropic|deepmind|language model|coding (?:agent|assistant))\b", re.I)
# questions about ZEHEN herself: she answers those, not the app (it would describe itself)
SELF_Q = re.compile(r"\b(?:what (?:can|do) you do|what you can do|what can i ask you|what are you able to do|what (?:stuff|things) (?:can|do) you|how (?:do )?you work|who are you|"
                    r"what are you|about yourself|what (?:can|does) zehen do|your (?:features|abilities|skills))\b")
AI_MODELS = {}  # the models each app offers, read from its own menu: {"antigravity": ["Gemini 4 Neon Medium", ...]}
_TIER = {"low": 0, "flash": 0, "fast": 0, "lite": 0, "medium": 1, "high": 2, "pro": 2, "thinking": 2, "max": 3}


def model_name(item):
    """'Gemini 4 Carbon High For your hardest, long-horizon tasks' -> 'Gemini 4 Carbon High' (menu text to a name)."""
    m = re.match(r"(.+?\b(?:Low|Medium|High|Fast|Flash|Lite|Pro|Max|Thinking)\b)", item)
    return (m[1] if m else " ".join(item.split()[:4])).strip()


def pick_model(names, want):
    """Which of the app's models: a name you chose, or 'fast' (lowest tier) / 'best' (highest). Index or None."""
    if want in names:
        return names.index(want)
    if not names or want not in ("fast", "best"):
        return None
    tier = [max([_TIER[w] for w in n.lower().replace("(", " ").replace(")", " ").split() if w in _TIER] or [1])
            for n in names]  # only the words that say a speed: "Gemini" and "4" say nothing
    return (tier.index(min(tier)) if want == "fast" else tier.index(max(tier)))


def ag_pick_model(h, want):
    """Set the model of this Antigravity chat in its own menu (it applies to that chat only), while the window is
    hidden. Remembers the models it offers in AI_MODELS for the panel."""
    btn = next((c for k, n, c in _ag_controls(h) if n.startswith("Select model")), None)
    if btn is None:
        return
    current = (re.search(r"current: (.+?)(?:\.(?:\s|$)|$)", btn.Name or "") or [None, ""])[1].strip()  # "5.5" keeps its dot
    import uiautomation as auto
    try:  # its menus open from the keyboard (a plain "press" doesn't open them): focus the button, then Enter
        btn.SetFocus()
        time.sleep(0.15)
        focused = (auto.GetFocusedControl().Name or "").startswith("Select model")
    except Exception:
        focused = False
    if focused:
        pyautogui.press("enter")
    elif not ui_press(btn):
        return
    menu = lambda: [(model_name(n), c) for k, n, c in _ag_controls(h) if k == "MenuItemControl" and re.search(
        r"gemini|claude|gpt|sonnet|opus|flash|pro\b", n, re.I) and not re.match(r"google ai\b", n, re.I)]  # a plan
    t0, items = time.monotonic(), []
    while not items and time.monotonic() - t0 < 3:  # it takes a moment to open
        time.sleep(0.25)
        items = menu()
    trace("model menu", "open" if items else "didn't open", "| focused button:", focused)
    if items:
        AI_MODELS["antigravity"] = [n for n, _ in items]
        i = pick_model(AI_MODELS["antigravity"], want)
        trace("models", AI_MODELS["antigravity"], "current", current, "want", want, "->", i)
        if i is not None and items[i][0] != current:
            ui_press(items[i][1])
    for _ in range(4):  # closed before anything is typed: an open menu swallows the Enter
        time.sleep(0.3)
        if not menu():
            return
        pyautogui.press("esc")


def _flat(t):
    return " ".join(re.sub(r"[\"'“”‘’]", " ", t).lower().split())


def _echo(text, sent):
    """Is this text just what she sent (or a piece of it), shown back? Exact pieces, or a long text nearly all of
    whose words are hers."""
    if not sent:
        return False
    if _flat(text) in _flat(sent):
        return True
    if len(parse_draw(text)) >= 3:  # a drawing script reuses her shape words and your words: it's the answer
        return False
    words, mine = re.findall(r"[a-z0-9]+", text.lower()), set(re.findall(r"[a-z0-9]+", sent.lower()))
    return len(words) >= 6 and sum(w in mine for w in words) >= 0.8 * len(words)


def _find_sent_idx(items, box, sent):
    """Find the user's sent prompt bubble above the input box, forgiving line wraps or long voice transcripts."""
    norm = " ".join(sent.split())
    if not norm:
        return None
    for span in (40, 22):
        key = norm[:span].lower()
        if key:
            hit = max((i for i, (k, n, _) in enumerate(items[:box]) if key in " ".join(n.split()).lower()), default=None)
            if hit is not None:
                return hit
    toks = [w for w in re.findall(r"[a-z0-9]+", norm.lower()) if len(w) > 2][:6]
    if len(toks) >= 3:
        return max((i for i, (k, n, _) in enumerate(items[:box])
                    if k == "TextControl" and sum(w in n.lower() for w in toks) >= max(3, len(toks) - 1)), default=None)
    return None


def ag_live_step(items, start, box):
    """Extract the human-readable live step Antigravity is executing right now (for the pill and live step card)."""
    latest = ""
    has_words = False
    for k, n, _ in items[start + 1:box]:
        s = " ".join((n or "").split()).strip()
        if not s:
            continue
        if k == "ButtonControl":
            if m := re.match(r"((?:Running|Reading|Searching|Editing|Writing|Creating|Analyzing|Analysing|Exploring|"
                             r"Planning|Browsing|Viewing|Listing|Checking)\b.+?)(?:\s+\d+s)?$", s, re.I):
                latest = fit(m[1].strip(" ·›>"), 34)
            elif m := re.match(r"Thinking(?:\s+for)?\s+(\d+s)", s, re.I):
                latest = f"Reasoning deeply · {m[1]}"
        elif k == "TextControl":
            if m := re.match(r"Thinking(?:\s+for)?\s+(\d+s)", s, re.I):
                latest = latest or f"Reasoning · {m[1]}"
            elif s.lower() in ("thinking", "agent working", "working"):
                latest = latest or "Thinking through request…"
            elif not AG_LABEL.fullmatch(s) and not AG_STEP_LABEL.fullmatch(s) and "Asked by voice through ZEHEN" not in s:
                has_words = True
    if has_words and not latest:
        return "Writing final answer…"
    return latest or "Thinking…"


def ag_reply(h, sent, whole="", out_step=None):
    """(finished?, the answer) for the request that starts with `sent`, from Antigravity's chat: the text after your
    message up to the row of reply buttons (Copy, Fork...) it shows only once the answer is complete."""
    items = _ag_controls(h)
    box = next((i for i, (k, n, _) in enumerate(items) if k == "ComboBoxControl" and "message" in n.lower()), len(items))
    start = _find_sent_idx(items, box, sent)
    if start is None:  # (only the chat above the message box: a pop-up below it can repeat your words)
        return None, ""  # not in the chat (yet)
    mine = next((i for i in range(start + 1, box) if items[i][1] == "Undo to this point"), None)
    if mine is None:
        return False, ""  # your message is still being drawn: everything after it so far is still yours
    start = mine  # the rest of your message (her brief, screen text) isn't the answer
    if any(AG_NO_CREDITS.search(n) for _, n, _ in items[start + 1:box]):
        return True, NO_CREDITS
    if out_step is not None:
        out_step.append(ag_live_step(items, start, min(box, len(items))))
    if box == len(items):  # the read stopped before the message box (a slow moment): its Cancel button is unseen
        trace("partial read:", len(items), "controls")
        return False, ""
    worked = [i for i in range(start, box) if items[i][0] == "ButtonControl" and items[i][1].startswith("Worked for")]
    if worked:
        start = worked[-1]  # when a "Worked for Xs" accordion exists, the final answer sits right after the last one
    elif any((k == "ButtonControl" and AG_STEP.match(n)) or (k == "TextControl" and AG_STEP_LABEL.fullmatch(n.strip()))
             for k, n, _ in items[start + 1:box]):
        return False, ""  # still inside an active step ("Thinking 9s", "Running ... 12s"); quick replies skip "Worked for"
    words, done, cancelled = [], False, False
    for k, n, _ in items[start + 1:]:
        if n.startswith("User cancelled"):  # you stopped it in the app: she stops too
            cancelled = True
        if n == "Response actions":  # it shows one after each step too: finished only if nothing follows it
            done = True
            continue
        if k == "ComboBoxControl":
            break  # the message box: the end of the chat
        step = k == "ButtonControl" and AG_STEP.match(n)  # a step it's working on ("Running search ... 31s")
        text = (k == "TextControl" and n and n not in words[-1:] and not AG_LABEL.fullmatch(n)
                and not AG_STEP_LABEL.fullmatch(n.strip()) and "Asked by voice through ZEHEN" not in n
                and not _echo(n, whole))  # what she sent, echoed back: never the answer
        if done and (step or text):
            words, done = [], False  # more came after that row: it's still going, and only the last part is the answer
        if text:
            words.append(n)
    if any(k == "ButtonControl" and AG_BUSY.search(n) for k, n, _ in items):
        if out_step is not None and words:
            out_step[:] = ["Writing answer…"]
        return False, " ".join(" ".join(words).split())  # still working, whatever the chat shows so far
    if done and cancelled and not words:
        return True, "Stopped."
    return done and bool(words), " ".join(" ".join(words).split())


NO_CREDITS = "\x00no credits"  # what ag_reply returns when the app has no credits left for it
AG_NO_CREDITS = re.compile(r"credits? balance is too low|insufficient (?:ai )?credits|out of (?:ai )?credits|"
                           r"credits? (?:exhausted|ran out)|quota (?:exceeded|exhausted)", re.I)
AG_LABEL = re.compile(r"just now|\d+\s*(?:s|m|h|d|min|mins|hours?|days?) ago|agent said|agent working|working|"
                      r"thinking(?: for .+)?|[•·]|copy|worked for .+|thought for .+|user cancelled agent execution\.?", re.I)
AG_STEP_LABEL = re.compile(r"(?:thinking|exploring|searching|running|reading|working|editing|planning|analy[sz]ing|"
                           r"browsing|checking|writing|creating|viewing|listing)\b.{0,80}?\d+s\s*[>›]?", re.I)
AG_BUSY = re.compile(r"^(?:cancel|stop)\b.*\(ctrl|while the agent is running|applies to /btw", re.I)
AG_STEP = re.compile(r"^(?:running|reading|searching|editing|writing|creating|analy[sz]ing|thinking|planning|"
                     r"browsing|viewing|listing|checking|exploring)\b", re.I)


GHOST = {}  # app window -> (ex_style, was_visible, cr_key, alpha, lwa_flags) while ZEHEN keeps it invisible


def ghost(h, on, bottom=True):
    """on: make the window 100% invisible (alpha=0), click-through, and off the taskbar—even if Electron/Windows
    already set WS_EX_LAYERED on it (like Claude Desktop's 0x280100)—so it works silently in the background without
    showing a single pixel. off: return it to hidden tray (if it came from tray) or behind your windows."""
    u, h = ctypes.windll.user32, int(h)
    if on and h not in GHOST:
        ex = u.GetWindowLongW(h, -20)
        was_vis = bool(u.IsWindowVisible(h))
        cr, al, fl = wintypes.COLORREF(), ctypes.c_byte(255), wintypes.DWORD(0)
        if ex & 0x80000:
            u.GetLayeredWindowAttributes(h, ctypes.byref(cr), ctypes.byref(al), ctypes.byref(fl))
        GHOST[h] = (ex, was_vis, cr.value, al.value & 0xFF if fl.value else 255, fl.value or 2)
        # a window you already had open keeps its taskbar button: only a tray/new window is taken off the taskbar
        u.SetWindowLongW(h, -20, ex | 0x80000 | 0x20 | (0 if was_vis else 0x80))  # LAYERED | TRANSPARENT (| TOOLWINDOW)
        u.SetLayeredWindowAttributes(h, 0, 0, 2)  # LWA_ALPHA = 0 (100% invisible)
    elif not on and h in GHOST:
        ex, was_vis, cr_v, al_v, fl_v = GHOST.pop(h)
        if bottom and not was_vis:
            u.ShowWindow(h, 0)  # SW_HIDE: came from system tray, return silently to system tray
        elif bottom:
            u.SetWindowPos(h, 1, 0, 0, 0, 0, 0x13)  # HWND_BOTTOM behind your windows first
        if ex & 0x80000:
            u.SetLayeredWindowAttributes(h, cr_v, al_v, fl_v)
        else:
            u.SetLayeredWindowAttributes(h, 0, 255, 2)
        u.SetWindowLongW(h, -20, ex)
    return True


atexit.register(lambda: [ghost(h, False) for h in list(GHOST)])


def unghost_ai_apps():
    """A crash mid-job could leave an app see-through: put any such window back the next time ZEHEN starts. Every
    top-level window is checked, since a see-through one is also off the taskbar (so app_windows can't see it)."""
    if sys.platform != "win32":
        return
    u, exes, found = ctypes.windll.user32, {a["exe"] for a in AI_APPS.values()}, []
    u.EnumWindows(WNDENUMPROC(lambda hw, _: found.append(hw) or True), 0)
    for h in found:
        try:
            ex = u.GetWindowLongW(int(h), -20)
            if ex & 0x80020 == 0x80020 and process_exe(h) in exes and int(h) not in GHOST:
                u.SetLayeredWindowAttributes(int(h), 0, 255, 2)
                u.SetWindowLongW(int(h), -20, ex & ~0x800A0)
        except Exception:
            continue


AI_TELEMETRY = {}  # live per-user status: {"claude": {user, plan, model, quota, limited, reset, state}, "antigravity": ...}
_probe_lock = threading.Lock()


def parse_claude_telemetry(lines):
    """Extract the signed-in user, plan tier, active model, and live rate-limit/reset status from Claude OCR lines."""
    info = {"user": "", "plan": "", "model": "", "quota": "Quota active", "limited": False, "reset": ""}
    joined = " \n ".join(lines)
    for ln in lines:
        s = " ".join(ln.split()).strip()
        if m := re.search(r"what's up next,\s*([a-zA-Z0-9_.-]{2,24})", s, re.I):
            info["user"] = m[1]
        if m := re.match(r"^([a-zA-Z0-9_.-]{2,22})\s*[·•-]\s*(Pro|Max|Team|Enterprise|Free)\b", s, re.I):
            info["user"], info["plan"] = info["user"] or m[1], m[2].title()
        elif not info["plan"] and re.fullmatch(r"(?:Claude\s+)?(Pro|Max|Team|Enterprise)\s*[v▾⌄]?", s, re.I):
            info["plan"] = re.findall(r"Pro|Max|Team|Enterprise", s, re.I)[0].title()
        if m := re.search(r"\b(Opus|Sonnet|Haiku)\s*(\d+(?:\.\d+)?)(?:\s+(Low|Medium|High|Extra))?\b", s, re.I):
            mdl = f"{m[1].title()} {m[2]}" + (f" {m[3].title()}" if m[3] else "")
            if len(mdl) >= len(info["model"]):
                info["model"] = mdl
    if not re.search(r"\b(?:Low|Medium|High|Extra)$", info["model"], re.I):
        if m := re.search(r"\b(Opus|Sonnet|Haiku)\s*(\d+(?:\.\d+)?)(?:[\s\n]+|\s*[·•-]\s*)(Low|Medium|High|Extra)\b", joined, re.I):
            info["model"] = f"{m[1].title()} {m[2]} {m[3].title()}"
    if m := re.search(r"((?:\d+-hour|weekly|daily|session|message|usage)\s+limit\s+reached)", joined, re.I):
        info["limited"] = True
        kind = m[1].lower().replace("5-hour", "5-hr").replace("limit reached", "limit").strip().capitalize()
        rst = re.search(r"resets?\s*(?:at\s*)?(\d{1,2}(?::\d{2})?\s*(?:AM|PM)|(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*[^•\n]{0,14})",
                        joined, re.I)
        if rst:
            info["reset"] = re.sub(r"\s+", " ", rst[1]).strip()
            info["quota"] = f"{kind} · resets {info['reset']}"
        else:
            info["quota"] = f"{kind} reached"
        if not info["plan"]:
            info["plan"] = "Pro"  # 5-hour rolling window with Opus 5.5
    elif m := re.search(r"(\d{1,3}%\s*(?:of\s+(?:session|weekly)\s+)?(?:used|remaining|left))", joined, re.I):
        info["quota"] = " ".join(m[1].split())
    return info


def probe_ai_app(key, saved_models=None, have=True, app_id=None, wake_if_closed=False):
    """Silently read the user's live account, plan, active model and quota/limit status in the background—without
    opening any link, flashing a window, or stealing keyboard focus."""
    if sys.platform != "win32":
        return {}
    with _probe_lock:
        exe = AI_APPS[key]["exe"]
        h = app_any_window(exe)
        cold_spawned = False
        if not h and wake_if_closed and app_id and key == "claude":
            try:
                launch(app_id)
                t0 = time.monotonic()
                while time.monotonic() - t0 < 8.0:
                    h = app_any_window(exe)
                    if h:
                        ghost(h, True)  # catch HWND within 10 ms at alpha=0 before first frame
                        cold_spawned = True
                        break
                    time.sleep(0.01)
                if h:
                    time.sleep(2.2)  # let Electron paint its home screen while invisible
            except Exception:
                pass
        if key == "antigravity":
            models = list(AI_MODELS.get("antigravity") or saved_models or [])
            info = {"user": "", "plan": "", "model": "", "quota": "Ready in background" if have else "Not installed",
                    "limited": False, "reset": "", "state": "open" if app_window(exe) else ("tray" if h else ("installed" if have else ""))}
            if h:
                items = _ag_controls(h)
                for k_c, n_c, _ in items:
                    if k_c == "ButtonControl" and n_c.startswith("Select model"):
                        cur = (re.search(r"current:\s*(.+?)(?:\.\s*Applies|$)", n_c) or [None, ""])[1].strip()
                        info["model"] = model_name(cur) if cur else ""
                    elif k_c in ("TextControl", "ButtonControl") and re.search(r"\b(?:quota|rate limit|limit reached|credits? exhausted)\b", n_c, re.I):
                        if len(n_c) < 120 and "Asked by voice" not in n_c and "run.log" not in n_c:
                            info["limited"] = bool(re.search(r"exhausted|limit reached|exceeded", n_c, re.I))
                            info["quota"] = fit(n_c, 32)
                if any(any(p in m.lower() for p in ("neon", "carbon", "opus")) for m in models + ([info["model"]] if info["model"] else [])):
                    info["plan"] = "Pro"
                if not info["limited"]:
                    info["quota"] = f"Quota OK · {len(models)} models" if models else "Quota OK · Active"
            elif models:
                if any(any(p in m.lower() for p in ("neon", "carbon", "opus")) for m in models):
                    info["plan"] = "Pro"
                info["quota"] = f"Ready · {len(models)} models"
            AI_TELEMETRY[key] = {**AI_TELEMETRY.get(key, {}), **{k: v for k, v in info.items() if v != "" or k in ("limited", "reset")}}
            return AI_TELEMETRY[key]

        # Claude Desktop: read its window (even hidden in system tray!) at alpha=0 via SW_SHOWNA + PrintWindow + OCR
        info = {"user": "", "plan": "", "model": "", "quota": "Ready in background" if have else "Not installed",
                "limited": False, "reset": "", "state": "open" if app_window(exe) else ("tray" if h else ("installed" if have else ""))}
        if h:
            vis = bool(u32.IsWindowVisible(h))
            need_wake = cold_spawned or not vis or bool(u32.IsIconic(h))
            try:
                if need_wake:
                    ghost(h, True)
                    u32.ShowWindow(h, 8)  # SW_SHOWNA at alpha=0: zero pixels, zero focus steal
                    time.sleep(0.35)
                img = window_image(h)
            finally:
                if need_wake:
                    if cold_spawned:
                        u32.ShowWindow(h, 0)  # tuck cold-spawned Claude straight into hidden tray
                    ghost(h, False)
                    if cold_spawned:
                        u32.ShowWindow(h, 0)
            if img is not None:
                try:
                    parsed = parse_claude_telemetry([t for t, _, _ in ocr(img, timeout=4.0)])
                    info.update({k: v for k, v in parsed.items() if v != "" or k in ("limited", "reset")})
                except Exception:
                    pass
        AI_TELEMETRY[key] = {**AI_TELEMETRY.get(key, {}), **{k: v for k, v in info.items() if v != "" or k in ("limited", "reset")}}
        return AI_TELEMETRY[key]


def trace(*a):
    """A line in the debug log (ZEHEN_DEBUG=1) about what a hand-off is doing; nothing otherwise."""
    if os.environ.get("ZEHEN_DEBUG"):
        print("[trace]", time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)


def ui_press(c):
    """Press a control through UI Automation: no pointer, and it works while the window is see-through (a mouse
    click would fall through to the window under it). False when the control can't be pressed that way."""
    try:
        c.GetInvokePattern().Invoke()
        return True
    except Exception:
        pass
    try:
        p = c.GetLegacyIAccessiblePattern()
        if p.DefaultAction:  # a plain label has none, and "doing" it does nothing
            p.DoDefaultAction()
            return True
    except Exception:
        pass
    return False


def set_clipboard_image(img):
    """Put a picture on the clipboard (CF_DIB), so Ctrl+V pastes it into a chat box."""
    import io
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "BMP")
    data = buf.getvalue()[14:]  # a DIB is a .bmp without its 14-byte file header
    if not u32.OpenClipboard(None):
        return False
    try:
        u32.EmptyClipboard()
        hg = k32.GlobalAlloc(0x0002, len(data))
        if not hg:
            return False
        ptr = k32.GlobalLock(hg)
        if not ptr:
            return False
        try:
            ctypes.memmove(ptr, data, len(data))
        finally:
            k32.GlobalUnlock(hg)
        return bool(u32.SetClipboardData(8, hg))
    finally:
        u32.CloseClipboard()


def ag_button(h, pattern):
    """Antigravity's button whose name matches (Send message, Stop...), or None."""
    return next((c for k, n, c in _ag_controls(h) if k == "ButtonControl" and re.match(pattern, n, re.I)), None)


def ag_box_text(box):
    """What's typed in Antigravity's box ('' if it can't be read)."""
    try:
        return box.GetValuePattern().Value.strip()
    except Exception:
        return ""


def ag_clear(h, box=None):
    """Empty Antigravity's composer: the text and any picture still attached from a message that never left."""
    pyautogui.hotkey("ctrl", "a")
    pyautogui.press("backspace")
    for k, n, c in _ag_controls(h):
        if k == "ButtonControl" and re.match(r"Remove .+\.(png|jpe?g|gif|webp|bmp)$", n, re.I):
            ui_press(c)
    if box is not None:
        try:
            box.SetFocus()  # removing a picture moves the keyboard away from the box
        except Exception:
            pass


def ag_submit(h, box):
    """Send what's in Antigravity's box and make sure it left (the box empties): its own Send button first,
    Enter if that didn't take. False if it's still sitting there."""
    for attempt in range(3):
        btn = ag_button(h, r"send message$") if attempt < 2 else None
        if not (btn is not None and ui_press(btn)):
            pyautogui.press("enter")
        t0 = time.monotonic()
        while time.monotonic() - t0 < 2.0:
            time.sleep(0.25)
            if not ag_box_text(box):
                return True
    return False


def ag_stop(h):
    """Stop the answer Antigravity is working on: its stop button, on the message box's row only (a Cancel up in the
    chat belongs to something else). True if there was one to press."""
    items = _ag_controls(h)
    box = next((c for k, n, c in items if k in ("ComboBoxControl", "EditControl") and "message" in n.lower()), None)
    row = box.BoundingRectangle.top - 10 if box is not None else 0
    return any(ui_press(c) for k, n, c in items if k == "ButtonControl"
               and re.search(r"\b(?:stop|cancel|interrupt)\b", n, re.I) and c.BoundingRectangle.top >= row)


def quiet_click(ctrl=None, xy=None):
    """Click a control (or a point) and put your pointer straight back: you never see it move."""
    p = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
    try:
        ctrl.Click(simulateMove=False) if ctrl is not None else pyautogui.click(*xy)
    finally:
        ctypes.windll.user32.SetCursorPos(p.x, p.y)


def ag_send_background(h, prompt, new_chat=False, model=None, chat_title=None):
    """Send to Antigravity purely through UI Automation: the text is set straight into its box and its Send button is
    pressed, so the window is never focused, hidden, moved or taken off the taskbar, and the clipboard is never
    touched. True when it left; False (box cleared again) so the caller falls back to the paste path."""
    box = ag_send_box(h, new_chat, chat_title=chat_title)
    if box is None:
        return False
    if model:  # only when the chat isn't on it already, and only by pressing (no keyboard, no focus)
        try:
            btn = next((c for k, n, c in _ag_controls(h) if n.startswith("Select model")), None)
            cur = (re.search(r"current: (.+?)(?:\.(?:\s|$)|$)", (btn.Name if btn else "") or "") or [None, ""])[1].strip()
            names = AI_MODELS.get("antigravity") or []
            i = pick_model(names, model) if names else None
            if btn is not None and i is not None and model_name(cur) != names[i] and ui_press(btn):
                time.sleep(0.5)
                item = next((c for k, n, c in _ag_controls(h) if k == "MenuItemControl" and model_name(n) == names[i]), None)
                if item is None or not ui_press(item):
                    ui_press(btn)  # close the menu again: the chat keeps the model it has
                time.sleep(0.4)
                box = ag_send_box(h) or box
        except Exception:
            pass
    try:
        if ag_box_text(box):
            return False  # something of yours is typed there: never overwritten
        for k, n, c in _ag_controls(h):  # a picture still attached from a message that never left
            if k == "ButtonControl" and re.match(r"Remove .+\.(png|jpe?g|gif|webp|bmp)$", n, re.I):
                ui_press(c)
        box.GetValuePattern().SetValue(prompt)
        probe = " ".join(prompt.split())[:24]
        t_end, landed = time.monotonic() + 0.8, False
        while time.monotonic() < t_end and not landed:
            landed = probe in " ".join(ag_box_text(box).split())
            landed or time.sleep(0.1)
        send = ag_button(h, r"send message$") if landed else None
        if send is not None and send.IsEnabled and ui_press(send):
            t_end = time.monotonic() + 2.0
            while time.monotonic() < t_end:
                time.sleep(0.2)
                if not ag_box_text(box):
                    trace("sent in the background (UIA), window untouched")
                    return True
        box.GetValuePattern().SetValue("")  # didn't take: leave the box as it was
    except Exception:
        try:
            box.GetValuePattern().SetValue("")
        except Exception:
            pass
    return False


def send_to_ai_app(key, prompt, new_chat=False, app_id=None, note=lambda s: None, hide=True, model=None, image=None,
                   target_h=None, job=None, chat_title=None):
    """Put the request in the app's chat box and send it, 100% out of sight (hide): never opens a claude:// link,
    wakes hidden tray windows directly at alpha=0, never flashes on the taskbar, and returns focus immediately to your
    active window. '' when sent, else why not."""
    app = AI_APPS[key]
    prev = u32.GetForegroundWindow()
    h = (target_h if (target_h and u32.IsWindow(int(target_h)) and process_exe(target_h) == app["exe"])
         else app_any_window(app["exe"]))
    on_screen = bool(h and h == u32.GetForegroundWindow() and h not in GHOST)  # you're using it: left as it is
    was_open = bool(h and u32.IsWindowVisible(h) and h not in GHOST)  # open on your screen or taskbar
    was_min = bool(was_open and u32.IsIconic(h))
    if job is not None:
        job["was_front"] = was_open  # yours, open: left exactly where it is when she's done (never sent to tray)
    if key == "antigravity" and h and image is None:  # the clean way: nothing on screen changes at all
        if job is not None:
            job["hwnd"] = h
        try:
            if ag_send_background(h, prompt, new_chat, model, chat_title):
                note("Thinking")
                return ""
        except Exception:
            pass
        new_chat = False  # the attempt above already opened the new conversation: the fallback uses it
    do_ghost = hide and not on_screen and not (was_open and not was_min)  # never your open window
    if h and do_ghost:
        ghost(h, True)  # alpha=0 BEFORE ShowWindow/focus: not a single pixel ever renders visibly
        if not u32.IsWindowVisible(h):
            u32.ShowWindow(h, 8)  # SW_SHOWNA: wake hidden tray window while already alpha=0
    if h:
        focus_window(h)
    elif app_id:
        launch(app_id)
    else:
        return f"{app['name']} isn't installed on this PC."
    t0 = time.monotonic()
    while True:  # wait for it to be in front: a cold start catches the HWND within 10 ms at alpha=0
        if not (h and u32.IsWindow(int(h)) and process_exe(h) == app["exe"]):
            h = app_any_window(app["exe"])
        if h and do_ghost:
            ghost(h, True)
            if not u32.IsWindowVisible(h):
                u32.ShowWindow(h, 8)
        if h and u32.GetForegroundWindow() == h:
            break
        if time.monotonic() - t0 > 15:
            return f"{app['name']} didn't open."
        if h and time.monotonic() - t0 > 0.4:
            focus_window(h)
        time.sleep(0.05 if h else 0.01)
    if job is not None:
        job["hwnd"] = h  # pin the exact window handle so watching/stopping works even with 2+ windows open
    r = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(wintypes.HWND(h), ctypes.byref(r))
    old = clipboard_text()
    try:
        if key == "antigravity":
            box = ag_send_box(h, new_chat, chat_title=chat_title)
            if box is None:
                return "I couldn't find Antigravity's message box."
            if model:
                try:
                    ag_pick_model(h, model)
                except Exception:
                    pass  # its menu changed: the chat keeps the model it has
                time.sleep(0.4)  # picking a model redraws the composer: the box found before is gone
                box = ag_send_box(h) or box
            try:
                box.SetFocus()  # the box takes the keyboard without a click
            except Exception:
                if not hide:
                    quiet_click(box)
            ag_clear(h, box)  # an earlier message (or picture) that never left: not mixed into this one
        else:  # Claude: start a new session with Ctrl+N inside the alpha=0 window (never open a claude:// link!)
            if new_chat:
                time.sleep(0.35)
                pyautogui.hotkey("ctrl", "n")
                time.sleep(0.85)
            else:
                time.sleep(0.3)
                if not hide:
                    quiet_click(xy=((r.left + r.right) / 2, r.bottom - 110 * dpi_scale()))
        if image is not None and set_clipboard_image(image):  # what you're looking at, so it really sees it
            pyautogui.hotkey("ctrl", "v")
            time.sleep(1.0)
        set_clipboard_text(prompt)
        time.sleep(0.08)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.35)
        if key == "antigravity":
            probe = " ".join(prompt.split())[:24]

            def landed(wait=2.0):  # Antigravity reports what's in its box a moment late: keep looking
                t_end = time.monotonic() + wait
                while time.monotonic() < t_end:
                    if probe in " ".join(ag_box_text(box).split()):
                        return True
                    time.sleep(0.2)
                return False
            if probe and not landed():  # some builds ignore a paste: find the box and type it instead
                box = ag_send_box(h) or box
                try:
                    box.SetFocus()
                except Exception:
                    pass
                time.sleep(0.2)
                for attempt in range(2):  # a picture still being attached can swallow the first try
                    pyautogui.hotkey("ctrl", "a")
                    pyautogui.press("backspace")
                    for i, line in enumerate(prompt.split("\n")):
                        if i:
                            pyautogui.hotkey("shift", "enter")  # a new line, never an early send
                        type_text(line)
                        time.sleep(0.02)
                    trace("paste ignored: typed the message instead")
                    if landed(wait=4.0):
                        break
                    box = ag_send_box(h) or box
                    try:
                        box.SetFocus()
                    except Exception:
                        pass
                else:
                    ag_clear(h)  # don't leave it half-sent in the box
                    trace("message never reached the box")
                    return "it didn't take the message"
            sent = ag_submit(h, box)
            trace("submitted:", sent, "| title:", window_text(h)[:40])
            if not sent:
                ag_clear(h)  # don't leave it half-sent in the box
                return "it didn't take the message"
        else:
            pyautogui.press("enter")
        note("Thinking")
        return ""
    finally:
        time.sleep(0.25)
        if old:  # ponytail: text only; a picture you had copied isn't put back
            set_clipboard_text(old)
        elif sys.platform == "win32" and u32.OpenClipboard(None):
            u32.EmptyClipboard()
            u32.CloseClipboard()
        if do_ghost:
            back = prev if (prev and prev != h and u32.IsWindow(prev) and prev not in GHOST) else None
            if not back:
                back = next((hw for hw, _ in list_windows() if hw != h and hw not in GHOST), None)
            if back:
                focus_window(back)  # your active window keeps keyboard focus
            if was_min and key == "antigravity" and h in GHOST:
                u32.ShowWindow(h, 7)  # SW_SHOWMINNOACTIVE: back on your taskbar, minimised, as you left it
                ghost(h, False, bottom=False)
            elif h in GHOST:
                ctypes.windll.user32.SetWindowPos(int(h), 0, 0, 0, 0, 0, 0x13)  # alpha=0 on top so Chromium keeps rendering
        elif prev and prev != h and u32.IsWindow(prev):
            focus_window(prev)  # the app stays open as you had it; you go back to what you were doing


def dpi_scale():
    """Windows display scaling (1.25 at 125%): ZEHEN is DPI-aware, so app layouts measured in points grow by this."""
    try:
        return ctypes.windll.user32.GetDpiForSystem() / 96
    except Exception:
        return 1.0


# what the Claude window shows around an answer that isn't the answer: the usage banner, its avatar read as "(T)"
CLAUDE_CHROME = re.compile(r"you'?ve used \d+\s*(?:%|percent)|\b(?:weekly|session|daily|\d-hour) limit\b|get more usage|"
                           r"upgrade (?:to|your) |claude can make mistakes|^\W*(?:\(\w\)|x)\W*$", re.I)
MEMORY_JUNK = re.compile(r"asked by voice through zehen|be fast: the answer first|answered, but i couldn't read it|"
                         r"you'?ve used \d+\s*(?:%|percent) of|get more usage|\(T\)|\b\d+s\s*[>›]\s*(?:$|you'?ve)", re.I)
CLAUDE_STEP_TAIL = re.compile(r"\b\d+s\s*[>›]?\s*$")  # "Checking computer status 6s >": a tool step still running


def claude_reply(img, request, sent="", found=None):
    """The answer's text from a picture of the Claude window (it shows Windows nothing else): OCR, keeping what's
    below your message and above the chat box, without the sidebar or the app's own labels. Her message is found
    by its words and by any line of it shown back (her brief, the memory before it), so an unmatched request
    never makes the whole chat the answer. ponytail: only what's on screen; a long answer is read from where the
    app scrolled to, which is fine for a spoken gist."""
    w, h = img.size
    lines = [(re.sub(r"^\(\w\)\s*[•·]?\s*", "", t), b) for t, b, _ in (found if found is not None else ocr(img))
             if b[0] > w * 0.15 and h * 0.06 < b[1] < h * 0.86]
    first = [x for x in fold(request).split() if len(x) > 2][:4]
    below = max((b[3] for t, b in lines if first and sum(x in fold(t) for x in first) >= min(3, len(first))), default=0)
    mine = _flat(sent)
    below = max([below] + [b[3] for t, b in lines if len(_flat(t)) >= 20 and _flat(t) in mine])  # her message, shown back
    return " ".join(t for t, b in lines if b[1] >= below and t.strip() and not CLAUDE_CHROME.search(t))


def spoken_summary(answer, sent=""):
    """What she says: the app's own answer, which its brief already asks for in one to three short plain sentences
    in her voice. Code blocks and unprompted app self-mentions are left out (kept when you specifically asked about
    Claude/Antigravity/Gemini); a long answer is cut to its first three sentences."""
    answer = re.sub(r"```.*?```", " ", answer, flags=re.S)
    user_q = (sent or "").split("(Asked by voice through ZEHEN")[0]
    ask_app = bool(re.search(r"\b(?:antigravity|claude|claud|clawd|cloud|gemini|chat ?gpt|openai)\b", user_q, re.I))
    keep = [x for x in split_sentences(clean_for_speech(answer)) if (ask_app or not APP_WORDS.search(x))
            and not _echo(x, sent) and "asked by voice through zehen" not in x.lower()]  # never her own message
    return " ".join(keep[:3])[:500] or "Done."


def cloud_ears(cfg):
    """True when the key's service hears for her (Groq or OpenAI Whisper): the PC's own Whisper is only a spare."""
    ep = llm_endpoint(cfg)
    return bool(ep) and (ep[2].startswith("gsk_") or "groq.com" in ep[0] or "api.openai.com" in ep[0]
                         or (ep[2].startswith("sk-") and not ep[2].startswith("sk-or-")))


def whisper(cfg, pcm):
    """Accurate speech-to-text through Groq Whisper or OpenAI transcription when such a key is set; '' falls back locally."""
    if not cloud_ears(cfg):
        return ""
    url, _, key = llm_endpoint(cfg)
    is_groq = key.startswith("gsk_") or "groq.com" in url
    pcm = normalize_pcm(pcm)
    if len(pcm) < 3200:
        return ""
    wav = io.BytesIO()
    with wave.open(wav, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(pcm)
    b = uuid.uuid4().hex
    field = lambda k, v: f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    lang = cfg.get("language", "auto")  # auto: English or Hindi; a guess in any other script is thrown away below
    stt_model = "whisper-large-v3-turbo" if is_groq else "gpt-4o-mini-transcribe"
    body = (field("model", stt_model) + field("response_format", "text") + field("temperature", "0")
            + (field("language", lang) if lang != "auto" else b"")
            + field("prompt", "Zehen, Claude, Antigravity.")  # names only: a sentence here came back as a phantom
            + f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
              'Content-Type: audio/wav\r\n\r\n'.encode() + wav.getvalue() + f"\r\n--{b}--\r\n".encode())
    req = urllib.request.Request(url.rstrip("/") + "/audio/transcriptions", body, {
        "Content-Type": "multipart/form-data; boundary=" + b, "Authorization": "Bearer " + key,
        "User-Agent": "ZEHEN"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            text = r.read().decode().strip()
    except Exception as e:
        trace("cloud ear failed, the PC's own hears it:", repr(e)[:120])
        return ""
    if lang == "en" and not latin_script(text) or lang == "auto" and not (latin_script(text) or devanagari(text)):
        return ""  # a wrong-script guess (Urdu, Arabic...): the PC's own ear decides instead
    return text


def devanagari(text):
    """True when most letters are Devanagari: Hindi as Hindi is written."""
    letters = [ch for ch in text if ch.isalpha() or "\u0900" <= ch <= "\u097f"]
    return bool(letters) and sum("\u0900" <= ch <= "\u097f" for ch in letters) / len(letters) > 0.6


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
        # what her mouth is doing as you hear it: (time it leaves the speaker, loudness, brightness Hz, hiss 0..1)
        self.speak_feed, self._mouth = collections.deque(maxlen=256), (0.0, 0.0, 0.0)
        self.ready, self.talk = threading.Event(), threading.Lock()  # greeting done; one voice at a time
        self.follow, self.chain, self.chain_on = False, 0, False  # keep listening only after a question of hers
        self.follow_pending = False
        self.partial, self.heard, self.heard_at = "", "", -99.0  # your words as you speak them, and the last request
        self.hearing_at, self.rough = 0.0, ""  # when she began turning your words into text, and the quick ear's guess
        self.wake_score = 0.0  # how close the last wake word was; a borderline one is double-checked by Whisper
        set_wake(wake_phrase(cfg))
        self.tpl, self.thr = self._load_templates()  # your own wake phrase, learned from three samples (see enroll)
        self.enroll_left, self.samples, self.enrolled_now = 0, [], False
        self.pending, self.enroll_deadline, self.regrammar = None, 0.0, False  # a new phrase waits for its samples
        self.go, self._stop_speak = threading.Event(), threading.Event()
        self._vad, self._hpf = None, HighPassFilter()
        self.aec, self._in_latency = None, 0.03  # her voice taken out of the mic (see EchoCanceller)
        self.words, self.tts_ok = wake_vosk_words(cfg), True
        self.oww = None  # the trained "Hey Zehen" detector, when ~/.zehen/hey_zehen.onnx is there

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _load_templates(self):
        try:
            import numpy as np
            z = np.load(DATA / "wake.npz")
            if int(z["ver"]) < 2 if "ver" in z.files else True:  # pre-AEC/HPF templates fail against the new mic spectrum
                return None, 0.0
            said = str(z["phrase"]) if "phrase" in z.files else DEFAULT_WAKE  # older samples were all of "Zehen"
            if wake_core(said) != wake_core(wake_phrase(self.cfg)):
                return None, 0.0  # samples of another phrase would never match: Vosk listens until you retrain
            return [z[k] for k in sorted(z.files) if k[:1] == "t" and k[1:].isdigit()], float(z["thr"])  # not "thr"
        except (OSError, ValueError, ImportError):
            return None, 0.0

    def enroll(self, phrase=None, timeout=0.0):
        """Learn how you say your wake phrase: three samples. After this it wakes faster and over her own voice.
        With a new phrase, it becomes the wake phrase only once all three samples are in; given a timeout, an
        unfinished try gives up then, so she never sits deaf waiting for samples you aren't going to say."""
        self.samples, self.enroll_left, self.enrolled_now = [], 3, False
        self.pending = " ".join(phrase.split()) if phrase else None
        self.enroll_deadline = time.monotonic() + timeout if timeout else 0.0

    def enroll_name(self):
        """The phrase she is asking for right now."""
        return self.pending or wake_phrase(self.cfg)

    def _take_sample_pcm(self, pcm):
        self.samples.append(pcm)
        self.enroll_left -= 1
        if self.enroll_left:
            self.say(random.choice(["Again.", "Once more.", "One more time."]))
            return
        tpl = [f for f in (mfcc(x) for x in self.samples) if f is not None]
        if len(tpl) < 3:
            self.enroll_left, self.samples = 3, []
            self.say(f"That was too short. Let's try again. Say {self.enroll_name()}.")
            return
        intra = [dtw(tpl[i], tpl[j])[0] for i in range(3) for j in range(3) if i != j]
        if self.pending is not None:  # all three samples are in: now it is your wake phrase
            if wake_core(self.pending) == ["zehen"]:
                self.cfg.pop("wake_phrase", None)
            else:
                self.cfg["wake_phrase"] = self.pending
            save_config(self.cfg)
            self.pending, self.enroll_deadline = None, 0.0
            set_wake(wake_phrase(self.cfg))
            self.words, self.regrammar = wake_vosk_words(self.cfg), True
        self.tpl, self.thr = tpl, min(max(intra) * 2.6, 19.0)
        DATA.mkdir(exist_ok=True)
        np.savez(DATA / "wake.npz", ver=2, thr=self.thr, phrase=np.array(wake_phrase(self.cfg)),
                 **{f"t{i}": t for i, t in enumerate(tpl)})
        self.enrolled_now = True
        self.say(f"Got it. Say {wake_phrase(self.cfg)} whenever you need me.")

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
        for load in ((tts_engine,) if cloud_ears(self.cfg) else (lambda: stt_engine(self.cfg), tts_engine)):
            try:
                load()
            except Exception:
                pass

    def _warm_ears(self):
        try:  # with a cloud ear the PC's own stays on disk, unloaded (~1.1 GB), until the cloud one fails
            fetch_whisper(self.cfg.get("stt_model", "base.en"), self.note) if cloud_ears(self.cfg) else \
                stt_engine(self.cfg, self.note)
            self.note("")
        except Exception:
            pass  # the small model still hears; she tries again next launch
        end_of_turn(b"\0\0" * 1600, load=True)  # fetches Smart Turn once (8 MB); without it, silence decides
        try:
            fetch_silero()  # 1.3 MB: used from the next start (the current one keeps the bundled v6)
        except Exception:
            pass
        if self.cfg.get("language", "auto") != "en":
            fetch_hindi_ear(self.note)  # 480 MB once, in the background: Hindi and Hinglish heard properly

    def _warm_voice(self):
        try:
            tts_engine()
        except Exception:
            pass  # speak() falls back to Windows' voice
        if self.cfg.get("greeting", True):
            h = time.localtime().tm_hour
            part = "morning" if h < 12 else "afternoon" if h < 18 else "evening"
            self.speak(say_wake(random.choice(GREETINGS).format(part=part), self.cfg))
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
        """Her ears. One bad moment (a broken file, a driver hiccup) must not leave her deaf: the loop starts again on
        its own, and only gives up after three failures inside a minute."""
        fails = []
        while True:
            try:
                return self._loop()
            except ImportError:
                self.state, self.error = "off", "Voice needs: pip install vosk sounddevice"
                return
            except Exception as e:
                if sys.stderr:  # why, for the log (pythonw has no stderr)
                    import traceback
                    traceback.print_exc()
                fails = [t for t in fails if time.monotonic() - t < 60] + [time.monotonic()]
                if len(fails) >= 3:
                    self.state, self.error = "off", str(e) if isinstance(e, RuntimeError) else f"Voice: {e}"[:90]
                    return
                self.state = "loading"
                time.sleep(1.0)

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
        self._in_latency = float(stream.latency or 0.03)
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
        if WAKE_MODEL_FILE.exists():
            try:
                fetch_oww()
                self.oww = WakeNet(WAKE_MODEL_FILE, float(self.cfg.get("wake_threshold", 0.5)))
            except Exception:
                self.oww = None  # no model or no network: the Vosk + your-voice + Whisper checks still wake her
        try:
            self.aec = EchoCanceller()
        except Exception:
            self.aec = None  # no livekit: interrupting her takes "Zehen" or "stop", as before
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
        empty_n, reopen_fails, talk_n = 0, 0, 0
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
                if self.aec is not None:
                    block = self.aec.clean(block)
                raw_f32 = np.frombuffer(block, np.int16).astype(np.float32) / 32768.0
                filt_f32 = self._hpf.process(raw_f32)
                filt_pcm = (np.clip(filt_f32, -0.999, 0.999) * 32767.0).astype(np.int16).tobytes()
                rms = float(np.sqrt(np.mean(filt_f32 * filt_f32))) * 32768.0
                self.level = self.level * 0.55 + 0.45 * min(1.0, math.sqrt(rms / 2200.0))
                p = self._vad.prob(filt_f32)
                preroll.append(filt_pcm)
                oww_hit = False
                if self.oww is not None:
                    if self.muted or self.enroll_left or WAKE_CORE:
                        self.oww.reset()  # her own voice ("say Hey Zehen") or another phrase: never a wake
                    else:
                        try:
                            oww_hit = self.oww.feed(filt_pcm) >= self.oww.threshold
                        except Exception:
                            self.oww = None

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
                    # her voice is already taken out of the mic: real speech left for ~0.25 s is you, talking over her
                    talk_n = talk_n + 1 if (self.aec is not None and in_speech and p >= 0.6 and rms > 200) else 0
                    if talk_n >= 8 and self.cfg.get("talk_over", False):
                        self.shush()  # no draining here: every word you're saying is still in the queue
                        pre = b"".join(speech_buf) or b"".join(list(preroll)[-10:])
                        in_speech = False
                        speech_frames = vad_on_n = vad_off_n = stable = bstable = talk_n = 0
                        self.spoke, self.follow, self.chain_on, self.chain = False, False, False, 0
                        self._command(model, q, pre, 0.0, confirm=False, manual=False)
                        rec, brec = wake(), barge_wake()
                        self._vad.reset()
                        preroll.clear()
                        speech_buf.clear()
                        self.follow_pending = self.follow or self.keep()
                        if self.state != "speaking":
                            self.state = "idle"
                        continue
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
                            stop_word = bool(bw) and bw[0] in {"stop", "quiet", "cancel"}
                            if stop_word or (bw and self._wake_start(bw)):
                                bstable += 1  # heard twice in a row, never on one guess from random words
                                if bstable >= 2 and stop_word:
                                    self.shush()
                                    bstable = 0
                                elif bstable >= 2:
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

                talk_n = 0  # she's quiet: the next time she talks, talking over her counts from zero
                if self.regrammar:  # a new wake phrase: Vosk listens for it from now on
                    self.regrammar = False
                    rec, brec = wake(), barge_wake()
                if self.enroll_left and self.enroll_deadline and time.monotonic() > self.enroll_deadline:
                    self.enroll_left, self.samples, self.pending, self.enroll_deadline = 0, [], None, 0.0
                    self.say(f"No problem. I'll keep listening for {wake_phrase(self.cfg)}.")
                if self.enroll_left:
                    if prev_in and not in_speech:
                        if 7 <= speech_frames <= 75:
                            self._take_sample_pcm(b"".join(speech_buf))
                        speech_buf.clear()
                        speech_frames = 0
                    continue

                if not (in_speech or (prev_in and not in_speech)):
                    continue

                woke, pre, cut, confirm, strict = False, b"", None, False, False
                if oww_hit:  # the trained detector heard "Hey Zehen": the surest wake there is
                    woke, pre = True, b"".join(speech_buf) or b"".join(list(preroll)[-30:])
                vosk_acc.extend(filt_pcm)
                if len(vosk_acc) >= 3072 or (prev_in and not in_speech and vosk_acc):
                    vchunk = bytes(vosk_acc)
                    vosk_acc.clear()
                    if self._heard_wake(rec, vchunk):
                        stable += 1 if stable >= 0 else 0
                    else:
                        stable = 0 if stable >= 0 else stable
                    early = (WAKE_CORE and in_speech  # your own phrase: "hey" alone is too soon to judge its name
                             and all(w in WAKE_GREET for w in getattr(self, "_wake_heard", [])))
                    if stable >= WAKE_STABLE and not woke and not early:  # the trained detector decided: no second guess
                        cand_pcm = b"".join(speech_buf)
                        like = self._wake_like(model, cand_pcm)
                        if like == "wait":
                            stable = 0
                        elif like:
                            woke, pre, strict = True, cand_pcm, like == "maybe"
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
                    if self.oww is not None:
                        self.oww.reset()
                    rec.Reset()
                    speech_buf.clear()
                    vosk_acc.clear()
                    preroll.clear()
                    in_speech = False
                    speech_frames = vad_on_n = vad_off_n = stable = bstable = 0
                    checked_18 = checked_28 = False
                    self.spoke, self.follow, self.chain_on = False, False, False
                    self.chain = 0
                    self._command(model, q, pre, cut, confirm=confirm, manual=False, strict=strict)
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
        self._wake_heard = words  # what the wake grammar has so far ("hey" alone, or "hey jarvis")
        if not words:
            return False
        return self._wake_start(words) or (words[0] in {"hey", "ok", "okay"} and len(words) == 1)

    def _wake_start(self, words):
        """Does what Vosk heard begin with the wake phrase (one to four words)?"""
        return any(" ".join(words[:k]) in self.words for k in range(1, min(4, len(words)) + 1))

    def _wake_like(self, model, pcm):
        """Vosk's grammar maps any sound to its nearest wake word, so a hit is checked once more with free hearing:
        "sure", "maybe" (Whisper must hear the wake word too), or "" (not a wake)."""
        import vosk
        r = vosk.KaldiRecognizer(model, 16000)
        r.AcceptWaveform(pcm)
        words = [w.replace("'", "") for w in json.loads(r.FinalResult())["text"].split()]  # Vosk writes "he's"
        if words and all(w in {"hey", "ok", "okay"} for w in words):
            return "maybe"  # only "hey" so far: "Hey Zehen" said fast, or just "Hey, can you..."; Whisper decides
        if words and words[0] in {"hey", "ok", "okay"} and len(words) >= 2:
            words = words[1:]
        if not words:
            return ""
        if WAKE_CORE:
            target, n = "".join(WAKE_CORE), len(WAKE_CORE)
            if any(difflib.SequenceMatcher(None, "".join(words[:k]), target).ratio() >= 0.7 for k in (n, n + 1)):
                return "sure"  # "sky dive" is "skydive"
            heard = "".join(words[:n + 1])
            if len(heard) < len(target) and difflib.SequenceMatcher(None, heard, target[:len(heard)]).ratio() >= 0.75:
                return "wait"  # "hey sky...": the start of your phrase, still being said: check again in a moment
            return ""
        return "sure" if words[0] in WAKE_LIKE else "maybe" if words[0] in WAKE_MAYBE else ""

    def _command(self, model, q, phrase=b"", cut=None, confirm=False, manual=False, strict=False):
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
        n_pre, cmd_speech, silence_n, turn = 0, 0, 0, None
        n_pre_total, wake_only_pre, checked_pre = len(feed), False, not feed
        in_sp, vad_on, vad_off = False, 0, 0
        t0 = time.monotonic()
        max_wait_s = 10.0 if self.keep() else (7.0 if manual else 6.0)
        while time.monotonic() - t0 < 18.0:
            live = not feed
            if live and not checked_pre:  # the buffered wake audio is used up: was it only "Hey Zehen"?
                checked_pre = True
                if vosk_acc:
                    if rec.AcceptWaveform(bytes(vosk_acc)):
                        words += json.loads(rec.Result()).get("result", [])
                    vosk_acc.clear()
                pre_raw = (" ".join(w["word"] for w in words) + " "
                           + json.loads(rec.PartialResult()).get("partial", "")).strip()
                paused = not any(sp for _, sp in frames[-8:])  # you stopped after her name (not mid-sentence)
                if phrase and not manual and paused and not strip_wake_prefix(pre_raw)[0].strip():
                    # only her name so far: stay LISTENING for what you say next, never end on "Hey Zehen."
                    wake_only_pre, cmd_speech, silence_n, turn = True, 0, 0, None
                    t0, max_wait_s = time.monotonic(), max(max_wait_s, 7.0)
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
                if self.aec is not None:
                    block = self.aec.clean(block)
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
                    if silence_n == 0:
                        turn = None  # you spoke again: ask afresh at the next pause
                    elif silence_n == 8:  # 0.26 s of quiet: did that sound finished?
                        turn = end_of_turn(b"".join(b for b, _ in (frames[n_pre_total:] if wake_only_pre else frames)))
                    if not ptoks:
                        need_silence = 60  # only her name so far ("Zehen... "): ~2 s for you to say what you want
                    elif last_w in DANGLING_WORDS:
                        need_silence = 39  # "open the": ~1.25 s, you're still choosing the word
                    else:  # finished-sounding: go now; unfinished: give you ~1.4 s; no model: ~0.64 s
                        need_silence = 8 if turn else 45 if turn is False else 20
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

        if wake_only_pre:  # only what you said after her name: Whisper never gets a lone "Hey Zehen" to finish
            sp_idxs = [i for i in range(n_pre_total, len(frames)) if frames[i][1]]
        else:
            sp_idxs = [i for i, (_, sp) in enumerate(frames) if sp]
        if not sp_idxs:
            self.state = "idle"
            self.partial = ""
            return
        i0 = max(n_pre_total if wake_only_pre else 0, sp_idxs[0] - 7)
        i1 = min(len(frames), sp_idxs[-1] + 8)
        pcm = b"".join(b for b, _ in frames[i0:i1])
        if wake_only_pre and (strict or confirm):  # these check the wake word itself: keep it in front
            pcm = phrase + b"\0\0" * 2400 + pcm
        speech_s = len(sp_idxs) * 0.032

        cut_s = 0.0 if cut is None else cut
        if phrase and words and cut is None:
            g = vosk.KaldiRecognizer(model, 16000, json.dumps(self.words + ["[unk]"]))
            g.SetWords(True)
            g.AcceptWaveform(b"".join(b for b, _ in frames))
            gwords = json.loads(g.FinalResult()).get("result", [])
            wake_toks, end = {t for p in self.words for t in p.split()} | WAKE_GREET, None
            for w in gwords:  # the whole wake phrase ("hey jarvis"), not only its first word
                if w["word"] in wake_toks:
                    end = w["end"]
                elif end is not None:
                    break
            cut_s = end if end is not None else words[0]["start"] + 0.4
        text = " ".join(w["word"] for w in words if w["start"] >= cut_s) if (phrase and not manual) else " ".join(
            w["word"] for w in words)
        if phrase and not manual and text:
            text = strip_wake_prefix(text)[0]
        self.partial = ""
        if os.environ.get("ZEHEN_DEBUG"):
            print(f"[heard] cut {cut_s:.2f}s speech {speech_s:.2f}s words {[(w['word'], round(w['start'], 2)) for w in words]}",
                  flush=True)

        self.state, self.hearing_at, self.rough = "thinking", time.monotonic(), text  # you've finished: on to it
        small = text
        heard = whisper(self.cfg, pcm)
        if heard and (is_prompt_echo(heard, small) or is_hallucination(heard, speech_s)):
            heard = ""  # "Zehen, Claude, Antigravity.": its spelling prompt read back, not you
            self.state = "idle"
            return
        if not heard:
            try:
                hints = self.hints()
                heard = hear_local(self.cfg, pcm, hints)
                if heard and (not sane_transcript(heard, hints, small) or is_hallucination(heard, speech_s)
                              or is_prompt_echo(heard, small)):
                    self.state = "idle"  # made up from silence or its own hints: nothing is run
                    return
            except Exception:
                heard = ""
        self.hearing_at = 0.0  # heard: from here on she is working out what to do
        if heard and len(heard.split()) > max(5, speech_s * 5):  # 10 words from 0.7 s of "Zehen": made up
            self.state = "idle"
            return
        if os.environ.get("ZEHEN_DEBUG"):
            print(f"[ear] whisper {heard!r} | vosk {small!r} | confirm {confirm}", flush=True)
        if strict and not manual and not (heard and strip_wake_prefix(heard)[1]):
            self.state = "idle"  # a sound-alike start ("He's going...") that Whisper says wasn't the wake word
            return
        if heard:
            cleaned, matched_wake = strip_wake_prefix(heard)
            if not manual and phrase and confirm and not matched_wake and speech_s < 0.9:
                self.state = "idle"
                return
            if matched_wake and not cleaned.strip():
                self.state = "idle"  # only "Hey Zehen" / "Wake up": never sent on as if it were a request
                self.follow = not manual  # listen straight away for what you say next
                return
            text = cleaned or heard
        if is_hallucination(text, speech_s):
            self.state = "idle"
            return
        self.alts = [small] if small and small.lower().strip(" .") != text.lower().strip(" .") else []
        if len(text.strip()) > 1:
            self.heard, self.heard_at = text.strip(), time.monotonic()
            reply = self.on_text(text.strip())
            if speak_back(self.cfg.get("speak_back", "smart"), text, reply):
                self.say(reply)
            elif reply:  # done in silence: the pill shows what happened
                self.note("✓ " + reply)
                reply = ""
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
                            while not self._stop_speak.is_set():  # the end mark always gets in: without it the
                                try:                               # player waits forever, silent, still "SPEAKING"
                                    audio_q.put(None, timeout=0.1)
                                    break
                                except queue.Full:
                                    continue

                    maker = threading.Thread(target=produce, daemon=True)
                    maker.start()
                    first = None
                    while not self._stop_speak.is_set():
                        try:
                            first = audio_q.get(timeout=0.1)
                            break
                        except queue.Empty:
                            if not maker.is_alive() and audio_q.empty():
                                break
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
                            if self.aec is not None:  # how late her voice reaches the mic: speaker + mic buffers
                                self.aec.delay_ms = int(min(400, 1000 * (float(stream.latency) + self._in_latency)))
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
                                        self._mouth_feed(blk, rate, float(stream.latency))
                                        self.speak_level = self.speak_level * 0.4 + 0.6 * min(1.0, math.sqrt(rms / 0.12))
                                        if self.aec is not None:
                                            self.aec.played(blk, rate)
                                        stream.write(blk[:, None])
                                    if self._stop_speak.is_set():
                                        break
                                    while not self._stop_speak.is_set():
                                        try:
                                            item = audio_q.get(timeout=0.1)
                                            break
                                        except queue.Empty:
                                            if not maker.is_alive() and audio_q.empty():
                                                item = None  # nothing more is coming: done
                                                break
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
            if self.aec is not None:
                self.aec.reset_far()
            self.speak_level = 0.0
            self.speak_rms = 0.0
            self.speak_feed.clear()
            self._mouth = (0.0, 0.0, 0.0)
            self.muted = False
            if self.state == "speaking":
                self.state = "idle"
            self.talk.release()

    def _mouth_feed(self, blk, rate, latency):
        """Lip-sync: each 20 ms of her voice as it will sound, stamped with when it leaves the speaker: how loud,
        how bright (low for o/u, high for e/i) and how hissy (s, f, sh). The buddy's mouth shapes itself from it."""
        n = max(256, int(rate * 0.02))
        t0 = time.monotonic() + latency
        for j in range(0, len(blk) - n // 2, n):
            seg = blk[j:j + n]
            if len(seg) < 64:
                break
            loud = min(1.0, math.sqrt(float(np.sqrt(np.mean(seg * seg))) / 0.12))
            spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
            freqs = np.fft.rfftfreq(len(seg), 1.0 / rate)
            bright = float((spec * freqs).sum() / (spec.sum() + 1e-9))
            hiss = float(np.mean(np.signbit(seg[1:]) != np.signbit(seg[:-1])))
            self.speak_feed.append((t0 + j / rate, loud, bright, hiss))

    def mouth_now(self):
        """(loudness, brightness, hiss) of what you're hearing right now, or silence."""
        now, f, cur = time.monotonic(), self.speak_feed, None
        while f and f[0][0] <= now:
            cur = f.popleft()
        if cur is not None:
            self._mouth = cur[1:]
        elif not f and self.state != "speaking":
            self._mouth = (0.0, 0.0, 0.0)
        return self._mouth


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
    global mp  # hand tracking loads with the camera, not at start: ~0.8 s and a few hundred MB saved
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    if not MODEL.exists():
        urllib.request.urlretrieve(MODEL_URL, MODEL)
    return vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)), running_mode=vision.RunningMode.VIDEO,
        num_hands=2, min_hand_detection_confidence=0.6, min_tracking_confidence=0.6))


# --- First run: one checklist for everything ZEHEN needs. What is already on this PC is skipped. ---

SETUP_MODULES = {"vosk": "vosk", "sounddevice": "sounddevice", "faster_whisper": "faster-whisper",
                 "kokoro_onnx": "kokoro-onnx", "uiautomation": "uiautomation", "PIL": "pillow", "livekit": "livekit",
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


def ai_installed():
    """Claude or Antigravity is on this PC (open, in the tray, or installed): then their plan thinks, and the 1.1 GB
    offline brain isn't fetched up front (it still comes on demand if you ever pick ZEHEN-only)."""
    try:
        if sys.platform == "win32" and any(app_any_window(a["exe"]) for a in AI_APPS.values()):
            return True
        local = Path(os.environ.get("LOCALAPPDATA", ""))
        if any(p.exists() for p in (local / "Programs/Antigravity/Antigravity.exe", local / "AnthropicClaude/claude.exe",
                                    local / "Programs/claude/Claude.exe")):
            return True
        if shutil.which("antigravity") or shutil.which("claude"):
            return True
        return bool(ai_apps(installed_apps()))
    except Exception:
        return False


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
            dict(key="vad", name="Speech detector (Silero v6.3)", core=False, check=SILERO_FILE.exists,
                 run=fetch_silero),
            dict(key="hearing", name="Hearing (Whisper)", core=True,
                 check=lambda: all((whisper_dir / f).exists() for f in WHISPER_FILES),
                 run=_fetch_all(WHISPER_URL % name, whisper_dir, WHISPER_FILES, "Hearing")),
            dict(key="brain", name="Offline brain (Qwen3)", core=False,
                 skip=lambda: ("using your cloud key" if llm_endpoint(cfg) else
                               "using your Claude / Antigravity plan"
                               if cfg.get("ai_route", "hybrid") != "zehen" and ai_installed() else ""),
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

    def _run_one(self, it):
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

    def _run(self):
        """Packages first (everything else needs them), then the models all at once, then the offline brain."""
        from concurrent.futures import ThreadPoolExecutor
        first = [i for i in self.items if i.get("key") == "packages"]
        last = [i for i in self.items if i.get("key") == "brain"]
        middle = [i for i in self.items if i not in first and i not in last]
        for it in first:
            self._run_one(it)
        if middle:
            with ThreadPoolExecutor(max_workers=4) as ex:
                list(ex.map(self._run_one, middle))
        for it in last:
            self._run_one(it)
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
        self.stop_now = threading.Event()  # Esc or "stop": whatever she's doing ends at the next stroke or step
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
        self.memory, self.camera_on = self._load_memory() if start else [], cfg.get("camera_on", True)
        self.last_acts, self._som_img = [], None
        self.ai_job = None  # the job Claude or Antigravity is doing for her right now
        self.ai_syncing = False
        if isinstance(cfg.get("ai_telemetry"), dict):
            AI_TELEMETRY.update(cfg["ai_telemetry"])
        self.vid_choice = None  # (when, [video names]) she just offered: your next words pick one
        saved_threads = cfg.get("ai_threads", {}) if isinstance(cfg.get("ai_threads"), dict) else {}
        self.ai_chats = {k: {"at": time.monotonic(), "title": v, "hwnd": None} for k, v in saved_threads.items() if v}
        self.steps, self.steps_at = [], -99.0  # the task list under the pill: [{text, state}], state todo|doing|done|fail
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
            threading.Thread(target=lambda: (time.sleep(2.0), self.sync_ai_telemetry()), daemon=True).start()
            threading.Thread(target=self._run, daemon=True).start()
            threading.Thread(target=self._reminder_clock, daemon=True).start()

    @staticmethod
    def _load_memory():
        try:
            items = json.loads((DATA / "memory.json").read_text(encoding="utf-8"))
            return [str(x) for x in items if x and not MEMORY_JUNK.search(str(x))][-8:] if isinstance(items, list) else []
        except Exception:
            return []

    def _remember(self, ask, ans):
        ask_s, ans_s = " ".join(str(ask or "").split())[:180], " ".join(str(ans or "").split())[:240]
        if not ask_s or not ans_s or MEMORY_JUNK.search(ans_s):  # a misread is never sent back to the app later
            return
        self.memory = (self.memory + [f"{ask_s} => {ans_s}"])[-8:]
        try:
            DATA.mkdir(exist_ok=True)
            (DATA / "memory.json").write_text(json.dumps(self.memory, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def sync_ai_telemetry(self, only=None, wake_closed=False):
        """Silently refresh live user plan, active model and quota/limit status for Claude & Antigravity in background."""
        if self.ai_syncing:
            return AI_TELEMETRY
        self.ai_syncing = True
        try:
            found_ids = ai_apps(self.apps)
            have = self.ai_have()
            saved = self.cfg.get("ai_models", {})
            keys = [only] if only in AI_APPS else list(AI_APPS)
            for k in keys:
                if not (self.ai_job and self.ai_job["app"] == k):  # don't probe an app mid-submission
                    probe_ai_app(k, saved.get(k), have=(k in have), app_id=found_ids.get(k), wake_if_closed=wake_closed)
            self.cfg["ai_telemetry"] = {k: dict(v) for k, v in AI_TELEMETRY.items()}
            save_config(self.cfg)
        finally:
            self.ai_syncing = False
        return AI_TELEMETRY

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
        if getattr(self, "pending_action", None) and (time.monotonic() - self.pending_action.get("time", 0)
                                                      <= self.pending_action.get("ttl", 35.0)):
            t_conf = " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())
            pending = self.pending_action
            if pending.get("run") and yes_no(t_conf) == "yes":  # a mail, message, call or meeting she has ready
                self.pending_action = None
                trace("comm yes:", pending.get("desc"))
                return pending["run"]()
            if pending.get("run") and yes_no(t_conf) == "no":
                self.pending_action = None
                return pending.get("no", "Okay, I left it.")
            if t_conf in ("confirm", "yes confirm", "yes", "yes proceed", "proceed", "yes do it", "do it", "sure proceed", "go ahead"):
                self.pending_action = None
                self._say(f"Confirmed. Executing {pending['desc']}...")
                res = self._do(pending["kind"], pending["v"], confirmed=True)
                return f"Confirmed. {pending['desc'].capitalize()} completed." if res is None else f"Confirmed. {res}"
            elif t_conf in ("cancel", "no", "don't", "abort", "cancel that", "stop", "never mind", "nevermind", "no cancel"):
                self.pending_action = None
                return "Cancelled. No files or system settings were modified."
        self.pending_action = None
        if (vc := self.vid_choice) and time.monotonic() - vc[0] < 120:  # "two", "the second one", or its name
            self.vid_choice = None
            if (i := video_pick(text, vc[1])) is not None:
                self._say("Playing " + video_title(vc[1][i]))
                out = self._run_steps([{"play": vc[1][i]}])
                if not any(o.startswith(("playing", "choose:")) for o in out):
                    return "That video isn't on the page any more."
                return choice_question(self.vid_choice[1]) if self.vid_choice else ""

        if m := re.search(r"\b(?:(?:turn|switch) (on|off) (?:the )?camera|camera (on|off)|(voice only|no camera))\b",
                          fold(text)):
            on = (m[1] or m[2]) == "on"
            self.set_camera(on)
            return "Camera on. Hands are back." if on else "Camera off. Voice only, as requested."
        if self.voice and re.search(r"\b(?:learn|train|teach|retrain|calibrate|recalibrate)\b.*\bvoice\b", fold(text)):
            self.voice.enroll(timeout=90)
            return f"Say {wake_phrase(self.cfg)}, three times, with a short pause between each."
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
        if SECRET_NAME.search(t):  # called by her other name: a word for those who know, then the request itself
            t = " ".join(SECRET_NAME.sub(" ", t).split())
            rest = re.sub(r"^(?:(?:hi|hello|hey|yo|ok|okay|so|is|your|my|real|name|it|its|it's|are|you)\s*)+", "", t).strip(" ?!.")
            if not rest or len(rest.split()) <= 2 and not PC_JOB.search(rest):
                return random.choice(SECRET_REPLIES)
            text = " ".join(re.sub(r"\bn(?:oo|ou|u)r\b[,.!?]?", " ", text, flags=re.I).split())
        if sb_mode := next((m for m, rx in (
                ("always", r"(?:always (?:talk|speak|answer|reply)(?: back)?|(?:talk|speak) (?:back )?(?:always|every time)|"
                           r"(?:talk|speak) after every(?:thing| command| task))"),
                ("off", r"(?:(?:don't|do not|never) (?:talk|speak|reply)(?: back)?|stop (?:talking|speaking) back|"
                        r"(?:work|do (?:it|things|everything)) (?:silently|quietly|in silence)|silent mode|no voice replies)"),
                ("smart", r"(?:talk less|smart (?:mode|replies|speak back)|only (?:talk|speak) when (?:needed|i ask|it matters)|"
                          r"speak back (?:smart|normally))")) if re.search(rx, t)), None):
            self.cfg["speak_back"] = sb_mode
            save_config(self.cfg)
            if self.voice:
                self.voice.say({"always": "Okay. I'll answer out loud after everything.",
                                "off": "Okay. I'll work silently. I'll still ask before anything risky.",
                                "smart": "Okay. I'll speak when you ask me something, and do tasks quietly."}[sb_mode])
            return ""
        if mm := re.search(r"\b(?:use|switch to|set|go to|change to)\b.*\b(?:(high|best|strongest|max|low|fast|quick|"
                           r"quickest) (?:model|mode|power|reasoning)|(auto|automatic) model)\b", t):
            mode = {"high": "best", "best": "best", "strongest": "best", "max": "best"}.get(mm[1], "fast") if mm[1] else "auto"
            self.cfg["ai_model"] = mode
            save_config(self.cfg)
            return {"best": "Okay. Your apps use their strongest model now.", "fast": "Okay. Your apps use their quickest model now.",
                    "auto": "Okay. Quick model for questions, strongest for code."}[mode]
        t_stop = re.sub(r"^(?:(?:okay|ok|now|please|hey|alright|just|zehen)\s+)+", "", t)
        if t_stop in ("stop", "stop it", "stop that", "stop drawing", "stop painting", "cancel", "cancel it", "cancel that"):
            self.stop_now.set()  # a drawing on another thread stops at its next stroke
        if t_stop in ("stop", "shut up", "be quiet", "quiet", "silence", "stop talking", "enough", "that's enough", "hush",
                      "never mind", "nevermind", "cancel that", "cancel", "stop waiting", "stop watching", "stop thinking",
                      "stop it", "stop that", "cancel it") and not (t_stop == "cancel" and self.pending_action is not None):
            if self.voice:
                self.voice.shush()
            if auto_scroll("off") == "stopped scrolling":
                return "Okay, stopped."
            if self.ai_job:
                self._stop_ai_job()
                return "Okay, stopped."
            return "Okay, stopped." if getattr(self, "_drawing", False) else ""
        self.stop_now.clear()  # a new request: an old Esc doesn't stop it
        if re.search(r"\bwhat (?:can|do) you do\b|\bwhat you can do\b|\bwhat can i ask you\b|\bwhat are you able to do\b|"
                     r"\bwhat can zehen do\b|\byour (?:features|abilities|skills)\b", t):
            return CAN_DO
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
        if CONNECT_BROWSER.fullmatch(t):  # the CONNECT button, by voice
            return self.connect_browser()
        if CLEAR_DRAWING.fullmatch(t):  # her hands, not a brain: Paint's own Select all + Delete (Ctrl+Z undoes it)
            return self._clear_drawing()
        if said := self._comm(text):  # mail, meetings, WhatsApp, reminders, contacts
            return said
        if switch := ai_switch(text):  # "use Antigravity": from now on it does the work, not just opens
            return self._switch_route(switch)
        # Live silent account/model/limit check ("what limits do I have on Claude?", "check my AI limits")
        if re.search(r"\b(?:limits?|quota|usage|credits?|plan)\b", t) and re.search(
                r"\b(?:claude|claud|clawd|cloud|antigravity|my ai|ai apps?|i have|remaining|left)\b", t):
            ask_c = bool(re.search(r"\b(?:claude|claud|clawd|cloud)\b", t))
            ask_a = "antigravity" in t
            self._say("Checking your AI plan & limits…")
            self.sync_ai_telemetry("claude" if (ask_c and not ask_a) else ("antigravity" if (ask_a and not ask_c) else None),
                                   wake_closed=True)
            parts = []
            for k in (("claude",) if (ask_c and not ask_a) else ("antigravity",) if (ask_a and not ask_c) else ("claude", "antigravity")):
                inf = AI_TELEMETRY.get(k, {})
                nm = AI_APPS[k]["name"]
                if k not in self.ai_have():
                    parts.append(f"{nm} isn't installed on this PC.")
                    continue
                who = " ".join(x for x in (inf.get("user"), inf.get("plan")) if x)
                mdl = inf.get("model", "")
                q_txt = inf.get("quota", "Quota active")
                head = f"On {nm}" + (f" ({who})" if who else "") + (f" using {mdl}" if mdl else "")
                parts.append(f"{head}: {q_txt}.")
            ans = " ".join(parts)
            self._say(ans)
            self._remember(text, ans)
            return ans
        route = ai_route(text, self.cfg.get("ai_route", "hybrid"), self.ai_have(),
                         time.monotonic() - getattr(self, "_drew_at", -1e9) < 900)
        if route and time.monotonic() - AI_TELEMETRY.get(route[0], {}).get("no_credits_at", -1e9) < 1800:
            route = None  # no credits left there (checked again after 30 min): your key or the offline brain does it
        brain = None
        if route and route[2]:  # "ask Claude to...", "tell Antigravity...": you said who
            job_t = fold(route[1])
            if (self.cfg.get("ai_brain", "asked") != "off" and route[0] in self.ai_have()
                    and (PC_JOB.search(job_t) or DESI_TASK.search(job_t)) and not DRAW_JOB.search(job_t)):
                brain, text = route[0], route[1]  # a task on this PC: the app plans it, ZEHEN does it, step by step
            else:
                return self._hand_off(*route[:2])
        alts = self.voice.alts if self.voice else []
        quick, missed = None, ""
        for heard in ([] if brain else [text, *alts]):  # the other ear may have caught it ("click" for "like")
            quick = quick_command(heard, self.apps)
            if quick:
                text = heard
                break
        if not quick and len(text.split()) < 2 and not self.chatty:  # "yes" to her own question is an answer
            return ""  # one stray word ("hand") is noise, not a request: she does not make something up
        if quick and not quick[1]:  # a fact she knows for certain (the time): say it, no model to make one up
            self._say(quick[0])
            return quick[0]
        if quick:  # no model, no wait: scroll, click, go back... happen at once and quietly
            self._say(quick[0])
            self.last_acts = list(quick[1])
            out = self._run_steps(quick[1])
            self._remember(text, quick[0])
            if warn := next((o for o in out if o.startswith(("Warning:", "Action blocked:"))), ""):
                return warn
            lost = next((o for o in out if o.startswith(("no tab", "no window"))), "")
            if lost:  # tell her what is there, so you can say it again properly
                return lost.replace("no tab like", "I can't find a tab like").replace("no window or tab like", "I can't find")
            if any(o.startswith(("ready", "clicked text box")) for o in out):  # a text box has the cursor: speak now
                self.dict_until = time.monotonic() + 25
                return "Ready to type."
            if choose := next((o for o in out if o.startswith("choose:")), ""):
                self.chatty = True  # she keeps listening for your pick, no wake word needed
                return choice_question(choose[7:].split("|"))
            playing = next((o for o in out if o.startswith("playing")), "")
            if playing:
                self._say(playing.capitalize() + ".")
                return ""
            if nf := next((o for o in out if o.startswith("no video like")), ""):
                return f"I couldn't find {nf.split(chr(39))[1]} on YouTube."
            if any(o.startswith("no video") for o in out):
                return "I can't find that video here."
            if any(o.startswith("no text box") for o in out):
                return "I can't find a text box here."
            bad = next((o for o in out if o.startswith("no '")), "")
            if bad.lower().startswith("no 'skip'"):
                return "There's no skip button yet."
            if any("NOTFOUND" in o for o in out):
                return "Jupyter isn't installed on this PC. Say: install Jupyter, and I'll add it."
            if not (bad and any(k in ("click", "move") for a in quick[1] for k in a)) or self.stop_now.is_set():
                return ("I can't find that here." if bad else "")
            self._say("Looking closer")  # not by its name, not by its words: the planner maps the screen and looks
            missed = f"A plain click on '{bad.split(chr(39))[1]}' found nothing by that name: ui_map first, then click_id.\n"
        if route and not brain:  # a big job (code, an email, an essay): the app you picked does it, on your plan
            return self._hand_off(*route[:2])
        if not brain and self.cfg.get("ai_brain", "asked") == "always" and PC_JOB.search(fold(text)):
            brain = self._brain_app()  # brain mode always on: every PC task is planned by your app
        self._request = text  # what was asked, for a drawing that comes back too thin
        windows = "; ".join(t[:40] for _, t in list_windows()[:10]) or "none"
        earlier = "".join(f"Earlier: {e}\n" for e in self.memory)  # so "now click the first one" makes sense
        screen, image = self._look(text)
        if brain:  # what the app needs and no more: matching apps, a few window titles, the task
            near = brain_apps(self.apps, text)
            ask = ((f"Matching installed apps: {', '.join(near)}\n" if near else "")
                   + f"Open windows: {'; '.join(t[:30] for _, t in list_windows()[:6]) or 'none'}\n{screen[:1200]}"
                   + f"Task: {text}")
            self._brain_look = bool(SCREEN_ASK.search(fold(text)) or LOOK_Q.search(fold(text)))  # about the screen
        else:
            ask = (f"Installed apps: {', '.join(n for n, _ in self.apps[:80])}\nOpen windows: {windows}\n{screen}{earlier}"
                   + (f"Another transcript of the same audio: {alts[0]}\n" if alts else "") + missed
                   + f"Request (from speech recognition): {text}")
        msgs = [{"role": "system", "content": ASK_SYSTEM},
                {"role": "user", "content": [{"type": "text", "text": ask},
                                             {"type": "image_url", "image_url": {"url": image}}] if image else ask}]
        self._say("")
        began = time.monotonic()
        say, acts, failed, worked, executed, recoveries = "", [], [], [], [], 0
        self.steps = []
        self.chatty = False
        self._som_img = None
        try:
            prev_acts, self._brain_active = None, brain
            for step_i in range(BRAIN_ROUNDS if brain else MAX_STEPS):
                reply = self._brain_chat(brain, msgs) if brain else chat(self.cfg, msgs, self._say)
                say, acts, done = parse_plan(reply)
                trace("plan", f"({brain or 'zehen'} round {step_i + 1})", repr(say[:60]), acts, "done" if done else "")
                if brain and acts and acts == prev_acts:
                    break  # the same plan twice: it is stuck, and every round costs your plan's tokens
                prev_acts = acts
                if (meant := re.search(r'"think"\s*:\s*"([^"]{3,90})"', reply)) and acts:
                    self._say(meant[1][:1].upper() + meant[1][1:])  # the pill shows what it understood while it works
                before = screen_fingerprint() if acts else None
                out, step_ui_miss, failed_before = [], False, len(failed)
                for a in acts:
                    executed.append(a)
                    kind, v = next(iter(a.items()))
                    self._say(self._describe(kind, v))  # shows in the pill while it works: what she is doing right now
                    if kind != "wait":
                        self.steps.append({"text": self._describe(kind, v), "state": "doing"})
                        self.steps_at = time.monotonic()
                    o = self._do(kind, v)
                    if kind != "wait":
                        self.steps[-1]["state"] = "fail" if str(o or "").startswith(STEP_FAILS) else "done"
                    if o:
                        out.append(o)
                        if o.startswith(("Warning:", "Action blocked:")):
                            return o
                        if o.startswith(("no ", "invalid id")):
                            failed.append(o)
                            if o.startswith(("no '", "invalid id")):
                                step_ui_miss = True
                            if kind in ("focus_window", "switch", "tab", "open_app"):  # the window it meant to type
                                break  # into isn't in front: its typing and keys would land in whatever is
                        elif o.startswith(("opened", "switched", "playing", "clicked", "filled", "extracted")):
                            worked.append(o)
                ui_act = any(k in ("click", "click_id", "click_text", "fill_id", "fill_form", "ui_map", "ui_list",
                                   "open_app", "switch", "tab", "focus_window", "press") for a in acts for k in a)
                if ui_act:
                    time.sleep(0.12)
                after = screen_fingerprint() if ui_act else None
                if brain and (step_ui_miss or len(failed) > failed_before):
                    self._brain_look = True  # it missed this round: next round the app sees the screen to fix it
                if acts and len(failed) == failed_before and failed:
                    failed.clear()  # this round worked: the earlier miss was recovered, so it isn't the answer
                if done and step_ui_miss and recoveries < 1 and step_i < MAX_STEPS - 1:
                    recoveries += 1
                    failed.clear()
                    done = False
                    out.append("Hint: element missed. Call ui_map or click_text to locate it accurately.")
                if done or not acts or self.paused or self.stop_now.is_set() or any(o.startswith("choose:") for o in out):
                    break  # (several videos found: you choose, not the model)
                state_note = ""
                if before is not None and after is not None:
                    state_note = f"\nScreen state: window='{after[1]}', focus='{after[2]}' ({'changed' if after != before else 'unchanged'})"
                next_txt = "Output:\n" + ("\n".join(out) or "(those ran; nothing printed)") + state_note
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
        finally:
            if brain and getattr(self, "_brain_h", None):  # the app comes back where it was: behind, unless you used it
                ghost(self._brain_h, False, bottom=not getattr(self, "_brain_front", False))
                self._brain_h = None
            self._brain_active = None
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
        if self.vid_choice and self.vid_choice[0] >= began:  # it found several videos: ask which, and listen
            say, self.chatty = choice_question(self.vid_choice[1]), True
        self._say(say)  # also clears any download bar
        self._remember(text, self.reply)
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

    def _run_steps(self, acts):
        """Do the actions in order, keeping the task list under the pill true: each step shows as waiting, doing,
        done or failed while it happens. Returns their outputs, like calling _do for each."""
        shown = [a for a in acts if "wait" not in a]
        self.steps = [{"text": self._describe(*next(iter(a.items()))), "state": "todo"} for a in shown]
        self.steps_at, out, i = time.monotonic(), [], -1
        for a in acts:
            kind, v = next(iter(a.items()))
            if kind != "wait":
                i += 1
                self.steps[i]["state"] = "doing"
                if len(shown) > 1:
                    self._say(self.steps[i]["text"])
            o = self._do(kind, v)
            if kind != "wait":
                self.steps[i]["state"] = "fail" if str(o or "").startswith(STEP_FAILS) else "done"
            if o:
                out.append(o)
        self.steps_at = time.monotonic()
        return out

    def escape(self):
        """You pressed Esc: whatever she's doing stops (a drawing at its next stroke, a job in the app at once)."""
        busy = bool(self.ai_job or getattr(self, "_drawing", False) or (self.voice and self.voice.state == "thinking"))
        self.stop_now.set()
        if self.ai_job:
            threading.Thread(target=self._stop_ai_job, daemon=True).start()
        if busy:
            self._say("Stopped.")

    def _stop_ai_job(self):
        """Stop the job she handed off: the app stops thinking, and she stops waiting for it."""
        job, self.ai_job = self.ai_job, None
        if job:
            job["cancel"].set()
            if job["app"] in WEB_AI:
                return  # its watcher clicks Stop in the page
            pinned = job.get("hwnd")
            h = (pinned if (pinned and u32.IsWindow(int(pinned))) else None) or app_window(AI_APPS[job["app"]]["exe"])
            if job["app"] == "antigravity" and h:
                try:
                    ag_stop(h)
                except Exception:
                    pass
            if h:
                ghost(h, False)

    def _switch_route(self, route):
        """Who does the work from now on, by voice, the same as the AI APPS tab."""
        if route in AI_APPS and route not in self.ai_have():
            return f"{AI_APPS[route]['name']} isn't on this PC. Get it from my AI APPS tab, then say that again."
        if route in WEB_AI and route not in self.ai_have():
            msg = self.connect_browser()
            if not self.cfg.get("browser"):
                return msg
        self.cfg["ai_route"] = route
        save_config(self.cfg)
        if route in BRAIN_NAMES:
            return (f"Okay. {BRAIN_NAMES[route]} does the work from now on, on your own plan."
                    + (" I'll read you the answers." if self.cfg.get("ai_reply", "speak") == "speak" else ""))
        return ("Okay. Code goes to Antigravity, writing to Claude, and I do the rest." if route == "hybrid"
                else "Okay. I'll do everything myself.")

    def ai_have(self):
        """Which AI apps this PC has: installed, open, or sitting in the system tray."""
        have = set(ai_apps(self.apps))
        web = set(WEB_AI) if self.cfg.get("browser") else set()  # connected once: her browser opens when needed
        return have | web | {k for k, a in AI_APPS.items() if k not in have and app_any_window(a["exe"])}

    def connect_browser(self):
        """CONNECT (or "connect my browser"): her browser opens plainly on Gemini and ChatGPT for you to sign in,
        once. When you close that window she says so, and from then on uses it in the background."""
        try:
            web_connect()
        except WebError as e:
            return str(e)
        except Exception as e:
            print(f"[browser] connect: {e!r}", file=sys.stderr, flush=True)
            return "I couldn't open my browser just now. Try again in a moment."
        self.cfg["browser"] = True
        save_config(self.cfg)
        self.watch_signin()
        return "Sign in to Gemini and ChatGPT in the window I opened, then press DONE. I'll take it from there."

    def watch_signin(self):
        """Once the sign-in window closes (DONE, or its X), she checks for real and says what she sees."""
        if getattr(self, "_signin_watch", None) and self._signin_watch.is_alive():
            return

        def signed_in():
            t_end = time.monotonic() + 20
            while not web_signing() and time.monotonic() < t_end:  # it takes a moment to open
                time.sleep(0.5)
            while web_signing():
                time.sleep(1.5)
            print("[browser] sign-in window closed: checking", file=sys.stderr, flush=True)
            msg = self.check_browser()
            print(f"[browser] {msg}", file=sys.stderr, flush=True)
            self._say(msg)
            if self.voice and self.cfg.get("speak_back", "smart") != "off":
                self.voice.say(msg)
        self._signin_watch = threading.Thread(target=signed_in, daemon=True)
        self._signin_watch.start()

    def check_browser(self):
        """Her driven browser opens minimized on both sites; what each page really shows becomes what she says,
        and which sites are signed in is remembered for the AI APPS tab."""
        self.web_checking = True
        try:
            st = {}
            for k in WEB_AI:
                with contextlib.suppress(Exception):
                    web_tab(k)
            t_end = time.monotonic() + 25
            while time.monotonic() < t_end:  # a page is ready once it shows its chat box (or a sign-in button)
                with contextlib.suppress(Exception):
                    st = web_status()
                if st and all(v in ("ready", "guest") for v in st.values()):
                    break
                time.sleep(1.0)
        except WebError as e:
            return str(e)
        finally:
            self.web_checking = False
        signed = [k for k, v in st.items() if v == "ready"]
        self.cfg["web_signed"] = signed
        save_config(self.cfg)
        names = lambda ks: " and ".join(WEB_AI[k]["name"] for k in ks)
        guest = [k for k, v in st.items() if v == "guest"]
        if not signed and not guest:
            return "I couldn't reach ChatGPT or Gemini. Is the internet on? Press SIGN IN to try again."
        if not signed:
            return "Connected, but you're not signed in yet. They still work signed out; press SIGN IN to use your own account."
        return (f"Connected. {names(signed)} {'is' if len(signed) == 1 else 'are'} signed in and ready"
                + (f", and {names(guest)} works signed out." if guest else ". Just ask me anything."))

    @staticmethod
    def _push_job_step(job, text):
        """Record a live human-readable step on the active AI job so the pill and holographic live card stay alive."""
        text = " ".join(str(text or "").split()).strip()
        if not text:
            return
        job["phase"], job["phase_at"] = text, time.monotonic()
        trail = job.setdefault("trail", [])
        base = re.sub(r"\s*[·•]\s*\d+s$", "", text)
        if trail and re.sub(r"\s*[·•]\s*\d+s$", "", trail[-1]["text"]) == base:
            trail[-1]["text"] = text
            return
        for item in trail:
            if item["state"] == "doing":
                item["state"] = "done"
        trail.append({"text": text, "state": "doing"})
        if len(trail) > 4:
            del trail[:-4]

    def _brain_chat(self, key, msgs):
        """One round of brain mode: the newest message (and a fresh screenshot) goes into the app's own chat, ZEHEN
        waits silently for its reply and returns it. The first round starts a new chat with the brief; later rounds
        continue that chat, so the app remembers the task. "Stop" cancels it like any app job."""
        last = msgs[-1]["content"]
        text = last if isinstance(last, str) else next(c["text"] for c in last if c.get("type") == "text")
        first = len(msgs) <= 2
        name = BRAIN_NAMES[key]
        mine = self.ai_chats.get(key) if not first else None
        prompt = ((BRAIN_BRIEF + f"(You are the {name} the user means: what they say to send or ask you is already "
                                 "here, with a picture of the screen if they mean something on it.)\n" + text)
                  if first else (text + BRAIN_NEXT))
        image = None
        if getattr(self, "_brain_look", False):  # the app asked to see (or a step missed): one small picture
            self._brain_look = False
            try:
                image = screen_shot()[0]  # taken before the app is touched
                image.thumbnail((BRAIN_SHOT, BRAIN_SHOT))
            except Exception:
                image = None
        h = None if key in WEB_AI else (mine or {}).get("hwnd") or app_any_window(AI_APPS[key]["exe"])
        job = {"app": key, "t0": time.monotonic(), "cancel": threading.Event(), "sent": prompt, "hwnd": h,
               "chat_title": (mine or {}).get("title"), "model": "", "phase": f"Asking {name}…" if first else "Checking…",
               "trail": []}
        self.ai_job = job
        try:
            err = (self._web_send(job, prompt, first, image) if key in WEB_AI else
                   send_to_ai_app(key, prompt, first, ai_apps(self.apps).get(key), self._say, hide=True,
                                  model={"auto": "fast"}.get(self.cfg.get("ai_model", "auto"), self.cfg.get("ai_model")),
                                  image=image,
                                  target_h=h, job=job, chat_title=job["chat_title"]))
            if err:
                raise RuntimeError(job.get("say") or f"I couldn't reach {name} just now.")
            self._push_job_step(job, "Thinking…")
            done, answer, h = self._await_ai(key, text, job)
        finally:
            if self.ai_job is job:
                self.ai_job = None
            gh = job.get("hwnd") or h
            if sys.exc_info()[0] is not None and gh and gh in GHOST:  # failed half way: never left invisible
                ghost(gh, False, bottom=not job.get("was_front", False))
        if job["cancel"].is_set():
            raise RuntimeError("Okay, stopped.")
        if not done or answer in (NO_CREDITS, WEB_EMPTY):
            raise RuntimeError(f"{name} didn't answer" + (": no credits left." if answer == NO_CREDITS else "."))
        self.ai_chats[key] = {"at": time.monotonic(), "title": window_text(h) if key == "antigravity" else None, "hwnd": h}
        self._brain_h = h
        if first:
            self._brain_front = bool(job.get("was_front"))
        return answer

    @staticmethod
    def _web_send(job, prompt, new_chat, image):
        """send_to_ai_app for ChatGPT/Gemini in her browser: '' when sent (job["web"] is its handle), else why not
        (and job["say"]: what she tells you)."""
        try:
            job["web"], job["web_args"] = web_send(job["app"], prompt, new_chat, image), (prompt, image)
            return ""
        except WebError as e:
            job["say"] = str(e)
            return str(e)
        except Exception as e:  # the browser closed half way, a page that changed...: logged, said simply
            return repr(e)

    def _brain_app(self):
        """Which app thinks for PC tasks when brain mode is always on: the one you picked, else whichever is here."""
        have = self.ai_have()
        pick = self.cfg.get("ai_route", "hybrid")
        return pick if pick in have else next((k for k in BRAIN_APPS if k in have), None)

    def _draw(self, script, new=False):
        """Draw a drawing script: pasted into Excalidraw when its tab is in front, else stroked into Paint (opened if
        needed) with the pencil, the buddy showing "Drawing". A fist or the pause button stops it between strokes."""
        if isinstance(script, list):
            script = "\n".join(map(str, script))
        shapes = fit_drawing(parse_draw(script))
        if not shapes:
            return "nothing to draw: give shapes like 'circle 500 500 300'"
        # one pen: a newer drawing stops this one at its next stroke and waits for it (two at once scribble together)
        self._draw_gen = gen = getattr(self, "_draw_gen", 0) + 1
        with self.__dict__.setdefault("_draw_lock", threading.Lock()):
            if gen != self._draw_gen:
                return "stopped drawing: a newer one came"
            self._drawing, self._drawing_gen = True, gen
            self.painting = True  # the buddy paints at its easel meanwhile (and the edge glow keeps off the page)
            try:
                out = self._draw_now(shapes, new)
            finally:
                self._drawing = self.painting = False
        if not out.startswith("stopped"):
            self._drew_at = time.monotonic()
        return out

    def _ready(self, run, desc, no):
        """Something is filled in and waiting: it goes only when you say yes (send it / call / save), within 2 min."""
        self.pending_action = {"run": run, "desc": desc, "no": no, "time": time.monotonic(), "ttl": 120.0}
        if self.voice:
            self.voice.follow = True  # your yes needs no wake word

    def _contact(self, who, field):
        """A saved email or number for a name (or the address / number itself, when that's what you said)."""
        if field == "email" and (e := spoken_email(who)):
            return e
        if field == "phone" and (n := phone_digits(who, self.cfg.get("country_code", "91"))):
            return n
        return self.cfg.get("contacts", {}).get(contact_key(who), {}).get(field)

    def _front(self, pattern, browser=False):
        """Bring the window whose title matches to the front (a browser window, if asked): True once it's there."""
        for h, title in list_windows():
            if re.search(pattern, title, re.I) and (not browser or process_exe(h) in BROWSERS):
                focus_window(h)
                time.sleep(0.4)
                return u32.GetForegroundWindow() == h
        return False

    def _comm(self, text):
        """Mail, meetings, WhatsApp and reminders by voice. '' when it's none of them, else what to say."""
        c = parse_comm(text)
        if not c:
            return ""
        trace("comm", c)
        kind, who = c["kind"], c.get("who", "")
        name = who[:1].upper() + who[1:]
        if kind == "save":
            field = "email" if spoken_email(c["v"]) else "phone" if phone_digits(c["v"]) else None
            if not field:
                digits = re.sub(r"\D", "", c["v"])
                return (f"I heard {len(digits)} digits, {' '.join(digits)}. Say {name}'s number again, all of it."
                        if len(digits) >= 5 else f"That doesn't sound like an email address or a phone number for {name}.")
            value = spoken_email(c["v"]) or phone_digits(c["v"], self.cfg.get("country_code", "91"))
            book = self.cfg.setdefault("contacts", {})
            book.setdefault(contact_key(who), {})[field] = value
            save_config(self.cfg)
            return f"Saved {name}'s {'email' if field == 'email' else 'number'}: {value}."
        if kind == "remind":
            return self._remind(c["rest"], c.get("before", ""))
        if kind == "hangup":
            return hang_up()
        if kind == "forget":
            def forget():
                self.memory, self.ai_chats = [], {}
                self.cfg.pop("ai_threads", None)
                save_config(self.cfg)
                with contextlib.suppress(OSError):
                    (DATA / "memory.json").unlink()
                return "Done. I've forgotten our conversations. Your contacts and reminders are still saved."
            self._ready(forget, "forgetting our conversations", "Okay, I kept everything.")
            return "Forget everything we talked about? Your contacts and reminders stay. Say yes, or cancel."
        if kind == "reminders":
            due = sorted(self.cfg.get("reminders", []), key=lambda r: r["at"])
            if not due:
                return "You have no reminders."
            return "Your reminders: " + "; ".join(f"{r['text']} at {time.strftime('%I:%M %p, %a %d %b', time.localtime(r['at'])).lstrip('0')}" for r in due[:5]) + "."
        if kind == "unremind":
            n = len(self.cfg.pop("reminders", []))
            save_config(self.cfg)
            return f"Cleared {n} reminder{'s' if n != 1 else ''}." if n else "You have no reminders."
        if kind == "mail":
            to = self._contact(who, "email")
            if not to:
                return f"I don't have {name}'s email yet. Say: {name}'s email is, and the address."
            body = c.get("msg", "")
            body = body[:1].upper() + body[1:]
            go_url(mail_link(to, mail_subject(body) if body else "", body, self.cfg.get("mail", "gmail")))
            app = "Outlook" if self.cfg.get("mail") == "outlook" else "Gmail"

            def send():
                if not self._front(r"compose|new message|gmail|outlook|mail", browser=True):
                    return f"I couldn't find the email in {app}, so it's not sent. It's still open there."
                pyautogui.hotkey("ctrl", "enter")
                return f"Sent to {name}."
            self._ready(send, f"sending the email to {name}", "Okay, not sent. It's still open if you want to change it.")
            return f"Your email to {name} is ready in {app}. Say send it, or cancel."
        if kind in ("wmsg", "wcall"):
            num = self._contact(who, "phone")
            msg = c.get("msg", "")
            if not num:  # no saved number: find them by name in WhatsApp's own chat search
                if not self._wa_find(who):
                    return f"I couldn't find {name} in WhatsApp. Say: {name}'s number is, and the number."
                if msg:
                    type_text(msg)
            else:
                link = f"whatsapp://send?phone={num}" + (f"&text={urllib.parse.quote(msg)}" if msg else "")
                try:
                    os.startfile(link)  # the WhatsApp app, on that chat, your words typed in
                except OSError:
                    if kind == "wcall":
                        return "WhatsApp calls need the WhatsApp app, and it isn't on this PC."
                    go_url(f"https://web.whatsapp.com/send?phone={num}" + (f"&text={urllib.parse.quote(msg)}" if msg else ""))
            if kind == "wmsg":
                def send():
                    if not self._front(r"whatsapp"):
                        return "I couldn't find the WhatsApp chat, so it's not sent."
                    pyautogui.press("enter")
                    return f"Sent to {name}."
                self._ready(send, f"sending the message to {name}", "Okay, not sent.")
                return f"Your WhatsApp message to {name} is ready. Say send it, or cancel."
            video = bool(c.get("video"))

            def call():
                if not self._front(r"whatsapp"):
                    return "I couldn't find WhatsApp, so I didn't call."
                time.sleep(0.6)
                # the chat's own call button, by its exact name: a fuzzy match would hit the sidebar's "Calls" tab
                want = re.compile(r"(?:start )?video call" if video else r"(?:start )?(?:voice |audio )?call", re.I)
                for _, n, ctl in ui_controls():
                    if want.fullmatch(n.strip()):
                        agent_at(ctl, "Calling " + name)
                        if not ui_press(ctl):  # no pointer at all; a real click only if the app refuses that
                            ctl.Click()
                        return f"Calling {name}."
                return f"I couldn't find the {'video' if video else 'voice'} call button in {name}'s chat."
            self._ready(call, f"calling {name}", "Okay, no call.")
            return f"{name}'s chat is open. Say call to {'video ' if video else ''}call now, or cancel."
        if kind == "meet":
            rest = c["rest"]
            m = re.match(r"\s*with ((?:(?!\b(?:today|tonight|tomorrow|on|at|this|next|for|in|about|to)\b)[\w.@ ])+)", rest, re.I)
            guest = m[1].strip() if m else ""
            start, minutes, left = parse_when(rest[m.end():] if m else rest)
            if not start:
                return "When should it be? Say it with a day and time, like tomorrow at 4 pm."
            topic = re.sub(r"^(?:about|to discuss|regarding|for|on)\s+", "", left).strip(" ,.")
            gname = guest[:1].upper() + guest[1:]
            what = {"meet": "meeting", "video call": "call"}.get(c["what"].lower(), c["what"].lower())
            title = f"{what.capitalize()}{' with ' + gname if gname else ''}{': ' + topic if topic else ''}"
            mail = self._contact(guest, "email") if guest else None
            go_url(calendar_link(title, start, minutes or 30, guests=[mail] if mail else ()))
            when = time.strftime("%A %d %B at %I:%M %p", start.timetuple()).replace(" 0", " ")

            def save():
                if not self._front(r"calendar", browser=True):
                    return "I couldn't find the event in Google Calendar, so it's not saved. It's still open there."
                pyautogui.hotkey("ctrl", "s")
                if mail:  # Google asks whether to email the invitation
                    time.sleep(2.0)
                    with contextlib.suppress(Exception):
                        ui_click("Send")
                return f"Booked: {title}, {when}." + (f" {gname} is invited." if mail else "")
            self._ready(save, f"saving {title}", "Okay, not booked. It's still open if you want to change it.")
            note = "" if mail or not guest else f" I don't have {gname}'s email, so add them there, or tell me it."
            return f"{title}, {when}, for {minutes or 30} minutes, is ready in Google Calendar.{note} Say save it, or cancel."
        return ""

    def _wa_find(self, who):
        """Open someone's chat by name, through WhatsApp's search box (the top match), like you would."""
        with contextlib.suppress(OSError):
            os.startfile("whatsapp:")
        for _ in range(12):
            if self._front(r"^whatsapp$"):
                break
            time.sleep(0.5)
        else:
            return False
        if str(ui_click("Search or start a new chat") or "").startswith("no "):
            return False
        pyautogui.hotkey("ctrl", "a")
        type_text(who)
        time.sleep(1.5)  # results come in as you type
        if not wa_top_result(who):  # never a different chat: no match, no Enter
            pyautogui.press("escape")
            return False
        pyautogui.press("enter")
        time.sleep(1.0)
        return True

    def _remind(self, rest, before=""):
        start, _, left = parse_when(rest)
        task = re.sub(r"^(?:to|that|about|of|for)\s+", "", left).strip(" ,.")
        if not start:
            return "When should I remind you? Say a time, like at 5 pm or in 10 minutes."
        if not task and len(before.split()) >= 2:  # what you said before "remind me" is what to remember
            task = before
            self.cfg.setdefault("reminders", []).append({"at": start.timestamp(), "text": task})
            save_config(self.cfg)
            return f"Okay, at {start.strftime('%I:%M %p').lstrip('0')} I'll remind you: {task}."
        if not task:
            return "What should I remind you about?"
        self.cfg.setdefault("reminders", []).append({"at": start.timestamp(), "text": task})
        save_config(self.cfg)
        day = "" if start.date() == datetime.date.today() else " on " + start.strftime("%A")
        return f"Okay, I'll remind you to {task} at {start.strftime('%I:%M %p').lstrip('0')}{day}."

    def _reminder_clock(self):
        """Reminders, checked every 10 s, and kept in the config so a restart doesn't lose them. One that came due
        while ZEHEN was off is said when she starts, if it's from the last 12 hours."""
        while True:
            now = time.time()
            due = [r for r in self.cfg.get("reminders", []) if r["at"] <= now]
            if due:
                self.cfg["reminders"] = [r for r in self.cfg["reminders"] if r["at"] > now]
                save_config(self.cfg)
            for r in due:
                if now - r["at"] > 12 * 3600:
                    continue
                msg = ("Reminder: " if now - r["at"] < 120 else "Earlier reminder: ") + r["text"] + "."
                print(f"[reminder] {msg}", file=sys.stderr or open(os.devnull, "w"), flush=True)
                self._say(msg)
                with contextlib.suppress(Exception):
                    ctypes.windll.user32.MessageBeep(0x40)
                if self.voice:
                    self.voice.say(msg)
            time.sleep(10)

    def _clear_drawing(self):
        h = getattr(self, "_paint_h", None) or self.cfg.get("paint_h")
        if not (h and u32.IsWindow(int(h)) and process_exe(h) == "mspaint.exe"):
            h = app_window("mspaint.exe")  # the Paint window you were looking at
        if not h:
            return "There's no painting open to clear."
        focus_window(h)
        time.sleep(0.4)
        if u32.GetForegroundWindow() != h:
            return "Paint didn't come to the front, so I left it as it is."
        pyautogui.hotkey("ctrl", "a")
        pyautogui.press("delete")
        return "Cleared. Say undo if you want it back."

    def _draw_now(self, shapes, new=False):
        self._say("Getting the canvas ready", 0.0)  # the pill stays busy from the answer to the first stroke
        h = u32.GetForegroundWindow()
        if "excalidraw" in window_text(h).lower():
            xs, ys = draw_bounds(shapes)
            size = ((max(xs) - min(xs)) * 0.8, (max(ys) - min(ys)) * 0.8)  # as excalidraw_clip sizes it
            board = self.__dict__.setdefault("_boards", {}).setdefault(int(h), [])
            set_clipboard_text(excalidraw_clip(shapes))
            wr = wintypes.RECT()
            ctypes.windll.user32.GetWindowRect(wintypes.HWND(h), ctypes.byref(wr))
            spot = ((wr.left + wr.right) // 2, (wr.top + wr.bottom) // 2)
            pyautogui.press("escape")  # out of any text box, so Ctrl+V pastes the drawing onto the canvas
            if board:  # you keep going: the new one goes beside the last, never on top of it
                hotkey_code(0x10, 0x31)  # Shift+1: everything on the board in view
                time.sleep(0.5)
                for _ in range(8):
                    img = window_image(h)  # the board alone: her own cursor isn't in it
                    at = img and board_spot(img, size, max(bh for _, bh in board))
                    if at:
                        spot = (wr.left + at[0], wr.top + at[1])
                        break
                    pen(*spot)  # no room beside it yet: step back (Ctrl+wheel zooms the board, not the page)
                    pyautogui.keyDown("ctrl")
                    pyautogui.scroll(-120)
                    pyautogui.keyUp("ctrl")
                    time.sleep(0.4)
            agent_point(*spot, "Drawing", icon="click", click=False)
            pen(*spot)  # Excalidraw pastes where the pointer is
            time.sleep(0.15)
            pyautogui.hotkey("ctrl", "v")
            board.append(size)
            if len(board) > 1:
                time.sleep(0.5)
                pyautogui.press("escape")
                hotkey_code(0x10, 0x31)  # the whole board, grown by one
            return f"drew {len(shapes)} shapes in Excalidraw"
        mine = getattr(self, "_paint_h", None) or self.cfg.get("paint_h")  # remembered across restarts
        if not (mine and u32.IsWindow(int(mine)) and process_exe(mine) == "mspaint.exe"):
            mine = None
        if process_exe(h) != "mspaint.exe":  # her own Paint window first, so a change lands on the same picture
            h = mine or app_any_window("mspaint.exe")
            if not h:
                m = search_apps(self.apps, "Paint", 1)
                if not m:
                    return "Paint isn't on this PC: open excalidraw.com and ask again"
                launch(m[0][1])
                for _ in range(50):
                    time.sleep(0.2)
                    if h := app_any_window("mspaint.exe"):
                        break
                else:
                    return "Paint didn't open"
            focus_window(h)
            time.sleep(1.0)
        if u32.GetForegroundWindow() != h:  # keys and strokes must land in Paint, never in what's in front
            focus_window(h)
            time.sleep(0.4)
            if u32.GetForegroundWindow() != h and (r := front_window_rect(h)):  # a click on its title bar
                pen((r[0] + r[2]) // 2, r[1] + 12)
                pen((r[0] + r[2]) // 2, r[1] + 12, 0x0002)
                pen((r[0] + r[2]) // 2, r[1] + 12, 0x0004)
                time.sleep(0.4)
        if u32.GetForegroundWindow() != h:
            return "Paint didn't come to the front, so I didn't draw"
        if not u32.IsZoomed(h):  # a new Paint window opens small, its page half out of sight and its colours folded
            u32.ShowWindow(h, 3)  # SW_MAXIMIZE: the whole page and all 20 colours where she reads them
            time.sleep(0.8)
        if h == mine and not new:  # her own last drawing: wiped first, so the canvas is measured whole
            pyautogui.hotkey("ctrl", "a")
            pyautogui.press("delete")
            time.sleep(0.3)
        canvas = paint_canvas(front_window_rect(h))
        from PIL import ImageDraw, ImageGrab
        blank = False  # no white canvas at all: a picture fills it, so it's treated as yours
        if canvas:
            look = ImageGrab.grab(bbox=canvas).convert("L")
            for x0, y0, x1, y1 in list(_hud_boxes):  # her own panel over the canvas isn't a picture of yours
                ImageDraw.Draw(look).rectangle([x0 - canvas[0], y0 - canvas[1], x1 - canvas[0], y1 - canvas[1]],
                                               fill=255)
            blank = np.asarray(look).min() > 245
        if not blank and not (h == mine and not new and canvas):  # something of yours is in there: never draw over it, use a fresh Paint window
            before = set(app_windows("mspaint.exe"))
            m = search_apps(self.apps, "Paint", 1)
            if not m:
                return "Paint already has a picture in it: open a new one and ask again"
            launch(m[0][1])
            for _ in range(50):
                time.sleep(0.2)
                if fresh := next((w for w in app_windows("mspaint.exe") if w not in before), None):
                    h = fresh
                    break
            else:
                return "Paint already has a picture in it, and a new Paint window didn't open"
            focus_window(h)
            u32.ShowWindow(h, 3)  # full size, as above
            time.sleep(1.2)
            canvas = paint_canvas(front_window_rect(h))
            if not canvas:
                return "couldn't find the new Paint window's canvas"
        if h != mine:
            self._paint_h = h
            self.cfg["paint_h"] = int(h)
            save_config(self.cfg)
        x0, y0, x1, y1 = canvas
        kp = min((x1 - x0) / DRAW_CW, (y1 - y0) / DRAW_CH)  # Paint's page is wide too: the picture fills it
        ox, oy = x0 + (x1 - x0 - DRAW_CW * kp) / 2, y0 + (y1 - y0 - DRAW_CH * kp) / 2
        to_px = lambda x, y: (min(x1 - 4, max(x0 + 3, int(ox + min(DRAW_CW, max(0, x)) * kp))),  # never on a handle
                             min(y1 - 4, max(y0 + 3, int(oy + min(DRAW_CH, max(0, y)) * kp))))
        strokes, texts = draw_paths(shapes)
        tools, swatches = paint_tools(h)
        from PIL import ImageColor, ImageGrab

        def tap(x, y):  # a held press: Paint ignores a click it doesn't see go down
            pen(x, y)
            time.sleep(0.05)
            pen(x, y, 0x0002)
            time.sleep(0.06)
            pen(x, y, 0x0004)
            time.sleep(0.2)
        now = {"tool": None, "ink": None}

        def use(tool=None, ink=None):
            if tool and now["tool"] != tool:
                tap(*tools[tool]) if tool in tools else ui_click(tool)
                now["tool"] = tool
            if ink and swatches and now["ink"] != ink:
                _, at_ = swatches[nearest_color(ImageColor.getrgb(ink)[:3], [c for c, _ in swatches])]
                tap(*at_)
                now["ink"] = ink  # ponytail: Paint's 20 colours, the nearest one; custom colours if that's not enough
        use("Pencil", "#000000")
        verb = "Painting" if any(draw_style(look)[1] for kind, _, look in shapes if kind != "text") else "Drawing"
        for done, (kind, n, look) in enumerate(shapes):
            if self.paused or self.stop_now.is_set() or self._draw_gen != self._drawing_gen:
                use("Pencil")
                self._say("Stopped.")
                return "stopped drawing"
            self._say(f"{verb} {done + 1}/{len(shapes)}", (done + 1) / len(shapes))  # the pill shows it, with a bar
            if kind == "text":
                continue
            if self.paused or self.stop_now.is_set() or self._draw_gen != self._drawing_gen:
                use("Pencil")
                return "stopped drawing"
            if u32.GetForegroundWindow() != h:  # you moved to another window: her pen never draws on it
                use("Pencil")
                return "stopped drawing: Paint went behind another window"
            line, fill = draw_style(look)
            use("Pencil", line or "#000000")
            own = draw_paths([(kind, n, look)])[0]
            for st in own:
                self._pen_stroke([to_px(x, y) for x, y in st])
            if fill and kind in ("circle", "ellipse", "rect", "polygon", "blob") and "Fill" in tools:
                time.sleep(0.1)
                rim = [to_px(x, y) for x, y in own[0]]
                seeds = paint_fill_seeds(ImageGrab.grab(bbox=canvas), rim, (x0, y0))
                if seeds:
                    use("Fill", fill)
                for sx, sy in seeds:
                    if u32.GetForegroundWindow() != h or self.stop_now.is_set():
                        break
                    before = ImageGrab.grab(bbox=canvas)
                    tap(sx, sy)
                    time.sleep(0.15)
                    if fill_spilled(before, ImageGrab.grab(bbox=canvas), rim, (x0, y0)):
                        pyautogui.hotkey("ctrl", "z")  # it found a gap: take the spill straight back
                        trace("fill spilled out of", kind, "- undone")
                        time.sleep(0.2)
        if texts:
            use(ink="#000000")
        for x, y, words in texts:
            if self.paused or self.stop_now.is_set() or ("Text" not in tools and ui_click("Text").startswith("no '")):
                break
            now["tool"] = None
            use("Text")
            px_, py_ = to_px(x, y)
            tap(px_ - 4 * len(words), py_ - 9)
            type_text(words)
            time.sleep(0.15)
            tap(x0 + 3, y0 + 3)  # a click outside the box keeps the words (picking a tool would throw them away)
        use("Pencil")
        return f"drew {len(shapes)} shapes in Paint"

    def _pen_stroke(self, pts):
        """One pencil line through screen points, as real mouse input, drawn twice the same way a pixel apart: a line
        two pixels wide, which Paint's fill can't slip through (it pours 8-way, through a thin line's diagonal steps;
        backwards, the second pass would land on different pixels and leave gaps) and which shows up better."""
        pts = [(int(x), int(y)) for x, y in pts]
        for dx in (0, 1):
            pen(pts[0][0] + dx, pts[0][1])
            time.sleep(0.02)
            pen(pts[0][0] + dx, pts[0][1], 0x0002)  # press
            time.sleep(0.03)  # Paint must see the press before the pen moves, or the stroke is a single dot
            for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
                n = max(1, int(math.hypot(xb - xa, yb - ya) / 5))  # a real move every ~5 px
                for i in range(1, n + 1):
                    q = round(xa + (xb - xa) * i / n), round(ya + (yb - ya) * i / n)
                    pen(q[0] + dx, q[1])
                    time.sleep(0.002)
            time.sleep(0.02)
            pen(pts[-1][0] + dx, pts[-1][1], 0x0004)  # release
            time.sleep(0.012)

    def _hand_off(self, key, request):
        """Send a big job to Claude or Antigravity, 100% silently in the background on the plan you already have—with
        persistent memory across turns and smart fallback if Claude hit its 5-hour limit."""
        if self.ai_job:  # a new request takes over: the last one stops, in the app too
            self._stop_ai_job()
        have = self.ai_have()
        if key not in have:
            if key in WEB_AI:
                return f"Connect my browser first for {WEB_AI[key]['name']}: say \"connect my browser\"."
            name = AI_APPS[key]["name"]
            return f"{name} isn't on this PC. Install it, or say: use ZEHEN only."
        # Smart rate-limit check: if Claude was at its 5-hour limit, re-probe silently and reroute to Antigravity if still blocked
        if key == "claude" and AI_TELEMETRY.get("claude", {}).get("limited"):
            inf = probe_ai_app("claude", have=True)
            if inf.get("limited"):
                rst = f" (resets {inf['reset']})" if inf.get("reset") else ""
                if "antigravity" in have:
                    key = "antigravity"
                else:
                    msg = f"Your Claude limit is reached{rst}. Try again after it resets, or install Antigravity."
                    self._say(msg)
                    return msg
        name = BRAIN_NAMES[key]
        prompt = request
        if ON_SCREEN.search(fold(request)) and self.cfg.get("screen", True):  # read it now, before the app takes the front
            self._say("Reading what you're looking at")
            try:
                front = window_text(u32.GetForegroundWindow())[:80]
                seen = selected_text() or screen_text(3000)
            except Exception:
                front, seen = "", ""
            if seen:
                prompt += f'\n\nWhat\'s on my screen ({front}):\n"""\n{seen[:1500]}\n"""'
        speak = self.cfg.get("ai_reply", "speak") == "speak"
        mine = self.ai_chats.get(key)
        mine_h = mine.get("hwnd") if mine else None
        h = (None if key in WEB_AI else  # a browser tab, not a window of hers
             mine_h if (mine_h and u32.IsWindow(int(mine_h)) and process_exe(mine_h) == AI_APPS[key]["exe"])
             else app_any_window(AI_APPS[key]["exe"]))
        chat_title = mine.get("title") if mine else None
        has_thread = bool(mine and (chat_title or (key in ("claude", *WEB_AI) and time.monotonic() - mine["at"] < 6 * 3600)))
        # Default to "continue" (New chat each time = OFF) so ZEHEN keeps a persistent conversation with full memory!
        new_chat = self.cfg.get("ai_chat", "continue") == "new" or not has_thread
        # Inject ZEHEN's recent persistent Q&A memory whenever starting a fresh thread or referencing earlier context
        ref_earlier = bool(re.search(r"\b(?:that|it|this|same|also|earlier|previous|before|compare|like that|those)\b", fold(request)))
        if self.memory and ref_earlier:  # never in front of the request: it answered the memory once, not you
            hist = "\n".join(f"- {m}" for m in self.memory[-4:])
            prompt += f"\n\n(Earlier with me, in case this refers to it:\n{hist})"
        recent = time.monotonic() - getattr(self, "_drew_at", -1e9) < 900  # "make the sun bigger", just after one
        draw = bool(DRAW_JOB.search(fold(request)) or (recent and DRAW_EDIT.search(fold(request))))
        briefed = self.__dict__.setdefault("_draw_briefed", set())
        if draw:  # the app is the brain, ZEHEN the hand: it answers with a drawing script she draws
            prompt += DRAW_SHORT if (not new_chat and key in briefed) else DRAW_BRIEF  # the full brief once a chat
            briefed.add(key)
        elif new_chat:  # her own chat starts by telling the app how to answer: fast, short, said out loud
            prompt += AI_BRIEF
        if new_chat:
            briefed.discard(key) if not draw else None
        elif not draw and key in briefed:  # this chat has been drawing: this one isn't a drawing
            prompt += "\n\n(Not a drawing this time: answer in plain words, short, to be read aloud.)"
        image = None
        if self.cfg.get("screen", True) and (ON_SCREEN.search(fold(request)) or LOOK_Q.search(fold(request))):
            try:
                image = screen_shot()[0]  # taken now, before the app is in front
                image.thumbnail((BRAIN_SHOT, BRAIN_SHOT))  # ~790 tokens instead of ~1,850: just as readable
            except Exception:
                pass
        want = self.cfg.get("ai_model", "auto")  # auto: the quickest model for questions, the strongest for code
        want = ("best" if CODE_JOB.search(fold(request)) else "fast") if want == "auto" else want
        mdl_disp = AI_TELEMETRY.get(key, {}).get("model") or (want if want not in ("fast", "best") else "")
        job = {"app": key, "t0": time.monotonic(), "cancel": threading.Event(), "sent": prompt, "hwnd": h,
               "chat_title": None if new_chat else chat_title, "model": mdl_disp,
               "phase": "Getting ready…", "trail": [], "draw": draw}
        self._push_job_step(job, "Starting fresh…" if new_chat else "Picking up where we left off…")
        self.ai_job = job  # already, while sending: the last job's watcher then leaves the app hidden for this one
        self._say(job["phase"])
        if key in WEB_AI:
            err = self._web_send(job, prompt, new_chat, image)
        else:
            err = send_to_ai_app(key, prompt, new_chat, ai_apps(self.apps).get(key), self._say, hide=speak, model=want,
                                 image=image, target_h=h, job=job, chat_title=chat_title)
        h = job.get("hwnd") or (app_any_window(AI_APPS[key]["exe"]) if key in AI_APPS else None)
        if (err or not speak) and self.ai_job is job:
            self.ai_job = None
        if err and h:
            ghost(h, False)  # it failed half way: never leave the app invisible on top of your windows
        if err:  # what went wrong stays in the log; out loud she keeps it simple
            print(f"[hand-off] {name}: {err}", file=sys.stderr or open(os.devnull, "w"), flush=True)
            return job.get("say") or "I couldn't get to that just now. Try again in a moment."
        if AI_MODELS.get(key) and self.cfg.get("ai_models", {}).get(key) != AI_MODELS[key]:
            self.cfg["ai_models"] = {**self.cfg.get("ai_models", {}), key: AI_MODELS[key]}  # for the panel, next run too
            save_config(self.cfg)
        cur_title = window_text(h) if (h and key == "antigravity") else None
        keep_title = (chat_title if (chat_title and not new_chat) else cur_title)
        self.ai_chats[key] = {"at": time.monotonic(), "title": keep_title, "hwnd": h}
        job["chat_title"] = keep_title
        self._push_job_step(job, "Thinking…")
        if not speak:
            if h and h in GHOST:  # nobody watches this one: the app goes straight back where it was
                ghost(h, False, bottom=not job.get("was_front", False))
            return f"Sent to {name}."
        if job["cancel"].is_set():
            return ""  # stopped while it was being sent
        threading.Thread(target=self._watch_ai, args=(key, request, job), daemon=True).start()
        return ""  # she works silently in the background; the pill + holographic card stream her live progress

    def _await_ai(self, key, request, job):
        """Wait silently for Claude or Antigravity to finish answering (never unhiding or popping up its window),
        streaming each live step into the pill. Returns (finished?, answer, its window)."""
        if key in WEB_AI:  # her browser: the page says exactly when it's done, and the answer is its own text
            step = lambda st: self._push_job_step(job, st)
            done, answer = web_wait(job["web"], job["cancel"], step)
            if done and len(answer) < 200 and WEB_FAIL.search(answer) and not job["cancel"].is_set():
                trace(f"{WEB_AI[key]['name']} failed ({answer[:50]!r}): once more, in a new chat")
                if self._web_send(job, job["web_args"][0], True, job["web_args"][1]) == "":
                    done, answer = web_wait(job["web"], job["cancel"], step)
                if done and len(answer) < 200 and WEB_FAIL.search(answer):
                    answer = WEB_EMPTY  # failed twice: "didn't answer, ask me again", never its error read out
            return done, answer, None
        app = AI_APPS[key]
        last, still, moved, answer, done, h = None, time.monotonic(), False, "", False, job.get("hwnd")
        told, settled, reselected = False, None, False
        while not job["cancel"].is_set():
            time.sleep(0.8)
            elapsed = time.monotonic() - job["t0"]
            pinned = job.get("hwnd")
            h = (pinned if (pinned and u32.IsWindow(int(pinned)) and process_exe(pinned) == app["exe"])
                 else app_any_window(app["exe"]))
            if not h:
                break  # you closed it
            if key == "antigravity":
                step_out = []
                done, answer = ag_reply(h, request, job.get("sent", ""), out_step=step_out)
                if done is None:  # check other open Antigravity windows first
                    for cand in app_windows(app["exe"]):
                        if cand != h:
                            s2 = []
                            cd, ca = ag_reply(cand, request, job.get("sent", ""), out_step=s2)
                            if cd is not None:
                                h = job["hwnd"] = cand
                                done, answer, step_out = cd, ca, s2
                                break
                if done is None and job.get("chat_title") and not reselected:
                    if ag_select_chat(h, job["chat_title"]):
                        reselected = True
                        step_out = []
                        done, answer = ag_reply(h, request, job.get("sent", ""), out_step=step_out)
                if step_out:
                    self._push_job_step(job, step_out[-1])
                used = self.__dict__.setdefault("_used_answers", set())
                if done and answer in used and elapsed < 20:  # an older copy of your message, already answered
                    done = False
                if done and answer != settled:  # the same finished answer twice in a row: really finished
                    settled, done = answer, False
                    self._push_job_step(job, "Finalizing reply…")
                if done is None and elapsed > 45:
                    if not told:
                        told = True
                        trace("not in the chat yet; title", window_text(h)[:40], "| texts:",
                              [n[:50] for k, n, _ in _ag_controls(h) if k == "TextControl" and len(n) > 12][:25])
                    break  # message never landed in any window: release THINKING cleanly instead of hanging
            else:  # Claude: watched silently at alpha=0 via PrintWindow
                img = window_image(h)
                if img is None:
                    continue  # minimised: it keeps working, we keep waiting
                if image_change(img, last) > 0.03:
                    moved, still = True, time.monotonic()
                    if elapsed > 2.0:
                        self._push_job_step(job, "Writing response…")
                elif moved and time.monotonic() - still > 1.4 and elapsed > 3.5:
                    self._push_job_step(job, "Reading reply…")
                if moved and time.monotonic() - still > 3.2 and elapsed > 5.5:
                    found = ocr(img, timeout=4.0)
                    lines = [t for t, _, _ in found]
                    c_info = parse_claude_telemetry(lines)
                    AI_TELEMETRY["claude"] = {**AI_TELEMETRY.get("claude", {}), **{k: v for k, v in c_info.items() if v != "" or k in ("limited", "reset")}}
                    if c_info.get("limited") and not answer:
                        rst = f" and resets at {c_info['reset']}" if c_info.get("reset") else ""
                        done, answer = True, f"Your Claude limit was just reached{rst}."
                    else:
                        answer = claude_reply(img, request, job.get("sent", ""), found)
                        done = not CLAUDE_STEP_TAIL.search(answer)  # a tool step still running: not the end
                        if not done:
                            still = time.monotonic()  # look again once the screen has been still a while longer
                last = img
            if done:
                if key == "antigravity":
                    self.__dict__.setdefault("_used_answers", set()).add(answer)
                break
        return done, answer, h

    def _watch_ai(self, key, request, job):
        """Wait silently in the background for the app to finish (never unhiding or popping up any window), streaming
        each live step into the pill and holographic step card, then speak the answer and save it to persistent memory."""
        app = AI_APPS.get(key) or WEB_AI[key]
        answer, done, h = "", False, job.get("hwnd")
        try:
            done, answer, h = self._await_ai(key, request, job)
            if job["cancel"].is_set():
                return
            if h and key in self.ai_chats:  # remember ZEHEN's dedicated thread title across turns & restarts
                t_now = window_text(h)
                if t_now:
                    self.ai_chats[key]["title"] = t_now
                    if key == "antigravity":
                        self.cfg["ai_threads"] = {**self.cfg.get("ai_threads", {}), key: t_now}
                        save_config(self.cfg)
                self.ai_chats[key]["hwnd"] = h
            if not done:  # the app was closed before it answered
                print(f"[hand-off] {app['name']}: closed before answering", file=sys.stderr or open(os.devnull, "w"))
                return self.voice and self.voice.say("I lost track of that one. Ask me again?")
            trace("done in %.0fs" % (time.monotonic() - job["t0"]), "| title:", window_text(h)[:40], "| answer:", answer[:80])
            if answer == WEB_EMPTY:  # the site finished with nothing: signed-out sessions get refused like this
                msg = (f"{app['name']} didn't answer that one. "
                       + (f"Signing in to {app['name']} fixes that: press SIGN IN in my AI APPS tab."
                          if key not in self.cfg.get("web_signed", []) else "Ask me again in a moment."))
                self._say(msg)
                return self.voice and self.voice.say(msg)
            if answer == NO_CREDITS:  # her plan is used up: she says so once, then answers it herself
                AI_TELEMETRY[key] = {**AI_TELEMETRY.get(key, {}), "no_credits_at": time.monotonic()}
                if self.ai_job is job:
                    self.ai_job = None
                if self.voice:
                    self.voice.say("You're out of AI credits for now, so I'll answer this one myself.") \
                        if self.cfg.get("speak_back", "smart") != "off" else None
                out = self._agent(request)
                if out:
                    self._say(out)
                    if self.voice:
                        self.voice.say(out) if self.cfg.get("speak_back", "smart") != "off" else None
                return
            for item in job.get("trail", []):
                item["state"] = "done"
            job["done_at"] = time.monotonic()
            if job.get("draw") and parse_draw(answer):
                if self.ai_job is job:
                    self.ai_job = None
                out = self._draw(answer, new=bool(NEW_PICTURE.search(fold(request))))
                self._say("Stopped." if out.startswith("stopped") else "✓ " + out)
                if self.voice and self.cfg.get("speak_back", "smart") == "always":
                    self.voice.say("Done. " + out.capitalize() + ".")
                return
            if job.get("draw"):  # it made a picture or wrote prose instead of a script: she draws it herself
                trace("draw fallback", app["name"], (answer or "")[:60])
                try:
                    mine = chat(self.cfg, [{"role": "system", "content": DRAW_SYSTEM},
                                           {"role": "user", "content": "Draw: " + request}], self._say)
                except Exception:
                    mine = ""
                if len(parse_draw(mine)) >= 3:
                    if self.ai_job is job:
                        self.ai_job = None
                    out = self._draw(mine, new=bool(NEW_PICTURE.search(fold(request))))
                    self._say("Stopped." if out.startswith("stopped") else "✓ " + out)
                    return
            summary = spoken_summary(answer, job.get("sent", "")) or (
                f"{app['name']} answered, but I couldn't read it. It's there in the app.")
            self._remember(request, summary)
            self._say(summary)
            if self.voice:
                self.voice.say(summary) if self.cfg.get("speak_back", "smart") != "off" else None
            if key in AI_APPS:
                threading.Thread(target=lambda: probe_ai_app(key, self.cfg.get("ai_models", {}).get(key), True), daemon=True).start()
        except Exception as e:  # the answer is still there in the app; ZEHEN says so instead of going quiet
            import traceback
            print(f"[hand-off] {key}: {e!r}\n{traceback.format_exc()}", file=sys.stderr or open(os.devnull, "w"), flush=True)
            if not job["cancel"].is_set() and self.voice and self.cfg.get("speak_back", "smart") != "off":
                self.voice.say(f"Something went wrong reading that answer. It's there in {BRAIN_NAMES.get(key, key)}.")
        finally:
            nxt = self.ai_job
            if h and not (nxt and nxt is not job and nxt["app"] == key):  # unless a new job is using it right now
                ghost(h, False, bottom=not job.get("was_front", False))
            if self.ai_job is job:
                self.ai_job = None

    @staticmethod
    def _describe(kind, v, past=False):
        """One honest phrase for an action: "Opening Spotify" while it runs, "Opened Spotify" when it has."""
        host = urllib.parse.urlparse(v).netloc.removeprefix("www.") if kind == "open_url" else v
        now, then = {"open_app": ("Opening {}", "Opened {}"), "focus_window": ("Switching to {}", "Switched to {}"),
                     "open_url": ("Opening {}", "Opened {}"), "search_web": ("Searching for {}", "Searched for {}"),
                     "type": ("Typing", "Typed it"), "send": ("Sending", "Sent"), "press": ("Pressing {}", "Pressed {}"),
                     "powershell": ("Running a command", "Ran the command"), "click": ("Clicking {}", "Clicked {}"),
                     "play": ("Playing the {} video", "Played the {} video"), "tab": ("Switching tabs", "Switched tabs"),
                     "switch": ("Switching to {}", "Switched to {}"), "scroll": ("Scrolling", "Scrolled"),
                     "open_folder": ("Opening {}", "Opened {}"), "ui_list": ("Looking at the screen", "Looked"),
                     "ui_map": ("Mapping controls", "Mapped controls"), "click_id": ("Clicking #{}", "Clicked #{}"),
                     "fill_id": ("Filling field", "Filled field"), "fill_form": ("Filling form", "Filled form"),
                     "extract": ("Extracting data", "Extracted data"), "workflow": ("Running workflow", "Ran workflow"),
                     "wait": ("Waiting", "Waited"), "volume": ("Volume {}", "Volume {}"), "window": ("Window {}", "Window {}"),
                     "media": ("Media", "Media"), "mouse": ("Clicking", "Clicked"), "zoom": ("Zooming", "Zoomed"), "draw": ("Drawing", "Drew"),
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

        if kind == "draw":
            if (len(parse_draw(v)) < 12 and getattr(self, "_request", "") and not getattr(self, "_brain_active", None)
                    and not BASIC_SHAPE.search(fold(self._request))):  # "a perfect circle" stays one circle
                try:
                    better = chat(self.cfg, [{"role": "system", "content": DRAW_SYSTEM},
                                             {"role": "user", "content": "Draw: " + self._request}], self._say)
                    if len(parse_draw(better)) > len(parse_draw(v)):
                        v = better
                except Exception:
                    pass  # the plan's own sketch is still drawn
            return self._draw(v, new=bool(NEW_PICTURE.search(fold(getattr(self, "_request", "")))))
        if kind == "look":  # brain mode: the app wants to see the screen; it gets a picture with the next round
            self._brain_look = True
            return "screenshot attached next round"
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
            if re.match(r"(?i)(mailto|tel|sms|whatsapp|spotify|msteams|zoommtg|slack|discord|steam|ms-[a-z-]+):", v):
                webbrowser.open(v)  # not a web page ("mailto:..." became "https://mailto:..."): the app that handles it
                return "opened " + v.split(":")[0]
            target = v if v.startswith(("http://", "https://")) else f"https://{v}" if "." in v else None
            if target:
                u = urllib.parse.urlparse(target)
                go_url(target, load=bool(u.path.strip("/") or u.query))  # "open youtube": the YouTube tab you have
                return "opened " + u.netloc
            return f"no link like '{v}'"
        elif kind == "search_web":
            go_url("https://www.google.com/search?q=" + urllib.parse.quote(v))
        elif kind == "type":
            self._type(v)
        elif kind == "send":
            time.sleep(0.3)  # the app shows its Send button once there is text
            return send_now()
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
            out = play_video(v)
            if out.startswith("choose:"):  # she asks which one, and listens for your pick
                self.vid_choice = (time.monotonic(), out[7:].split("|"))
            return out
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
        elif kind == "autoscroll":
            return auto_scroll(v)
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

        if "_types" not in EdgeAura.__dict__:  # declared once: every layered window shares the same types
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
            EdgeAura._types = (_POINT, _SIZE, _BLENDFUNCTION, _BITMAPINFOHEADER)
            EdgeAura._gdi = gdi32  # the one handle whose functions were declared above
        _POINT, _SIZE, _BLENDFUNCTION, _BITMAPINFOHEADER = EdgeAura._types
        gdi32 = self._gdi32 = EdgeAura._gdi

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
        self._init_frame()
        self.enabled = True

    def _init_frame(self):
        self._sw, self._sh, self._mask, self._de, self._dc, self._ang = make_aura_grid(self.W, self.H)
        self._small = np.zeros((self._sh, self._sw, 4), dtype=np.uint8)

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




class Sprite(EdgeAura):
    """A small click-through window with true per-pixel alpha (soft glow, smooth edges, real shadows), moved
    anywhere on screen each frame: the buddy's body. Same Win32 plumbing as the edge aura."""

    def _init_frame(self):
        self._raised = 0.0

    def show(self, img, x, y, now):
        if not self.enabled:
            return
        self._dib[...] = img
        self._pt_dst.x, self._pt_dst.y = int(round(x)), int(round(y))
        if not self.visible:
            u32.ShowWindow(self.hwnd, 8)  # SW_SHOWNA: shown without taking focus
            self.visible = True
        if now - self._raised > 1.5:  # stays above the HUD and other topmost windows
            u32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x13)
            self._raised = now
        self.last_ok = bool(u32.UpdateLayeredWindow(
            self.hwnd, self._hdc_scr, ctypes.byref(self._pt_dst), ctypes.byref(self._sz),
            self._hdc_mem, ctypes.byref(self._pt_src), 0, ctypes.byref(self._blend), 2))

    def hide(self):
        if self.enabled and self.visible:
            u32.ShowWindow(self.hwnd, 0)
            self.visible = False


# --- the buddy's life: what it does by itself, alone or as two. Poses are in units of its radius R, from where it
# rests (x right, y down); props too. Each act is a few lines of motion: anticipation, action, follow-through.
BUDDY_PAUSE_S = 5  # this long after you last used ZEHEN: its acts start, one after another
BUDDY_AWAY_S = (20, 40)  # and this long (a new pick each time): it splits in two and they play
BUDDY_TIRED_S = 600  # ten minutes unused: the games wind down and the two read quietly (less work for the PC)
_QUIET = ("read", "reading together", "nap", "bubble pass")  # slow enough to paint 20 times a second
BUDDY_COL = {"pink": (244, 114, 182), "violet": (167, 139, 250), "gold": (251, 191, 36), "mint": (94, 234, 212),
             "coral": (251, 113, 133), "sky": (125, 211, 252)}
_COLS = tuple(BUDDY_COL)
DUO_A, DUO_B, DUO_K = 0.55, -2.95, 0.8  # where the two stand when split (room to play between), and their size
GROUND = 1.0  # the floor, in units of R below where it rests: what they stand on and balls bounce on


def _c(x):
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def _eo(x):  # ease-out: quick start, soft landing (things arriving)
    return 1 - (1 - _c(x)) ** 3


def _eio(x):  # ease-in-out: moving from one place to another on screen
    x = _c(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def _arc(u):  # 0 -> 1 -> 0, a thrown thing's height
    return 4 * u * (1 - u)


def _B(**kw):
    b = {"x": 0.0, "y": 0.0, "sx": 1.0, "sy": 1.0, "k": 1.0, "look": None, "eyes": "open", "mouth": "smile",
         "talk": 0.0, "mirror": False, "fluff": 0.0, "back": False, "spin": 0.0}
    b.update(kw)
    return b


def _ctr(b):  # the body's centre, from where it rests
    return b["x"], b["y"] + 1 - b["k"] * b["sy"]


def _hop(t, D, n=1, h=0.8, pre=0.14):
    """n hops in D seconds after a crouch: (y, sx, sy). Squash on take-off and landing, stretch in the air."""
    if t < pre:
        k = math.sin(math.pi / 2 * t / pre)
        return 0.0, 1 + 0.08 * k, 1 - 0.12 * k
    u = (t - pre) / max(1e-3, D - pre) * n
    if u >= n:
        return 0.0, 1.0, 1.0
    q = u % 1
    up, land = _arc(q), max(0.0, 1 - min(q, 1 - q) / 0.14)
    return -h * up, 1 - 0.05 * up + 0.07 * land, 1 + 0.09 * up - 0.1 * land


def _duo(**kw):  # the two, resting where they stand, looking at each other
    a = _B(x=DUO_A, k=DUO_K, look=(-1, 0))
    b = _B(x=DUO_B, k=DUO_K, look=(1, 0), mirror=True)
    for key, v in kw.items():
        (a if key.startswith("a_") else b)[key[2:]] = v
    return a, b


# --- alone, one buddy ---
def mv_look(t, D, v):
    d = 1 if v["dir"] == "right" else -1
    seq = [(d, -0.1), (-d, -0.1), (0, -1), None]
    return [_B(look=seq[min(3, int(t / D * 4))], sy=1 + 0.02 * math.sin(t * 3))], []


def mv_hops(t, D, v):
    y, sx, sy = _hop(t, D, v["n"], v["h"])
    return [_B(y=y, sx=sx, sy=sy, eyes="happy" if y < -0.2 else "open", mouth="grin")], []


def mv_yawn(t, D, v):
    if t < D * 0.45:
        k = _eo(t / (D * 0.45))
        return [_B(sy=1 + 0.14 * k, sx=1 - 0.08 * k, eyes="closed", mouth="yawn", talk=k)], []
    if t < D * 0.6:
        w = math.sin((t - D * 0.45) * 40) * (1 - (t - D * 0.45) / (D * 0.15))
        return [_B(sx=1 + 0.06 * w, sy=1 - 0.04 * w, eyes="closed", fluff=0.6)], []
    return [_B(eyes="happy", mouth="smile")], []


def mv_dance(t, D, v):
    f = v["tempo"]
    sway, bounce = math.sin(2 * math.pi * f * t), abs(math.sin(2 * math.pi * f * t))
    props = []
    for i in range(int(t * f * 2) + 1):  # a note every half beat, rising and fading
        age = t - i / (f * 2)
        if 0 <= age < 1.4:
            props.append(("note", 0.9 * (1 if i % 2 else -1) + 0.3 * age, -1.4 - 1.1 * age, 0.32, BUDDY_COL[v["col"]],
                          1 - age / 1.4))
    return [_B(x=0.3 * sway, y=-0.18 * bounce, sy=1 + 0.06 * bounce, sx=1 - 0.04 * bounce, eyes="happy",
               mouth="sing", talk=0.5 * bounce)], props


def mv_juggle(t, D, v):
    n, props, per = v["n"], [], 0.75
    for i in range(n):
        q = ((t / per) + i / n) % 1
        side = int((t / per) + i / n) % 2
        u = q if side == 0 else 1 - q
        props.append(("ball", -0.75 + 1.5 * u, 0.25 - (1.7 + 0.3 * i) * _arc(q), 0.22,
                      BUDDY_COL[_COLS[(_COLS.index(v["col"]) + i) % len(_COLS)]]))
    b = props[0]
    dip = max(0.0, 1 - min((t / per) % 1, 1 - (t / per) % 1) / 0.12)
    return [_B(look=(b[1], b[2]), y=0.04 * dip, sy=1 - 0.04 * dip, mouth="o" if n > 2 else "smile")], props


def mv_headball(t, D, v):
    per = D / v["n"]
    q = (t % per) / per
    contact = max(0.0, 1 - min(q, 1 - q) / 0.15)
    return [_B(y=0.05 * contact, sy=1 - 0.07 * contact, sx=1 + 0.05 * contact, look=(0, -1), eyes="wide")], \
        [("ball", 0.0, -1.25 - 1.5 * _arc(q), 0.24, BUDDY_COL[v["col"]])]


def mv_bubble(t, D, v):
    d, size = (1 if v["dir"] == "right" else -1), v["size"]
    if t < 1.5:
        r = size * _eo(t / 1.5)
        return [_B(mouth="o", look=(d * 0.3, 0.3))], [("bubble", d * (0.1 + r), 0.35, r, 0.9)]
    if t < 3.1:
        u = (t - 1.5) / 1.6
        bx, by = d * (0.1 + size + 1.2 * u), 0.35 - 2.0 * _eo(u)
        return [_B(look=(bx, by), eyes="wide")], [("bubble", bx, by, size, 0.9)]
    u = (t - 3.1) / max(0.1, D - 3.1)
    bx, by = d * (1.3 + size), -1.65
    return [_B(eyes="happy", mouth="grin")], [("star", bx + 0.5 * u * math.cos(i * 1.26), by + 0.5 * u * math.sin(i * 1.26),
                                                0.22 * (1 - u), BUDDY_COL[_COLS[i % 6]], 1 - u) for i in range(5)]


def mv_sing(t, D, v):
    f = v["tempo"]
    beat = abs(math.sin(math.pi * f * t))
    props = [("note", 0.8 + 0.4 * ((t - i * 0.5) % 2), -1.2 - 0.8 * ((t - i * 0.5) % 2), 0.3, BUDDY_COL[v["col"]],
              1 - ((t - i * 0.5) % 2) / 2) for i in range(3) if t >= i * 0.5]
    return [_B(x=0.08 * math.sin(t * 2.5), mouth="sing", talk=0.4 + 0.6 * beat, eyes="closed" if beat > 0.8 else "open",
               look=(0.4, -0.5))], props


def mv_starcatch(t, D, v):
    d = 1 if v["dir"] == "right" else -1
    u = _c(t / 1.8)
    sx_, sy_ = d * (1.4 - 1.4 * u), -3.0 + 3.0 * u ** 2 - 0.9 * u
    if t < 1.8:
        return [_B(x=d * 0.5 * _eio(u), look=(sx_ - d * 0.5 * u, sy_), eyes="wide", mouth="o")], \
            [("star", sx_, sy_, 0.3, BUDDY_COL[v["col"]], 1.0)]
    y, sx, sy = _hop(t - 1.8, D - 1.8, 1, 0.5)
    return [_B(x=d * 0.5 * (1 - _eio((t - 1.8) / (D - 1.8))), y=y, sx=sx, sy=sy, eyes="happy", mouth="grin")], \
        [("star", d * 0.5 * (1 - _eio((t - 1.8) / (D - 1.8))), -1.3 + y, 0.3, BUDDY_COL[v["col"]], 1.0)]


def mv_sneeze(t, D, v):
    d = 1 if v["dir"] == "right" else -1
    if t < 1.0:
        k = _eo(t)
        return [_B(sy=1 + 0.08 * k, sx=1 - 0.04 * k, eyes="squint", mouth="o", y=-0.05 * k)], []
    u = (t - 1.0) / (D - 1.0)
    rec = math.exp(-u * 6) * math.cos(u * 25)
    return [_B(x=-d * 0.25 * rec, sx=1 + 0.12 * rec, sy=1 - 0.1 * rec, eyes="closed" if u < 0.3 else "open",
               mouth="o" if u < 0.2 else "smile", fluff=0.8 * (1 - u))], \
        [("puff", d * (0.9 + 1.2 * _eo(u * 2)), 0.2, 0.25 + 0.3 * _eo(u * 2), 1 - u)]


def mv_fluff(t, D, v):
    u = t / D
    w = math.sin(t * 38) * (1 - u)
    return [_B(sx=1 + 0.07 * w, sy=1 - 0.05 * w, fluff=1 - u, eyes="closed", mouth="grin")], \
        [("star", 1.2 * math.cos(i * 2.1 + t), -0.4 + 1.2 * math.sin(i * 2.1 + t) - u, 0.15, BUDDY_COL["mint"], 1 - u)
         for i in range(3)]


def mv_firefly(t, D, v):
    fx, fy = 1.6 * math.sin(t * 1.7), -1.4 + 0.7 * math.sin(t * 2.9)
    if t > D - 1.2:  # it lands on its head: delight
        u = _eo((t - (D - 1.2)) / 0.6)
        fx, fy = fx * (1 - u), fy * (1 - u) + (-1.2) * u
    near = max(0.0, 1 - math.hypot(fx, fy + 0.5) / 1.4)
    return [_B(look=(fx, fy), y=-0.25 * near * abs(math.sin(t * 6)), eyes="happy" if t > D - 0.6 else "wide")], \
        [("glow", fx, fy, 0.14, BUDDY_COL[v["col"]])]


def mv_balloon(t, D, v):
    d = 1 if v["dir"] == "right" else -1
    rise = _eio((t - 2.4) / (D - 2.4)) if t > 2.4 else 0.0
    bx, by = d * 0.9 + 0.15 * math.sin(t * 2), -2.1 + 0.12 * math.sin(t * 3) - 1.6 * rise
    y, sx, sy = _hop(t - 2.0, 0.8, 1, 0.45) if 2.0 < t < 2.8 else (0.0, 1.0, 1.0)
    return [_B(look=(bx, by), y=y, sx=sx, sy=sy, eyes="wide" if rise > 0 else "happy", mouth="o" if rise > 0.3 else "grin")], \
        [("balloon", bx, by, 0.42, BUDDY_COL[v["col"]], d * 0.45 * (1 - rise), -0.6 - 1.4 * rise)]


def mv_read(t, D, v):
    """Reading: a little book held up in front of it, its covers to you (ZEHEN on the front, a blurb and a barcode on
    the back), its eyes peeking over the top and running along the lines. It turns the pages (each one rising over the
    top edge and sweeping across), chuckles at a good bit, and closes the book with a happy little sigh."""
    col, n = BUDDY_COL[v["col"]], v["pages"]
    o = _eo(t / 0.5) * (1 - _eo(_seg(t, D - 0.6, D - 0.25)))
    al = min(1.0, t / 0.25, max(0.0, (D - t) / 0.2))
    per = (D - 1.2) / n
    j = int((t - 0.5) / per) if t > 0.5 else 0
    q = ((t - 0.5) % per) / per if 0.5 < t < D - 0.7 else 0.0
    flip = _seg(q, 0.8, 1.0) if j < n - 1 else 0.0
    line = (q * 5) % 1
    look = (-0.6 + 1.2 * _eio(min(1.0, line / 0.85)), 0.6) if flip == 0 else (-0.7 + 1.4 * flip, -0.3)
    laugh = v["laugh"] and j == min(1, n - 1) and 0.35 < q < 0.6
    b = _B(look=look, sy=1 - 0.03 * o + 0.015 * math.sin(t * 2.2),
           eyes="happy" if laugh else "squint" if flip == 0 and o > 0.9 else "open",
           mouth="grin" if laugh else "closed", y=-0.07 * abs(math.sin(t * 20)) if laugh else 0.0)
    if t > D - 0.6:
        b.update(eyes="happy", mouth="smile", look=(0.0, 0.0))
    return [b], [("book", 0.0, 0.97 + b["y"], o, flip, col, al, 1.35)]


_SKY, _SUN, _HILL = (125, 211, 252), (251, 191, 36), (74, 222, 128)
_RAINBOW = ((248, 113, 113), (251, 146, 60), (250, 204, 21), (74, 222, 128), (96, 165, 250), (167, 139, 250))
_SPLATS = ((0.38, -0.22, 0.17), (-0.42, 0.28, 0.15), (0.1, 0.55, 0.19), (-0.28, -0.5, 0.13), (0.58, 0.3, 0.14),
           (-0.05, 0.08, 0.12))  # where the flecks land on its fur, and how big


def _paint_col(prog):
    """The colour on the brush as the picture comes along: the sky, the sun, the hill, then the rainbow band by band."""
    if prog < 0.18:
        return _SKY
    if prog < 0.32:
        return _SUN
    if prog < 0.46:
        return _HILL
    return _RAINBOW[min(5, int((prog - 0.46) / 0.54 * 6))]


def _rnd(i):
    """A fixed pseudo-random number in [0, 1) for each i, so an act plays the same every time."""
    return math.sin(i * 12.9898 + 78.233) * 43758.5453 % 1


def _paint_t(n):  # how long the painting part takes, n flecks landing on it meanwhile
    return 1.1 + 0.85 * n


def mv_paint(t, D, v):
    """Painting at a little easel: dab, dab, and the picture comes stroke by stroke (a sky wash, the sun, a green
    hill, a rainbow band by band), while flecks of each colour fly off the brush onto its fur. It looks down at
    itself... and shakes like a wet dog: fur on end, twisting this way and that, the paint whooshing off into the air.
    Clean again, it steps back and admires its picture, sparkling. v["end"]: keep painting until then (ZEHEN drawing)."""
    d = 1 if v["dir"] == "right" else -1
    n = v["n"]
    T_P = _paint_t(n)  # the picture is done by now
    T_E = max(T_P, v.get("end", T_P))  # it stops painting here
    T_S = T_E + 0.3  # the shake
    al = min(1.0, t / 0.3, max(0.0, (D - t) / 0.3))
    prog = _seg(t, 0.4, T_P)
    dab = max(0.0, math.sin(t * 9)) if 0.4 < t < T_E else 0.0
    b = _B(x=d * (0.3 + 0.08 * dab), look=(d, -0.35), mouth="closed", eyes="open")
    x0 = d * 0.3  # where it stands while it shakes
    spots, props, drops = [], [], []
    tip = (x0 + d * 1.2, -0.1)  # the brush's tip, at the canvas
    for i in range(n):
        ts = 0.9 + i * (T_P - 1.5) / max(1, n - 1)
        sx_, sy_, r = _SPLATS[i]
        sx_ *= d
        rgb = _paint_col(_seg(ts, 0.4, T_P))
        to = (x0 + sx_ * 0.95, sy_ * 0.95)
        if ts - 0.16 < t < ts:  # a fleck flies off the brush...
            q = (t - ts + 0.16) / 0.16
            drops.append((tip[0] + (to[0] - tip[0]) * q, tip[1] + (to[1] - tip[1]) * q - 0.3 * _arc(q),
                          (to[0] - tip[0]) * 6, 0.0, 0.05, rgb, 1.0, False))
        if t < ts:
            continue
        if t < ts + 0.25:  # ...and lands on its fur: it flinches
            b.update(eyes="squint", x=b["x"] - d * 0.06)
        tf = T_S + 0.12 + 0.09 * i  # flung off in the shake, one after another
        gone = _seg(t, tf, tf + 0.14)
        spots.append((sx_, sy_, r * _eo((t - ts) / 0.12) * (1 - 0.6 * gone), rgb, 1 - gone))
        mist = _seg(t, tf, tf + 0.5)
        if 0 < mist < 1:  # a puff of colour where it leaves
            props.append(("puff", x0 + sx_ * 1.1, sy_ * 1.1, 0.12 + 0.4 * _eo(mist), 0.5 * (1 - mist), rgb))
        for k in range(10):  # the spray: streaks of paint whooshing off into the air, slowing, thinning away to nothing
            tau = t - tf - 0.01 * k
            if not 0 < tau < 0.8:
                continue
            sd = i * 17 + k
            ang = math.atan2(sy_ - 0.5, sx_) + (_rnd(sd) - 0.5) * 2.4
            sp = 2.6 + 2.2 * _rnd(sd + 5)
            vx, vy = math.cos(ang) * sp, math.sin(ang) * sp
            go, now_ = (1 - math.exp(-2.2 * tau)) / 2.2, math.exp(-2.2 * tau)  # the air slows it
            thin = _seg(tau, 0.3, 0.8)
            drops.append((x0 + sx_ * 0.9 + vx * go, sy_ * 0.9 + vy * go + 0.9 * tau * tau, vx * now_, vy * now_ + 1.8 * tau,
                          (0.03 + 0.055 * _rnd(sd + 9) ** 2) * (1 - 0.5 * thin), rgb, 1 - thin, False))
    if T_E <= t < T_S:  # it looks down at itself: oh no
        u = _eo(_seg(t, T_E, T_S))
        b.update(x=x0, look=(0.0, 1.0), eyes="wide", mouth="o", sy=1 - 0.08 * u, sx=1 + 0.05 * u)
    elif T_S <= t < T_S + 1.05:  # the shake, like a wet dog
        u = _seg(t, T_S, T_S + 1.05)
        w = math.sin((t - T_S) * 40) * _c(u / 0.08) * (1 - u) ** 0.8
        b.update(x=x0 + 0.05 * w, y=-0.05 * abs(w), spin=0.34 * w, sx=1 + 0.09 * w, sy=1 - 0.07 * abs(w),
                 fluff=1.0 - 0.5 * u, eyes="closed", mouth="grin")
    elif t >= T_S + 1.05:  # clean: a shiver, a look at itself, then it steps back and admires its picture
        u = t - T_S - 1.05
        if u < 0.35:
            b.update(x=x0, look=(0.0, 0.9), eyes="happy", mouth="smile",
                     sx=1 + 0.03 * math.sin(u * 60) * (1 - u / 0.35), fluff=0.5 * (1 - u / 0.35))
        else:
            y, sx, sy = _hop(_c(u - 0.45), 0.6, 1, 0.3, 0.06)
            b.update(x=x0 * (1 - _eio(_seg(u, 0.35, 0.8))), y=y, sx=sx, sy=sy, eyes="happy", mouth="grin", look=(d, -0.3))
            props += _spark(d * 2.05, -0.45, _seg(u, 0.5, 1.3), 6, 0.75, 0.16)
    b["spots"] = spots
    brush_al = al * (1 - _seg(t, T_E, T_E + 0.15))
    props += [("easel", d * 2.05, prog, al),
              ("brush", b["x"] + d * 0.8, 0.15, d * (115 + 25 * dab), 0.75, brush_al, _paint_col(prog))]
    if drops:
        props.append(("drops", 0.0, 0.0, drops, 1.0))
    return [b], props


def mv_readtogether(t, D, v):
    """Quiet time: each with its own little book, side by side, pages turning at their own pace. One chuckles at
    something; the other leans over to see what's so funny, and chuckles too."""
    a, b = _duo()
    bods = [a, b]
    o = _eo(t / 0.5) * (1 - _eo(_seg(t, D - 0.6, D - 0.25)))
    al = min(1.0, t / 0.25, max(0.0, (D - t) / 0.2))
    fun, peek = (a, b) if v["who"] == "a" else (b, a)
    props = []
    for i, bd in enumerate(bods):
        per = 2.1 + 0.5 * i
        q = ((t - 0.5 - 0.4 * i) % per) / per if 0.5 < t < D - 0.7 else 0.0
        flip = _seg(q, 0.8, 1.0)
        line = (q * 5) % 1
        bd.update(look=(-0.6 + 1.2 * _eio(min(1.0, line / 0.85)), 0.6) if flip == 0 else (-0.7 + 1.4 * flip, -0.3),
                  mouth="closed", sy=1 + 0.015 * math.sin(t * 2.2 + i), eyes="squint" if flip == 0 and o > 0.9 else "open")
        props.append(("book", bd["x"], GROUND - 0.03, o, flip, BUDDY_COL[(v["col"], "sky")[i]], al, DUO_K * 1.35))
    lol = _seg(t, D * 0.35, D * 0.42) * (1 - _seg(t, D * 0.62, D * 0.7))
    if lol > 0:  # the funny bit
        fun.update(eyes="happy", mouth="grin", y=-0.07 * abs(math.sin(t * 20)) * lol)
        lean = _seg(t, D * 0.42, D * 0.5) * (1 - _seg(t, D * 0.62, D * 0.7))
        k = 1 if peek is a else -1
        peek.update(x=peek["x"] - k * 0.45 * lean, look=(fun["x"] - peek["x"], 0.7), eyes="wide" if lean < 0.9 else "happy",
                    mouth="o" if lean < 0.9 else "grin")
        i = bods.index(peek)
        props[i] = props[i][:1] + (peek["x"],) + props[i][2:]
        f = bods.index(fun)
        props[f] = props[f][:2] + (GROUND - 0.03 + fun["y"],) + props[f][3:]
    if t > D - 0.6:
        for bd in bods:
            bd.update(eyes="happy", mouth="smile", look=(0.0, 0.0))
    return bods, props




def mv_peek(t, D, v):
    d = 1 if v["dir"] == "right" else -1
    k = math.sin(math.pi * _c(t / D))
    return [_B(x=d * 0.45 * k, sx=1 - 0.08 * k, sy=1 + 0.04 * k, look=(d, 0), eyes="wide" if k > 0.6 else "open")], []


def mv_stars(t, D, v):
    props = [("star", -1.2 + 2.4 * i / max(1, v["n"] - 1), -2.2 - 0.4 * math.sin(i * 1.7), 0.18 + 0.06 * math.sin(t * 6 + i),
              BUDDY_COL[_COLS[i % 6]], _c((t - 0.4 * i) / 0.25)) for i in range(v["n"]) if t >= 0.4 * i]
    return [_B(look=(-1.2 + 2.4 * min(t / (0.4 * v["n"]), 1), -1), eyes="happy" if t > D - 0.8 else "wide", mouth="o")], props


def mv_turn(t, D, v):  # it turns about: a little hop each way, its tail swinging round to trail behind it
    half = D / (2 * v["n"])
    k = min(int(t / half), 2 * v["n"] - 1)
    y, sx, sy = _hop(t - k * half, 0.55, 1, 0.2)
    return [_B(y=y, sx=sx, sy=sy, look=(-1 if k % 2 == 0 else 1, 0), eyes="happy" if t > D - 0.3 else "open",
               mouth="grin", turn=True)], []


def mv_bigjump(t, D, v):
    y, sx, sy = _hop(t, D, 1, v["h"])
    return [_B(y=y, sx=sx, sy=sy, eyes="happy" if y < -0.5 else "wide", mouth="grin" if y < -0.3 else "o")], \
        ([("star", 0.9 * math.cos(i * 1.57 + t * 3), y - 0.3 + 0.9 * math.sin(i * 1.57 + t * 3), 0.12, BUDDY_COL["gold"], 1.0)
          for i in range(4)] if y < -0.6 else [])


def mv_nap(t, D, v):
    if t < D - 1.0:
        props = [("z", 0.8 + 0.6 * ((t * 0.5 + k * 0.5) % 1), -0.7 - 1.1 * ((t * 0.5 + k * 0.5) % 1),
                  0.16 + 0.14 * ((t * 0.5 + k * 0.5) % 1), 1 - abs(((t * 0.5 + k * 0.5) % 1) - 0.5) * 1.4) for k in range(2)]
        return [_B(sy=0.94 + 0.03 * math.sin(t * 1.4), sx=1.03, eyes="closed", mouth="closed")], props
    y, sx, sy = _hop(t - (D - 1.0), 1.0, 1, 0.5)
    return [_B(y=y, sx=sx, sy=sy, eyes="wide", mouth="o")], []


def mv_kick(t, D, v):
    d = 1 if v["dir"] == "right" else -1
    if t < 0.6:
        k = _eo(t / 0.6)
        return [_B(x=-d * 0.15 * k, sx=1 + 0.05 * k, look=(d, 0.5))], [("ball", d * 0.75, 0.75, 0.16, BUDDY_COL[v["col"]])]
    u = _c((t - 0.6) / (D - 0.6))
    return [_B(x=d * 0.1 * (1 - u), look=(d * (0.75 + 2 * u), 0.5), eyes="happy" if u > 0.6 else "wide", mouth="grin")], \
        [("ball", d * (0.75 + 2.2 * _eo(u)), 0.75 - 0.5 * _arc(_c(u * 2)) - 0.2 * _arc(_c(u * 2 - 1)), 0.16,
          BUDDY_COL[v["col"]])]


def mv_jelly(t, D, v):
    w = math.exp(-t * 3.2) * math.sin(t * 22)
    return [_B(sx=1 + 0.12 * w, sy=1 - 0.12 * w, eyes="squint" if t < 0.4 else "happy", mouth="grin")], []


def mv_slide(t, D, v):
    d = 1 if v["dir"] == "right" else -1
    x = d * 0.9 * math.sin(math.pi * _c(t / D))
    trail = [("star", x - d * 0.3 * i, 0.6 + 0.1 * math.sin(t * 9 + i), 0.12 * (1 - i / 5), BUDDY_COL[v["col"]],
              (1 - i / 5) * math.sin(math.pi * _c(t / D))) for i in range(5)]
    return [_B(x=x, sx=1 + 0.06 * abs(math.cos(math.pi * t / D)), sy=0.95, look=(d * math.cos(math.pi * t / D), 0),
               eyes="happy", mouth="grin")], trail


# --- alone for a while: two of it ---
def mv_split(t, D, v):
    """One becomes two: it shivers, stretches, and its twin pops out to the side."""
    if t < 0.35:
        w = math.sin(t * 60) * t / 0.35
        return [_B(sx=1 + 0.05 * w + 0.06 * t / 0.35, sy=1 - 0.06 * t / 0.35, eyes="squint", fluff=t / 0.35)], []
    u = _c((t - 0.35) / (D - 0.35))
    e = 1 + 0.1 * math.sin(math.pi * u) if v["style"] == "spring" else 1.0  # a little overshoot, then settles
    xb = DUO_B * _eo(u) * e
    stretch = 0.3 * math.sin(math.pi * u) if v["style"] != "pop" else 0.0
    a = _B(x=DUO_A * _eo(u), k=1 - (1 - DUO_K) * _eo(u), sx=1 + 0.1 * (1 - u), eyes="happy", mouth="grin")
    b = _B(x=xb, k=0.45 + (DUO_K - 0.45) * _eo(u), sx=1 + stretch, sy=1 - 0.5 * stretch, mirror=True, look=(1, 0),
           eyes="wide" if u < 0.6 else "happy", mouth="grin", back=u < 0.7)
    puff = [("star", 0.0 + 0.9 * u * math.cos(i * 1.05), -0.2 + 0.9 * u * math.sin(i * 1.05), 0.16 * (1 - u),
             BUDDY_COL[_COLS[i % 6]], 1 - u) for i in range(6)] if u < 1 else []
    return [a, b], puff


def mv_merge(t, D, v):
    """You're back: the twin rushes home, they bump, and it pops back to one with a sparkle ring."""
    T1 = D - 0.5  # (longer when one of them is far off across the screen)
    if t < T1:
        u = t / T1
        bx0, by0, ax0, ay0 = v.get("bx", DUO_B), v.get("by", 0.0), v.get("ax", DUO_A), v.get("ay", 0.0)
        xb = bx0 + (DUO_A - bx0) * (u ** 2 if v["style"] != "hop" else u)
        y = -0.8 * _arc(u) if v["style"] == "hop" else 0.0
        e = _eo(_c(u * 1.6))
        return [_B(x=ax0 + (DUO_A - ax0) * e, y=ay0 * (1 - e), k=DUO_K, look=(-1, 0), eyes="wide"),
                _B(x=xb, y=y + by0 * (1 - u), k=DUO_K, mirror=True, sx=1 + 0.25 * u, sy=1 - 0.12 * u, look=(1, 0),
                   eyes="happy", back=True)], []
    u = _c((t - T1) / 0.5)
    pop = 1 + 0.14 * math.sin(math.pi * u) * (1 - u)  # overshoot, then settles: a bounce of about 0.2
    ring = [("star", 1.4 * _eo(u) * math.cos(i * 0.785), -0.2 + 1.4 * _eo(u) * math.sin(i * 0.785), 0.16 * (1 - u),
             BUDDY_COL[_COLS[i % 6]], 1 - u) for i in range(8)]
    return [_B(x=DUO_A * (1 - _eo(u)), k=DUO_K + (1 - DUO_K) * _eo(u), sx=pop, sy=pop, eyes="happy", mouth="grin")], ring


def _seg(t, a, b):
    """How far t is through [a, b], 0..1."""
    return _c((t - a) / (b - a))


def _fly(q, p0, p1, h):
    """A thrown thing q of the way from p0 to p1, rising h above the straight line at the top of its arc."""
    return p0[0] + (p1[0] - p0[0]) * q, p0[1] + (p1[1] - p0[1]) * q - h * _arc(q)


def _bounce(u, h=0.6, k=0.45, n=4):
    """Height above the floor of a ball u seconds after it lands, bouncing lower each time until it rolls."""
    for _ in range(n):
        d = 0.55 * math.sqrt(h)
        if u < d:
            return h * _arc(u / d)
        u, h = u - d, h * k
    return 0.0


def _shade(x, y, w=0.24):
    """Its shadow on the floor: smaller and fainter the higher it flies."""
    h = _c((GROUND - y) / 4.5)
    return ("shadow", x, GROUND, w * (1 - 0.5 * h), 1 - 0.8 * h)


def _spark(x, y, u, n=5, d=0.8, z=0.2):
    """A ring of little stars bursting out of (x, y), fading as they fly (u 0..1)."""
    if not 0 < u < 1:
        return []
    return [("star", x + d * _eo(u) * math.cos(6.283 * i / n - 1.571), y + d * _eo(u) * math.sin(6.283 * i / n - 1.571),
             z * (1 - u), BUDDY_COL[_COLS[i % 6]], 1 - u) for i in range(n)]


def _top(bd, r=0.2):
    """Where a ball sits on its head."""
    return bd["x"], bd["y"] + GROUND - 2 * bd["k"] * bd["sy"] - r * 0.95


def _home(bods, t, D, w=0.45):
    """The act's last moments: the two walk back to where they stand, so the next act starts from rest."""
    u = _eio(_seg(t, D - w, D))
    for bd, x0 in zip(bods, (DUO_A, DUO_B)):
        bd["x"] += (x0 - bd["x"]) * u
        bd["y"] *= 1 - u
    return bods


_KIT = ("ball", "disc", "shadow", "bat", "stumps", "rope", "table", "paddle", "goal", "hoop")


def _gear(t, v, on=(0.0, 0.35), off=None):
    """How much of a game's kit is out, 0..1: set out as it starts and put away at the end, but mid-game (a round
    before this one, or one to come) it stays out."""
    g = 1.0 if v.get("cont") else _seg(t, *on)
    return g if v.get("more") or off is None else min(g, 1 - _seg(t, *off))


def _carry(old, new, u):
    """A game's next round picks up where the last one left off: its kit and the ball glide from where they were to
    where this round has them (the ball in a little hop), u 0..1."""
    was = {}
    for p in old:
        if p[0] in _KIT:
            was.setdefault(p[0], []).append(p)
    out = []
    for p in new:
        q = was.get(p[0]) and was[p[0]].pop(0)
        if q and len(q) == len(p):
            hop = min(1.2, 0.3 * abs(p[1] - q[1])) * _arc(u) if p[0] in ("ball", "disc") else 0.0
            p = tuple(x + (y - x) * u if type(x) in (int, float) and type(y) in (int, float) else y
                      for x, y in zip(q, p))
            p = p[:2] + (p[2] - hop,) + p[3:]
        out.append(p)
    return out


def _cheer(bd, t, n=2, h=0.4, D=0.9):
    """A happy hop: just the one, and small (they don't bounce about all the time)."""
    y, sx, sy = _hop(t, D * 0.55, 1, h * 0.6, 0.08)
    bd.update(y=bd["y"] + y, sx=sx, sy=sy, eyes="happy", mouth="grin")


_THROW = {"lob": (0.95, 2.2), "fast": (0.5, 0.45), "bounce": (0.8, 0.0), "high": (1.3, 3.3), "disc": (1.1, 0.9)}
_PLAN = {"lobs": ("lob", "lob", "high", "lob", "lob"), "mixed": ("lob", "fast", "bounce", "high", "fast"),
         "fast": ("fast", "fast", "lob", "fast", "fast"), "bounces": ("bounce", "lob", "bounce", "bounce", "high"),
         "disc": ("disc",) * 5}
_WIND, _HOLD, _CHEER = 0.26, 0.2, 0.8


def _catch_d(v):
    return sum(_WIND + _THROW[k][0] + _HOLD for k in _PLAN[v["style"]][:v["n"]]) + _CHEER


def mv_catch(t, D, v):
    """Catch: a wind-up, the throw, and the other tracks it, gets under it and catches it with a squash. Lobs, fast
    ones, bounce passes, sky-high ones that send the catcher back a step, or a frisbee it leaps for."""
    a, b = _duo()
    bods, col, plan = [a, b], BUDDY_COL[v["col"]], _PLAN[v["style"]][:v["n"]]
    disc = v["style"] == "disc"
    t0 = 0.0
    for i, kind in enumerate(plan):
        seg = _WIND + _THROW[kind][0] + _HOLD
        if t < t0 + seg:
            break
        t0 += seg
    else:  # all caught: the last catcher holds it up and they both hop for joy
        last = bods[len(plan) % 2]
        for bd in bods:
            _cheer(bd, t - t0, 1, 0.42, _CHEER)
        hx, hy = (last["x"] + (0.55 if last is b else -0.55), 0.15 + last["y"]) if disc else _top(last)
        thing = ("disc", hx, hy, 0.0, col, 1.0) if disc else ("ball", hx, hy, 0.2, col)
        return bods, [thing, _shade(hx, hy)] + _spark(hx, hy - 0.3, _seg(t, t0, t0 + 0.6), 5, 0.6, 0.18)
    thr, cat = bods[i % 2], bods[(i + 1) % 2]
    fw = -1 if thr is a else 1  # the way the throw goes
    F, h = _THROW[kind]
    tau = t - t0
    back = 0.45 * fw if kind == "high" else 0.0  # a sky-high one: the catcher backs up under it
    rel = (thr["x"] + 0.42 * fw, -0.6)
    cp = (cat["x"] + back - 0.3 * fw, -0.62 - (0.7 if disc else 0.0))
    props = []
    if tau < _WIND:  # wind-up: it leans back, the ball on its head
        w = _eo(tau / _WIND)
        thr.update(x=thr["x"] - 0.12 * fw * w, sy=1 - 0.08 * w, sx=1 + 0.05 * w, look=(fw, -0.2))
        cat.update(sy=0.97, look=(-fw, -0.3))
        bx, by = (thr["x"] + 0.5 * fw, 0.12) if disc else _top(thr)
    elif tau < _WIND + F:  # in the air
        q = (tau - _WIND) / F
        r = 1 - _c(q / 0.2)
        thr.update(x=thr["x"] + 0.1 * fw * r, sy=1 + 0.1 * r, sx=1 - 0.05 * r, mouth="grin")

        def at(q):
            if kind == "bounce":
                pb = (rel[0] + (cp[0] - rel[0]) * 0.55, GROUND - 0.19)
                if q < 0.55:
                    u = q / 0.55
                    return rel[0] + (pb[0] - rel[0]) * u, rel[1] + (pb[1] - rel[1]) * u * u
                u = (q - 0.55) / 0.45
                return pb[0] + (cp[0] - pb[0]) * u, pb[1] + (cp[1] - pb[1]) * (1 - (1 - u) ** 2)
            if kind == "disc":  # it floats, dips and lifts
                return rel[0] + (cp[0] - rel[0]) * q, rel[1] + (cp[1] - rel[1]) * q - h * _arc(q) + 0.3 * math.sin(6.283 * q)
            return _fly(q, rel, cp, h)
        bx, by = at(q)
        if kind == "fast":  # a fast one leaves a short streak
            props += [("ball", *at(max(0.0, q - 0.07 * k)), 0.2, col, 0.4 / k) for k in (1, 2)]
        if kind == "bounce" and 0.55 <= q < 0.85:
            props.append(("puff", cp[0] - (cp[0] - rel[0]) * 0.45, GROUND - 0.08, 0.14 + 0.2 * _seg(q, 0.55, 0.85),
                          1 - _seg(q, 0.55, 0.85)))
        an = _seg(q, 0.7, 1.0)  # the catcher: gets under it, crouches, and (a frisbee) leaps for it
        cat.update(x=cat["x"] + back * math.sin(math.pi / 2 * _c(q / 0.6)), sy=1 - 0.06 * an,
                   eyes="wide" if q > 0.6 else "open", mouth="o" if q > 0.75 else "smile",
                   y=-0.7 * math.sin(math.pi / 2 * an) if disc else 0.0)
        for bd in bods:
            bd["look"] = (bx - bd["x"], by - _ctr(bd)[1])
    else:  # caught: a squash, the ball on its head, and it steps back to its place
        hd = (tau - _WIND - F) / _HOLD
        sq = 1 - hd
        cat.update(x=cat["x"] + back * (1 - _eio(hd)), sy=1 - 0.14 * sq, sx=1 + 0.1 * sq, eyes="happy", mouth="grin",
                   y=-0.7 * (1 - _eo(hd)) if disc else 0.0)
        bx, by = (cat["x"] - 0.5 * fw, 0.12 + cat["y"]) if disc else _top(cat)
    props += [("disc", bx, by, 14 * math.sin(t * 9), col, 1.0) if disc else ("ball", bx, by, 0.2, col), _shade(bx, by)]
    return bods, props


def mv_cricket(t, D, v):
    """Cricket, one ball of the over. The twin bats in front of its stumps; the other walks back to its mark, runs in
    and bowls. A six over the top, a four along the floor (the bowler leaps and it shoots under), bowled (stumps
    flying), caught, or a dot ball: blocked dead, and the bowler walks up, picks it up and goes back to its mark."""
    end, col = v["end"], BUDDY_COL[v["col"]]
    a, b = _duo()
    bx0, sx_ = DUO_B - 0.25, DUO_B - 1.35  # the batter's crease and its stumps
    gear = _gear(t, v, (0.0, 0.35), (D - 0.4, D))
    T_REL, T_BNC, T_HIT = 1.55, 1.9, 2.15
    run0, run1 = DUO_A + 1.5, DUO_A + 0.15
    if t < 0.75:  # back to its mark
        u = t / 0.75
        a.update(x=DUO_A + (run0 - DUO_A) * _eio(u), y=-0.1 * abs(math.sin(math.pi * 3 * u)),
                 look=(1, 0) if u < 0.8 else (-1, 0))
    elif t < T_REL:  # the run-up: bounding steps, faster and faster
        u = (t - 0.75) / (T_REL - 0.75)
        a.update(x=run0 + (run1 - run0) * u ** 1.25, y=-0.28 * abs(math.sin(math.pi * 3 * u)), look=(-1, 0.1))
    else:  # the delivery: up and over
        r = 1 - _seg(t, T_REL, T_REL + 0.2)
        a.update(x=run1 - 0.1 * r, sy=1 + 0.12 * r, sx=1 - 0.06 * r, look=(-1, 0))
    b.update(x=bx0, look=(1, 0.1))
    hand = (run1 - 0.55, 0.05)
    bnc, hitp = (bx0 + 1.25, GROUND - 0.15), (bx0 + 0.62, 0.42)
    props, ball, alpha = [], None, 1.0
    if t < T_REL:
        ball = (a["x"] - 0.55, a["y"] + 0.05)
    elif t < T_BNC:
        ball = _fly(_seg(t, T_REL, T_BNC), hand, bnc, 0.5)
    elif t < T_HIT:
        q = _seg(t, T_BNC, T_HIT)
        ball = (bnc[0] + (hitp[0] - bnc[0]) * q, bnc[1] + (hitp[1] - bnc[1]) * (1 - (1 - q) ** 2))
        if q < 0.6:
            props.append(("puff", bnc[0], GROUND - 0.06, 0.12 + 0.2 * q, 1 - q / 0.6))
    elif end in ("six", "four"):  # over the top, or skimming along the floor under the bowler's leap: far across
        six = end == "six"  # the screen, and the bowler has to go and get it
        L = _far_x(v, 1)
        h6 = max(4.6, 0.3 * (L - hitp[0]))  # the further it goes, the higher
        ball = _lost(t - T_HIT, a, hitp, L, 1, h6 if six else 0.35, 1.5 if six else 0.9, DUO_A)
        if six and t < T_HIT + 0.5:
            props += [("ball", *_fly(max(0.0, (t - T_HIT) / 1.5 - 0.03 * k), hitp, (L, GROUND - 0.19), h6),
                       0.2, col, 0.3 / k) for k in (1, 2)]
    elif end == "bowled":  # past the bat into the stumps, then it drops and rolls
        if t < T_HIT + 0.2:
            q = _seg(t, T_HIT, T_HIT + 0.2)
            ball = (hitp[0] + (sx_ + 0.12 - hitp[0]) * q, hitp[1] + (0.5 - hitp[1]) * q)
        else:
            u = t - T_HIT - 0.2
            ball = (sx_ - 0.6 * _eo(u / 1.2), GROUND - 0.19 - _bounce(u, 0.5))
    elif end == "block":  # a dead bat: it drops at the crease and trickles back down the pitch
        x0, xs = hitp[0] + 0.3, -0.6
        if t < T_HIT + 0.3:
            ball = _fly(_seg(t, T_HIT, T_HIT + 0.3), hitp, (x0, GROUND - 0.19), 0.15)
        else:
            u = t - T_HIT - 0.3
            ball = (x0 + (xs - x0) * _eo(min(1.0, u / 1.3)), GROUND - 0.19 - _bounce(u, 0.12))
        pick, x1 = T_HIT + 1.75, xs + 0.55  # the bowler walks up for it, scoops it up, and back to its mark
        if t > T_HIT + 0.45:
            dip = math.sin(math.pi * _seg(t, pick - 0.2, pick + 0.2))
            if t < pick:
                u = _seg(t, T_HIT + 0.45, pick - 0.2)
                x, look = run1 + (x1 - run1) * _eio(u), (-1, 0.5)
            else:
                u = _seg(t, pick + 0.2, D - 0.5)
                x, look = x1 + (DUO_A - x1) * _eio(u), (1, 0) if u > 0.05 else (-1, 0.5)
                ball = (x - 0.55, 0.05 - 0.12 * dip)  # in its hand
            a.update(x=x, y=-0.06 * abs(math.sin(math.pi * 4 * u)), sy=1 - 0.12 * dip, sx=1 + 0.08 * dip, look=look)
    else:  # caught: up, up, and down into the bowler's... head
        q = _seg(t, T_HIT, T_HIT + 1.15)
        ball = _fly(q, hitp, (run1 - 0.05, -0.8), 3.2) if q < 1 else _top(a)
    # the batter's bat: a tap at the crease, the backlift, the swing (or, bowled, too late)
    if t < 1.75:
        ang = -25 + (6 * math.sin(t * 7) if t > 0.4 else 0.0)
    elif t < 2.05:
        ang = -25 - 95 * _eo((t - 1.75) / 0.3)
    else:
        ts = 2.05 if end != "bowled" else 2.25
        follow = {"six": 165, "four": 100, "caught": 70, "bowled": 60, "block": -15}[end]
        ang = -120 + (follow + 120) * _eio(_seg(t, ts, ts + 0.2))
        if end in ("caught", "bowled"):  # it droops
            ang += (-10 - follow) * _eio(_seg(t, ts + 0.9, ts + 1.5))
        elif end == "block":  # held a moment, then a tap at the crease, waiting for the next one
            ang += -10 * _eio(_seg(t, ts + 1.0, ts + 1.4)) + 6 * math.sin(t * 7) * (t > ts + 1.5)
    hit_u = _seg(t, T_HIT, T_HIT + 0.5)
    # how they take it
    if end in ("six", "four") and t > T_HIT:  # the batter's delighted; it watches the bowler go and get it
        if end == "six":
            props += _spark(hitp[0], hitp[1] - 0.2, hit_u, 6, 0.7)
            ang += 8 * math.sin(t * 10) * (T_HIT + 0.3 < t < T_HIT + 2.0)
        elif t < T_HIT + 0.62:
            y, sx, sy = _hop(_c(t - T_HIT - 0.06), 0.55, 1, 0.65, 0.06)  # the bowler leaps, and it shoots under
            a.update(y=y, sx=sx, sy=sy, mouth="o")
        _cheer(b, (t - T_HIT - 0.3) % 1.1 if t < T_HIT + 2.5 else 1.0, 2, 0.35, 1.0)
        b.update(eyes="happy", mouth="grin", look=(ball[0] - b["x"], ball[1] - _ctr(b)[1]))
    elif end == "bowled" and t > T_HIT + 0.2:
        props += _spark(sx_, GROUND - 1.15, _seg(t, T_HIT + 0.2, T_HIT + 0.75), 5, 0.6, 0.17)
        _cheer(a, _c(t - T_HIT - 0.3), 2, 0.5, 1.1)
        if t < T_HIT + 0.7:  # out! it looks round at its stumps, and it's crushed
            b.update(look=(-1, 0.3), eyes="wide", mouth="o")
        else:
            _sad(b, t - T_HIT - 0.7)
    elif end == "block" and t > T_HIT:  # well left alone: it watches the ball trickle away
        b.update(look=(ball[0] - b["x"], ball[1] - _ctr(b)[1]), mouth="smile")
    elif end == "caught" and t > T_HIT:
        a.update(look=(ball[0] - a["x"], ball[1] - _ctr(a)[1]) if t < T_HIT + 1.15 else (0, -1), eyes="wide")
        if t > T_HIT + 1.15:
            hd = _seg(t, T_HIT + 1.15, T_HIT + 1.35)
            a.update(sy=1 - 0.12 * (1 - hd), sx=1 + 0.08 * (1 - hd))
            _cheer(a, _c(t - T_HIT - 1.35), 2, 0.4, 0.9)
            ball = _top(a)
            props += _spark(ball[0], ball[1] - 0.3, _seg(t, T_HIT + 1.15, T_HIT + 1.7), 5, 0.6, 0.17)
        if t > T_HIT + 1.3:  # out, caught: crushed
            _sad(b, t - T_HIT - 1.3)
        else:
            b.update(look=(ball[0] - b["x"], ball[1]), mouth="o" if t > T_HIT + 1.0 else "smile")
    _home([a, b], t, D, 0.4)
    fall = _seg(t, T_HIT + 0.2, T_HIT + 0.65) if end == "bowled" else 0.0
    props += [("stumps", sx_, fall, gear), ("bat", b["x"] + 0.55, 0.2 + b["y"], ang, 1.0, gear)]
    if ball:
        props += [("ball", ball[0], ball[1], 0.2, col, alpha), _shade(*ball)]
    return [a, b], props


def mv_balloonpop(t, D, v):
    """Balloon: the twin blows one up, they bat it to each other through the air, it keeps growing with every hit,
    then swells by itself, trembles... and POPS. They leap back, fur on end, and then they laugh."""
    col, n = BUDDY_COL[v["col"]], v["hits"]
    a, b = _duo()
    bods, PER, T_BLOW = [a, b], 1.15, 1.7
    T_VOL = T_BLOW + n * PER
    T_POP = T_VOL + 1.1
    props = []
    if t < T_BLOW:  # three big puffs, the balloon growing at its mouth
        k = t / T_BLOW * 3
        i, f = int(k), k % 1
        puff = math.sin(math.pi * min(1.0, f / 0.7))
        r = 0.12 + 0.1 * (i + _eo(min(1.0, f / 0.7)))
        b.update(sx=1 + 0.09 * puff, sy=1 - 0.03 * puff, mouth="o", eyes="squint" if puff > 0.5 else "open", look=(1, 0))
        a.update(look=(-1, 0.1), eyes="wide", y=-0.08 * abs(math.sin(t * 9)))
        props.append(("balloon", b["x"] + 0.75 + r, 0.2 - 0.3 * r, r, col, None, None, 0.0))
    elif t < T_VOL:  # the volley: it floats from head to head, a little bigger every hit
        j = int((t - T_BLOW) / PER)
        q = (t - T_BLOW) / PER - j
        hit, oth = bods[(j + 1) % 2], bods[j % 2]  # the twin (B) hits first
        r = 0.42 + 0.07 * j
        x0, x1 = hit["x"], oth["x"]
        bx = x0 + (x1 - x0) * _eio(q)
        by = -1.15 - r - 1.5 * math.sin(math.pi * q)
        jump = math.sin(math.pi * _c(q / 0.25))  # the hitter springs up into it
        hit.update(y=-0.45 * jump, sy=1 + 0.08 * jump, eyes="squint" if q < 0.1 else "happy", mouth="grin")
        oth.update(sy=1 - 0.04 * _seg(q, 0.7, 1.0), eyes="wide" if q > 0.6 else "open")
        for bd in bods:
            bd["look"] = (bx - bd["x"], by - _ctr(bd)[1])
        if q < 0.2:
            props += _spark(x0, -1.2 - r, q / 0.2, 4, 0.45, 0.14)
        props += [("balloon", bx, by, r, col, None, None, 0.07 * math.sin(t * 7)), _shade(bx, by, 0.3)]
    elif t < T_POP:  # it drifts to the middle and swells on its own; they lean away
        u = _seg(t, T_VOL, T_POP)
        r0 = 0.42 + 0.07 * n
        mx, my = (DUO_A + DUO_B) / 2, -1.5
        last = bods[n % 2]
        bx, by = last["x"] + (mx - last["x"]) * _eo(u / 0.4), -1.15 - r0 + (my + 1.15 + r0) * _eo(u / 0.4)
        r = r0 + (0.95 - r0) * _eio(u)
        a.update(x=a["x"] + 0.3 * u, sx=1 - 0.06 * u, eyes="wide", mouth="o")
        b.update(x=b["x"] - 0.3 * u, sx=1 - 0.06 * u, eyes="wide", mouth="o")
        for bd in bods:
            bd["look"] = (bx - bd["x"], by - _ctr(bd)[1])
        props += [("balloon", bx, by - 0.3 * u, r, col, None, None, 0.16 * u * math.sin(t * 45)), _shade(bx, by, 0.35)]
    else:  # POP. A burst of confetti and a ring; they jump back with their fur on end, then fall about laughing
        u = _seg(t, T_POP, T_POP + 0.8)
        mx, my = (DUO_A + DUO_B) / 2, -1.8
        if u < 1:
            props.append(("burst", mx, my, 0.95, u, col))
        jump = _arc(_seg(t, T_POP, T_POP + 0.45))
        fl = max(0.0, 1 - (t - T_POP) / 1.2)
        for bd, d in ((a, 1), (b, -1)):
            bd.update(x=bd["x"] + d * (0.3 + 0.35 * _eo((t - T_POP) / 0.45)), y=-0.55 * jump, fluff=fl,
                      eyes="wide" if t < T_POP + 0.5 else "happy", mouth="o" if t < T_POP + 0.5 else "grin")
            if t > T_POP + 0.6:
                _cheer(bd, t - T_POP - 0.6, 2, 0.3, 0.9)
        _home(bods, t, D, 0.6)
    return bods, props


def mv_keepy(t, D, v):
    """Keepy-uppy: headers back and forth, never letting it touch the floor. In the end one is a moment late and it
    bounces away (and they laugh), or one catches it on its head and balances it there."""
    col, n, end = BUDDY_COL[v["col"]], v["n"], v["end"]
    a, b = _duo()
    bods, PER, T0 = [a, b], 0.78, 0.4
    T_END = T0 + n * PER
    top = -1.2
    props = []
    for i, bd in enumerate(bods):  # each jumps to meet the ball, its head at the top of the jump as the ball arrives
        late = 0.22 if (end == "miss" and i == n % 2) else 0.0
        tcs = [T0 + j * PER + (late if j == n else 0.0) for j in range(n + 1) if j % 2 == i]
        d = min((t - tc for tc in tcs), key=abs)
        jump = max(0.0, 1 - (d / 0.2) ** 2)
        bd.update(y=-0.42 * jump, sy=1 + 0.07 * jump, eyes="squint" if abs(d) < 0.05 else "open")
    if t < T0:  # A flicks it up off the floor onto its head
        q = t / T0
        bx, by = _fly(q, (a["x"] - 0.6, GROUND - 0.19), (a["x"], top), 0.6)
    elif t < T_END:
        j = int((t - T0) / PER)
        q = (t - T0) / PER - j
        x0, x1 = bods[j % 2]["x"], bods[(j + 1) % 2]["x"]
        bx, by = _fly(q, (x0, top), (x1, top), 1.9)
    elif end == "catch":  # on its head, wobbling, and it holds it there
        rcv, oth = bods[n % 2], bods[(n + 1) % 2]
        bx, by = _top(rcv)
        bx += 0.07 * math.sin(t * 7) * max(0.0, 1 - (t - T_END) / 1.2)
        rcv.update(eyes="happy", mouth="grin", x=rcv["x"] + 0.05 * math.sin(t * 7))
        _cheer(oth, t - T_END - 0.1, 2, 0.4, 0.9)
        props += _spark(bx, by - 0.3, _seg(t, T_END, T_END + 0.6), 5, 0.6, 0.16)
    else:  # missed: it hits the floor and bounces away
        rcv, oth = bods[n % 2], bods[(n + 1) % 2]
        away = -1 if rcv is b else 1
        u = t - T_END
        tg = 0.22  # falling to the floor
        if u < tg:
            bx, by = rcv["x"] + away * 0.35 * u / tg, top + (GROUND - 0.19 - top) * (u / tg) ** 2
        else:
            bx, by = rcv["x"] + away * (0.35 + 1.2 * _eo((u - tg) / 1.2)), GROUND - 0.19 - _bounce(u - tg, 0.7)
        rcv.update(look=(away, 0.6), eyes="squint" if u < 0.6 else "happy", mouth="o" if u < 0.6 else "grin")
        if u > 0.3:
            _cheer(oth, u - 0.3, 2, 0.35, 0.9)
    for bd in bods:
        if bd["eyes"] == "open":
            bd["look"] = (bx - bd["x"], by - _ctr(bd)[1])
    return _home(bods, t, D, 0.4), props + [("ball", bx, by, 0.2, col), _shade(bx, by)]


def mv_pingpong(t, D, v):
    """Ping-pong over a little table between them: a rally that gets quicker and quicker, then a smash the other
    swings at and misses. The winner leaps."""
    n, win = v["n"], v["win"]
    out = 0.45 * _eio(_seg(t, 0.0, 0.35))  # they step out to their ends of the table
    a, b = _duo(a_x=DUO_A + out, b_x=DUO_B - out)
    bods = [a, b]
    first = 0 if (n % 2 == 0) == (win == "a") else 1  # so the winner plays the smash
    net = (DUO_A + DUO_B) / 2
    x0, x1, ty = net - 1.0, net + 1.0, 0.35
    gear = _gear(t, v, (0.0, 0.3), (D - 0.35, D))
    face = {0: (DUO_A + 0.45 - 0.95, 0.05), 1: (DUO_B - 0.45 + 0.95, 0.05)}
    durs = [max(0.3, 0.5 - 0.035 * j) for j in range(n)] + [0.42]
    t0, j = 0.35, 0
    while j < len(durs) and t >= t0 + durs[j]:
        t0 += durs[j]
        j += 1
    swing = {0: 0.0, 1: 0.0}
    props = []
    if t < 0.35 or j >= len(durs):  # serve coming / all over
        hit_i = (first + min(j, len(durs) - 1)) % 2
        if j >= len(durs):  # the smash got past: the winner leaps, the other looks round after it
            wi = first if (len(durs) - 1) % 2 == 0 else 1 - first
            u = t - t0
            _cheer(bods[wi], u, 2, 0.45, 1.0)
            props += _spark(bods[wi]["x"], -1.3, _c(u / 0.6), 6, 0.7, 0.18)
            if u < 0.5:  # it looks round after it... and hangs its head
                bods[1 - wi].update(look=(-1 if wi == 0 else 1, -0.5), eyes="wide", mouth="o")
            else:
                _sad(bods[1 - wi], u - 0.5)
            ball = None
        else:
            ball = face[hit_i][0], face[hit_i][1] - 0.35 * (1 - t / 0.35)
    else:
        hit_i = (first + j) % 2
        rcv_i = 1 - hit_i
        q = (t - t0) / durs[j]
        h0, r0 = face[hit_i], face[rcv_i]
        smash = j == len(durs) - 1
        bpx = net + (0.3 if rcv_i == 0 else -0.3)  # it bounces on the receiver's half
        if smash:  # steep onto the table, then up past the receiver and away
            if q < 0.35:
                u = q / 0.35
                ball = h0[0] + (bpx - h0[0]) * u, h0[1] - 0.5 + (ty - 0.08 - h0[1] + 0.5) * u * u
            else:
                u = (q - 0.35) / 0.65
                far = 4.9 if rcv_i == 0 else -4.9
                ball = bpx + (far - bpx) * u, ty - 0.08 - 2.2 * u
            props += [("ball", ball[0] - (0.25 if rcv_i == 0 else -0.25) * k, ball[1] + 0.12 * k, 0.11, (255, 255, 255),
                       0.35 / k) for k in (1, 2)]
            swing[rcv_i] = math.sin(math.pi * _seg(q, 0.45, 0.9))  # a swing at nothing
        elif q < 0.55:
            u = q / 0.55
            ball = h0[0] + (bpx - h0[0]) * u, h0[1] + (ty - 0.08 - h0[1]) * u - 0.35 * _arc(u)
        else:
            u = (q - 0.55) / 0.45
            ball = bpx + (r0[0] - bpx) * u, ty - 0.08 + (r0[1] - ty + 0.08) * u - 0.25 * _arc(u)
        swing[hit_i] = max(swing[hit_i], 1 - _c(q / 0.25))  # the follow-through of the shot just played
        if not smash:
            swing[rcv_i] = max(swing[rcv_i], math.sin(math.pi / 2 * _seg(q, 0.7, 1.0)))  # and the next one coming
        bods[hit_i]["mouth"] = "grin" if smash else "smile"
        if ball and 0.5 < q < 0.65 and not smash:
            props.append(("puff", bpx, ty - 0.02, 0.06, 0.6))
    for i, bd in enumerate(bods):
        if ball:
            bd["look"] = (ball[0] - bd["x"], ball[1] - _ctr(bd)[1])
        bd["sx"] *= 1 + 0.04 * swing[i]
    angs = (-70 - 45 * swing[0], 70 + 45 * swing[1])
    props += [("table", x0, x1, ty, gear), ("paddle", a["x"] - 0.6, 0.25 + a["y"], angs[0], 0.7, gear),
              ("paddle", b["x"] + 0.6, 0.25 + b["y"], angs[1], 0.7, gear)]
    if ball:
        props.append(("ball", ball[0], ball[1], 0.11, (255, 255, 255)))
    return _home(bods, t, D, 0.35), props


def mv_hoop(t, D, v):
    """Basketball: a hoop on the twin's side. They take turns: crouch, jump, shoot. Swish (the net dances) or off the
    rim; the ball bounces back to whoever's next."""
    a, b = _duo()
    bods, col = [a, b], (251, 146, 60)
    rim, side = (DUO_B - 1.45, -2.35), 1
    seq = ("swish", "rim", "swish") if v["seq"] == "swish first" else ("rim", "swish", "swish")
    first = 0 if v["first"] == "a" else 1
    PER = 2.45
    gear = _gear(t, v, (0.0, 0.35), (D - 0.4, D))
    j = min(int(t / PER), v["shots"] - 1)
    tau = t - j * PER
    sh = bods[(first + j) % 2]
    nxt = bods[(first + j + 1) % 2]
    res = seq[j]
    props, wob = [], 0.0
    rel = (sh["x"] - 0.2, -1.55)
    tgt = (rim[0] + (0.0 if res == "swish" else 0.42), rim[1] - 0.12)
    if tau < 0.4:  # it scoops the ball up onto its head and crouches
        c = _eo(tau / 0.4)
        sh.update(sy=1 - 0.1 * c, sx=1 + 0.06 * c, look=(rim[0] - sh["x"], rim[1]), eyes="open")
        if j == 0:
            ball = _top(sh)
        else:
            gx, gy = sh["x"] + (0.5 if sh is b else -0.5), GROUND - 0.19
            ball = gx + (_top(sh)[0] - gx) * c, gy + (_top(sh)[1] - gy) * c
    elif tau < 0.6:  # up it goes
        u = (tau - 0.4) / 0.2
        sh.update(y=-0.55 * math.sin(math.pi / 2 * u), sy=1 + 0.1 * u, look=(rim[0] - sh["x"], rim[1]))
        ball = _top(sh)
    elif tau < 1.45:  # the shot
        q = (tau - 0.6) / 0.85
        sh.update(y=-0.55 * (1 - _eio(_c(q / 0.4))), sy=1 - 0.08 * _arc(_c((q - 0.35) / 0.3)), mouth="o")
        ball = _fly(q, rel, tgt, 2.0)
    elif res == "swish":  # through the net, a bounce, and it rolls to whoever's next
        u = tau - 1.45
        wob = math.exp(-u * 3) * math.sin(u * 22)
        if u < 0.35:
            ball = rim[0] + 0.1 * u, tgt[1] + (GROUND - 0.19 - tgt[1]) * (u / 0.35) ** 2
        else:
            w = u - 0.35
            gx = nxt["x"] + (0.5 if nxt is b else -0.5)
            ball = rim[0] + 0.035 + (gx - rim[0] - 0.035) * _eo(w / 0.62), GROUND - 0.19 - _bounce(w, 0.55)
        props += _spark(rim[0], rim[1] - 0.4, _c(u / 0.55), 6, 0.7, 0.17)
        _cheer(sh, u, 2, 0.4, 0.9)
        nxt.update(eyes="happy", mouth="grin")
    else:  # off the rim: up, out, down, and back along the floor
        u = tau - 1.45
        if u < 0.5:
            ball = _fly(u / 0.5, tgt, (rim[0] + 1.6, GROUND - 0.19), 0.9)
        else:
            w = u - 0.5
            gx = nxt["x"] + (0.5 if nxt is b else -0.5)
            ball = rim[0] + 1.6 + (gx - rim[0] - 1.6) * _eo(w / 0.45), GROUND - 0.19 - _bounce(w, 0.45)
        wob = 0.4 * math.exp(-u * 4) * math.sin(u * 30)
        sh.update(eyes="closed" if u < 0.5 else "open", sy=1 - 0.06 * _arc(_c(u / 0.6)))
        if u >= 0.5:  # missed: that stings
            _sad(sh, u - 0.5)
    for bd in bods:
        if bd["look"] in ((-1, 0), (1, 0)):
            bd["look"] = (ball[0] - bd["x"], ball[1] - _ctr(bd)[1])
    props += [("hoop", rim[0], rim[1], side, wob, gear), ("ball", ball[0], ball[1], 0.22, col), _shade(*ball, 0.26)]
    return _home(bods, t, D, 0.4), props


_TUG = {1: (0.62, 1.7, 0.4), 2: (0.8, 1.3, 2.1), 3: (0.55, 2.1, 4.0)}  # each match sways its own way
_T_PULL = 2.8


def mv_tug(t, D, v):
    """Tug of war: they dig in and heave, the rope swaying one way and the other, and the one who'll win nearly goes
    over first. Then a last great yank: the other flies off its feet and tumbles head over heels across the floor
    while the winner falls back in a roll. Or the rope snaps and both go rolling backwards. They sit up dizzy, stars
    going round their heads, and then laugh about it."""
    a, b = _duo()
    bods = [a, b]
    end = v["end"]
    f1, f2, ph = _TUG[v["seed"]]
    d = {"a": 1, "b": -1}.get(end, 0)  # the way it goes: towards the winner (A stands on the right)
    T1 = _T_PULL
    gear = _gear(t, v, (0.0, 0.3), (T1 + 1.6, T1 + 2.2))
    dig = _eo(t / 0.4)
    tt = min(t, T1)
    c = (0.24 * math.sin(2 * math.pi * f1 * max(0.0, tt - 0.4) + ph)
         + 0.07 * math.sin(2 * math.pi * f2 * max(0.0, tt - 0.4))) * _seg(tt, 0.4, 0.9)
    near = math.sin(math.pi * _seg(tt, 1.55, 2.45)) if d else 0.0  # the winner-to-be nearly goes over...
    c -= d * 0.42 * near
    lean = 0.17 * dig + 0.1 * near
    props = []
    for bd, k in ((a, 1), (b, -1)):  # dug in, leaning back, straining
        shake = 0.025 * math.sin(t * 31 + k)
        bd.update(x=bd["x"] + k * 0.2 * dig + c, sx=1 + 0.08 * dig + shake, sy=1 - 0.06 * dig, spin=k * lean,
                  eyes="squint", mouth="grin", look=(-k, 0.2))
    if near > 0.3:  # ...its feet skid (dust), its eyes go wide, and it digs back in
        sk = bods[0 if d == 1 else 1]
        sk.update(eyes="wide", mouth="o", spin=sk["spin"] + d * 0.1 * near)
        props.append(("puff", sk["x"] + d * 0.5, GROUND - 0.06, 0.1 + 0.12 * near, 0.6 * near))
    rope = ("rope", a["x"] - 0.75, 0.3 + a["y"], b["x"] + 0.75, 0.3 + b["y"], 0.06, gear)
    if t < T1:
        return bods, props + [rope]
    u = t - T1
    stars = []
    if d:  # the yank
        win, lose = (a, b) if d == 1 else (b, a)
        T_FLY, T_LAND, T_ROLL = 0.22, 0.85, 1.45
        if u < T_FLY:  # the winner heaves, the other is lifted onto its toes
            h = _eo(u / T_FLY)
            win.update(x=win["x"] + d * 0.25 * h, spin=win["spin"] + d * 0.25 * h, eyes="squint")
            lose.update(x=lose["x"] + d * 0.3 * h, sy=1 + 0.1 * h, sx=1 - 0.06 * h, eyes="wide", mouth="o",
                        spin=lose["spin"] * (1 - h))
            rope = rope[:1] + (a["x"] - 0.75, 0.3 + a["y"], b["x"] + 0.75, 0.3 + b["y"], 0.03, gear)
            return bods, props + [rope]
        x_l = lose["x"] + d * 0.3
        if u < T_LAND:  # off its feet: head over heels through the air
            q = _seg(u, T_FLY, T_LAND)
            lose.update(x=x_l + d * 1.5 * q, y=-1.05 * _arc(q), spin=d * 2 * math.pi * 1.3 * _eio(q), eyes="closed",
                        mouth="o", sx=1, sy=1)
        else:  # and rolling along the floor, slowing, upright at the end
            q = _seg(u, T_LAND, T_ROLL)
            lose.update(x=x_l + d * (1.5 + 0.4 * _eo(q)), y=-0.16 * _arc(_c(q * 2)),
                        spin=d * 2 * math.pi * (1.3 + 0.7 * _eo(q)), eyes="closed", mouth="o",
                        sy=1 - 0.08 * (1 - _c(q * 4)))
        w = _seg(u, T_FLY, T_FLY + 0.8)  # the rope gives: the winner sits down hard and rolls over backwards
        s0 = abs(win["spin"]) + 0.25
        win.update(x=win["x"] + d * (0.25 + 0.75 * _eo(w)), y=-0.35 * _arc(w), spin=d * (s0 + (2 * math.pi - s0) * _eio(w)),
                   eyes="wide" if w < 0.5 else "closed", mouth="o")
        if u < T_ROLL:
            props += [("puff", lose["x"], GROUND - 0.06, 0.12 + 0.15 * _c(u - T_LAND), 0.5 * (1 - _seg(u, T_LAND, T_ROLL)))] \
                if u > T_LAND else []
        r = _seg(u, T_FLY, T_FLY + 0.35)  # the rope drops to the floor
        rope = ("rope", a["x"] - 0.75 + 0.4 * r * (d < 0), 0.3 + (GROUND - 0.35) * r, b["x"] + 0.75 - 0.4 * r * (d > 0),
                0.3 + (GROUND - 0.35) * r, 0.06 * (1 - r), gear)
    else:  # it snaps
        T_SNAP = 0.4
        if u < T_SNAP:  # heaving harder, stretched taut, trembling
            h = _eo(u / T_SNAP)
            tr = 0.03 * math.sin(t * 55)
            for bd, k in ((a, 1), (b, -1)):
                bd.update(x=bd["x"] + k * 0.12 * h, spin=bd["spin"] + k * 0.12 * h, sx=bd["sx"] + 0.04 * h)
            rope = ("rope", a["x"] - 0.75, 0.3 + tr, b["x"] + 0.75, 0.3 - tr, 0.0, gear)
            return bods, props + [rope]
        q = _seg(u, T_SNAP, T_SNAP + 1.05)
        mid = (DUO_A + DUO_B) / 2
        props += _spark(mid, 0.25, _seg(u, T_SNAP, T_SNAP + 0.5), 6, 0.6, 0.16)
        for bd, k in ((a, 1), (b, -1)):  # both fly backwards, rolling over and over
            x0, s0 = bd["x"] + k * 0.12, abs(bd["spin"]) + 0.12
            bd.update(x=x0 + k * 0.7 * _eo(q), y=-0.55 * _arc(_c(q / 0.6)) - 0.12 * _arc(_c((q - 0.6) / 0.4)),
                      spin=k * (s0 + (4 * math.pi - s0) * _eo(q)), eyes="closed" if q > 0.15 else "wide", mouth="o")
        whip = _eo(_seg(u, T_SNAP, T_SNAP + 0.35))  # the halves whip back and drop
        fall = _seg(u, T_SNAP + 0.2, T_SNAP + 0.6)
        rope = ("rope", a["x"] - 0.75, 0.3 + 0.5 * fall, mid + 0.04 + 0.7 * whip, 0.3 + (GROUND - 0.4) * fall,
                0.1 * whip, gear, False)
        props.append(("rope", b["x"] + 0.75, 0.3 + 0.5 * fall, mid - 0.04 - 0.7 * whip, 0.3 + (GROUND - 0.4) * fall,
                      0.1 * whip, gear, False))
    dz = _seg(u, 1.55, 2.35)  # dizzy: sitting up, swaying, stars round their heads
    if 0 < dz < 1:
        for j, bd in enumerate(bods):
            bd.update(spin=0.12 * math.sin(t * 7 + j) * (1 - dz), sx=1 + 0.05 * math.sin(t * 9 + j),
                      x=bd["x"] + 0.05 * math.sin(t * 4.5 + j), eyes="squint", mouth="o", look=(math.cos(t * 6), math.sin(t * 6)))
            hx, hy = _top(bd, 0.0)
            stars += [("star", hx + 0.42 * math.cos(t * 6 + 2.1 * k), hy - 0.15 + 0.1 * math.sin(t * 6 + 2.1 * k), 0.13,
                       BUDDY_COL[("gold", "pink", "sky")[k]], math.sin(math.pi * dz)) for k in range(3)]
    elif dz >= 1 and d:  # the winner's delighted; the one that went flying sulks
        _cheer(win, (u - 2.35) % 0.9, 2, 0.35, 0.9)
        win.update(eyes="happy", mouth="grin")
        _sad(lose, u - 2.35)
    elif dz >= 1:  # the rope snapped: they laugh about it
        for bd in bods:
            _cheer(bd, u - 2.35, 2, 0.3, 0.8)
    return _home(bods, t, D, 0.5), props + stars + [rope]


def mv_highfive(t, D, v):
    per = D / v["n"]
    q = (t % per) / per
    mid = (DUO_A + DUO_B) / 2
    go = _eio(q / 0.4) if q < 0.4 else 1.0 if q < 0.6 else 1 - _eio((q - 0.6) / 0.4)
    hop = _arc(_c((q - 0.35) / 0.3))
    a, b = _duo(a_x=DUO_A + (mid + 0.82 - DUO_A) * go, b_x=DUO_B + (mid - 0.82 - DUO_B) * go, a_y=-0.5 * hop,
                b_y=-0.5 * hop, a_eyes="happy", b_eyes="happy", a_mouth="grin", b_mouth="grin")
    props = [("star", mid + 0.8 * hop * math.cos(i * 1.26), -1.1 + 0.8 * hop * math.sin(i * 1.26), 0.2 * hop,
              BUDDY_COL[_COLS[i % 6]], hop) for i in range(5)] if hop > 0.05 else []
    return [a, b], props


def mv_tag(t, D, v):
    u = t / D
    swap = (u > 0.5) ^ (v["first"] == "b")
    k = math.sin(2 * math.pi * u)
    a, b = _duo()
    run, chase = (a, b) if not swap else (b, a)
    base_r, base_c = run["x"], chase["x"]
    run.update(x=base_r + 0.35 * abs(k) * (1 if run is a else -1), y=-0.2 * abs(math.sin(t * 12)), eyes="happy", mouth="grin")
    chase.update(x=base_c + 1.0 * abs(k) * (1 if chase is b else -1), y=-0.2 * abs(math.sin(t * 12 + 1)), eyes="wide",
                 sx=1.1, sy=0.94, mouth="o")
    return [a, b], []


def mv_seesaw(t, D, v):
    per = D / (2 * v["n"])
    i, q = int(t / per), (t % per) / per
    a, b = _duo()
    up = a if i % 2 == 0 else b
    up.update(y=-0.7 * _arc(q), eyes="happy", mouth="grin", sy=1 + 0.08 * _arc(q))
    (b if up is a else a).update(sy=1 - 0.06 * _arc(q), sx=1 + 0.04 * _arc(q))
    return [a, b], []


def mv_bubblepass(t, D, v):
    blower, popper = (0, 1) if v["dir"] == "left" else (1, 0)
    a, b = _duo()
    bods = [a, b]
    xs = [DUO_A, DUO_B]
    if t < 1.2:
        bods[blower].update(mouth="o")
        r = 0.35 * _eo(t / 1.2)
        return bods, [("bubble", xs[blower] + (r + 0.2) * (1 if xs[popper] > xs[blower] else -1), 0.3, r, 0.9)]
    u = _c((t - 1.2) / 2.0)
    bx = xs[blower] + (xs[popper] - xs[blower]) * _eio(u)
    bods[popper].update(look=(bx - xs[popper], -0.5), eyes="wide")
    if u < 1:
        return bods, [("bubble", bx, 0.3 - 1.0 * math.sin(math.pi * u), 0.35, 0.9)]
    w = _c((t - 3.2) / 0.6)
    bods[popper].update(y=-0.4 * _arc(w), eyes="happy", mouth="grin")
    return bods, [("star", xs[popper] + 0.6 * w * math.cos(i * 1.26), -0.9 + 0.6 * w * math.sin(i * 1.26), 0.16 * (1 - w),
                   BUDDY_COL[_COLS[i % 6]], 1 - w) for i in range(5)]


def mv_leapfrog(t, D, v):
    u = _c(t / D)
    a, b = _duo(b_back=True)  # the one leapt over stays behind
    if u < 0.5:  # the right one leaps over to the far side
        q = u / 0.5
        a.update(x=DUO_A + (DUO_B - 1.2 - DUO_A) * _eio(q), y=-1.3 * _arc(q), eyes="happy", sy=1 + 0.08 * _arc(q))
        b.update(sy=1 - 0.1 * _arc(q), look=(-1, -1), eyes="wide")
    else:  # and back
        q = (u - 0.5) / 0.5
        a.update(x=DUO_B - 1.2 + (DUO_A - DUO_B + 1.2) * _eio(q), y=-1.3 * _arc(q), eyes="happy", mouth="grin")
        b.update(sy=1 - 0.1 * _arc(q), look=(1, -1), eyes="happy")
    return [a, b], []


# --- out across the screen, and how they feel about it
def _sad(bd, t):
    """It takes it badly: slumps, looks at the floor, brows up in the middle, a frown."""
    k = _eo(t / 0.4)
    bd.update(eyes="sad", mouth="frown", look=(0.15 * (bd["look"] or (0, 0))[0], 0.9), sy=bd["sy"] * (1 - 0.07 * k),
              sx=bd["sx"] * (1 + 0.035 * k))


def _laugh(bd, t):
    """Laughing: eyes happy, a big grin, shaking with it."""
    k = abs(math.sin(t * 15))
    bd.update(eyes="happy", mouth="grin", sy=bd["sy"] * (1 + 0.045 * k), sx=bd["sx"] * (1 - 0.02 * k), y=bd["y"] - 0.05 * k)


def _run(bd, x0, x1, q, step=0.95):
    """Bounding along the floor from x0 to x1 (q 0..1, easing in and out): little hops, a squash at each landing."""
    x = x0 + (x1 - x0) * _eio(q)
    hop = abs(math.sin(math.pi * abs(x - x0) / step)) if 0 < q < 1 else 0.0
    bd.update(x=x, y=-0.28 * hop, sy=1 + 0.06 * hop - 0.05 * (1 - hop) * (0 < q < 1), sx=1 - 0.03 * hop,
              look=(1 if x1 > x0 else -1, 0.1))


def _lost(u, bd, H0, L, d, h, TF, x_back):
    """A ball gone far across the screen, u seconds after it's hit from H0: it flies TF seconds (rising h), lands at
    L, bounces and rolls on. bd watches it go (eyes wide), runs after it, scoops it up onto its head and brings it
    home to x_back. Returns where the ball is."""
    xs = L + 1.3 * d
    x_at, TR, TA = xs - 0.6 * d, 0.5, TF + 1.1
    TB = 0.5 + abs(x_at - x_back) / 13
    bd["floor"] = True
    if u < TF:
        ball = _fly(u / TF, H0, (L, GROUND - 0.19), h)
    else:
        w = u - TF
        ball = (L + 1.3 * d * _eo(w / 1.0), GROUND - 0.19 - _bounce(w, 0.55))
    if u < TR:
        bd.update(eyes="wide", mouth="o", look=(ball[0] - bd["x"], ball[1] - _ctr(bd)[1]))
    elif u < TA:  # off after it
        _run(bd, bd["x"], x_at, (u - TR) / (TA - TR))
    elif u < TA + 0.45:  # there: a crouch, and the ball hops up onto its head
        k = _seg(u, TA, TA + 0.45)
        bd.update(x=x_at, sy=1 - 0.12 * math.sin(math.pi * k), look=(d, 0.7) if k < 0.4 else (-d, 0.0),
                  eyes="happy" if k > 0.6 else "open")
        ball = _fly(_seg(k, 0.3, 1.0), (xs, GROUND - 0.19), _top(bd), 0.7) if k > 0.3 else (xs, GROUND - 0.19)
    elif u < TA + 0.45 + TB:  # and home with it, bouncing on its head
        _run(bd, x_at, x_back, (u - TA - 0.45) / TB)
        bd.update(eyes="happy", mouth="grin")
        ball = _top(bd)
    else:
        bd.update(x=x_back, eyes="happy", mouth="grin")
        ball = _top(bd)
    return ball


def _fetch_d(TF, far, x_back):
    """How long a fetch takes at most, from the hit: the flight, the roll, there and back."""
    return TF + 1.1 + 0.45 + 0.5 + abs(far + 0.7 - abs(x_back)) / 13 + 0.6


def _far_x(v, d, lo=4.6):
    """How far a ball goes this time, d the way: its variation's distance, kept on the screen."""
    room = v.get("room", (60.0, 60.0))[0 if d > 0 else 1]
    return d * max(lo, min(v["far"], room - 2.2))


_TOPICS = {"game": ((0, "wow"), (1, "!"), (0, "wow"), (1, "ha")),  # (who: 0 starts, 1 answers; how it's said)
           "joke": ((0, "talk"), (0, "talk"), (1, "?"), (0, "ha")),
           "question": ((0, "?"), (1, "talk"), (0, "!"), (1, "ha")),
           "song": ((0, "sing"), (1, "sing")),
           "story": ((0, "talk"), (1, "!"), (0, "talk"), (1, "ha"))}


def mv_chat(t, D, v):
    """Between games they chat, the way two friends do: one talks (mouth going, leaning in a little, a bounce on
    something exciting, a tilt of the head for a question), the other listens and nods, eyes going wide at the good
    bit, then answers back; a punchline has them both laughing, and now and then they hum something together."""
    script = _TOPICS[v["topic"]]
    br = math.sin(t * 2.1)
    a, b = _duo(a_sy=1 + 0.022 * br, a_sx=1 - 0.012 * br, b_sy=1 + 0.022 * math.sin(t * 2.1 + 1.3))
    bods = [a, b]
    T0 = 0.35
    per = max(0.85, (D - 0.5 - T0) / len(script))
    j = int((t - T0) // per) if t >= T0 else -1
    if 0 <= j < len(script):
        rel, how = script[j]
        t0 = T0 + j * per
        q = (t - t0) / per
        i = (v["first"] + rel) % 2
        sp, ls = bods[i], bods[1 - i]
        to = 1 if i == 1 else -1  # the twin stands on the left
        if how == "sing":  # humming a tune together, swaying
            for bd, k in ((sp, 0.0), (ls, 0.6)):
                beat = abs(math.sin((t - t0) * 5 + k))
                bd.update(mouth="sing", talk=0.3 + 0.5 * beat, x=bd["x"] + 0.07 * math.sin((t - t0) * 3.2),
                          eyes="happy" if beat > 0.8 else "open")
        elif how == "ha":  # the punchline: they both laugh
            _laugh(sp, t)
            _laugh(ls, t + 0.4)
        else:
            lean = 0.08 * _eo(q / 0.2) * (1 - _seg(q, 0.85, 1.0))
            sp.update(mouth="talk" if q < 0.85 else "smile", talk=1.0, x=sp["x"] + to * lean,
                      sy=sp["sy"] * (1 + 0.025 * math.sin(t * 13) * (q < 0.85)))
            if how == "!":  # said with a bounce
                sp["y"] -= 0.18 * _arc(_c(q / 0.25))
            elif how == "?":  # a tilt of the head
                sp["spin"] = -to * 0.13 * math.sin(math.pi * q)
            ls["sy"] *= 1 - 0.035 * max(0.0, math.sin(t * 8)) * (q > 0.3)  # nodding along
            if how == "wow":  # the good bit
                ls["eyes"] = "wide" if q > 0.3 else "open"
                ls["mouth"] = "o" if q > 0.5 else "smile"
    return bods, []


def mv_impress(t, D, v):
    """He tries to impress her. He fluffs himself up, walks over to her, and: holds out a flower (she gasps, smells
    it and takes it with a happy wiggle... or sneezes all over it), sings to her (she sways along, or his voice
    cracks and she giggles), does a big flip (a perfect landing she claps for, or flat on his face), or talks
    himself up, chest out (she's won over, or she laughs and he deflates). Then back to his place, proud or sheepish."""
    how, ok = v["how"], v["end"] == "charmed"
    a, b = _duo()
    bods, props = [a, b], []
    bx1 = DUO_A - 2.75  # closer, not on top of her
    if t < 0.4:  # he fluffs himself up
        b.update(fluff=math.sin(math.pi * t / 0.4), eyes="squint", sx=1 + 0.05 * math.sin(t * 40))
    elif t < 1.0:  # and walks over
        _run(b, DUO_B, bx1, (t - 0.4) / 0.6, 0.75)
    else:
        b["x"] = bx1
    a["look"] = (b["x"] - a["x"], 0.0)
    if how == "flower":
        fl, fal = None, 1.0
        if 1.0 <= t < 1.5:  # shy, eyes down, swaying: something behind his back
            b.update(look=(0.2, 0.8), eyes="happy", x=bx1 - 0.08 * math.sin((t - 1.0) * 9))
        if t >= 1.5:  # out it comes
            u = _eo(_seg(t, 1.5, 1.8))
            fl = [b["x"] + 0.2 + 0.65 * u, 0.5 - 0.6 * u, 0.22 + 0.12 * u, -15 * (1 - u)]
            props += _spark(fl[0], fl[1] - 0.2, _seg(t, 1.5, 2.1), 5, 0.6, 0.14)
            b.update(eyes="happy", mouth="grin", look=(1, -0.2))
        if 1.8 <= t < 2.6:  # she gasps
            a.update(eyes="wide", mouth="o", y=-0.12 * _arc(_seg(t, 1.8, 2.05)), look=(-1, -0.1))
        if t >= 2.6 and ok:
            if t < 3.2:  # she leans in and smells it
                a.update(x=a["x"] - 0.25 * _eo(_seg(t, 2.6, 2.9)), eyes="closed", mouth="smile",
                         sy=1 + 0.03 * math.sin(t * 20))
            else:  # takes it with a happy wiggle; he's very pleased with himself
                w = _eio(_seg(t, 3.2, 3.7))
                fl = [fl[0] + (a["x"] - 0.7 - fl[0]) * w, fl[1] + 0.15 * w, fl[2], 10 * w]
                a.update(eyes="happy", mouth="grin", x=a["x"] + 0.05 * math.sin(t * 9))
                b.update(sx=1.06, sy=1.03, eyes="happy", mouth="grin")
                if t > 4.2:
                    _cheer(b, (t - 4.2) % 1.4, 2, 0.3, 1.0)
        elif t >= 2.6:
            if t < 3.35:  # sniff, sniff... ah...
                a.update(x=a["x"] - 0.25 * _eo(_seg(t, 2.6, 2.9)), eyes="squint", mouth="o" if t > 3.05 else "smile",
                         sy=1 + 0.06 * _seg(t, 3.0, 3.35) + 0.02 * math.sin(t * 25))
            elif t < 3.75:  # ACHOO, all over it: the petals fly
                k = _seg(t, 3.35, 3.75)
                a.update(x=a["x"] - 0.25 - 0.12 * math.sin(math.pi * k), sy=1 - 0.18 * math.sin(math.pi * k),
                         sx=1 + 0.12 * math.sin(math.pi * k), eyes="closed", mouth="o")
                props.append(("puff", fl[0] + 0.3, fl[1], 0.2 + 0.3 * k, 1 - k))
                b.update(fluff=1.0, eyes="wide", mouth="o", x=b["x"] - 0.25 * _eo(k))
            else:  # she laughs; he stands there, fur blown back, then laughs too
                _laugh(a, t)
                b.update(x=b["x"] - 0.25, eyes="sad" if t < 4.6 else "happy", mouth="grin", fluff=max(0.0, 1 - (t - 3.75)))
            if t >= 3.35:
                fal = 0.0
                u = _seg(t, 3.35, 4.6)
                props += [("star", fl[0] + (0.4 + 1.1 * u) * math.cos(k * 1.26 + 0.3), fl[1] + 1.4 * u * u - 0.5 * u
                           + 0.3 * math.sin(k * 1.26 + 0.3), 0.13 * (1 - u), BUDDY_COL["pink"], 1 - u)
                          for k in range(5)] if u < 1 else []
        if fl and fal > 0:
            props.append(("flower", fl[0], fl[1], fl[2], BUDDY_COL["pink"], fal, fl[3]))
    elif how == "song":
        u = t - 1.0
        cracked = not ok and 2.9 <= t < 3.35
        if 1.0 <= t < 4.3 and (ok or t < 3.35):
            beat = abs(math.sin(u * math.pi * 1.6))
            b.update(mouth="o" if cracked else "sing", talk=0.4 + 0.6 * beat, look=(1, -0.2),
                     eyes="wide" if cracked else "closed" if beat > 0.85 else "happy",
                     x=bx1 + 0.08 * math.sin(u * 3.2), sy=1.12 if cracked else 1 + 0.03 * beat)
            props += [("note", b["x"] + 0.5 + 1.3 * w, -0.6 - 1.1 * w + 0.12 * math.sin(9 * w), 0.2,
                       BUDDY_COL["coral"] if cracked else BUDDY_COL[_COLS[k % 6]], math.sin(math.pi * w))
                      for k in range(4) for w in [(u * 0.6 + k * 0.25) % 1]]
            if ok:  # she sways along with him
                a.update(x=a["x"] + 0.07 * math.sin(u * 3.2 + 0.5), eyes="happy" if u > 1.0 else "open", mouth="smile")
            elif cracked:
                a.update(eyes="wide", mouth="o")
        elif not ok and t >= 3.35:  # she can't help it; he's sheepish, then laughs too
            _laugh(a, t)
            b.update(eyes="sad" if t < 4.5 else "happy", mouth="grin", look=(0.3, 0.6) if t < 4.5 else (1, 0))
            if t >= 4.5:
                _laugh(b, t + 0.3)
        if ok and t >= 4.3:  # they sway together, smiling
            for bd, k in ((a, 0.5), (b, 0.0)):
                bd.update(x=bd["x"] + 0.06 * math.sin(t * 3.2 + k), eyes="happy", mouth="grin")
    elif how == "trick":
        if 1.0 <= t < 1.6:  # watch this: he puffs up, a little bounce, a crouch
            b.update(sx=1.06, mouth="grin", look=(1, -0.2), y=-0.12 * _arc(_seg(t, 1.0, 1.3)),
                     sy=1 - 0.1 * _seg(t, 1.4, 1.6))
            a.update(eyes="wide" if t > 1.3 else "open")
        elif 1.6 <= t < 2.5:  # up, and over
            q = (t - 1.6) / 0.9
            b.update(y=-1.7 * _arc(q), spin=2 * math.pi * _eio(q) * (1.0 if ok else 1.3), eyes="closed", mouth="grin",
                     sy=1 + 0.08 * _arc(q))
            a.update(eyes="wide", mouth="o", look=(b["x"] - a["x"], -1.6 * _arc(q) - 0.2))
        elif t >= 2.5 and ok:  # a perfect landing and a bow; she claps
            k = _seg(t, 2.5, 2.8)
            b.update(sy=1 - 0.15 * math.sin(math.pi * k), sx=1 + 0.08 * math.sin(math.pi * k), eyes="happy", mouth="grin",
                     spin=0.3 * math.sin(math.pi * _seg(t, 3.0, 3.7)))
            props += _spark(b["x"], -0.9, _seg(t, 2.5, 3.1), 6, 0.8, 0.18)
            _cheer(a, (t - 2.7) % 0.8, 2, 0.35, 0.8)
        elif t >= 2.5:  # over-rotated: flat on his face, seeing stars; she laughs, he gets up sheepish
            k = _seg(t, 2.5, 2.7)
            up = _eio(_seg(t, 3.5, 3.9))
            b.update(spin=2.6 * math.pi - 0.6 * math.pi * up, sy=1 - (0.22 - 0.2 * up) * (0.5 + 0.5 * k),
                     sx=1 + 0.18 * (1 - up), eyes="closed" if t < 3.6 else "sad", mouth="o" if t < 3.6 else "grin",
                     y=0.12 * (1 - up))
            dz = _seg(t, 2.6, 3.6)
            if 0 < dz < 1:
                hx, hy = _top(b, 0.0)
                props += [("star", hx + 0.42 * math.cos(t * 6 + 2.1 * k_), hy - 0.15 + 0.1 * math.sin(t * 6 + 2.1 * k_),
                           0.13, BUDDY_COL[("gold", "pink", "sky")[k_]], math.sin(math.pi * dz)) for k_ in range(3)]
            _laugh(a, t)
            if t > 4.3:
                _laugh(b, t)
    else:  # talk: chest out, he tells her how great he is
        if 1.0 <= t < 4.3:
            j = int((t - 1.05) // 1.0)
            b.update(sx=1.1, sy=1.05, mouth="talk", talk=1.0, look=(1, -0.1), x=bx1 + 0.1,
                     y=-0.15 * _arc(_c(((t - 1.05) % 1.0) / 0.3)))
            a.update(eyes="happy" if (ok and j >= 2) else "squint" if (not ok and j >= 1) else "open")
        elif ok:  # she's won over; he hops for joy
            a.update(eyes="happy", mouth="grin", x=a["x"] + 0.04 * math.sin(t * 9))
            _cheer(b, (t - 4.4) % 1.0, 2, 0.35, 1.0)
        else:  # she laughs; he deflates, then laughs along
            _laugh(a, t)
            b.update(sx=0.95, sy=0.96, eyes="sad" if t < 5.2 else "happy", mouth="grin")
            if t >= 5.2:
                _laugh(b, t)
    return _home(bods, t, D, 0.7), props


def mv_football(t, D, v):
    """Football, a penalty. The twin in goal, bouncing on his toes; the other places the ball, steps back, runs in
    and shoots: into the top corner over his dive (the net bulges, the scorer jumps for joy, the keeper sits sadly in
    the net), a save (he leaps and holds on: now he's the happy one), off the crossbar (a clang; they both laugh),
    or over the bar and away across the screen: the keeper trots off to fetch it while the shooter holds its head."""
    end = v["end"]
    a, b = _duo()
    bods, props, col = [a, b], [], (248, 250, 252)
    gx, kx, spot = DUO_B - 0.6, DUO_B + 0.3, -0.75
    T_K = 1.65
    gear = _gear(t, v, (0.0, 0.35), (D - 0.4, D))  # the goal: up for the whole shoot-out
    b.update(x=kx, look=(1, 0.2))
    ball, bulge = (spot, GROUND - 0.19), 0.0
    if t < 0.25:  # places the ball
        a.update(look=(-1, 0.6))
    elif t < 0.9:  # steps back to run up
        _run(a, DUO_A, DUO_A + 0.8, (t - 0.25) / 0.65, 0.8)
        a["look"] = (-1, 0.3)
    elif t < 1.2:  # eyes on the goal
        a.update(x=DUO_A + 0.8, look=(-1, -0.2), sy=1 - 0.04 * _seg(t, 1.0, 1.2))
    elif t < T_K:  # the run-up
        _run(a, DUO_A + 0.8, spot + 0.62, (t - 1.2) / (T_K - 1.2), 0.65)
    else:
        a.update(x=spot + 0.62)
    if t < T_K:  # the keeper, on his toes
        b.update(y=-0.08 * abs(math.sin(t * 6)), eyes="wide" if t > 1.2 else "open", look=(spot - kx, 0.4))
        return _home(bods, t, D, 0.4), props + [("goal", gx, -1, 0.0, gear), ("ball", *ball, 0.2, col), _shade(*ball)]
    u = t - T_K
    k = _seg(u, 0.0, 0.12)  # the kick: a lunge
    a.update(sx=1 + 0.1 * math.sin(math.pi * k), spin=-0.25 * math.sin(math.pi * k), mouth="o" if u < 0.4 else a["mouth"])
    if end in ("goal", "save"):
        TF = 0.45
        tgt = (gx - 0.4, -0.95) if end == "goal" else (kx - 0.05, -0.85)
        if u < TF:
            ball = _fly(u / TF, (spot, GROUND - 0.19), tgt, 0.5)
        dv = _seg(u, 0.1, 0.45)  # the keeper's leap
        if end == "goal":
            b.update(y=-0.35 * _arc(dv), spin=0.5 * math.sin(math.pi * dv), eyes="wide", mouth="o", x=kx + 0.2 * _eo(dv))
            if u >= TF:  # in the net: it bulges, and the ball drops inside
                w = u - TF
                bulge = math.exp(-w * 3) * math.sin(w * 14) * 0.8 + 0.3 * math.exp(-w * 2)
                ball = (gx - 0.4 - 0.25 * _eo(w / 0.5), GROUND - 0.19 - max(0.0, 1.1 - 1.1 * (w / 0.45) ** 2)
                        - _bounce(max(0.0, w - 0.45), 0.3))
                _cheer(a, w % 0.85, 2, 0.5, 0.85)
                a.update(eyes="happy", mouth="grin", spin=0.0)
                props += _spark(a["x"], -1.0, _c(w / 0.7), 6, 0.8, 0.18)
                if w > 0.5:
                    _sad(b, w - 0.5)
                    b["look"] = (gx - 0.4 - b["x"], 0.8)
        else:
            b.update(y=-0.75 * math.sin(math.pi / 2 * _c(u / TF)) * (1 - _seg(u, TF + 0.1, TF + 0.45)), eyes="wide",
                     mouth="o")
            if u >= TF:  # caught! on his head, and he's the happy one
                w = u - TF
                ball = _top(b)
                b.update(eyes="happy", mouth="grin")
                if w > 0.4:
                    _cheer(b, (w - 0.4) % 0.85, 2, 0.4, 0.85)
                props += _spark(ball[0], ball[1] - 0.2, _c(w / 0.6), 6, 0.7, 0.17)
                if w > 0.3:
                    _sad(a, w - 0.3)
    elif end == "bar":
        TF = 0.5
        bar = (gx, -1.6)
        if u < TF:
            ball = _fly(u / TF, (spot, GROUND - 0.19), bar, 0.4)
            b.update(y=-0.4 * _arc(_seg(u, 0.15, 0.5)), eyes="wide", mouth="o")
        else:  # CLANG: back out, bouncing to the shooter
            w = u - TF
            ball = (bar[0] + (spot + 0.25 - bar[0]) * _eo(w / 1.0), GROUND - 0.19 - (GROUND - 0.19 - bar[1]) * max(
                0.0, 1 - (w / 0.4) ** 2) - _bounce(max(0.0, w - 0.4), 0.4))
            props += _spark(bar[0], bar[1], _c(w / 0.5), 6, 0.6, 0.15)
            for bd in bods:
                if w < 0.6:
                    bd.update(eyes="wide", mouth="o", sy=bd["sy"] * (1 - 0.05 * math.sin(math.pi * w / 0.6)))
                else:
                    _laugh(bd, t + (0.3 if bd is b else 0.0))
    else:  # over the bar, and far away
        L = _far_x(v, -1)
        qg = (spot - gx) / (spot - L)  # high enough to clear the bar
        ball = _lost(u, b, (spot, GROUND - 0.19), L, -1, max(4.5, 3.1 / (4 * qg * (1 - qg))), 1.5, DUO_B)
        if u < 0.5:
            b.update(y=-0.3 * _arc(_seg(u, 0.1, 0.5)))
        if u > 0.35:  # the shooter holds its head: so close
            _sad(a, u - 0.35)
            if u > 2.6:
                a.update(eyes="open", mouth="smile", look=(ball[0] - a["x"], ball[1] - _ctr(a)[1]))
    for bd in bods:
        if bd["look"] in ((1, 0), (-1, 0), (1, 0.2)):
            bd["look"] = (ball[0] - bd["x"], ball[1] - _ctr(bd)[1])
    props += [("goal", gx, -1, bulge, gear), ("ball", *ball, 0.2, col), _shade(*ball)]
    return _home(bods, t, D, 0.4), props


# hide and seek: places to hide (in R from home): peeking out, hidden, where the seeker stands to look, and what it
# hides behind (cut away). With no screen to plan round (a test), the screen's two edges just past the window.
_SEEK_SPOTS = ({"peek": (-6.0, 0.0), "hide": (-7.2, 0.0), "near": (-3.8, 0.0), "rect": (-99.0, -99.0, -6.4, 99.0)},
               {"peek": (6.2, 0.0), "hide": (7.4, 0.0), "near": (4.0, 0.0), "rect": (6.6, -99.0, 99.0, 99.0)})


def _trip(p, q):
    """Seconds to hop from p to q."""
    return 0.35 + math.hypot(q[0] - p[0], q[1] - p[1]) / 14


def _seek_plan(v, spots=None, rnd=None):
    """Hide and seek over the whole screen, planned start to end: the seeker shuts its eyes and counts, nodding,
    while the other hops off and hides (behind the taskbar, the pill, a window, the screen's edge), peeking out now
    and then; the seeker looks round, checks a place or two, and finds it: a peek at the wrong moment, a jolt, out it
    pops, they laugh and hop home. Or, its back turned, the hider slips out and races home first: home free.
    -> {"D", "keys": a track for each [(t, (x, y), how)], "ev": [(t0, t1, who, what)], "behind"}"""
    rnd = rnd or random.Random(7)
    spots = list(spots or _SEEK_SPOTS)
    h = 0 if v["who"] == "a" else 1
    s_ = 1 - h
    home = [(DUO_A, 0.0), (DUO_B, 0.0)]
    hide = rnd.choice(spots)
    decoys = rnd.sample([p for p in spots if p is not hide], min(2, len(spots) - 1))
    end = v["end"] if decoys else "found"
    ev, behind = [(0.0, 0.6, h, "grin")], []
    # the hider runs off and hides
    th = 0.6 + _trip(home[h], hide["peek"])
    hidden = th + 0.35
    count_end = max(3.0, hidden + 0.5)
    ev.append((0.45, count_end, s_, "count"))
    # the seeker: ready or not... then the places it checks
    S = [(0.0, home[s_], "hop"), (count_end + 0.8, home[s_], "hop")]
    ev.append((count_end, count_end + 0.8, s_, "around"))
    t, pos, slip = count_end + 0.8, home[s_], None
    for j, d_ in enumerate(decoys):
        if end == "home free" and j == len(decoys) - 1:
            slip = t  # as it heads off to look here, the hider slips out
        ta = t + _trip(pos, d_["near"])
        S.append((ta, d_["near"], "hop"))
        ev.append((ta, ta + 1.1, s_, "around"))
        S.append((ta + 1.1, d_["near"], "hop"))
        t, pos = ta + 1.1, d_["near"]
    H = [(0.0, home[h], "hop"), (0.6, home[h], "hop"), (th, hide["peek"], "hop"), (hidden, hide["hide"], "slide")]
    behind.append((th - 0.15, 1e9, h, hide["rect"]))
    out_at = slip + 0.3 if end == "home free" else t + _trip(pos, hide["near"]) + 0.35
    tp = hidden + 1.3
    while tp < out_at - 1.8:  # now and then it peeks out
        H += [(tp, hide["hide"], "slide"), (tp + 0.25, hide["peek"], "slide"), (tp + 0.95, hide["peek"], "slide"),
              (tp + 1.2, hide["hide"], "slide")]
        ev.append((tp + 0.2, tp + 0.95, h, "peek"))
        tp += 2.7
    if end == "found":
        ta = t + _trip(pos, hide["near"])
        S.append((ta, hide["near"], "hop"))
        tp = ta + 0.35  # it peeks just as the seeker arrives: caught
        nx, ny = hide["near"]
        px_, py_ = hide["peek"]
        out = (px_ + (nx - px_) * 0.45, py_ + (ny - py_) * 0.45)
        H += [(tp, hide["hide"], "slide"), (tp + 0.25, hide["peek"], "slide"), (tp + 0.95, out, "hop")]
        behind[-1] = behind[-1][:1] + (tp + 0.75,) + behind[-1][2:]
        ev += [(tp, tp + 0.95, h, "caught"), (tp + 0.25, tp + 1.0, s_, "wide"), (tp + 1.0, tp + 2.1, h, "laugh"),
               (tp + 1.1, tp + 2.1, s_, "laugh")]
        t = tp + 2.1
        H += [(t, out, "hop"), (t + _trip(out, home[h]), home[h], "hop")]
        S += [(t, hide["near"], "hop"), (t + _trip(hide["near"], home[s_]), home[s_], "hop")]
        D = max(H[-1][0], S[-1][0]) + 0.6
    else:  # home free: it races home while the seeker's back is turned
        tl = slip + 0.3
        thome = tl + 0.25 + _trip(hide["peek"], home[h])
        H += [(tl, hide["hide"], "slide"), (tl + 0.25, hide["peek"], "slide"), (thome, home[h], "hop")]
        behind[-1] = behind[-1][:1] + (tl + 0.5,) + behind[-1][2:]
        ev.append((thome, thome + 1.6, h, "cheer"))
        t_see = max(t, thome - 0.3)
        ev.append((t_see, t_see + 0.5, s_, "wide"))
        ts = t_see + 0.5 + _trip(pos, home[s_])
        S += [(t_see + 0.5, pos, "hop"), (ts, home[s_], "hop")]
        ev += [(ts, ts + 1.0, s_, "sad"), (ts + 1.0, ts + 2.0, s_, "laugh"), (ts + 1.0, ts + 2.0, h, "laugh")]
        D = ts + 2.2
    keys = [None, None]
    keys[h], keys[s_] = H, S
    return {"D": D, "keys": keys, "ev": ev, "behind": behind}


def _keys(track, t):
    """Where a body is at t on its track [(t, (x, y), how)], hopping (or sliding) from one place to the next. -> (x, y,
    how far up in its hop 0..1, the way it's going)."""
    if t <= track[0][0]:
        return track[0][1][0], track[0][1][1], 0.0, 0.0
    for (t0, p0, _), (t1, p1, how) in zip(track, track[1:]):
        if t < t1:
            q = (t - t0) / max(1e-6, t1 - t0)
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            if not dx and not dy:
                return p0[0], p0[1], 0.0, 0.0
            if how == "slide":
                e = _eio(q)
                return p0[0] + dx * e, p0[1] + dy * e, 0.0, 0.0
            n = max(1, round(math.hypot(dx, dy) / 3.2))
            hop = _arc((q * n) % 1)
            return p0[0] + dx * q, p0[1] + dy * q - 0.7 * hop, hop, (1.0 if dx > 0 else -1.0) if abs(dx) > 0.3 else 0.0
    return track[-1][1][0], track[-1][1][1], 0.0, 0.0


def mv_seek(t, D, v):
    """Hide and seek, all over the screen: _seek_plan says who goes where and when; this is how it looks."""
    P = v.get("plan") or _seek_plan(v)
    a, b = _duo()
    bods, props = [a, b], []
    for i, bd in enumerate(bods):
        x, y, hop, way = _keys(P["keys"][i], t)
        bd.update(x=x, y=y, sy=1 + 0.07 * hop, sx=1 - 0.04 * hop)
        if way:
            bd["look"] = (way, 0.1)
    for t0, t1, i, what in P["behind"]:
        if t0 <= t < t1:
            bods[i]["behind"] = what
    for t0, t1, i, what in P["ev"]:
        if not t0 <= t < t1:
            continue
        bd, other = bods[i], bods[1 - i]
        if what == "count":  # eyes shut, counting: a nod for every number
            bd.update(eyes="closed", look=(0.0, 0.3), mouth="talk", talk=0.6,
                      sy=bd["sy"] * (1 - 0.045 * max(0.0, math.sin(t * 8.4))))
        elif what == "around":  # where could it be?
            bd.update(look=(math.sin((t - t0) * 3.4), -0.15), eyes="open")
        elif what == "grin":
            bd.update(eyes="happy", mouth="grin", look=(other["x"] - bd["x"], 0.0))
        elif what == "peek":
            bd.update(eyes="wide", look=(other["x"] - bd["x"], other["y"] - bd["y"]))
        elif what == "caught":
            bd.update(eyes="wide", mouth="o", look=(other["x"] - bd["x"], other["y"] - bd["y"]))
        elif what == "wide":  # there you are! a jolt
            bd.update(eyes="wide", mouth="o", y=bd["y"] - 0.15 * _arc(_c((t - t0) / 0.3)))
        elif what == "laugh":
            _laugh(bd, t + i * 0.4)
        elif what == "cheer":
            _cheer(bd, (t - t0) % 0.8, 2, 0.4, 0.8)
        elif what == "sad":
            _sad(bd, t - t0)
    return bods, props


def far_split(bodies, props):
    """Out on the screen, away from home: the ones that go in windows of their own, so they can go anywhere (one far
    off fetching a ball or hiding behind something; a ball hit far). -> (bodies here, things here, outs): outs[0] and
    outs[1] each body's own window, outs[2] things on their own: [x, y, bodies, things, behind, on the floor]."""
    outs, here_b, here_p = [None, None, None], [], []
    for i, b in enumerate(bodies):
        if i < 2 and (abs(b["x"]) > 4.4 or not -3.6 < b["y"] < 1.2 or b.get("behind")):
            fl = bool(b.get("floor")) and -1.2 < b["y"] < 0.6
            ay = 0.0 if fl else b["y"]
            outs[i] = [b["x"], ay, [dict(b, x=0.0, y=b["y"] - ay, twin=i > 0)], [], b.get("behind"), fl]
            b = dict(b, away=True)
        here_b.append(b)
    for q in props:
        x, y = q[1], q[2]
        if abs(x) <= 4.7 and -5.5 < y < 3.0:
            here_p.append(q)
            continue
        g = min((o for o in outs[:2] if o), key=lambda o: math.hypot(x - o[0], y - o[1]), default=None)
        if g is None or math.hypot(x - g[0], y - g[1]) > 3.5:
            if outs[2] is None:
                outs[2] = [x, 0.0 if -5.5 < y < 3.0 else y, [], [], None, True]
            g = outs[2]
        g[3].append((q[0], x - g[0], y - g[1]) + tuple(q[3:]))
    return here_b, here_p, outs


# --- at work: while she thinks and works it busies itself, one little story at a time, in turn ---
_GUM = {"pink": (249, 168, 212), "grape": (196, 181, 253), "peach": (253, 186, 116)}
_CLAUDE = (217, 119, 87)  # Claude's spark


def _mouth_at(b):
    """Where its mouth is, from where it rests (its face turns a little toward what it looks at)."""
    x, y = _ctr(b)
    lk = b["look"] or (0.0, 0.0)
    return x + (0.07 * lk[0] / (math.hypot(*lk) or 1) - 0.02) * b["k"], y + 0.33 * b["k"]


def _gum(t, D):
    """The bubble at t: (radius, tremble, opacity, gum on its face). It puckers, blows in three slow breaths, each
    one bigger, holds it a moment as it thins and trembles, and it pops at D - 2."""
    pop = D - 2.0
    if t < 1.8:
        return 0.0, 0.0, 0.9, 0.0
    if t < 2.2:
        return 0.09 * _eo((t - 1.8) / 0.4), 0.0, 0.9, 0.0
    if t < pop - 0.8:
        k = min(2, int((t - 2.2) / 1.2))
        r0, r1 = (0.09, 0.22, 0.34, 0.45)[k:k + 2]
        return r0 + (r1 - r0) * _eio((t - 2.2 - 1.2 * k) / 0.8), 0.0, 0.96 - 0.08 * _c((t - 4.2) / 1.6), 0.0
    if t < pop:
        u = (t - (pop - 0.8)) / 0.8
        return 0.45 + 0.04 * _eo(u), 0.03 * math.sin(t * 40) * _c(u / 0.4), 0.88 - 0.08 * u, 0.0
    u = t - pop
    return 0.0, 0.0, 0.9, 1.0 if u < 0.9 else 1 - _eio((u - 0.9) / 0.5)


def mv_gum(t, D, v):
    """Bubble gum while she thinks: it chews, looking about; puckers; blows a bubble slowly, breath by breath, its
    eyes on it as it grows; holds it, thin and trembling... pop, all over its face. A deadpan look at you, then it
    sucks the gum back in and chews on, pleased with itself. Cut short (she's done), it slurps the bubble back in."""
    col, cut, pop = _GUM[v["col"]], v.get("cut"), D - 2.0
    r, wob, al, splat = _gum(t, D)
    chew = 0.5 + 0.5 * math.sin(t * 6.5)
    b = _B(mouth="chew", talk=chew, sy=1 + 0.012 * chew, sx=1 + 0.008 * chew)
    props = []
    if cut is not None and t > cut:  # it slurps it all back in, quick, and turns to you
        r, wob, al, splat = _gum(cut, D)
        u = _eo((t - cut) / 0.35)
        r, splat = r * (1 - u), splat * (1 - u)
        b.update(mouth="o", look=(0.0, 0.0), sy=1.0, sx=1.0)
    elif t < 1.8:
        b.update(x=0.04 * math.sin(t * 1.3), look=(math.sin(t * 0.9), -0.5))
    elif t < pop:
        q = (t - 2.2) % 1.2 if 2.2 <= t < pop - 0.8 else 9.0
        puff = math.sin(math.pi * q / 0.8) if q < 0.8 else 0.0  # cheeks full as it blows, then a breath in
        inhale = math.sin(math.pi * (q - 0.8) / 0.4) if 0.8 <= q < 1.2 else 0.0
        b.update(mouth="closed", look=(0.0, 1.0), eyes="wide" if t > 4.6 else "open",
                 sx=1 + 0.03 * puff, sy=1 - 0.012 * puff + 0.02 * inhale)
    else:
        u = t - pop
        rec = math.exp(-u * 7) * math.cos(u * 24)  # the jolt of the pop, dying away
        b.update(sy=1 - 0.06 * rec, sx=1 + 0.05 * rec, fluff=0.7 * _c(1 - u / 0.6), look=(0.0, 0.0),
                 eyes="closed" if u < 0.35 else "happy" if u > 1.4 else "open",
                 mouth="o" if 0.9 <= u < 1.4 else "chew" if u >= 1.4 else "closed")
        if u < 0.5:  # a pink mist, and shreds flung off
            mx, my = _mouth_at(b)
            props.append(("puff", mx, my + 0.2, 0.3 + 0.5 * _eo(u / 0.4), 0.8 * (1 - u / 0.5),
                          tuple(c + (255 - c) * 0.5 for c in col)))
            for i in range(7):
                an, d = i * 0.9 + 0.4, 0.5 + 0.6 * _eo(u / 0.45)
                props.append(("ball", mx + 1.1 * d * math.cos(an), my + 0.25 + 0.8 * d * math.sin(an) + 0.6 * u * u,
                              0.05, col, _c(1 - u / 0.45)))
    mx, my = _mouth_at(b)
    if r > 0.005 or splat > 0.005:
        props.insert(0, ("gum", mx, my, r, wob, al, splat, col))
    return [b], props


_LAP = (("think", 4.0), ("stream", 4.0), ("think", 4.0), ("bug", 3.2), ("stream", 4.0))  # its stories, in turn
_LAP_C, _LAP_IN = 7.5, 1.45  # each story's length; the laptop out and open


def _lap_at(t, d):
    """Its laptop t after it starts pulling it out of itself: x, y, scale, alpha, lid. It pops out of its middle,
    small, and flies out to its side in an arc, growing, lands with a little bounce, and the lid comes up."""
    u = _eio((t - 0.3) / 0.55)
    y = 0.72 + (GROUND - 0.72) * u - 0.2 * math.sin(math.pi * u)  # out of its belly, a low hop clear of its face
    if 0.85 <= t < 1.1:
        y -= 0.07 * math.sin(math.pi * (t - 0.85) / 0.25)
    return d * 1.45 * u, y, 0.22 + 0.78 * _eo((t - 0.3) / 0.5), _c((t - 0.22) / 0.1), _eio((t - 0.95) / 0.5)


def mv_laptop(t, D, v):
    """While she thinks it works at its laptop, as Claude does. It pulls the laptop out of itself (a crouch, a pop, an
    o), tosses it out to its side and flips the lid up, then works a story or two (v["n"], from story v["s0"]):
    it types, stops to think (eyes up, the screen's light gone warm as it waits), gets it (an o) and the rest streams
    in, its eyes running down the lines; or it sends a prompt, leans back and watches the answer stream in, and adds a
    line of its own; or it runs it and the light flashes red: it jolts back, leans in and squints, types the fix. Each
    ends in green light and a proud look at you. The laptop sits side on, its lid turned to it: you never see the
    screen, only its light on its face. Called away (she's done, or off to act on the screen) the lid
    snaps shut and the laptop flies back into it, in under half a second, with a gulp."""
    d, cut = (1 if v["dir"] == "right" else -1), v.get("cut")
    cut = D - 0.5 if cut is None else min(cut, D - 0.5)
    tc = min(t, cut)
    lx, ly, sc, al, op = _lap_at(tc, d)
    w = max(0.0, tc - _LAP_IN)
    k, u = int(w // _LAP_C), w % _LAP_C
    story, prog = _LAP[(k + v.get("s0", 0)) % len(_LAP)][0], 4.0 * k  # (lines down the screen: where its eyes go)
    b = _B(x=d * 0.08 * _eio((tc - 0.9) / 0.5), look=(d, 0.3), mouth="closed")
    ok = bad = spin = 0.0
    typing, enter, go = (), (), 9.0
    if tc < _LAP_IN:  # it pulls it out of itself
        if tc < 0.22:  # a crouch, eyes on its middle
            kk = math.sin(math.pi / 2 * tc / 0.22)
            b.update(sy=1 - 0.09 * kk, sx=1 + 0.06 * kk, look=(0.0, 0.8))
        elif tc < 0.5:  # pop! a stretch and an o, as out it comes
            kk = math.sin(math.pi * (tc - 0.22) / 0.28)
            b.update(sy=1 + 0.1 * kk, sx=1 - 0.06 * kk, mouth="o", eyes="wide", look=(d * 0.6, -0.3))
        else:  # its eyes follow it out and down
            b.update(look=(d, 0.3 * _c((tc - 0.5) / 0.4)), mouth="smile")
    elif story == "think":
        prog += 1.6 * _c(u / 2.2) + 2.4 * _c((u - 3.8) / 1.8)
        typing, enter, go = ((0.0, 2.2),), (5.6,), 6.0
        spin = _eo((u - 2.2) / 0.2) * (1 - _c((u - 5.6) / 0.2))
        if 2.2 <= u < 3.8:  # stuck: eyes up, thinking... then it has it
            b.update(look=(d * 0.4, -1.0), mouth="o" if u > 3.3 else "closed", eyes="wide" if u > 3.3 else "open")
        elif 3.8 <= u < 5.6:  # the rest streams in: its eyes run down the lines, a little nod
            b.update(look=(d, 0.05 + 0.35 * (prog % 1)), sy=1 + 0.015 * math.sin(u * 8))
    elif story == "stream":
        prog += 3.0 * _c((u - 1.0) / 3.3) + 1.0 * _c((u - 4.7) / 1.2)
        typing, enter, go = ((4.7, 5.9),), (0.0, 5.9), 6.3
        spin = _eo((u - 0.4) / 0.2) * (1 - _c((u - 4.3) / 0.2))
        if 0.4 <= u < 4.7:  # it leans back and watches the answer come, eyes running down the lines
            lean = _eio((u - 0.4) / 0.5) * (1 - _eio((u - 4.2) / 0.5))
            b.update(x=d * (0.08 - 0.07 * lean), look=(d, 0.05 + 0.35 * (prog % 1)), sy=1 + 0.012 * lean,
                     mouth="smile" if u > 3.0 else "closed")
    else:  # a bug
        prog += 1.6 * _c(u / 2.3) + 1.6 * _c((u - 4.0) / 1.8)
        typing, enter, go = ((0.0, 2.3), (4.0, 5.8)), (2.3, 5.8), 6.2
        bad = _eo((u - 2.6) / 0.15) * (1 - _c((u - 3.75) / 0.2))
        if 2.7 <= u < 4.0:  # red: it jolts back, eyes wide... then leans in close and squints at it
            kk = math.exp(-(u - 2.7) * 9) * math.cos((u - 2.7) * 30)
            near = _eio((u - 3.3) / 0.4)
            b.update(x=d * (0.08 * near + 0.1 * near), sy=1 - 0.05 * kk, sx=1 + 0.04 * kk, look=(d, 0.3),
                     eyes="wide" if u < 3.3 else "squint", mouth="o" if u < 3.3 else "closed")
    tap = abs(math.sin(t * 15)) ** 6 if any(a <= u < b_ for a, b_ in typing) and tc >= _LAP_IN else 0.0
    hit = next((e for e in enter if e <= u < e + 0.4), None) if tc >= _LAP_IN else None
    if hit is not None:  # enter!
        kk = math.sin(math.pi * (u - hit) / 0.4)
        b.update(sy=1 - 0.05 * kk, sx=1 + 0.04 * kk, eyes="closed" if u < hit + 0.15 else "open")
    if tc >= _LAP_IN and go <= u < 7.1:  # it works: a green tick, a proud look at you (after a bug, a sigh first)
        ok = _eo((u - go) / 0.25) * (1 - _c((u - 6.8) / 0.3))
        kk = math.sin(math.pi * _c((u - go) / 0.6))
        b.update(look=(0.0, 0.0), eyes="happy", mouth="grin", sy=1 + 0.04 * kk, sx=1 - 0.025 * kk)
    if t > cut:  # the lid snaps shut and back into it the laptop goes, with a gulp
        e = t - cut
        f = _eio((e - 0.1) / 0.3)
        op, ok, bad, spin, tap = op * (1 - _eo(e / 0.14)), ok * (1 - _c(e / 0.1)), 0.0, 0.0, 0.0
        lx, ly, sc = lx * (1 - f), ly + (0.72 - ly) * f, sc + (0.2 - sc) * f
        al *= 1 - _c((e - 0.34) / 0.08)
        kk = math.sin(math.pi * _c((e - 0.3) / 0.15))
        b = _B(x=d * 0.08 * (1 - f), look=(d * (1 - f), 0.3 + 0.4 * f), sy=1 - 0.06 * kk, sx=1 + 0.05 * kk,
               mouth="closed", eyes="happy" if kk > 0.3 else "open")
    return [b], ([("laptop", lx, ly, op, al, prog, ok, d, tap, bad, sc, spin)] if al > 0.01 else [])


def mv_notes(t, D, v):
    """Working down a checklist: a clipboard stands up beside it, side on and turned to it (you see its back, never
    what it writes). A pencil writes the first line, its eyes on it, and flicks a tick (a little green tick pops up
    over the board); it stops to think, the pencil tapping the board's top, eyes up, then an o: it has it; two more
    lines, quicker, each ticked; a proud look at you; the board fades away. Cut short, it fades straight away."""
    d, cut = (1 if v["dir"] == "right" else -1), v.get("cut")
    tc = t if cut is None else min(t, cut)
    al = _eo(tc / 0.5) * (1 - _c((tc - (D - 0.8)) / 0.6))
    rows = ((0.6, 2.0), (3.7, 5.1), (5.5, 6.9))  # when each line is written
    pop = max(math.sin(math.pi * _c((tc - b_) / 0.7)) for _, b_ in rows)
    row_h = lambda j: 0.82 - 0.24 * j  # how high up the board each line is
    b = _B(x=d * 0.06, look=(d, 0.2), mouth="closed")
    w = next((j for j, (a, b_) in enumerate(rows) if a <= tc < b_), None)
    f = next((j for j, (_, b_) in enumerate(rows) if b_ <= tc < b_ + 0.3), None)
    if w is not None:  # writing: the pencil scribbles down the line, its eyes on it
        u = (tc - rows[w][0]) / (rows[w][1] - rows[w][0])
        pen_ = (row_h(w) - 0.1 * u + 0.02 * math.sin(t * 40), 0.0)
        b.update(look=(d, 0.15 + 0.15 * w), sy=1 + 0.01 * math.sin(t * 9))
    elif f is not None:  # a tick: the pencil flicks up
        pen_ = (row_h(f) - 0.1 + 0.12 * math.sin(math.pi * (tc - rows[f][1]) / 0.3), 0.05)
        b.update(look=(d, 0.1), mouth="smile")
    elif 2.3 <= tc < 3.7:  # thinking: the pencil taps the board's top, eyes up... then it has it
        pen_ = (0.98 + 0.07 * abs(math.sin((tc - 2.3) * 9)), 0.02)
        b.update(look=(d * 0.35, -1.0), mouth="o" if tc > 3.35 else "closed", eyes="wide" if tc > 3.35 else "open")
    elif tc < 0.6:  # the pencil comes to the board
        e = _eo(tc / 0.6)
        pen_ = (0.6 + 0.22 * e, 0.35 * (1 - e))
    elif tc < 7.2:  # on to the next line
        pen_ = (row_h(next((j for j, (a, _) in enumerate(rows) if a > tc), 2)), 0.05)
    else:  # done: the pencil rests, a proud look at you
        pen_ = (0.5, 0.3 * _eo((tc - 7.2) / 0.4))
        if tc < D - 0.8:
            k = math.sin(math.pi * _c((tc - 7.2) / 0.6))
            b.update(look=(0.0, 0.0), eyes="happy", mouth="grin", sy=1 + 0.04 * k, sx=1 - 0.025 * k)
    if cut is not None and t > cut:
        al *= 1 - _eo((t - cut) / 0.4)
        b = _B(look=(0.0, 0.0))
    return [b], ([("notes", d * 1.42, GROUND, al, pop, pen_, d)] if al > 0.01 else [])


def mv_plant(t, D, v):
    """A seedling while she works on something big: a little clay pot by it; a shoot pokes up and grows, leaf by leaf,
    its eyes on the tip; a bud swells (it holds its breath) and opens into a flower, sparkling; it leans in to smell
    it, eyes shut, and sighs happily. Then the pot fades away. Cut short, it fades straight away."""
    d, col, cut = (1 if v["dir"] == "right" else -1), BUDDY_COL[v["col"]], v.get("cut")
    tc = t if cut is None else min(t, cut)
    al = _eo(tc / 0.5) * (1 - _c((tc - (D - 0.9)) / 0.7))
    grow = 0.12 * _eo((tc - 0.6) / 1.0) + 0.88 * _eio((tc - 1.6) / 4.6)
    bloom = 0.4 * _eio((tc - 6.2) / 0.8) + 0.6 * _eo((tc - 7.0) / 0.8)
    sway = 0.08 * math.sin(t * 1.6)
    px, tip_y = d * 1.3, GROUND - 0.4 - 1.15 * grow
    tip_x = px + sway * grow
    lean = d * (0.06 * _eo((tc - 0.6) / 1.0) + 0.2 * _eio((tc - 7.8) / 0.4) - 0.26 * _eio((tc - 8.7) / 0.5))
    b = _B(x=lean, look=(tip_x - lean, tip_y - 0.04), mouth="o" if 0.6 < tc < 1.6 else "smile",
           eyes="wide" if 0.6 < tc < 1.6 else "open")
    props = []
    if 6.2 <= tc < 7.0:  # the bud: it holds its breath
        b.update(sy=1 + 0.02 * _eo((tc - 6.2) / 0.4), eyes="wide", mouth="closed")
    elif 7.0 <= tc < 7.8:  # it opens: delight
        k = math.sin(math.pi * (tc - 7.0) / 0.8)
        b.update(eyes="happy", mouth="grin", sy=1 + 0.04 * k, sx=1 - 0.03 * k)
        u = (tc - 7.0) / 0.8
        props += [("star", tip_x + 0.32 * math.cos(i * 2.1 - 1.2), tip_y + 0.32 * math.sin(i * 2.1 - 1.2) - 0.15 * u,
                   0.14 * (1 - u), BUDDY_COL["gold"], 1 - u) for i in range(3)]
    elif 7.8 <= tc < 8.9:  # a long sniff, eyes shut, and a happy sigh
        u = (tc - 7.8) / 1.1
        b.update(eyes="closed", mouth="o" if u < 0.6 else "smile", sy=1 + 0.03 * math.sin(math.pi * min(1.0, u / 0.6)))
        props += [("ball", tip_x + 0.12 * math.sin(i * 2.3 + tc * 2), tip_y - 0.1 - 0.7 * ((u + i * 0.25) % 1), 0.035,
                   BUDDY_COL["gold"], math.sin(math.pi * ((u + i * 0.25) % 1))) for i in range(4)]
    elif tc >= 8.9:
        b.update(eyes="happy" if tc < 9.4 else "open", look=(0.0, 0.0))
    if cut is not None and t > cut:
        u = _eo((t - cut) / 0.4)
        al, b, props = al * (1 - u), _B(look=(0.0, 0.0)), []
    return [b], ([("plant", px, GROUND, grow, bloom, al, col, sway)] if al > 0.01 else []) + props


def buddy_catalog():
    """Every act the buddy knows, with all its variations: [(name, kind, seconds, fn, variant)]. 200+ in all."""
    import itertools
    cat = []

    def add(name, kind, dur, fn, **opts):
        keys = list(opts)
        for combo in itertools.product(*(opts[k] for k in keys)) if keys else [()]:
            v = dict(zip(keys, combo))
            cat.append((name, kind, dur(v) if callable(dur) else dur, fn, v))
    lr, cols = ("left", "right"), _COLS
    add("look around", "solo", 3.2, mv_look, dir=lr, speed=(1, 2))
    add("hops", "solo", lambda v: 0.3 + 0.55 * v["n"], mv_hops, n=(1, 2, 3), h=(0.5, 0.9))
    add("yawn", "solo", 3.0, mv_yawn, speed=(1, 2))
    add("dance", "solo", 4.0, mv_dance, tempo=(1.0, 1.5, 2.0), col=cols)
    add("juggle", "solo", 4.0, mv_juggle, n=(1, 2, 3), col=cols)
    add("head ball", "solo", lambda v: 0.9 * v["n"], mv_headball, n=(3, 4), col=cols)
    add("bubble", "solo", 4.0, mv_bubble, dir=lr, size=(0.3, 0.45))
    add("sing", "solo", 4.0, mv_sing, col=cols, tempo=(1.5, 2.5))
    add("gum", "work", 8.6, mv_gum, col=tuple(_GUM))  # while she thinks and works
    add("laptop", "work", lambda v: _LAP_IN + v["n"] * _LAP_C + 0.5, mv_laptop, dir=lr, n=(1, 2), s0=(0, 1, 2, 3, 4))
    add("notes", "work", 9.0, mv_notes, dir=lr)
    add("plant", "work", 10.0, mv_plant, dir=lr, col=("pink", "gold", "violet", "coral"))
    add("star catch", "solo", 3.0, mv_starcatch, dir=lr, col=("gold", "sky", "mint"))
    add("sneeze", "solo", 2.6, mv_sneeze, dir=lr)
    add("fluff shake", "solo", 1.8, mv_fluff)
    add("firefly", "solo", 5.0, mv_firefly, col=cols)
    add("balloon", "solo", 5.0, mv_balloon, col=cols, dir=lr)
    add("peek", "solo", 2.4, mv_peek, dir=lr)
    add("read", "solo", lambda v: 1.2 + 2.6 * v["pages"], mv_read, col=cols, pages=(2, 3), laugh=(True, False))
    add("paint", "solo", lambda v: _paint_t(v["n"]) + 3.2, mv_paint, dir=lr, n=(4, 6))
    add("count stars", "solo", lambda v: 1.4 + 0.4 * v["n"], mv_stars, n=(3, 4, 5))
    add("turn around", "solo", lambda v: 1.4 * v["n"], mv_turn, n=(1, 2))
    add("big jump", "solo", 1.6, mv_bigjump, h=(1.2, 1.6))
    add("nap", "solo", 5.0, mv_nap)
    add("kick", "solo", 2.4, mv_kick, dir=lr, col=("gold", "pink", "mint"))
    add("jelly", "solo", 1.5, mv_jelly)
    add("slide", "solo", 3.0, mv_slide, dir=lr, col=("mint", "violet", "gold"))
    add("split", "split", 1.3, mv_split, style=("ease", "spring", "pop"))
    add("merge", "merge", 1.1, mv_merge, style=("rush", "hop", "glide"))
    add("catch", "duo", _catch_d, mv_catch, style=tuple(_PLAN), n=(3, 4, 5), col=cols)
    add("cricket", "duo", lambda v: 4.8 if v["end"] in ("bowled", "caught") else 5.6 if v["end"] == "block" else
        2.15 + _fetch_d(1.5 if v["end"] == "six" else 0.9, v["far"], DUO_A) + 0.3, mv_cricket,
        end=("six", "four", "bowled", "caught", "block", "block"), col=("coral", "gold"), far=(12, 22, 36))
    add("football", "duo", lambda v: 1.65 + (_fetch_d(1.5, v["far"], DUO_B) + 0.3 if v["end"] == "over" else 2.9),
        mv_football, end=("goal", "save", "bar", "over"), far=(12, 22, 36))
    add("impress", "duo", 7.0, mv_impress, how=("flower", "song", "trick", "talk"), end=("charmed", "giggle"))
    add("balloon pop", "duo", lambda v: 1.7 + 1.15 * v["hits"] + 1.1 + 1.9, mv_balloonpop, col=cols, hits=(3, 4))
    add("keepy-uppy", "duo", lambda v: 0.4 + 0.78 * v["n"] + 1.5, mv_keepy, n=(4, 6), end=("miss", "catch"),
        col=("gold", "mint", "sky"))
    add("ping-pong", "duo", lambda v: 0.35 + sum(max(0.3, 0.5 - 0.035 * j) for j in range(v["n"])) + 0.42 + 1.4,
        mv_pingpong, n=(5, 7), win=("a", "b"))
    add("basketball", "duo", lambda v: 2.45 * v["shots"] + 0.4, mv_hoop, shots=(2, 3), first=("a", "b"),
        seq=("swish first", "rim first"))
    add("tug of war", "duo", _T_PULL + 3.6, mv_tug, end=("a", "b", "snap"), seed=(1, 2, 3))
    add("reading together", "duo", 7.0, mv_readtogether, who=("a", "b"), col=("violet", "coral", "gold"))
    add("high five", "duo", lambda v: 2.4 * v["n"], mv_highfive, n=(1, 2))
    add("tag", "duo", 4.0, mv_tag, first=("a", "b"))
    add("seesaw", "duo", lambda v: 0.8 * v["n"], mv_seesaw, n=(3, 4))
    add("bubble pass", "duo", 4.0, mv_bubblepass, dir=lr)
    add("leapfrog", "duo", 3.2, mv_leapfrog)
    add("hide and seek", "duo", lambda v: _seek_plan(v)["D"], mv_seek, who=("a", "b"), end=("found", "home free"))
    return cat


BUDDY_MOVES = buddy_catalog()


def system_idle_s():
    """Seconds since the last keyboard or mouse input on this PC (0 when it can't tell)."""
    if sys.platform != "win32":
        return 0.0

    class _LII(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    li = _LII(ctypes.sizeof(_LII), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
        return 0.0
    return ((ctypes.windll.kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0


_FLIP_X = {"balloon": (1, 5), "table": (1, 2), "rope": (1, 3)}  # which numbers of a toy are x (the rest: 1 only)
_FLIP_A = {"bat": 3, "paddle": 3, "disc": 3, "hoop": 3, "brush": 3, "flower": 6, "goal": 2}  # and which
# is an angle or a facing


def _flip(bodies, props):
    """The same act, mirrored: the twin plays on the right (the buddy rests near the screen's left edge)."""
    bodies = [dict(b, x=-b["x"], mirror=not b["mirror"], look=None if b["look"] is None else (-b["look"][0], b["look"][1]),
                   spin=-b.get("spin", 0.0), **({"spots": [(-sp[0],) + tuple(sp[1:]) for sp in b["spots"]]} if "spots" in b else {}),
                   **({"behind": (-b["behind"][2], b["behind"][1], -b["behind"][0], b["behind"][3])} if b.get("behind") else {}))
              for b in bodies]
    out = []
    for q in props:
        q = list(q)
        for i in _FLIP_X.get(q[0], (1,)):
            q[i] = None if q[i] is None else -q[i]
        if q[0] in _FLIP_A:
            q[_FLIP_A[q[0]]] = -q[_FLIP_A[q[0]]]
        if q[0] == "drops":
            q[3] = [(-dr[0], dr[1], -dr[2]) + tuple(dr[3:]) for dr in q[3]]
        out.append(tuple(q))
    return bodies, out


def desktop_locked():
    """The PC is locked, its screen saver is up, or another user has it: nobody can see the buddy."""
    if sys.platform != "win32":
        return False
    st = ctypes.c_int(0)
    try:
        return ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(st)) == 0 and st.value == 1
    except (OSError, AttributeError):
        return False


def screen_free():
    """Is the desktop simply there: nothing full screen in front (a film, a game, a slideshow)? The window in front
    is asked, not Windows: its "busy" answer counts ZEHEN's own edge glow, a window the size of the screen. A
    maximized window isn't full screen."""
    if sys.platform != "win32":
        return True
    h, r = u32.GetForegroundWindow(), wintypes.RECT()
    if not h or window_pid(h) == os.getpid() or u32.IsZoomed(h) or not u32.GetWindowRect(h, ctypes.byref(r)):
        return True
    cls = ctypes.create_unicode_buffer(32)
    u32.GetClassNameW(h, cls, 32)
    if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd"):  # the desktop itself
        return True
    # ponytail: the main screen only; a film full screen on a second monitor doesn't stop the split
    return not (r.left <= 0 and r.top <= 0 and r.right >= u32.GetSystemMetrics(0) and r.bottom >= u32.GetSystemMetrics(1))


def work_area(W, H):
    """The main screen less the taskbar, in pixels: (left, top, right, bottom)."""
    r = wintypes.RECT()
    if sys.platform == "win32" and u32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0):
        return r.left, r.top, r.right, r.bottom
    return 0, 0, W, H


def front_window():
    """The window in front as you see it (no invisible borders): (left, top, right, bottom), or None when it's ZEHEN,
    the desktop, minimized or maximized (then the screen's own edges are the places to hide)."""
    if sys.platform != "win32":
        return None
    h, r = u32.GetForegroundWindow(), wintypes.RECT()
    if not h or window_pid(h) == os.getpid() or u32.IsZoomed(h) or u32.IsIconic(h) or not u32.IsWindowVisible(h):
        return None
    cls = ctypes.create_unicode_buffer(32)
    u32.GetClassNameW(h, cls, 32)
    if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
        return None
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(ctypes.c_void_p(h), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0 and \
            not u32.GetWindowRect(h, ctypes.byref(r)):
        return None
    return (r.left, r.top, r.right, r.bottom) if r.right - r.left > 0 and r.bottom - r.top > 0 else None


class BuddyArt:
    """ZEHEN's mascot, painted each frame with numpy and cv2 in a few milliseconds: the cyan drop with its point, soft
    and furry (a fringe of fine strands that sway as it breathes and trail behind when it moves, a furry texture, a
    soft sheen), white eyes that follow you, pink cheeks, a real soft shadow. It can be two (its twin, mirrored), it
    has toys and signs (balls, notes, bubbles, balloons, a flower), and a mouth that shapes every sound
    of her voice. Every pose blends with easing (never a snap), hops have a crouch before and a wobble after, and only
    the pixels a layer covers are painted, so it stays light on the PC."""
    DARK, MID, LIGHT_C, TIP = (np.array(c, np.float32) for c in ((7, 104, 134), (23, 188, 214), (120, 236, 252),
                                                                  (190, 250, 255)))
    B_DARK, B_MID, B_LIGHT, B_TIP = (np.array(c, np.float32) for c in ((18, 48, 140), (56, 118, 236), (148, 192, 255),
                                                                       (206, 226, 255)))  # the twin's coat: a boy, in blue
    INK = np.array((6, 34, 43), np.float32)
    MOUTH, TONGUE = np.array((62, 16, 40), np.float32), np.array((244, 114, 152), np.float32)
    LIGHT = np.array((-0.45, -0.55, 0.70), np.float32)

    def __init__(self, s, R=None):
        self.s = s
        R = R or 15 * s
        self.N = N = int(round(160 * s))
        self.cx, self.cy = N / 2, N * 0.6  # where it rests: room all round for its point, its twin and its hops
        self.B = B = int(R * 4.4) | 1  # one body's own box, painted locally
        self.sm, self.t_last = {}, None
        ly, lx = np.mgrid[0:B, 0:B].astype(np.float32)
        self.lx, self.ly = lx, ly
        rng = np.random.default_rng(7)  # the same fur every run
        k = 150
        self.f_ang = np.sort(rng.uniform(0, 2 * np.pi, k)).astype(np.float32)
        self.f_len = rng.uniform(0.1, 0.24, k).astype(np.float32)
        self.f_curl = rng.uniform(-0.45, 0.45, k).astype(np.float32)
        self.f_ph = rng.uniform(0, 6.3, k).astype(np.float32)
        self.f_wide = rng.random(k) < 0.45
        tex = np.zeros((B, B), np.float32)  # fur inside: short strands flowing out from the middle
        c = B / 2
        for _ in range(int(B * B / 9)):
            px_, py_ = rng.uniform(0, B, 2)
            ang = math.atan2(py_ - c, px_ - c) + rng.uniform(-0.5, 0.5)
            ln = rng.uniform(1.5, 3.5) * s
            cv2.line(tex, (int(px_ * 16), int(py_ * 16)), (int((px_ + ln * math.cos(ang)) * 16),
                     int((py_ + ln * math.sin(ang)) * 16)), float(rng.uniform(0.4, 1.0)), 1, cv2.LINE_AA, 4)
        tex = cv2.GaussianBlur(tex, (0, 0), 0.45)
        self.tex = (tex - tex.mean()) / (tex.std() + 1e-6)

    def _ease(self, key, target, rate):
        v = self.sm.get(key, target)
        v += (target - v) * rate
        self.sm[key] = v
        return v

    @staticmethod
    def _p(x, y):  # sub-pixel point for cv2 (shift=4)
        return int(round(x * 16)), int(round(y * 16))

    _LABELS = {}

    @classmethod
    def _label(cls, txt, hpx):
        """Tiny text as an alpha mask: drawn four times bigger and scaled down, so it stays crisp. Cached."""
        key = (txt, round(hpx * 4) / 4)
        m = cls._LABELS.get(key)
        if m is None:
            f = cv2.FONT_HERSHEY_DUPLEX
            sc = key[1] * 4 / cv2.getTextSize(txt, f, 1.0, 1)[0][1]
            th = max(2, int(round(sc * 4)))
            (tw, th_), base = cv2.getTextSize(txt, f, sc, th)
            big = np.zeros((th_ + base + 8, tw + 8), np.uint8)
            cv2.putText(big, txt, (4, th_ + 4), f, sc, 255, th, cv2.LINE_AA)
            m = cls._LABELS[key] = cv2.resize(big, (max(1, (tw + 8) // 4), max(1, (th_ + base + 8) // 4)),
                                              interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        return m

    def _local(self, draw):
        m = np.zeros((self.B, self.B), np.uint8)
        draw(m)
        return m

    def frame(self, now, a, R):
        """a: bodies (see _B), props, kind, t, ball, mode, level, voice, tip, calm, home -> BGRA, premultiplied."""
        N = self.N
        dt = 1 / 60 if self.t_last is None else max(1 / 240, min(0.1, now - self.t_last))
        self.t_last = now
        bodies = a["bodies"]
        for k in [k for k in self.sm if int(k.split(":")[0]) >= len(bodies)]:
            del self.sm[k]  # a twin that merged back: it starts fresh next time
        out_rgb = np.zeros((N, N, 3), np.float32)
        out_a = np.zeros((N, N), np.float32)

        def over(rgb, alpha, k=1.0, at=(0, 0)):
            """Paint a layer over what's there, only where it covers. alpha: uint8 0..255 or float 0..1."""
            if alpha.dtype == np.uint8:
                x, y, w, h = cv2.boundingRect(alpha)
                if not w:
                    return
                al = alpha[y:y + h, x:x + w].astype(np.float32) * (k / 255)
            else:
                x, y, w, h = cv2.boundingRect((alpha > 0.004).astype(np.uint8))
                if not w:
                    return
                al = alpha[y:y + h, x:x + w] * k
            if isinstance(rgb, np.ndarray) and rgb.ndim == 3:
                rgb = rgb[y:y + h, x:x + w]
            X, Y = at[0] + x, at[1] + y
            o, oa = out_rgb[Y:Y + h, X:X + w], out_a[Y:Y + h, X:X + w]
            o *= (1 - al)[..., None]
            o += rgb * al[..., None]
            oa *= 1 - al
            oa += al
        where = {i: self._body(i, bodies[i], a, R, now, dt, over)  # the ones behind first; one out on the screen
                 for i in sorted(range(len(bodies)), key=lambda i: (not bodies[i]["back"], i))  # (in a window of its
                 if not bodies[i].get("away")}  # own) only keeps its place here, for when it comes back
        for i, b in enumerate(bodies):
            if b.get("away"):
                self.sm[f"{i}:x"], self.sm[f"{i}:y"] = b["x"] * R, b["y"] * R
                self.sm.pop(f"{i}:_bx", None), self.sm.pop(f"{i}:_by", None)
        if 0 in where:
            self._props(a, over, *where[0], now)
        self._things(a["props"], over, R, now)
        bgra = np.empty((N, N, 4), np.uint8)
        bgra[..., :3] = np.clip(out_rgb[..., ::-1], 0, 255)  # already premultiplied, as UpdateLayeredWindow wants
        bgra[..., 3] = np.clip(out_a * 255, 0, 255)
        return bgra

    def _body(self, i, b, a, R, now, dt, over):
        """One of it: shadow, glow, the furry drop, its coat and its face. Returns its centre and radius."""
        N, B, s, K, local = self.N, self.B, self.s, f"{i}:", self._local
        mode, calm, main = a["mode"], a["calm"], i == 0 and not b.get("twin")  # (twin: him, alone out on the screen)
        boy = 0.0 if main else self.sm.get(K + "boy", 1.0 if b.get("twin") else 0.0)  # the twin turns blue as it
        if not main:  # splits off: a boy
            boy += (1 - boy) * 0.07
        self.sm[K + "boy"] = boy
        DARK, MID, LIGHT_C, TIP = (c0 + (c1 - c0) * boy for c0, c1 in (
            (self.DARK, self.B_DARK), (self.MID, self.B_MID), (self.LIGHT_C, self.B_LIGHT), (self.TIP, self.B_TIP)))
        k = self._ease(K + "k", b["k"], 0.3)
        Rk = R * k
        x, y = self._ease(K + "x", b["x"] * R, 0.45), self._ease(K + "y", b["y"] * R, 0.45)
        sx, sy = self._ease(K + "sx", b["sx"], 0.5), self._ease(K + "sy", b["sy"], 0.5)
        lvl = self._ease(K + "lvl", a["level"] if main else 0.0, 0.3)
        fl = self._ease(K + "fl", b["fluff"], 0.2)
        grow = 1 + 0.05 * lvl  # it listens with its whole body; speaking, only the mouth moves
        Rx, Ry = Rk * sx * grow, Rk * sy * grow
        bx, by = self.cx + x, self.cy + R - Ry + y  # squash and stretch about its feet
        vx = self._ease(K + "vx", (bx - self.sm.get(K + "_bx", bx)) / dt, 0.25)  # its speed: the fur trails behind
        vy = self._ease(K + "vy", (by - self.sm.get(K + "_by", by)) / dt, 0.25)
        self.sm[K + "_bx"], self.sm[K + "_by"] = bx, by
        kick = abs(b["sy"] - self.sm.get(K + "_sy", b["sy"])) * 6  # follow-through: landings set the body wobbling
        self.sm[K + "_sy"] = b["sy"]
        wob, wv = self.sm.get(K + "wob", 0.0), self.sm.get(K + "wv", 0.0)
        wv += (-wob * 140 - wv * 9) * dt + kick
        wob += wv * dt
        self.sm[K + "wob"], self.sm[K + "wv"] = wob, wv
        wob = (0.0 if calm else max(-0.06, min(0.06, wob))) + 0.04 * lvl
        ox = min(max(0, int(bx) - B // 2), N - B)
        oy = min(max(0, int(by) - B // 2), N - B)
        cx, cy = bx - ox, by - oy  # the body's centre in its box
        side0, lk = (1.0 if b["mirror"] and not main else -1.0), b["look"]  # its point stays on its own side
        if len(a["bodies"]) == 1 and lk and b.get("turn"):  # (only when it turns right about, now and then, its
            if abs(lk[0]) > 0.5:  # whole body turns the way it looks: its point swings round behind it)
                self.sm[K + "aim"] = -1.0 if lk[0] > 0 else 1.0
            side0 = self.sm.get(K + "aim", side0)
        else:
            self.sm.pop(K + "aim", None)
        side = self._ease(K + "tsx", side0, 0.14)  # its point, a flowing tail, swings over when it turns
        swish = self._ease(K + "swish", (side - self.sm.get(K + "_side", side)) / dt, 0.3)  # and its fur swishes
        self.sm[K + "_side"] = side  # after it, the way its point went
        tx, ty = a["tip"] if main and a["tip"] is not None else (1.25 * Rk * side, -1.25 * Rk - 0.35 * Rk * (1 - abs(side)))
        tx, ty = tx * sx, ty * sy
        spin = b.get("spin", 0.0)  # turned (clockwise, radians): tumbling, rolling, leaning back
        if spin:
            cs_, sn_ = math.cos(spin), math.sin(spin)
            tx, ty = tx * cs_ - ty * sn_, tx * sn_ + ty * cs_
        # the silhouette: the drop (a round body, its point where it acts), with a fringe of fur round the round part
        dist = math.hypot(tx, ty)
        theta, span = math.atan2(ty, tx), math.acos(min(0.97, Rk / max(dist, 1e-3)))
        th = np.linspace(theta + span, theta + 2 * np.pi - span, 48, dtype=np.float32)
        r = 1 + wob * (0.6 * np.sin(3 * th + now * 2.3 + i) + 0.4 * np.sin(5 * th - now * 3.1))
        drop = np.concatenate([[[cx + tx, cy + ty]], np.stack([cx + Rx * 0.97 * r * np.cos(th),
                                                               cy + Ry * 0.97 * r * np.sin(th)], 1)])
        ang = self.f_ang
        gap = np.abs((ang - theta + np.pi) % (2 * np.pi) - np.pi)
        keep = gap > span + 0.12  # no fur on the point: it stays crisp
        sway = (0.0 if calm else 0.18 + 0.3 * fl) * np.sin(now * (1.8 + 6 * fl) + self.f_ph + i) + self.f_curl
        drag = np.clip(np.array([-vx * 0.012 + swish * 0.03, -vy * 0.012], np.float32), -0.35, 0.35)  # trailing behind
        a2 = ang + sway
        ln = self.f_len * Rk * (1 + 0.15 * lvl + 0.6 * fl)
        bx0, by0 = cx + Rx * 0.86 * np.cos(ang), cy + Ry * 0.86 * np.sin(ang)
        ex = bx0 + ln * np.cos(a2) + drag[0] * Rk
        ey = by0 + ln * np.sin(a2) + drag[1] * Rk
        mx, my = (bx0 + ex) / 2 + (ey - by0) * 0.18, (by0 + ey) / 2 - (ex - bx0) * 0.18  # each strand curves a little
        strands = np.round(np.stack([np.stack([bx0, by0], 1), np.stack([mx, my], 1), np.stack([ex, ey], 1)], 1)
                           * 16).astype(np.int32)[keep]
        wide = self.f_wide[keep]
        # the point's two edges get short tufts too, shorter toward the tip, so the point stays sharp where it acts
        T = np.array([cx + tx, cy + ty], np.float32)
        tuft = []
        for e in (drop[1], drop[-1]):
            d = T - e
            n = np.array([d[1], -d[0]], np.float32) / (np.hypot(*d) or 1)
            if n @ (e - (cx, cy)) < 0:
                n = -n  # outward
            for j in range(1, 8):
                u = j / 8
                q0 = e + d * u
                ln = Rk * 0.16 * (1 - u) + 0.6 * s
                sw_ = (0.0 if calm else 0.15) * math.sin(now * 1.8 + j)
                dirv = n * math.cos(0.55 + sw_) + d / (np.hypot(*d) or 1) * math.sin(0.55 + sw_)
                q2 = q0 + dirv * ln + drag * Rk * (1 - u)
                tuft.append(np.round(np.array([q0, (q0 + q2) / 2 + n * 0.3 * s, q2]) * 16).astype(np.int32))
        tip_tri = np.round(np.array([T, drop[1], drop[-1]]) * 16).astype(np.int32)

        def silhouette(m):
            cv2.fillPoly(m, [np.round(drop * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
            cv2.polylines(m, list(strands[wide]), False, 255, max(2, int(round(1.6 * s * k))), cv2.LINE_AA, 4)
            cv2.polylines(m, list(strands[~wide]), False, 255, 1, cv2.LINE_AA, 4)
            cv2.polylines(m, tuft, False, 255, 1, cv2.LINE_AA, 4)
        body = local(silhouette)
        tipm = cv2.GaussianBlur(local(lambda m: cv2.fillPoly(m, [tip_tri], 255, cv2.LINE_AA, 4)).astype(np.float32),
                                (0, 0), 0.8 * s) * (1 / 255)
        # shadows: on the ground at home (smaller as it hops), a soft drop shadow while it flies about
        if not a.get("shadow", True):  # a picture of it for a page or a film: the page brings its own
            pass
        elif a["home"]:
            gw = Rk * 0.85 * (1 - min(0.5, -y / (R * 1.6)))
            sh = np.zeros((N, N), np.float32)
            cv2.ellipse(sh, self._p(bx, self.cy + R + 2.5 * s), self._p(gw, 2.6 * s * k), 0, 0, 360, 1.0, -1,
                        cv2.LINE_AA, 4)
            over(0.0, cv2.GaussianBlur(sh, (0, 0), 1.8 * s), 0.3)
        else:
            sh = cv2.GaussianBlur(body.astype(np.float32) * (1 / 255), (0, 0), 2.2 * s)
            over(0.0, sh, 0.35, (ox + int(3 * s), oy + int(3 * s)))
        q = max(4, B // 4)  # a faint glow of its own colour
        g = cv2.resize(cv2.GaussianBlur(cv2.resize(body, (q, q), interpolation=cv2.INTER_AREA).astype(np.float32)
                                        * (1 / 255), (0, 0), 1.6), (B, B), interpolation=cv2.INTER_LINEAR)
        over(MID, g, 0.22 + 0.35 * lvl + (0.1 if main and mode == "working" else 0), (ox, oy))
        # its coat: lit from the top left, furry inside, the strand tips catching the light (worked out only where
        # the body is, not over its whole box)
        X0, Y0, BW, BH = cv2.boundingRect(body)
        cut_ = (slice(Y0, Y0 + BH), slice(X0, X0 + BW))
        tipm_ = tipm[cut_]
        nx, ny = (self.lx[cut_] - cx) / Rx, (self.ly[cut_] - cy) / Ry
        d2 = nx * nx + ny * ny
        nz = np.sqrt(np.clip(1 - d2, 0, 1))
        L = self.LIGHT
        lam = np.clip(L[0] * nx + L[1] * ny + L[2] * nz + 0.15, 0, 1)
        lam = np.clip(lam + 0.09 * self.tex[cut_], 0, 1)  # the fur's own texture
        col = DARK + (MID - DARK) * np.clip(lam * 1.6, 0, 1)[..., None] \
            + (LIGHT_C - MID) * np.clip(lam * 1.6 - 0.6, 0, 1)[..., None]
        tips = np.clip((d2 - 0.78) / 0.5, 0, 1) * (0.35 + 0.65 * lam) * (1 - tipm_)  # fluffy, lit edge
        col += (TIP - col) * (tips * 0.7)[..., None]
        tipc = DARK + (MID - DARK) * np.clip(0.55 + 0.45 * lam, 0, 1)[..., None]  # the point: same coat
        col += (tipc - col) * (tipm_ * 0.85)[..., None]
        sheen = np.exp(-((nx + 0.35) ** 2 + 1.5 * (ny + 0.42) ** 2) / 0.07) * 0.38  # fur shines softly, not glossy
        col += (255 - col) * sheen[..., None]
        if main and mode == "paused":  # resting: its colour settles
            col = col * 0.75 + col.mean(2, keepdims=True) * 0.25
        over(col, body[cut_], 1.0, (ox + X0, oy + Y0))
        p = self._p
        for sdx, sdy, sr, rgb, sal in b.get("spots", ()):  # paint on its fur: a blob and two flecks, never past its edge
            if sal > 0.01 and sr > 0.01:
                ox_, oy_ = sdx * Rx, sdy * Ry
                if spin:
                    ox_, oy_ = ox_ * cs_ - oy_ * sn_, ox_ * sn_ + oy_ * cs_
                sp = local(lambda m: [cv2.circle(m, p(cx + ox_ + fx * sr * Rk, cy + oy_ + fy * sr * Rk),
                                                 int(sr * Rk * f * 16), 255, -1, cv2.LINE_AA, 4)
                                      for fx, fy, f in ((0, 0, 1), (1.0, -0.55, 0.42), (-0.75, 0.85, 0.32))])
                over(np.array(rgb, np.float32), np.minimum(sp, body), sal, (ox, oy))
        if spin:  # the face turns with it
            M = cv2.getRotationMatrix2D((cx, cy), -math.degrees(spin), 1.0)
            over0 = over

            def over(rgb, alpha, k=1.0, at=(0, 0)):
                over0(rgb, cv2.warpAffine(alpha, M, (alpha.shape[1], alpha.shape[0]), flags=cv2.INTER_LINEAR), k, at)
        self._face(i, b, a, over, ox, oy, cx, cy, Rx, Ry, Rk, now)
        return bx, by, Rk

    def _face(self, i, b, a, over, ox, oy, cx, cy, Rx, Ry, R, now):
        """White eyes with dark pupils that follow what it looks at (wide when listening or surprised, ^ ^ when
        happy, half shut when it squints, closed when paused), a blink every few seconds, pink cheeks, and the
        mouth. The whole face turns a little toward what it looks at."""
        p, at, local, K = self._p, (ox, oy), self._local, f"{i}:"
        mode = a["mode"] if i == 0 else "idle"
        look = b["look"] or (0.0, 0.0)
        lx, ly = self._ease(K + "lx", look[0], 0.25), self._ease(K + "ly", look[1], 0.25)
        turn = lx * 0.07 * R
        bl, bl2 = (now + 1.7 * i) % 4.3, (now * 1.13 + 0.6 + 2.3 * i) % 6.7  # two rhythms: blinks come irregularly,
        blink = max(math.sin(math.pi * bl / 0.15) if bl < 0.15 else 0.0,  # now and then a double; the twin on its own
                    math.sin(math.pi * bl2 / 0.15) if bl2 < 0.15 else 0.0)
        eyes = "closed" if mode == "paused" else b["eyes"]
        open_ = self._ease(K + "open", {"closed": 0.0, "squint": 0.45, "sad": 0.8}.get(eyes, 1.0) * (1 - blink), 0.6)
        happy = self._ease(K + "happy", 1.0 if eyes == "happy" else 0.0, 0.3)
        wide = self._ease(K + "wide", 1.18 if eyes == "wide" or mode == "listening" else 1.0, 0.3)
        th_ = max(2, int(round(0.11 * R)))
        boy = self.sm.get(K + "boy", 0.0)
        sad = self._ease(K + "sad", 1.0 if eyes == "sad" else 0.0, 0.25)
        for side in ((-0.30, 0.34) if b["mirror"] else (-0.34, 0.30)):
            ex, ey = cx + side * Rx + turn, cy + 0.04 * Ry
            if happy > 0.5:  # ^ ^
                pts = np.array([[ex - 0.17 * R, ey + 0.07 * R], [ex, ey - 0.1 * R], [ex + 0.17 * R, ey + 0.07 * R]])
                over(self.INK, local(lambda m: cv2.polylines(m, [np.round(pts * 16).astype(np.int32)], False, 255, th_,
                                                             cv2.LINE_AA, 4)), 1.0, at)
            elif open_ < 0.2:  # closed
                over(self.INK, local(lambda m: cv2.ellipse(m, p(ex, ey - 0.03 * R), p(0.15 * R, 0.07 * R), 0, 20, 160,
                                                           255, th_, cv2.LINE_AA, 4)), 1.0, at)
            else:
                ew, eh = 0.17 * R * wide, 0.23 * R * wide * open_
                over(255.0, local(lambda m: cv2.ellipse(m, p(ex, ey), p(ew, eh), 0, 0, 360, 255, -1, cv2.LINE_AA, 4)),
                     1.0, at)
                px_, py_ = ex + lx * 0.11 * R, ey + ly * 0.11 * R * open_
                pr = 0.1 * R
                over(self.INK, local(lambda m: cv2.ellipse(m, p(px_, py_), p(pr, pr * min(1.0, open_ * 1.3)), 0, 0, 360,
                                                           255, -1, cv2.LINE_AA, 4)), 1.0, at)
                if open_ > 0.6:  # a catch-light: the eyes come alive
                    over(255.0, local(lambda m: cv2.circle(m, p(px_ - 0.035 * R, py_ - 0.04 * R), int(0.035 * R * 16), 255,
                                                           -1, cv2.LINE_AA, 4)), 0.9, at)
            ck = local(lambda m: cv2.ellipse(m, p(ex - 0.02 * R, ey + 0.35 * R), p(0.11 * R, 0.06 * R), 0, 0, 360, 255, -1,
                                             cv2.LINE_AA, 4))
            over(np.array((255, 158, 192), np.float32), cv2.GaussianBlur(ck.astype(np.float32) * (1 / 255), (0, 0),
                                                                         0.6 * self.s), 0.9 * (1 - 0.55 * boy), at)
            if boy > 0.05 or sad > 0.05:  # his brows: a little bolder, lifted when he's happy or surprised; and
                lift = (0.05 if happy > 0.5 else 0.0) + 0.08 * (wide - 1) / 0.18  # sad, anyone's: up in the middle
                o_ = -1 if side < 0 else 1  # toward the outside of the face
                yb = ey - (0.43 + lift) * R
                br = np.array([[ex + o_ * 0.16 * R, yb + (0.05 + 0.08 * sad) * R], [ex, yb - 0.03 * R],
                               [ex - o_ * 0.14 * R, yb + (0.02 - 0.11 * sad) * R]])
                over(self.INK, local(lambda m: cv2.polylines(m, [np.round(br * 16).astype(np.int32)], False, 255, max(
                    1, int(round((0.05 + 0.025 * boy) * R))), cv2.LINE_AA, 4)), max(boy, sad), at)
        self._mouth(i, b, a, over, at, cx + turn - 0.02 * R, cy + 0.33 * R, R, now)
        if boy > 0.05:  # and his bow tie
            tx_, ty_ = cx + turn * 0.6, cy + 0.68 * Ry
            bow = [np.array([[tx_, ty_], [tx_ + d * 0.24 * R, ty_ - 0.13 * R], [tx_ + d * 0.24 * R, ty_ + 0.13 * R]])
                   for d in (-1, 1)]
            over(np.array((244, 63, 94), np.float32), local(lambda m: cv2.fillPoly(
                m, [np.round(q * 16).astype(np.int32) for q in bow], 255, cv2.LINE_AA, 4)), boy, at)
            over(np.array((176, 28, 64), np.float32), local(lambda m: cv2.circle(
                m, p(tx_, ty_), int(0.065 * R * 16), 255, -1, cv2.LINE_AA, 4)), boy, at)

    def _mouth(self, i, b, a, over, at, mx, my, R, now):
        """One mouth shape that opens, rounds, widens and shows teeth and tongue, so each sound blends into the next.
        Her own voice drives it while she speaks (loud opens it, a dark sound rounds it into an o, a bright one
        widens it into an e, a hiss shows the teeth, a pause closes the lips); its own chatter and songs drive it
        too. Nothing else moves while she speaks."""
        K, m, talk = f"{i}:", b["mouth"], b["talk"]
        voice = a.get("voice") if i == 0 else None
        op, rnd, wd, teeth, smile, frown = 0.0, 0.3, 1.0, 0.0, 0.0, 0.0
        if voice is not None:
            loud, bright, hiss = voice
            op = _c((loud - 0.22) / 0.6)
            rnd, wide = _c((1300 - bright) / 700), _c((bright - 1500) / 1200)
            sib = _c((hiss - 0.18) / 0.2) * (1 - 0.6 * op)
            op = max(op, 0.22 * sib)
            teeth, wd, smile = max(sib, 0.6 * wide * op), 1 + 0.35 * wide - 0.3 * rnd, 0.3
        elif m == "smile":
            smile = 1.0
        elif m == "closed":
            smile = 0.25
        elif m == "frown":  # sad: the corners turned down
            frown = 1.0
        elif m == "grin":
            op, rnd, wd, teeth, smile = 0.5, 0.0, 1.3, 0.5, 1.0
        elif m == "o":
            op, rnd, wd = 0.42, 1.0, 0.8
        elif m == "yawn":
            op, rnd = 0.25 + 0.75 * talk, 0.85
        elif m == "chew":  # its jaw working: open a little, shut, open...
            op, rnd, wd, smile = 0.03 + 0.13 * talk, 0.5, 0.9, 0.15
        elif m in ("sing", "talk"):
            syl = abs(math.sin(now * 9.0 + 2.1 * i)) * (0.65 + 0.35 * math.sin(now * 3.7 + i))
            op = talk * (0.3 + 0.7 * syl) if m == "talk" else 0.2 + 0.6 * talk
            rnd, smile = 0.5 + 0.5 * math.sin(now * 5.3 + i), 0.2
        rate = 0.6 if voice is not None else 0.35
        op, rnd, wd, teeth, smile, frown = (self._ease(K + n, v, rate) for n, v in (
            ("op", op), ("rnd", rnd), ("wd", wd), ("teeth", teeth), ("smile", smile), ("frown", frown)))
        p = self._p
        if op < 0.07 and frown > 0.4:  # a sad little mouth
            over(self.INK, self._local(lambda mm: cv2.ellipse(mm, p(mx, my + 0.07 * R), p(R * 0.1, R * 0.06 * frown), 0,
                                                              200, 340, 255, max(1, int(round(0.055 * R))),
                                                              cv2.LINE_AA, 4)), 1.0, at)
            return
        if op < 0.07:  # lips together: a smile, or a soft line
            hh = R * (0.025 + 0.055 * smile)
            over(self.INK, self._local(lambda mm: cv2.ellipse(mm, p(mx, my - 0.03 * R), p(R * (0.09 + 0.04 * smile), hh),
                                                              0, 15, 165, 255, max(1, int(round(0.055 * R))),
                                                              cv2.LINE_AA, 4)), 1.0, at)
            return
        w, h = R * 0.12 * wd * (1 - 0.3 * rnd), R * 0.28 * op
        ht, hb = h * (0.2 + 0.45 * rnd) * (1 - 0.5 * smile), h * (0.8 + 0.1 * rnd)
        th = np.linspace(0, 2 * np.pi, 32, endpoint=False)
        sn, cs = np.sin(th), np.cos(th)
        poly = np.round(np.stack([mx + w * cs, my + np.where(sn > 0, hb, ht) * sn - R * 0.04 * smile * cs * cs], 1)
                        * 16).astype(np.int32)
        mouth = self._local(lambda mm: cv2.fillPoly(mm, [poly], 255, cv2.LINE_AA, 4))
        over(self.MOUTH, mouth, 1.0, at)
        tg = _c((op - 0.22) / 0.2) * (1 - 0.45 * rnd)
        if tg > 0:  # the tongue, low in the mouth once it's open enough to see
            over(self.TONGUE, np.minimum(mouth, self._local(lambda mm: cv2.ellipse(
                mm, p(mx, my + hb * 0.88), p(w * 0.6, hb * 0.42), 0, 0, 360, 255, -1, cv2.LINE_AA, 4))), tg, at)
        if teeth > 0.05:  # the top teeth: a bright e, an s
            over(255.0, np.minimum(mouth, self._local(lambda mm: cv2.rectangle(
                mm, p(mx - w, my - ht - R), p(mx + w, my - ht + max(h * 0.25, 0.05 * R)), 255, -1, cv2.LINE_AA, 4))),
                0.95 * teeth, at)

    def _things(self, props, over, R, now):
        """Its toys and signs, placed in units of its size from where it rests: balls (and their shadows), notes,
        stars, bubbles, puffs, fireflies, balloons, z's, and the games' gear: bat and stumps, paddles and table, hoop,
        rope, frisbee, and a balloon's burst."""
        if not props:
            return
        N, p = self.N, self._p

        def full(draw):
            m = np.zeros((N, N), np.uint8)
            draw(m)
            return m
        lw = max(1, int(round(0.09 * R)))

        def label(txt, cxp, cyp, hpx, rgb, al_):  # tiny text, centred on (cxp, cyp)
            m = self._label(txt, hpx)
            hh, ww = m.shape
            x0_, y0_ = int(round(cxp - ww / 2)), int(round(cyp - hh / 2))
            if hpx >= 1.2 and 0 <= x0_ and 0 <= y0_ and x0_ + ww <= N and y0_ + hh <= N:
                big = np.zeros((N, N), np.float32)
                big[y0_:y0_ + hh, x0_:x0_ + ww] = m
                over(np.array(rgb, np.float32), big, al_)
        for q in props:
            kind, x, y = q[0], self.cx + q[1] * R, self.cy + q[2] * R
            if kind == "ball":
                r, col, al = q[3] * R, np.array(q[4], np.float32), q[5] if len(q) > 5 else 1.0
                if al <= 0.01:
                    continue
                over(col, full(lambda m: cv2.circle(m, p(x, y), int(r * 16), 255, -1, cv2.LINE_AA, 4)), al)
                over(255.0, full(lambda m: cv2.circle(m, p(x - 0.33 * r, y - 0.33 * r), int(0.33 * r * 16), 255, -1,
                                                      cv2.LINE_AA, 4)), 0.8 * al)
            elif kind == "shadow":  # on the floor under something in the air
                w, al = q[3] * R, q[4]
                over(np.array((8, 12, 24), np.float32), full(lambda m: cv2.ellipse(
                    m, p(x, y), p(w, max(1.0, w * 0.3)), 0, 0, 360, 255, -1, cv2.LINE_AA, 4)), 0.3 * al)
            elif kind == "book":  # held up in front of it, its covers to you; a page turning rises over the top
                op, flip, col, al = q[3], q[4], np.array(q[5], np.float32), q[6]
                z = (q[7] if len(q) > 7 else 1.0) * R
                if al <= 0.01:
                    continue
                W, h = 0.52 * z * (0.3 + 0.7 * op), 0.55 * z
                top = y - h

                def poly(pts, rgb, a_=1.0, closed=None):
                    pts = np.round(np.array(pts) * 16).astype(np.int32)
                    over(np.array(rgb, np.float32), full(lambda m: cv2.fillPoly(m, [pts], 255, cv2.LINE_AA, 4) if closed is None
                                                         else cv2.polylines(m, [pts], closed, 255, 1, cv2.LINE_AA, 4)), a_ * al)
                if 0 < flip < 1:  # the page turning, behind the covers: only its top shows, rising and sweeping over
                    ex_ = x - W * 0.92 * math.cos(math.pi * flip)
                    lift = 0.85 * h * math.sin(math.pi * flip)
                    page = [[x, top + 0.05 * h], [x, y - 0.1 * h], [ex_, y - 0.1 * h - lift], [ex_, top - lift]]
                    poly(page, (250, 246, 234))
                    poly(page, (190, 180, 160), 0.6, True)
                for dd in (-1, 1):  # the page block's top edge, then the covers, a little smaller toward their far edges
                    poly([[x, top - 0.07 * h], [x + dd * W * 0.95, top - 0.02 * h], [x + dd * W * 0.95, top + 0.1 * h],
                          [x, top + 0.06 * h]], (246, 240, 226))
                    poly([[x, top], [x + dd * W, top + 0.05 * h], [x + dd * W, y - 0.03 * h], [x, y]],
                         (34, 40, 64) if dd > 0 else (28, 33, 54))
                poly([[x - 0.025 * z, top], [x + 0.025 * z, top], [x + 0.025 * z, y], [x - 0.025 * z, y]], (18, 21, 36))
                if op > 0.5:  # the front (your right): ZEHEN and WORKFLOWS over a band of colour
                    k_ = _c((op - 0.5) / 0.4)
                    poly([[x + 0.1 * W, y - 0.3 * h], [x + 0.9 * W, y - 0.28 * h], [x + 0.9 * W, y - 0.2 * h],
                          [x + 0.1 * W, y - 0.22 * h]], q[5], k_)
                    label("ZEHEN", x + 0.5 * W, top + 0.36 * h, min(0.2 * h, 0.8 * W / 4.4), (94, 234, 212), k_ * al)
                    label("WORKFLOWS", x + 0.5 * W, top + 0.58 * h, min(0.1 * h, 0.8 * W / 7.6), (226, 232, 240), 0.9 * k_ * al)
                    for f_ in (0.28, 0.4, 0.52):  # the back (your left): a blurb and a barcode
                        poly([[x - 0.85 * W, top + f_ * h], [x - 0.18 * W, top + f_ * h]], (226, 232, 240), 0.35 * k_, False)
                    bx0, bx1, by0, by1 = x - 0.72 * W, x - 0.36 * W, y - 0.34 * h, y - 0.12 * h
                    poly([[bx0, by0], [bx1, by0], [bx1, by1], [bx0, by1]], (240, 244, 250), k_)
                    for f_ in (0.15, 0.32, 0.45, 0.62, 0.8):
                        xb = bx0 + (bx1 - bx0) * f_
                        poly([[xb, by0 + 0.15 * (by1 - by0)], [xb, by1 - 0.12 * (by1 - by0)]], (20, 24, 36), 0.9 * k_, False)
            elif kind == "easel":  # a little easel; the picture comes stroke by stroke: a sky, the sun, a hill, a rainbow
                prog, al = q[2], q[3]
                x = self.cx + q[1] * R
                if al <= 0.01:
                    continue
                gy, top, bot = self.cy + GROUND * R, self.cy - 0.95 * R, self.cy + 0.15 * R
                xl, xr = x - 0.55 * R, x + 0.55 * R
                wood = np.array((150, 108, 76), np.float32)
                over(wood, full(lambda m: [cv2.line(m, p(x + dx * R, bot - 0.2 * R), p(x + ex2 * R, gy), 255,
                                                    max(1, int(0.07 * R)), cv2.LINE_AA, 4)
                                           for dx, ex2 in ((-0.3, -0.5), (0.3, 0.5), (0.0, 0.05))]), al)
                over(wood, full(lambda m: cv2.rectangle(m, p(xl - 0.05 * R, top - 0.05 * R), p(xr + 0.05 * R, bot + 0.05 * R),
                                                        255, -1, cv2.LINE_AA, 4)), al)
                clip = full(lambda m: cv2.rectangle(m, p(xl, top), p(xr, bot), 255, -1, cv2.LINE_AA, 4))
                over(np.array((250, 248, 242), np.float32), clip, al)

                def paint(rgb, draw, a_=1.0):
                    over(np.array(rgb, np.float32), np.minimum(clip, full(draw)), a_ * al)
                k = _c(prog / 0.18)  # the sky, washed in from the top
                if k > 0:
                    paint(_SKY, lambda m: cv2.rectangle(m, p(xl, top), p(xr, top + (bot - top) * k), 255, -1, cv2.LINE_AA, 4), 0.42)
                k = _c((prog - 0.18) / 0.14)  # the sun, glowing
                if k > 0:
                    sx_, sy_ = xr - 0.2 * R, top + 0.22 * R
                    paint((254, 240, 138), lambda m: cv2.circle(m, p(sx_, sy_), int(0.2 * R * k * 16), 255, -1, cv2.LINE_AA, 4), 0.55)
                    paint(_SUN, lambda m: cv2.circle(m, p(sx_, sy_), int(0.13 * R * k * 16), 255, -1, cv2.LINE_AA, 4))
                for j_, rgb in enumerate(_RAINBOW):  # the rainbow, band by band (its feet behind the hill)
                    k = _c((prog - 0.46 - 0.09 * j_) / 0.09)
                    if k > 0:
                        rr = (0.47 - 0.055 * j_) * R
                        paint(rgb, lambda m: cv2.ellipse(m, p(x - 0.08 * R, bot - 0.02 * R), p(rr, rr), 0, 180, 180 + 180 * k, 255,
                                                         max(1, int(round(0.065 * R))), cv2.LINE_AA, 4))
                k = _c((prog - 0.32) / 0.14)  # the hill
                if k > 0:
                    paint(_HILL, lambda m: cv2.ellipse(m, p(x - 0.1 * R, bot + 0.08 * R), p(0.62 * R, 0.3 * R), 0, 180,
                                                       180 + 180 * k, 255, -1, cv2.LINE_AA, 4))
            elif kind == "drops":  # paint: streaks stretched along their way, and splats on the floor; one layer a colour
                layers = {}
                for dx_, dy_, vx_, vy_, r_, rgb, a_, flat in q[3]:
                    m = layers.get(rgb)
                    if m is None:
                        m = layers[rgb] = np.zeros((N, N), np.uint8)
                    X, Y, rr = self.cx + dx_ * R, self.cy + dy_ * R, max(0.7, r_ * R)
                    if flat:
                        cv2.ellipse(m, p(X, Y), p(rr * 1.5, rr * 0.5), 0, 0, 360, int(255 * a_), -1, cv2.LINE_AA, 4)
                    else:
                        cv2.ellipse(m, p(X, Y), p(rr * (1 + 0.16 * math.hypot(vx_, vy_)), rr),
                                    math.degrees(math.atan2(vy_, vx_)), 0, 360, int(255 * a_), -1, cv2.LINE_AA, 4)
                for rgb, m in layers.items():
                    over(np.array(rgb, np.float32), m, q[4])
            elif kind in ("bat", "paddle", "brush"):  # at (x, y), turned q[3] degrees from hanging straight down toward +x
                an, ln, al = math.radians(q[3]), q[4] * R, q[5] if len(q) > 5 else 1.0
                if al <= 0.01:
                    continue
                dx, dy = math.sin(an), math.cos(an)

                def bar(u0, u1, w0, w1):
                    return np.round(np.array([[x + dx * ln * u0 + dy * w0, y + dy * ln * u0 - dx * w0],
                                              [x + dx * ln * u1 + dy * w1, y + dy * ln * u1 - dx * w1],
                                              [x + dx * ln * u1 - dy * w1, y + dy * ln * u1 + dx * w1],
                                              [x + dx * ln * u0 - dy * w0, y + dy * ln * u0 + dx * w0]]) * 16).astype(np.int32)
                if kind == "brush":  # a thin handle, a ferrule, a tip loaded with paint
                    over(np.array((120, 84, 60), np.float32),
                         full(lambda m: cv2.fillPoly(m, [bar(0.0, 0.62, 0.04 * R, 0.035 * R)], 255, cv2.LINE_AA, 4)), al)
                    over(np.array((200, 205, 215), np.float32),
                         full(lambda m: cv2.fillPoly(m, [bar(0.6, 0.72, 0.045 * R, 0.045 * R)], 255, cv2.LINE_AA, 4)), al)
                    over(np.array(q[6], np.float32),
                         full(lambda m: cv2.fillPoly(m, [bar(0.7, 1.0, 0.05 * R, 0.01 * R)], 255, cv2.LINE_AA, 4)), al)
                elif kind == "bat":
                    over(np.array((120, 84, 60), np.float32),
                         full(lambda m: cv2.fillPoly(m, [bar(0.0, 0.38, 0.05 * R, 0.05 * R)], 255, cv2.LINE_AA, 4)), al)
                    over(np.array((242, 208, 152), np.float32),
                         full(lambda m: cv2.fillPoly(m, [bar(0.34, 1.0, 0.1 * R, 0.12 * R)], 255, cv2.LINE_AA, 4)), al)
                else:
                    over(np.array((120, 84, 60), np.float32),
                         full(lambda m: cv2.fillPoly(m, [bar(0.0, 0.5, 0.05 * R, 0.05 * R)], 255, cv2.LINE_AA, 4)), al)
                    over(np.array((248, 92, 112), np.float32), full(lambda m: cv2.circle(
                        m, p(x + dx * ln * 0.74, y + dy * ln * 0.74), int(ln * 0.3 * 16), 255, -1, cv2.LINE_AA, 4)), al)
            elif kind == "stumps":  # three stumps and two bails; fall 0..1 sends the bails flying, the stumps back
                fall, al = q[2], q[3]
                if al <= 0.01:
                    continue
                gy, h, w = self.cy + GROUND * R, 0.95 * R, max(1, int(round(0.075 * R)))
                x = self.cx + q[1] * R
                for i, dx0 in enumerate((-0.17, 0.0, 0.17)):
                    tilt = math.radians(-(18 + 14 * i) * fall)
                    bx0 = x + dx0 * R
                    over(np.array((245, 228, 196), np.float32), full(lambda m: cv2.line(
                        m, p(bx0, gy), p(bx0 + h * math.sin(tilt), gy - h * math.cos(tilt)), 255, w, cv2.LINE_AA, 4)), al)
                for i, (u0, u1) in enumerate(((-0.2, -0.01), (0.01, 0.2))):
                    fx, fy = -(0.9 + 0.5 * i) * fall * R, -1.1 * R * _arc(min(1.0, fall * 1.4))
                    over(np.array((245, 228, 196), np.float32), full(lambda m: cv2.line(
                        m, p(x + u0 * R + fx, gy - h - 0.06 * R + fy), p(x + u1 * R + fx, gy - h - 0.06 * R + fy - fall * 4),
                        255, w, cv2.LINE_AA, 4)), al)
            elif kind == "table":  # a little ping-pong table, its net in the middle
                xa, xb = sorted((self.cx + q[1] * R, self.cx + q[2] * R))
                ty, al = self.cy + q[3] * R, q[4]
                if al <= 0.01:
                    continue
                gy = self.cy + GROUND * R
                over(np.array((70, 76, 140), np.float32), full(lambda m: (
                    cv2.line(m, p(xa + 0.15 * (xb - xa), ty), p(xa + 0.15 * (xb - xa), gy), 255, max(1, int(0.07 * R)), cv2.LINE_AA, 4),
                    cv2.line(m, p(xb - 0.15 * (xb - xa), ty), p(xb - 0.15 * (xb - xa), gy), 255, max(1, int(0.07 * R)), cv2.LINE_AA, 4))), al)
                over(np.array((88, 98, 210), np.float32), full(lambda m: cv2.rectangle(
                    m, p(xa, ty), p(xb, ty + 0.12 * R), 255, -1, cv2.LINE_AA, 4)), al)
                over(255.0, full(lambda m: (cv2.line(m, p(xa, ty), p(xb, ty), 255, 1, cv2.LINE_AA, 4),
                                            cv2.line(m, p((xa + xb) / 2, ty), p((xa + xb) / 2, ty - 0.22 * R), 255,
                                                     max(1, int(0.06 * R)), cv2.LINE_AA, 4))), 0.9 * al)
            elif kind == "hoop":  # a backboard on its pole, an orange rim, and a net that dances after a swish
                side, wob, al = q[3], q[4], q[5]
                if al <= 0.01:
                    continue
                gy, bx_ = self.cy + GROUND * R, x - side * 0.5 * R
                over(np.array((150, 160, 185), np.float32), full(lambda m: cv2.line(
                    m, p(bx_ - side * 0.1 * R, y - 0.2 * R), p(bx_ - side * 0.1 * R, gy), 255, max(1, int(0.08 * R)),
                    cv2.LINE_AA, 4)), al)
                over(np.array((240, 244, 252), np.float32), full(lambda m: cv2.rectangle(
                    m, p(bx_ - 0.06 * R, y - 0.95 * R), p(bx_ + 0.06 * R, y + 0.25 * R), 255, -1, cv2.LINE_AA, 4)), al)
                net = [(x + (i - 2) * 0.17 * R, y + 0.05 * R, x + (i - 2) * 0.09 * R + wob * 0.12 * R * (1 - abs(i - 2) / 3),
                        y + 0.55 * R) for i in range(5)]
                over(np.array((235, 240, 250), np.float32), full(lambda m: [cv2.line(
                    m, p(x0_, y0_), p(x1_, y1_), 255, 1, cv2.LINE_AA, 4) for x0_, y0_, x1_, y1_ in net]), 0.8 * al)
                over(np.array((251, 120, 48), np.float32), full(lambda m: cv2.ellipse(
                    m, p(x, y), p(0.42 * R, 0.1 * R), 0, 0, 360, 255, max(1, int(0.08 * R)), cv2.LINE_AA, 4)), al)
            elif kind == "rope":  # sagging between two grips, a red flag tied in the middle
                x1_, y1_, sag, al = self.cx + q[3] * R, self.cy + q[4] * R, q[5] * R, q[6]
                if al <= 0.01:
                    continue
                pts = np.array([[x + (x1_ - x) * u, y + (y1_ - y) * u + 4 * sag * u * (1 - u)] for u in np.linspace(0, 1, 14)])
                over(np.array((214, 182, 132), np.float32), full(lambda m: cv2.polylines(
                    m, [np.round(pts * 16).astype(np.int32)], False, 255, max(1, int(0.1 * R)), cv2.LINE_AA, 4)), al)
                if len(q) > 7 and not q[7]:
                    continue
                fx, fy = pts[7]
                flag = np.array([[fx - 0.12 * R, fy], [fx + 0.12 * R, fy], [fx, fy + 0.32 * R]])
                over(np.array((248, 92, 112), np.float32), full(lambda m: cv2.fillPoly(
                    m, [np.round(flag * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)), al)
            elif kind == "disc":  # a frisbee, tilting as it flies
                tilt, col, al = q[3], np.array(q[4], np.float32), q[5]
                over(col, full(lambda m: cv2.ellipse(m, p(x, y), p(0.42 * R, 0.13 * R), tilt, 0, 360, 255, -1,
                                                     cv2.LINE_AA, 4)), al)
                over(255.0, full(lambda m: cv2.ellipse(m, p(x, y - 0.03 * R), p(0.3 * R, 0.06 * R), tilt, 180, 360, 255,
                                                       1, cv2.LINE_AA, 4)), 0.7 * al)
            elif kind == "burst":  # a balloon popping: a flash, a ring, and confetti flung out and falling
                sz, u, col = q[3] * R, q[4], q[5]
                if u < 0.22:
                    over(255.0, full(lambda m: cv2.circle(m, p(x, y), int(sz * (0.7 + 0.5 * u) * 16), 255, -1,
                                                          cv2.LINE_AA, 4)), 0.85 * (1 - u / 0.22))
                if u < 0.6:
                    over(np.array((255, 248, 230), np.float32), full(lambda m: cv2.circle(
                        m, p(x, y), int(sz * (0.6 + 1.3 * _eo(u / 0.6)) * 16), 255, max(1, int(0.08 * R)), cv2.LINE_AA, 4)),
                        0.9 * (1 - u / 0.6))
                for i in range(14):
                    an = 6.283 * i / 14 + 0.4 * math.sin(i * 7.3)
                    d = sz * (0.35 + (1.4 + 0.5 * math.sin(i * 3.1)) * _eo(u))
                    cx_, cy_ = x + d * math.cos(an), y + d * math.sin(an) + 1.6 * R * u * u
                    rot, pw = an + u * (9 + i % 4), 0.13 * R
                    piece = np.array([[cx_ + pw * math.cos(rot) - 0.5 * pw * math.sin(rot), cy_ + pw * math.sin(rot) + 0.5 * pw * math.cos(rot)],
                                      [cx_ - pw * math.cos(rot) - 0.5 * pw * math.sin(rot), cy_ - pw * math.sin(rot) + 0.5 * pw * math.cos(rot)],
                                      [cx_ - pw * math.cos(rot) + 0.5 * pw * math.sin(rot), cy_ - pw * math.sin(rot) - 0.5 * pw * math.cos(rot)],
                                      [cx_ + pw * math.cos(rot) + 0.5 * pw * math.sin(rot), cy_ + pw * math.sin(rot) - 0.5 * pw * math.cos(rot)]])
                    pc = col if i % 3 == 0 else BUDDY_COL[_COLS[i % 6]]
                    over(np.array(pc, np.float32), full(lambda m: cv2.fillPoly(
                        m, [np.round(piece * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)), 1 - u ** 1.5)
            elif kind == "gum":  # a bubble blown from its mouth (glossy, trembling when thin), or gum stuck over its face
                r, wob, al, splat, col = q[3] * R, q[4], q[5], q[6], np.array(q[7], np.float32)
                if r > 0.5:
                    cy_, rx, ry = y + 0.55 * r, r * (1 + wob), r * (1 - wob)
                    over(col, full(lambda m: cv2.ellipse(m, p(x, cy_), p(rx, ry), 0, 0, 360, 255, -1, cv2.LINE_AA, 4)), al)
                    over(col * 0.8, full(lambda m: cv2.ellipse(m, p(x, cy_), p(rx, ry), 0, 0, 360, 255,
                                                               max(1, int(0.12 * r)), cv2.LINE_AA, 4)), 0.5 * al)
                    over(col * 0.75, full(lambda m: cv2.ellipse(m, p(x, y), p(0.06 * R, 0.035 * R), 0, 0, 360, 255, -1,
                                                                cv2.LINE_AA, 4)), al)  # its neck, at the lips
                    over(255.0, full(lambda m: cv2.ellipse(m, p(x - 0.4 * rx, cy_ - 0.42 * ry), p(0.22 * r, 0.12 * r), -40,
                                                           0, 360, 255, -1, cv2.LINE_AA, 4)), 0.75)
                    over(255.0, full(lambda m: cv2.circle(m, p(x - 0.1 * rx, cy_ - 0.66 * ry), int(0.06 * r * 16) + 1, 255,
                                                          -1, cv2.LINE_AA, 4)), 0.55)
                if splat > 0.01:
                    z = R * splat

                    def gunk(m):
                        cv2.ellipse(m, p(x, y + 0.02 * R), p(0.34 * z, 0.17 * z), 0, 0, 360, 255, -1, cv2.LINE_AA, 4)
                        for j in range(7):  # lumpy edges, flatter above (it's stuck to its cheeks, under its eyes)
                            an, dd = j * 0.9 + 0.3, (0.24 + 0.1 * _rnd(j)) * z
                            cv2.circle(m, p(x + 1.15 * dd * math.cos(an), y + 0.02 * R + dd * math.sin(an) *
                                            (0.45 if math.sin(an) < 0 else 0.8)),
                                       int((0.06 + 0.05 * _rnd(j + 9)) * z * 16) + 1, 255, -1, cv2.LINE_AA, 4)
                        for j, sx_ in enumerate((x - 0.14 * z, x + 0.12 * z)):  # and two thin strings of it, sagging
                            ln_ = (0.2 + 0.1 * _rnd(j + 4)) * z
                            cv2.line(m, p(sx_, y + 0.1 * z), p(sx_ + 0.02 * z, y + ln_), 255, max(1, int(0.035 * R)),
                                     cv2.LINE_AA, 4)
                            cv2.circle(m, p(sx_ + 0.02 * z, y + ln_), int(0.03 * z * 16) + 1, 255, -1, cv2.LINE_AA, 4)
                    over(col, full(gunk), 0.95)
                    over(255.0, full(lambda m: cv2.ellipse(m, p(x - 0.15 * z, y - 0.04 * z), p(0.1 * z, 0.04 * z), -10,
                                                           0, 360, 255, -1, cv2.LINE_AA, 4)), 0.45 * splat)
            elif kind == "laptop":  # side on beside it, its lid turned to it: you see the lid's back, never the screen,
                # and the screen's light on its face (cyan as it works, warm as it waits, red for a bug, green when done)
                op, al, prog, ok, d, tap = q[3], q[4], q[5], q[6], q[7], q[8]
                bad, sc, spin = (list(q[9:]) + [0.0, 1.0, 0.0][len(q[9:]):])[:3]
                if al <= 0.01:
                    continue
                Rl = R * sc

                def poly(pts, rgb, a_=1.0):
                    pts = np.round(np.array(pts) * 16).astype(np.int32)
                    over(np.array(rgb, np.float32), full(lambda m: cv2.fillPoly(m, [pts], 255, cv2.LINE_AA, 4)), a_ * al)
                w, hb, th = 1.05 * Rl, 0.13 * Rl, 0.09 * Rl  # its depth, the base's height, the lid's
                hx, hy = x + 0.5 * w * d, y - hb  # the hinge, at the far end
                ang = math.radians(108) * op  # shut, the lid lies back over the base; open, it leans a little away
                ux, uy = -d * math.cos(ang), -math.sin(ang)  # up the lid
                nx, ny = -uy * d, ux * d  # across it, towards its back
                ln = 0.9 * w
                if op > 0.15:  # the screen's light, falling from the lid onto its face
                    rgb = np.array((94, 234, 212), np.float32)
                    for c_, f in ((_CLAUDE, spin), ((239, 68, 68), bad), ((74, 222, 128), ok)):
                        rgb = rgb + (np.array(c_, np.float32) - rgb) * f
                    lx_, ly_ = hx + ux * ln * 0.55, hy + uy * ln * 0.55
                    fan = [[lx_ - nx * 0.02 * Rl, ly_ - ny * 0.02 * Rl], [lx_ - d * 1.5 * Rl, ly_ - 0.55 * Rl],
                           [lx_ - d * 1.5 * Rl, ly_ + 0.45 * Rl]]
                    lit = full(lambda m: cv2.fillPoly(m, [np.round(np.array(fan) * 16).astype(np.int32)], 255,
                                                      cv2.LINE_AA, 4))
                    flick = 0.85 + 0.15 * math.sin(now * 23) * math.sin(now * 7.3)
                    over(rgb, cv2.GaussianBlur(lit.astype(np.float32) * (1 / 255), (0, 0), 0.3 * R),
                         (0.3 + 0.25 * max(bad, ok)) * op * al * flick)
                base = [[x - 0.5 * w, y], [x + 0.5 * w, y], [x + 0.5 * w, y - hb], [x - 0.5 * w, y - hb]]
                poly(base, (71, 85, 105))
                poly([[x - 0.5 * w, y - hb], [x + 0.5 * w, y - hb], [x + 0.5 * w, y - hb + 0.03 * Rl],
                      [x - 0.5 * w, y - hb + 0.03 * Rl]], (148, 163, 184), 0.8)  # the keys' edge, catching the light
                if tap > 0.05:  # the key it just hit, a glint along the top
                    kx = x - d * w * (0.4 - 0.5 * _rnd(int(now * 15)))
                    poly([[kx - 0.06 * Rl, y - hb - 0.025 * Rl], [kx + 0.06 * Rl, y - hb - 0.025 * Rl],
                          [kx + 0.06 * Rl, y - hb + 0.02 * Rl], [kx - 0.06 * Rl, y - hb + 0.02 * Rl]], (94, 234, 212), tap)
                lid = [[hx, hy], [hx + ux * ln, hy + uy * ln], [hx + ux * ln + nx * th, hy + uy * ln + ny * th],
                       [hx + nx * th, hy + ny * th]]
                poly(lid, (51, 65, 85))  # the lid: its back to you
                poly([[hx, hy], [hx + ux * ln, hy + uy * ln], [hx + ux * ln + nx * th * 0.3, hy + uy * ln + ny * th * 0.3],
                      [hx + nx * th * 0.3, hy + ny * th * 0.3]], (148, 163, 184), 0.75)  # the screen's rim, towards it
                if op > 0.5:  # a little light on its back
                    lc = (hx + ux * ln * 0.55 + nx * th, hy + uy * ln * 0.55 + ny * th)
                    over(np.array((94, 234, 212), np.float32), full(lambda m: cv2.circle(
                        m, p(*lc), max(1, int(0.04 * Rl * 16)), 255, -1, cv2.LINE_AA, 4)), 0.8 * al * op)
            elif kind == "notes":  # a clipboard side on beside it, turned to it: its back to you, a pencil at its face
                al, pop, (ph, gap), d = q[3], q[4], q[5], q[6]
                if al <= 0.01:
                    continue

                def poly(pts, rgb, a_=1.0):
                    pts = np.round(np.array(pts) * 16).astype(np.int32)
                    over(np.array(rgb, np.float32), full(lambda m: cv2.fillPoly(m, [pts], 255, cv2.LINE_AA, 4)), a_ * al)
                lean = math.radians(12)  # leaning back a little, away from it
                ux, uy, fx, fy = d * math.sin(lean), -math.cos(lean), -d * math.cos(lean), -math.sin(lean)
                bh, th = 1.05 * R, 0.14 * R
                on = lambda h, o: [x + ux * h + fx * o, y + uy * h + fy * o]  # h up the board, o off its face
                poly([on(0, -th), on(bh, -th), on(bh, 0), on(0, 0)], (146, 98, 60))  # the board's back
                poly([on(0.05 * R, 0), on(bh - 0.1 * R, 0), on(bh - 0.1 * R, 0.025 * R), on(0.05 * R, 0.025 * R)],
                     (248, 246, 238))  # the paper's edge, towards it
                poly([on(bh - 0.16 * R, -0.01 * R), on(bh + 0.04 * R, -0.01 * R), on(bh + 0.04 * R, 0.07 * R),
                      on(bh - 0.16 * R, 0.07 * R)], (148, 163, 184))  # the clip
                if pop > 0.01:  # ticked: a little green tick pops up over the board
                    cx_, cy_ = on(bh + (0.25 + 0.2 * pop) * R, 0.0)
                    tk = np.round(np.array([[cx_ - 0.1 * R, cy_], [cx_ - 0.03 * R, cy_ + 0.08 * R],
                                            [cx_ + 0.11 * R, cy_ - 0.1 * R]]) * 16).astype(np.int32)
                    over(np.array((74, 222, 128), np.float32), full(lambda m: cv2.polylines(
                        m, [tk], False, 255, max(1, int(0.055 * R)), cv2.LINE_AA, 4)), pop * al)
                tx_, ty_ = on(ph * R, (gap + 0.03) * R)  # the pencil: its tip on the paper, leaning back towards it
                vx, vy = -d * 0.36, -0.933
                nx_, ny_ = -vy, vx
                ln_, hw = 0.55 * R, 0.045 * R
                pt = lambda a_, o_: [tx_ + vx * a_ + nx_ * o_, ty_ + vy * a_ + ny_ * o_]
                poly([pt(0.0, 0.0), pt(0.12 * R, hw), pt(0.12 * R, -hw)], (51, 41, 30))  # its point
                poly([pt(0.12 * R, hw), pt(ln_ - 0.1 * R, hw), pt(ln_ - 0.1 * R, -hw), pt(0.12 * R, -hw)], (250, 204, 21))
                poly([pt(ln_ - 0.1 * R, hw), pt(ln_, hw), pt(ln_, -hw), pt(ln_ - 0.1 * R, -hw)], (244, 114, 182))
            elif kind == "plant":  # a seedling in a clay pot: the stem grows and sways, leaves unfold, a bud, a flower
                grow, bloom, al, col, sway = q[3], q[4], q[5], np.array(q[6], np.float32), q[7]
                if al <= 0.01:
                    continue
                pw, ph = 0.3 * R, 0.4 * R
                soil, h = y - ph, 1.15 * R * grow
                over(np.array((194, 104, 72), np.float32), full(lambda m: cv2.fillPoly(m, [np.round(np.array(
                    [[x - pw, soil], [x + pw, soil], [x + 0.75 * pw, y], [x - 0.75 * pw, y]]) * 16).astype(np.int32)],
                    255, cv2.LINE_AA, 4)), al)
                over(np.array((150, 74, 50), np.float32), full(lambda m: cv2.fillPoly(m, [np.round(np.array(
                    [[x + 0.35 * pw, soil], [x + pw, soil], [x + 0.75 * pw, y], [x + 0.3 * pw, y]]) * 16).astype(np.int32)],
                    255, cv2.LINE_AA, 4)), 0.5 * al)  # its shaded side
                over(np.array((214, 128, 92), np.float32), full(lambda m: cv2.rectangle(
                    m, p(x - 1.12 * pw, soil - 0.02 * R), p(x + 1.12 * pw, soil + 0.08 * R), 255, -1, cv2.LINE_AA, 4)), al)
                over(np.array((68, 46, 36), np.float32), full(lambda m: cv2.ellipse(
                    m, p(x, soil - 0.02 * R), p(pw, 0.05 * R), 0, 180, 360, 255, -1, cv2.LINE_AA, 4)), al)
                if grow > 0.01:
                    tx_ = x + sway * R * grow
                    stem = np.array([[x + (tx_ - x) * f * f, soil - 0.03 * R - h * f] for f in np.linspace(0, 1, 12)])
                    over(np.array((74, 170, 90), np.float32), full(lambda m: cv2.polylines(
                        m, [np.round(stem * 16).astype(np.int32)], False, 255, max(1, int(0.07 * R)), cv2.LINE_AA, 4)), al)
                    leaves = []
                    for f, side in ((0.3, -1), (0.55, 1), (0.78, -1)):  # each unfolds as the stem grows past it
                        unf = _c((grow - f - 0.05) / 0.2)
                        if unf > 0:
                            ax_, ay_ = x + (tx_ - x) * (f / grow) ** 2, soil - 0.03 * R - 1.15 * R * f
                            leaves.append((ax_ + side * 0.13 * R * unf, ay_ - 0.03 * R, 0.15 * R * unf, 0.065 * R * unf,
                                           -25 * side))
                    if bloom <= 0:  # the growing tip: a pair of tiny leaves
                        leaves += [(tx_ + sd * 0.07 * R, soil - 0.03 * R - h, 0.08 * R, 0.04 * R, -35 * sd) for sd in (-1, 1)]
                    over(np.array((74, 222, 128), np.float32), full(lambda m: [cv2.ellipse(
                        m, p(lx_, ly_), p(a_, b_), an_, 0, 360, 255, -1, cv2.LINE_AA, 4) for lx_, ly_, a_, b_, an_ in leaves]), al)
                    fx, fy = tx_, soil - 0.03 * R - h
                    if 0 < bloom < 0.4:  # a bud, swelling and blushing
                        k_ = bloom / 0.4
                        over(np.array((74, 170, 90), np.float32) * (1 - k_) + col * k_, full(lambda m: cv2.ellipse(
                            m, p(fx, fy - 0.05 * R), p((0.06 + 0.05 * k_) * R, (0.08 + 0.06 * k_) * R), 0, 0, 360, 255, -1,
                            cv2.LINE_AA, 4)), al)
                    elif bloom >= 0.4:  # the flower opens
                        o_ = (bloom - 0.4) / 0.6
                        over(col, full(lambda m: [cv2.ellipse(
                            m, p(fx + 0.125 * R * o_ * math.cos(a_), fy + 0.125 * R * o_ * math.sin(a_)),
                            p(0.115 * R * o_ + 0.5, 0.075 * R * o_ + 0.5), math.degrees(a_), 0, 360, 255, -1, cv2.LINE_AA, 4)
                            for a_ in (math.radians(18 + 72 * k_) for k_ in range(5))]), al)
                        over(np.array((250, 204, 21), np.float32), full(lambda m: cv2.circle(
                            m, p(fx, fy), int(0.065 * R * 16) + 1, 255, -1, cv2.LINE_AA, 4)), al)
            elif kind == "flower":  # held out: a green stem, five petals round a gold centre
                z, col, al, an = q[3] * R, np.array(q[4], np.float32), q[5], math.radians(q[6])
                if al <= 0.01:
                    continue
                ex_, ey_ = x - math.sin(an) * 2.2 * z, y + math.cos(an) * 2.2 * z
                over(np.array((74, 222, 128), np.float32), full(lambda m: (
                    cv2.line(m, p(x, y), p(ex_, ey_), 255, max(1, int(round(0.2 * z))), cv2.LINE_AA, 4),
                    cv2.ellipse(m, p((x + ex_) / 2 + 0.3 * z, (y + ey_) / 2), p(0.32 * z, 0.14 * z), -30, 0, 360, 255, -1,
                                cv2.LINE_AA, 4))), al)
                over(col, full(lambda m: [cv2.circle(m, p(x + 0.55 * z * math.cos(a_), y + 0.55 * z * math.sin(a_)),
                                                     int(0.4 * z * 16), 255, -1, cv2.LINE_AA, 4)
                                          for a_ in (an + k_ * 1.2566 for k_ in range(5))]), al)
                over(np.array((250, 204, 21), np.float32), full(lambda m: cv2.circle(
                    m, p(x, y), int(0.3 * z * 16), 255, -1, cv2.LINE_AA, 4)), al)
            elif kind == "goal":  # a football goal side on: the post, the bar running back, the net (it bulges)
                sd, bulge, al = q[2], q[3], q[4]
                if al <= 0.01:
                    continue
                top, gy = self.cy - 1.6 * R, self.cy + GROUND * R
                xb, xf = x + sd * 1.0 * R, x + sd * (1.25 + 0.35 * bulge) * R
                lw2 = max(2, int(round(0.1 * R)))

                def mesh(m):
                    for k_ in range(1, 7):
                        u_ = k_ / 7
                        cv2.line(m, p(x + (xb - x) * u_, top), p(x + (xf - x) * u_, gy), 255, 1, cv2.LINE_AA, 4)
                    for k_ in range(1, 6):
                        v_ = k_ / 6
                        yy = top + (gy - top) * v_
                        cv2.line(m, p(x, yy), p(xb + (xf - xb) * v_ + sd * 0.2 * R * bulge * math.sin(math.pi * v_), yy),
                                 255, 1, cv2.LINE_AA, 4)
                over(np.array((226, 232, 240), np.float32), full(mesh), 0.4 * al)
                over(np.array((248, 250, 252), np.float32), full(lambda m: (
                    cv2.line(m, p(x, gy), p(x, top), 255, lw2, cv2.LINE_AA, 4),
                    cv2.line(m, p(x, top), p(xb, top), 255, lw2, cv2.LINE_AA, 4),
                    cv2.line(m, p(xb, top), p(xf, gy), 255, max(1, lw2 // 2), cv2.LINE_AA, 4))), al)
            elif kind == "note":
                z, col, al = q[3] * R * 1.35, np.array(q[4], np.float32), q[5]

                def note(m):
                    cv2.ellipse(m, p(x, y), p(z * 0.42, z * 0.3), -25, 0, 360, 255, -1, cv2.LINE_AA, 4)
                    cv2.line(m, p(x + z * 0.36, y - z * 0.08), p(x + z * 0.36, y - z * 1.25), 255, lw, cv2.LINE_AA, 4)
                    cv2.line(m, p(x + z * 0.36, y - z * 1.25), p(x + z * 0.85, y - z * 0.9), 255, lw, cv2.LINE_AA, 4)
                if al > 0.01:
                    over(col, full(note), al)
            elif kind == "star":
                z, col, al = q[3] * R, np.array(q[4], np.float32), q[5]
                if z < 0.5 or al <= 0.01:
                    continue
                pts = np.array([[0, -1], [.3, -.3], [1, 0], [.3, .3], [0, 1], [-.3, .3], [-1, 0], [-.3, -.3]]) * z + (x, y)
                over(col, full(lambda m: cv2.fillPoly(m, [np.round(pts * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)), al)
            elif kind == "bubble":
                r, al = q[3] * R, q[4]
                if r < 0.5:
                    continue
                over(np.array((186, 245, 255), np.float32),
                     full(lambda m: cv2.circle(m, p(x, y), int(r * 16), 255, -1, cv2.LINE_AA, 4)), 0.16 * al)
                over(np.array((210, 250, 255), np.float32),
                     full(lambda m: cv2.circle(m, p(x, y), int(r * 16), 255, max(1, int(0.06 * R)), cv2.LINE_AA, 4)), 0.8 * al)
                over(255.0, full(lambda m: cv2.ellipse(m, p(x, y), p(r * 0.62, r * 0.62), 0, 200, 250, 255,
                                                       max(1, int(0.07 * R)), cv2.LINE_AA, 4)), 0.9 * al)
            elif kind == "puff":
                r, al = q[3] * R, q[4]
                m = full(lambda m: [cv2.circle(m, p(x + dx * r, y + dy * r), int(r * 0.7 * 16), 255, -1, cv2.LINE_AA, 4)
                                    for dx, dy in ((-0.5, 0.1), (0.4, 0.15), (0, -0.35))])
                over(np.array(q[5] if len(q) > 5 else (235, 248, 255), np.float32),
                     cv2.GaussianBlur(m.astype(np.float32) * (1 / 255), (0, 0), 0.12 * R + 0.5), 0.75 * al)
            elif kind == "glow":  # a firefly: a bright dot in a soft pulsing halo
                r, col = q[3] * R * 1.3, np.array(q[4], np.float32)
                m = full(lambda m: cv2.circle(m, p(x, y), int(r * 2.6 * 16), 255, -1, cv2.LINE_AA, 4))
                over(col, cv2.GaussianBlur(m.astype(np.float32) * (1 / 255), (0, 0), r * 1.2 + 0.5),
                     0.55 * (0.7 + 0.3 * math.sin(now * 9)))
                over(np.array((255, 252, 220), np.float32),
                     full(lambda m: cv2.circle(m, p(x, y), int(r * 16), 255, -1, cv2.LINE_AA, 4)))
            elif kind == "balloon":
                r, col, sq = q[3] * R, np.array(q[4], np.float32), q[7] if len(q) > 7 else 0.0
                if q[5] is not None:
                    ex, ey = self.cx + q[5] * R, self.cy + q[6] * R
                    string = np.array([[x, y + r * 1.15], [(x + ex) / 2 + 0.15 * R * math.sin(now * 3), (y + r + ey) / 2],
                                       [ex, ey]])
                    over(np.array((230, 236, 245), np.float32), full(lambda m: cv2.polylines(
                        m, [np.round(string * 16).astype(np.int32)], False, 255, 1, cv2.LINE_AA, 4)), 0.8)
                rx, ry = r * 0.86 * (1 + sq), r * (1 - sq)
                knot = np.array([[x, y + ry * 0.95], [x - r * 0.14, y + ry * 1.15], [x + r * 0.14, y + ry * 1.15]])
                over(col, full(lambda m: (cv2.ellipse(m, p(x, y), p(rx, ry), 0, 0, 360, 255, -1, cv2.LINE_AA, 4),
                                          cv2.fillPoly(m, [np.round(knot * 16).astype(np.int32)], 255, cv2.LINE_AA, 4))))
                over(255.0, full(lambda m: cv2.ellipse(m, p(x - rx * 0.37, y - ry * 0.38), p(r * 0.17, r * 0.27), -30, 0,
                                                       360, 255, -1, cv2.LINE_AA, 4)), 0.55)
            elif kind == "z":
                zs, al = q[3] * R, q[4]
                zp = np.array([[x - zs, y - zs], [x + zs, y - zs], [x - zs, y + zs], [x + zs, y + zs]])
                over(np.array((165, 243, 252), np.float32), full(lambda m: cv2.polylines(
                    m, [np.round(zp * 16).astype(np.int32)], False, 255, max(1, int(0.08 * R)), cv2.LINE_AA, 4)), al)

    def _props(self, a, over, bx, by, R, now):
        """Signs of what she's doing: a doze's z's, the motes of listening, the sparkles of joy."""
        kind, t, calm, s, N, p = a["kind"], a["t"], a["calm"], self.s, self.N, self._p

        def full(draw):
            m = np.zeros((N, N), np.uint8)
            draw(m)
            return m
        if kind == "paused":
            for k in range(2):  # z's drifting up and fading
                f = 0.3 + 0.4 * k if calm else (now * 0.35 + k * 0.5) % 1
                zs, zx, zy = R * (0.16 + 0.14 * f), bx + R * (0.8 + 0.6 * f), by - R * (0.75 + 1.1 * f)
                zp = np.array([[zx - zs, zy - zs], [zx + zs, zy - zs], [zx - zs, zy + zs], [zx + zs, zy + zs]])
                over(np.array((165, 243, 252), np.float32), full(lambda m: cv2.polylines(
                    m, [np.round(zp * 16).astype(np.int32)], False, 255, max(1, int(0.08 * R)), cv2.LINE_AA, 4)),
                     1 - abs(f - 0.5) * 1.4)
        elif kind == "listening" and not calm:  # your voice, as motes of light drifting into it: more, brighter, faster
            lv = min(1.0, a["level"] * 2.2)  # the louder you speak
            m = np.zeros((N, N), np.uint8)
            for i in range(7):
                f = (now * (0.55 + 0.9 * lv) + i / 7) % 1
                an = i * 0.898 + 1.3 * f
                d = R * (2.3 - 1.25 * f)
                cv2.circle(m, p(bx + d * math.cos(an), by + 0.8 * d * math.sin(an)), int(R * (0.07 + 0.05 * lv) * (1 - 0.4 * f) * 16),
                           int(255 * math.sin(math.pi * f) * (0.35 + 0.65 * lv)), -1, cv2.LINE_AA, 4)
            over(np.array((125, 230, 252), np.float32), m)
        elif kind == "joy" and not calm:
            for i in range(5):  # a burst of little sparkles, out and gone
                f = min(1.0, t * 1.4)
                an = -math.pi / 2 + (i - 2) * 0.55
                d = R * (1.2 + 0.6 * f)
                qx, qy, z = bx + d * math.cos(an), by + d * math.sin(an), R * 0.16 * (1 - f) + 1
                star = np.array([[qx, qy - z], [qx + z * .3, qy - z * .3], [qx + z, qy], [qx + z * .3, qy + z * .3],
                                 [qx, qy + z], [qx - z * .3, qy + z * .3], [qx - z, qy], [qx - z * .3, qy - z * .3]])
                over(np.array(((94, 234, 212), (196, 181, 253), (249, 168, 212))[i % 3], np.float32),
                     full(lambda m: cv2.fillPoly(m, [np.round(star * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)), 1 - f)


class HUD:
    def __init__(self, root, tracker, cfg):
        self.root, self.t, self.cfg = root, tracker, cfg
        self.s = root.winfo_fpixels("1i") / 96  # Windows display scaling (125% -> 1.25)
        self.W, self.H = root.winfo_screenwidth(), root.winfo_screenheight()
        self.tut = None if cfg.get("tutorial_done") else 0
        self.great_until = self.step_start = 0.0
        self.open, self.left_at = False, None  # side panel: pill or full
        self.tab = "home"  # home | ai | settings | workflows
        self._mics, self._wfs_cache, self._wfs_at = None, [], 0.0
        self._ai_cache, self._ai_at = {}, -9.0  # AI APPS tab: which apps are open / installed, refreshed every 1.5 s
        self._web_cache, self._web_at = {}, -9.0  # ... and ChatGPT/Gemini in her browser, every 3 s (off the UI thread)
        self._web_signing = False  # her sign-in window is open
        self._ease, self._easing, self.panel_xy = {}, False, (0, 0)  # gliding knobs; where the panel is
        self._sig, self._built_at, self._hots, self._live_parts = None, 0.0, [], []  # the panel's still layer (draw_panel)
        self._live_full = self._dirty = self._content_moving = self._moving = False
        self.steps_box = None  # where the task list is drawn, if it is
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
        self.pc = ThemedCanvas(self.panel, bg=KEY, highlightthickness=0)
        self.pc.pack(fill="both", expand=True)
        self.pc.bind("<Button-1>", self._on_panel_click)
        self.pc.bind("<B1-Motion>", self._on_panel_drag)
        self.pc.bind("<ButtonRelease-1>", self._on_panel_release)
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
            ("set_voice_test", lambda: self.t.voice and self.t.voice.say(f"Hi, I'm {HER_NAME}. Ready when you are.")),
            ("set_speed", self._cycle_speed),
            ("set_mic", self._cycle_mic),
            ("set_enroll", self._retrain_wake),
            ("set_wake", self.open_wake_dialog),
            ("set_screen", self._toggle_screen),
            ("set_followup", self._toggle_followup),
            ("tab_ai", lambda: self.set_tab("ai")),
            ("set_talkover", lambda: self._set_cfg("talk_over", not self.cfg.get("talk_over", False))),
            *[(f"set_speed_{i}", lambda v=v: self._set_cfg("voice_speed", v)) for i, v in enumerate(SPEED_PRESETS)],
            *[(f"set_speak_{i}", lambda m=m: self._set_cfg("speak_back", m)) for i, (m, _) in enumerate(SPEAK_MODES)],
            *[(f"ai_brain_{i}", lambda m=m: self._set_cfg("ai_brain", m)) for i, (m, _) in enumerate(BRAIN_MODES)],
            *[(f"ai_model_{i}", lambda m=m: self._set_cfg("ai_model", m)) for i, (m, _) in enumerate(MODEL_MODES)],
            ("ai_stop", self._stop_ai),
            ("ai_sync_all", lambda: self._sync_ai()),
            ("ai_reply", lambda: self._set_cfg("ai_reply", "handoff" if self.cfg.get("ai_reply", "speak") == "speak" else "speak")),
            ("ai_model", self._cycle_model),
            ("ai_chat", lambda: self._set_cfg("ai_chat", "new" if self.cfg.get("ai_chat", "continue") == "continue" else "continue")),
        ]
        for k, a in AI_APPS.items():
            bindings += [(f"ai_sync_{k}", lambda k=k: self._sync_ai(k)),
                         (f"ai_open_{k}", lambda k=k: self._open_ai(k)),
                         (f"ai_get_{k}", lambda a=a: webbrowser.open(a["get"]))]
        bindings.append(("web_connect", self._connect_web))
        bindings += [("brain_scan", lambda: self._scan_models(force=True)), ("brain_prev", lambda: self._brain_page(-1)),
                     ("brain_next", lambda: self._brain_page(1)),
                     *[(f"brain_conn_{i}", lambda i=i: self._brain_conn_pick(i)) for i in range(4)],
                     *[(f"brain_model_{i}", lambda i=i: self._pick_brain_model(i)) for i in range(6)]]
        bindings.append(("web_done", self._done_web))
        for k in WEB_AI:
            bindings.append((f"web_open_{k}", lambda k=k: self._open_web(k)))
        for rid, _ in AI_ROUTES:
            bindings.append((f"ai_route_{rid}", lambda r=rid: self._pick_route(r)))
        for idx in range(7):
            bindings.append((f"wf_run_{idx}", lambda i=idx: self._run_wf_idx(i)))
            bindings.append((f"wf_del_{idx}", lambda i=idx: self._del_wf_idx(i)))
        for tag, fn in bindings:
            self.pc.tag_bind(tag, "<Button-1>", lambda e, fn=fn: time.monotonic() - getattr(self, "_opened_at", 0.0) > 0.4
                             and (fn(), setattr(self, "_dirty", True)))  # redrawn at once; not while it blooms open
        click_through(self.panel, clicks=True)
        self.frosted = False  # solid midnight panel; the corners outside its rounded shape are truly see-through
        self.panel.attributes("-transparentcolor", KEY)  # undrawn pixels pass through: no square box round the pill
        self.aura_boot_until = time.monotonic() + 4.5
        self.aura_preview_until = 0.0
        self.aura = EdgeAura(root, self.W, self.H)
        self.buddy_art = BuddyArt(self.s)
        self.sprite = Sprite(root, self.buddy_art.N, self.buddy_art.N)  # the buddy, in true light
        self.show_ev = None  # set by a second start of ZEHEN: open the panel
        self._gc_at, self._gc_n = 0.0, 0
        if sys.platform == "win32":
            k32.CreateEventW.restype = ctypes.c_void_p
            self.show_ev = k32.CreateEventW(None, False, False, SHOW_EVENT)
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
        self._tap_at = (time.monotonic(), e.x_root, e.y_root)

    def drop(self, e):
        """Let go: it stays right there, also after a restart. Dropped next to the pill, it docks there again."""
        if self.held is None:
            return
        self.held = None
        t0, x0, y0 = getattr(self, "_tap_at", (-9.0, 0, 0))
        if time.monotonic() - t0 < 0.35 and abs(e.x_root - x0) + abs(e.y_root - y0) < 6:  # a tap, not a carry
            return self.buddy_tap(time.monotonic())
        hx, hy = AGENT["home"]
        docked = rest_spot([hx, hy], self.dock, self.W, self.H, 15 * self.s) == self.dock
        self.cfg["buddy_at"] = None if docked else [int(hx), int(hy)]
        save_config(self.cfg)

    def toggle_pause(self):
        self.t.paused = not self.t.paused

    def toggle_open(self):
        self.open = not self.open
        self._just_toggled = time.monotonic()

    def open_panel(self):
        """The gear on the pill: the panel blooms open out of it."""
        self.open, self.left_at, self._opened_at = True, None, time.monotonic()

    def _on_panel_click(self, e):
        """Pressed on the pill (not its gear): a drag moves it. Only the gear opens it."""
        if time.monotonic() - getattr(self, "_just_toggled", 0.0) < 0.25:
            return
        on_gear = math.hypot(e.x - ((self.cw or 0) - self.px(20)), e.y - (self.ch or 0) / 2) <= self.px(14)
        if not self.open and not on_gear and self.tut is None and not self.t.state.mode:
            x0, y0 = self.panel_xy
            self._press = (e.x_root, e.y_root, x0, y0, False)

    def _on_panel_drag(self, e):
        p = getattr(self, "_press", None)
        if not p:
            return
        dx, dy = e.x_root - p[0], e.y_root - p[1]
        if p[4] or math.hypot(dx, dy) > 5 * self.s:
            self._press = (*p[:4], True)
            self.cfg["pill_at"] = [p[2] + dx, p[3] + dy]  # drawn there from the next frame on

    def _on_panel_release(self, e):
        p, self._press = getattr(self, "_press", None), None
        if not p:
            return
        if p[4]:
            save_config(self.cfg)  # stays where you put it, also after a restart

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

    def _retrain_wake(self, phrase=None):
        """Record the wake phrase again, or teach a new one (it takes over only once three samples are in)."""
        if self.t.voice:
            self.t.voice.enroll(phrase, timeout=90)
            self.t.voice.say(f"Say {self.t.voice.enroll_name()}, three times, with a short pause between each.")

    def open_wake_dialog(self):
        """Settings > Wake word > CHANGE: type any phrase, ZEHEN checks it can work, then you say it three times."""
        if getattr(self, "wakewin", None) is not None and self.wakewin.winfo_exists():
            return self.wakewin.lift()
        if not self.t.voice:
            return self.t._say("The microphone is off, so there is no wake word to change.")
        win = self.wakewin = tk.Toplevel(self.root)
        win.title("ZEHEN: wake word")
        win.configure(bg=BG, padx=22, pady=18)
        win.attributes("-topmost", True)
        win.resizable(False, False)
        lab = lambda text, **kw: tk.Label(win, text=text, bg=BG, fg=kw.pop("fg", SUB), font=("Segoe UI", 10), anchor="w",
                                          justify="left", wraplength=420, **kw)
        lab("What should wake her? Type it the way you'll say it.", fg=TEXT).grid(row=0, column=0, columnspan=2, sticky="w")
        lab("Best: two or three syllables you don't say often, like Hey Jarvis, Okay Nova or Hey Friday.").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(0, 10))
        phrase = tk.StringVar(value=wake_phrase(self.cfg))
        box = tk.Entry(win, textvariable=phrase, width=34, bg=TILE, fg=TEXT, insertbackground=CYAN, relief="flat",
                       font=("Segoe UI", 12), highlightthickness=1, highlightbackground=DIM, highlightcolor=CYAN)
        box.grid(row=2, column=0, columnspan=2, sticky="we", ipady=6)
        box.select_range(0, "end")
        box.focus_set()
        status = lab("Next, she asks you to say it three times. It switches over once all three are in.")
        status.grid(row=3, column=0, columnspan=2, sticky="w", pady=(10, 10))
        btn = lambda text, cmd, **kw: tk.Button(win, text=text, command=cmd, bg=CHIP, fg=kw.pop("fg", CYAN), relief="flat",
                                                activebackground=DARK, activeforeground=CYAN, padx=12, pady=4,
                                                font=("Segoe UI", 10, "bold"), cursor="hand2", **kw)

        def teach(p=None):
            p = " ".join((p or phrase.get()).split())
            why = check_wake_phrase(p)
            if why:
                return status.config(text=why, fg=AMBER)
            win.destroy()
            self._retrain_wake(p)
        btn("Teach her", teach).grid(row=4, column=0, sticky="w")
        btn(f"Back to {DEFAULT_WAKE}", lambda: teach(DEFAULT_WAKE), fg=SUB).grid(row=4, column=1, sticky="e")
        box.bind("<Return>", lambda e: teach())
        win.bind("<Escape>", lambda e: win.destroy())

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
            text = say_wake(TUTORIAL_SPEECH[self.tut] if self.tut < len(TUTORIAL) else TUTORIAL_END, self.cfg)
            v.say((random.choice(PRAISE) + " " if self.praise else "") + text)
            self.praise = False
            if self.tut < len(TUTORIAL) and TUTORIAL[self.tut][0] == "enroll":
                v.enroll()  # listens as soon as she has finished speaking

    def skip_tutorial(self):
        self.tut, self.great_until = len(TUTORIAL), 0.0

    def quit(self):
        """Close her: the windows go, the AI apps she made see-through come back, a settings save in progress
        finishes, and the process ends. Tk is not asked to tear down every widget one by one first: every crash on
        closing ("alloc: invalid block", 5 of 5) was Tcl's allocator tripping during that teardown after long use."""
        self.t.running = False
        if getattr(self, "aura", None):
            self.aura.close()
        if getattr(self, "sprite", None):
            self.sprite.close()
        for sp, _ in getattr(self, "_far", []):
            sp.close()
        if sys.platform == "win32":
            ctypes.windll.winmm.timeEndPeriod(1)
        with contextlib.suppress(Exception):
            self.root.withdraw()
            self.panel.withdraw()
            self.root.update_idletasks()
        for h in list(GHOST):  # the AI apps she made see-through are restored (what her atexit hook does)
            with contextlib.suppress(Exception):
                ghost(h, False)
        for f in (sys.stdout, sys.stderr):
            with contextlib.suppress(Exception):
                f.flush()
        with _cfg_lock:  # never half way through saving your settings
            os._exit(0)

    def animating(self, now, s):
        """True while something on screen is moving: the buddy flying or coming home, a ripple, the voice wave or
        mouth, a download bar. Then the HUD draws at 60 fps; otherwise 30 is plenty and saves battery."""
        a = AGENT
        glow_live = bool(self.aura and self.cfg.get("edge_glow", True) and (
            self.aura.intensity > 0.006 or now < self.aura_boot_until or now < self.aura_preview_until))
        return (self.held is not None or (a["x"] is not None and now - a["seen"] < ACTIVE_S + HOME_S)
                or self.voice_mode(now) in ("listening", "speaking", "working")
                or glow_live or self._easing
                or self.cw is None)

    # --- frame loop ---
    def tick(self):
        if self.t.error:
            messagebox.showerror("ZEHEN", self.t.error)
            return self.quit()
        now, s = time.monotonic(), self.t.state
        if now - self._gc_at > 1.0:  # the only place Python collects garbage (see main)
            self._gc_n += 1
            gc.collect(2 if self._gc_n % 120 == 0 else 1 if self._gc_n % 10 == 0 else 0)
            self._gc_at = now
        if self.show_ev and k32.WaitForSingleObject(ctypes.c_void_p(self.show_ev), 0) == 0:
            self.open_panel()  # you started her again: here she is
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
        self._easing = False  # set again by anything still gliding this frame
        self.draw_overlay(s, now)
        self.draw_panel(s, now)
        if getattr(self, "aura", None):
            v, vmode = self.t.voice, self.voice_mode(now)
            glow_on = self.cfg.get("edge_glow", True)
            if not glow_on:
                amode, aactive, aenergy = "working", False, 0.0
            elif now < self.aura_boot_until or now < self.aura_preview_until:
                amode, aactive, aenergy = "boot", True, 0.65
            elif getattr(self.t, "painting", False):  # off the page while she paints (it would read as a spill)
                amode, aactive, aenergy = "working", False, 0.0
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
            c.create_text(W / 2 + 2, px(96) + 2, text=s.flash, fill=DARK, font=self.font(28, True))
            c.create_text(W / 2, px(96), text=s.flash, fill=CYAN, font=self.font(28, True))
        self.draw_agent(c, now)
        v, y = self.t.voice, (self.panel_xy[1] - px(150) if getattr(self, "cap_low", False) else self.pill_bottom + px(12))
        you = (v.partial or (v.heard if now - v.heard_at < 8 else "")) if v else ""
        if you:  # what you said, small and quiet, as you say it
            for dx, dy, fg in ((1, 1, "#02060a"), (0, 0, SUB)):
                c.create_text(getattr(self, "cap_x", W - px(16)) - px(2) + dx, y + dy, text="\u201c" + you + "\u201d", anchor="ne", justify="right",
                              fill=fg, font=("Segoe UI", -px(11), "italic"), width=px(300))
            y += px(20) * (1 + len(you) // 48)
        self.steps_box = None
        y = self.draw_steps(c, y, now)
        age = now - self.t.reply_at
        if self.t.reply and age < 7 and self.voice_mode(now) != "working":  # what she said: small, below the pill
            col = TEXT if age < 5.5 else SUB if age < 6.3 else DIM  # fades out
            for dx, dy, fg in ((1, 1, "#02060a"), (0, 0, col)):
                c.create_text(W - px(18) + dx, y + dy, text=self.t.reply, anchor="ne",
                              justify="right", fill=fg, font=self.font(13), width=px(300))

    def draw_steps(self, c, y, now):
        """The task list under the pill for anything with two or more steps: a spinner on the step she's doing,
        a tick when it worked, a cross when it didn't. It stays 4 s after the last step, then goes."""
        st, px = self.t.steps, self.px
        running = any(x["state"] in ("todo", "doing") for x in st)
        if len(st) < 2 or not (running or now - self.t.steps_at < 4.0):
            return y
        x1 = getattr(self, "cap_x", self.W - px(16))
        x0, n, rh = x1 - px(270), px(9), px(24)
        h = px(30) + len(st[:6]) * rh + px(8)
        c.create_polygon(round_pts(x0, y, x1, y + h, px(12)), fill=PAPER, outline=LINE_L)  # the panel's own card
        c.create_line(x0 + px(14), y + 1, x0 + px(44), y + 1, fill=L_CYAN, width=px(2), capstyle="round")
        done = sum(x["state"] == "done" for x in st)
        c.create_text(x0 + px(14), y + px(15), text="TASK", anchor="w", fill=L_CYAN, font=self.mono(8, True))
        c.create_text(x1 - px(12), y + px(15), text=f"{done}/{len(st)} DONE", anchor="e",
                      fill="#4ade80" if done == len(st) else SLATE, font=self.mono(8, True))
        bar0, bar1 = x0 + px(56), x1 - px(84)  # progress, easing toward the share of steps done
        fill = self.ease("steps_bar", (bar1 - bar0) * done / len(st))
        c.create_line(bar0, y + px(15), bar1, y + px(15), fill=LINE_L, width=px(3))
        if fill > 1:
            c.create_line(bar0, y + px(15), bar0 + fill, y + px(15), fill="#4ade80", width=px(3))
        for i, x in enumerate(st[:6]):
            cy, cx, r = y + px(30) + i * rh + rh / 2, x0 + px(22), px(6)
            stt = x["state"]
            if stt == "doing":  # a turning arc: she's on it
                ang = 0 if reduce_motion() else (now * 420) % 360
                c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=LINE_L, width=px(2))
                c.create_arc(cx - r, cy - r, cx + r, cy + r, start=-ang, extent=110, style="arc", outline="#fbbf24",
                             width=px(2))
            elif stt == "done":
                c.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#1f3b33", outline="#4ade80")
                c.create_line(cx - r * 0.45, cy, cx - r * 0.1, cy + r * 0.38, cx + r * 0.5, cy - r * 0.4,
                              fill="#4ade80", width=px(2))
            elif stt == "fail":
                c.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#3b2230", outline="#fb7185")
                c.create_line(cx - r * 0.4, cy - r * 0.4, cx + r * 0.4, cy + r * 0.4, fill="#fb7185", width=px(2))
                c.create_line(cx - r * 0.4, cy + r * 0.4, cx + r * 0.4, cy - r * 0.4, fill="#fb7185", width=px(2))
            else:
                c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=LINE_L, width=px(1.5))
            if i < len(st[:6]) - 1:  # the thread between steps
                c.create_line(cx, cy + r + px(2), cx, cy + rh - r - px(2), fill="#4ade80" if stt == "done" else LINE_L)
            col = {"doing": INK, "done": SLATE, "fail": "#fb7185"}.get(stt, SLATE)
            c.create_text(cx + px(16), cy, text=fit(x["text"], 34), anchor="w", fill=col,
                          font=self.font(10, stt == "doing"))
        self.steps_box = (x0, y, x1, y + h)
        return y + h + px(10)

    def draw_icon(self, c, kind, x, y, col):
        """Small line icons drawn on the canvas, so they match the HUD on every Windows font: tap, play, type, scroll,
        move, look, brush."""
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
            if getattr(self, "sprite", None):
                self.sprite.hide()
                self.paint_far(now, [None] * 3, 0, 0, 0, {})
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
        box = [x - R * 0.6, y - R * 0.6, cx + R * 2.6 + (px(170) if a["label"] else 0), cy + R * 2.8] if busy else []
        sp = getattr(self, "sprite", None)  # (its label sits to the right of it)
        if sp and sp.enabled and sp.visible:
            q = sp._pt_dst
            box = [min([q.x] + box[:1]), min([q.y] + box[1:2]), max([q.x + sp._sz.cx] + box[2:3]),
                   max([q.y + sp._sz.cy] + box[3:4])]
        _agent_box[:] = box
        theta = math.atan2(y - cy, x - cx)  # towards the point
        span = math.acos(R / math.hypot(x - cx, y - cy))  # where the point's sides meet the orb (tangents)
        body = [x, y] + [v for k in range(25) for v in (
            cx + R * math.cos(theta + span + k * (2 * math.pi - 2 * span) / 24),
            cy + R * math.sin(theta + span + k * (2 * math.pi - 2 * span) / 24))]
        home = not busy and self.held is None and not late  # resting by the pill: it has a life of its own
        sprite = getattr(self, "sprite", None)
        act = self.buddy_act(now, mode, R) if home else \
            self.buddy_stow(now, mode, R) if busy and sprite and sprite.enabled else None
        if sprite and sprite.enabled:  # the real thing: painted with soft light, in its own see-through window
            self.paint_buddy(now, x, y, cx, cy, R, busy, home, act, mode)
            if home and (self.grabbable or self.held is not None):  # under it: catches your press to pick it up
                hx_ = cx + self.buddy_art.sm.get("0:x", 0.0)
                c.create_oval(hx_ - R * 0.7, cy - R * 0.7, hx_ + R * 0.7, cy + R * 0.7, fill="#5b4fc4", outline="")
        else:  # no layered windows here: the flat tk orb
            if act:  # a shadow on the ground: it stays put and shrinks as the buddy hops
                dx, dy = act["dx"], act["dy"]
                sw = R * 0.7 * (1 - min(0.5, -dy / (R * 1.6)))
                c.create_oval(cx + dx - sw, cy + R + px(1.5), cx + dx + sw, cy + R + px(3.5), fill="#3a4055", outline="")
            else:
                c.create_polygon([v + 3 * S for v in body], fill="#02060a", outline="")  # soft shadow: lifts it off the page
            mark = c.create_line(0, 0, 0, 0, state="hidden")  # everything after this is the buddy itself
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
                elif act and act["look"]:  # busy with something of its own: it looks at that
                    gx, gy = act["look"]
                else:  # at home: it watches your mouse, like it's keeping you company
                    mx, my = getattr(self, "mouse", (x, y))
                    gx, gy = mx - cx, my - cy
                g = math.hypot(gx, gy) or 1
                near = min(1.0, g / (R * 6))  # a mouse right next to it gets a smaller glance than one across the screen
                want = (gx / g * R * 0.11 * near, gy / g * R * 0.11 * near)
                self.gaze = tuple(o + (w_ - o) * 0.35 for o, w_ in zip(getattr(self, "gaze", want), want))  # eased
                lx, ly = self.gaze
                happy = (busy and a["click_at"] > 0 and 0 <= now - a["click_at"] < 0.45) or self.held is not None or (
                    act and act["happy"])
                wide = 1.18 if mode == "listening" else 1.0
                for ex in (-0.34, 0.30):
                    ex, ey = cx + ex * R, cy + 0.04 * R
                    if mode == "paused" or (act and act["blink"] and not happy):  # eyes closed: resting, or a blink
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
            if act:
                self.buddy_props(c, act, cx, cy, R)
                if act["sx"] != 1 or act["sy"] != 1 or act["dx"] or act["dy"]:
                    for item in c.find_all():
                        if item > mark:  # squash and stretch about its feet, then step and hop
                            c.scale(item, cx, cy + R, act["sx"], act["sy"])
                            c.move(item, act["dx"], act["dy"])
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

    def paint_buddy(self, now, x, y, cx, cy, R, busy, home, act, mode):
        """Hand the pose to the painter and put the picture where the buddy is: its tip on (x, y) when it's out
        acting, resting by the pill otherwise. Resting it paints 24 times a second, playing 30, else every frame."""
        a, v, art = AGENT, self.t.voice, self.buddy_art
        kind = act["kind"] if act else mode
        if now - getattr(self, "_lock_q", -9) > 1.0:  # nobody can see it (locked, screen saver): it isn't drawn
            self._lock_q, self._locked = now, desktop_locked()
        if self._locked and not busy:
            return
        fps = (act.get("fps", 30) if kind == "life" else
               24 if (home and self.held is None and kind in ("idle", "paused")) else 0)
        if fps and now - getattr(self, "_buddy_t", -9) < 1 / fps:
            return
        self._buddy_t = now
        happy = self.held is not None or (busy and a["click_at"] > 0 and 0 <= now - a["click_at"] < 0.45)
        bodies = act["bodies"] if act else [_B()]
        b0 = dict(bodies[0], **({"eyes": "happy"} if happy else {}))
        if b0["look"] is None:  # out acting it looks where it's going; at home it keeps an eye on your mouse
            if busy:
                gx, gy = (a["x"] - a["fx"], a["y"] - a["fy"]) if now - a["t0"] < a["dur"] else (x - cx, y - cy)
            else:
                mx, my = getattr(self, "mouse", (cx, cy))
                gx, gy = mx - cx, my - cy
            g = math.hypot(gx, gy) or 1
            near = min(1.0, g / (R * 6))  # a mouse right next to it gets a smaller glance than one across the screen
            b0["look"], b0["follow"] = (gx / g * near, gy / g * near), True

        def unit(b):  # the twin looks at its other half unless it's looking at something
            lk = b["look"] or (b0["x"] - b["x"], 0.0)
            g = math.hypot(*lk) or 1
            return dict(b, look=(lk[0] / g, lk[1] / g))
        bodies, props, outs = [unit(b0)] + [unit(b) for b in bodies[1:]], act["props"] if act else [], [None] * 3
        if act and home and kind == "life":  # some may be out on the screen, away from home
            bodies, props, outs = far_split(bodies, props)
        img = art.frame(now, {"bodies": bodies, "props": props,
                              "kind": kind, "t": act["t"] if act else 0.0,
                              "ball": act.get("ball", (0.0, 0.0)) if act else (0.0, 0.0), "mode": mode,
                              "level": (v.level if v and mode == "listening" else 0.0),
                              "voice": v.mouth_now() if v and mode == "speaking" else None,
                              "tip": (x - cx, y - cy) if busy else None, "calm": reduce_motion(), "home": home}, R)
        self.sprite.show(img, cx - art.cx, cy - art.cy, now)
        self.paint_far(now, outs, cx, cy, R, {"kind": kind, "t": act["t"] if act else 0.0, "ball": (0.0, 0.0),
                                              "mode": "idle", "level": 0.0, "voice": None, "tip": None,
                                              "calm": reduce_motion(), "home": True})

    def paint_far(self, now, outs, cx, cy, R, base):
        """The ones out on the screen, away from home (off after a ball hit far, hiding behind the taskbar; a ball on
        its own), each in a little window of its own that goes where it goes; what it hides behind is cut out of it.
        Nothing out there: the windows are hidden, and cost nothing."""
        wins = self.__dict__.setdefault("_far", [])
        for k, o in enumerate(outs):
            if o is None:
                if k < len(wins) and wins[k][0].visible:
                    wins[k][0].hide()
                    wins[k][1].sm.clear()
                continue
            while len(wins) <= k:
                art = BuddyArt(self.s)
                wins.append((Sprite(self.root, art.N, art.N), art))
            sp, art = wins[k]
            if not sp.enabled:
                continue
            x, y, bods, things, behind, floor = o
            img = art.frame(now, dict(base, bodies=bods, props=things, shadow=floor), R)
            X, Y = cx + x * R - art.cx, cy + y * R - art.cy
            if behind:  # hiding: the part behind the taskbar, the pill, a window, the screen's edge isn't there
                x0, y0, x1, y1 = (int(round(min(1e6, max(-1e6, c_)))) for c_ in (
                    cx + behind[0] * R - X, cy + behind[1] * R - Y, cx + behind[2] * R - X, cy + behind[3] * R - Y))
                img[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = 0
            sp.show(img, X, Y, now)

    def buddy_act(self, now, mode, R):
        """What the buddy does at home by the pill. While she thinks it does one little job after another, dealt at
        random (at its laptop, bubble gum, a checklist, a seedling), putting its things away the moment she's done; while
        she paints in Paint it paints at its easel; out acting on the screen it rides her cursor (it puts its things
        away on the way). It perks up as she listens, keeps still and looks at you as she speaks (only its mouth
        moves, with her voice), dozes when paused, squishes happily when a job is done, and when there's nothing to do
        it lives its own life (buddy_life). With reduced motion it only blinks and shows its props, standing still."""
        calm = reduce_motion()
        if getattr(self, "_bud_mode", None) != mode:
            if getattr(self, "_bud_mode", None) == "working":
                self._joy_at = now  # a job just finished
            self._bud_mode = mode
        drawing = getattr(self.t, "painting", False) and not calm
        P = getattr(self, "_paint", None)
        if drawing and P is None:  # she's drawing: it paints at its easel all the while
            P = self._paint = {"t0": now, "end": None, "last": now}
            W = getattr(self, "_work", None)
            if W and W["cut"] is None:  # its laptop goes back into it first
                W["cut"], P["t0"] = now - W["t0"], now + 0.45
        elif P and not drawing and P["end"] is None:  # the drawing's done: it finishes, shakes the paint off, admires it
            P["end"] = max(_paint_t(6), now - P["t0"])
        if P:
            W = getattr(self, "_work", None)
            if W and W["cut"] is not None and now - W["t0"] < min(W["act"][2], W["cut"] + 0.45):
                name, _, D, fn, v = W["act"]
                bods, props = fn(now - W["t0"], D, dict(v, cut=W["cut"]))
                P["last"] = now
                return self._legacy({"kind": "life", "t": now - W["t0"], "bodies": bods, "props": props}, now, R)
            self._work = None
            if mode == "speaking":  # she speaks: it holds still, only its mouth moving (its clock waits)
                P["t0"] += now - P["last"]
            P["last"] = now
            t = now - P["t0"]
            end = 1e9 if P["end"] is None else P["end"]
            if t < end + 3.2:
                bods, props = mv_paint(t, end + 3.2, {"dir": "right", "n": 6, "end": end})
                if mode == "speaking":  # it stops painting and looks at you while she speaks
                    bods[0]["look"] = (0.0, 0.0)
                return self._legacy({"kind": "life", "t": t, "bodies": bods, "props": props}, now, R)
            self._paint = None
        W = getattr(self, "_work", None)
        if mode == "working" and not calm:  # she thinks and works: it busies itself, one little story after another
            if W is None or W["cut"] is not None or now - W["t0"] >= W["act"][2] + 1.5:  # a breath between
                W = self._work = {"act": self._work_go(), "t0": now, "cut": None}
        elif W and W["cut"] is None:  # she's done: it puts its things away, quickly
            W["cut"] = now - W["t0"]
        if W:
            name, _, D, fn, v = W["act"]
            t = now - W["t0"]
            if t < (D if W["cut"] is None else min(D, W["cut"] + 0.45)):
                bods, props = fn(t, D, dict(v, cut=W["cut"]))
                if mode == "speaking":  # and looks at you
                    bods[0]["look"] = (0.0, 0.0)
                return self._legacy({"kind": "life", "t": t, "bodies": bods, "props": props}, now, R)
            if W["cut"] is not None:
                self._work = None
                if W["cut"] < D:  # then its happy squish
                    self._joy_at = now
        life = self.buddy_life(now, mode, calm)
        if life:
            return self._legacy(life, now, R)
        b = _B()
        act = {"kind": mode, "t": 0.0, "bodies": [b], "props": []}
        joy = now - getattr(self, "_joy_at", -9)
        if mode != "working" and joy < 1.0:  # done: a crouch to gather itself, then a happy squish in place, sparkles
            if joy < 0.12:  # anticipation
                k = math.sin(math.pi / 2 * joy / 0.12)
                b.update(eyes="happy", mouth="grin", sy=1 - 0.12 * k, sx=1 + 0.08 * k)
            else:
                u = (joy - 0.12) / 0.88
                k = math.sin(math.pi * min(1.0, u / 0.4)) * (1 - u)  # it stretches up happily and settles (no hop)
                b.update(eyes="happy", mouth="grin", sy=1 + 0.08 * k, sx=1 - 0.05 * k)
                act["t"] = u
            act["kind"] = "joy"
            self._easing = True
        elif mode == "working":  # between its little jobs: a breath, eyes on your mouse
            b.update(sy=1 + 0.02 * math.sin(now * 2.1), sx=1 - 0.01 * math.sin(now * 2.1))
        elif mode == "listening":  # all ears: it leans in, eyes wide, and its fur and body swell with your voice
            v = self.t.voice
            self._lv = e = getattr(self, "_lv", 0.0) + (min(1.0, (v.level if v else 0.0) * 2.2) - getattr(self, "_lv", 0.0)) * 0.3
            b.update(sy=1.04 + 0.06 * e, sx=0.98 - 0.03 * e, fluff=0.2 + 0.8 * e, eyes="wide", look=(0.0, 0.25),
                     y=-0.04 * e)
            act["t"] = now
        elif mode == "paused":  # dozing: slow breaths, z's drifting up
            b.update(sy=1 + 0.025 * math.sin(now * 1.3), mouth="closed")
            act["t"] = now
        if mode == "speaking":  # it stays put and looks at you (eyes front, face square on); only its mouth moves
            b["look"] = (0.0, 0.0)
        if calm:  # reduced motion: standing still; it keeps blinking and showing what it's doing
            b.update(x=0.0, y=0.0, sx=1.0, sy=1.0)
        return self._legacy(act, now, R)

    @staticmethod
    def _legacy(act, now, R):
        """The same pose for the flat tk buddy (no layered windows): its first body, in pixels."""
        b = act["bodies"][0]
        act.update(dx=b["x"] * R, dy=b["y"] * R, sx=b["sx"], sy=b["sy"], happy=b["eyes"] == "happy",
                   look=None if b["look"] is None else (b["look"][0] * R, b["look"][1] * R),
                   blink=b["eyes"] == "closed" or now % 4.3 < 0.13)
        return act

    def buddy_life(self, now, mode, calm):
        """Its life at home when there's nothing to do, paced like a good idle in a game, never in your way:
        - just after you used her: only breathing, blinking and watching your mouse;
        - 5 seconds on (BUDDY_PAUSE_S): its acts, one after another with a short rest between (a book, bubbles, a
          song, juggling, bubble gum, a seedling...), never the same twice running;
        - 20 to 40 seconds (BUDDY_AWAY_S, a new pick each time) without a word to her, nothing full screen: it
          finishes its act, splits in two and the pair play: a game, really played, round after round with the same
          ball (_ROUNDS: a whole over of cricket, a penalty shoot-out, rally after rally), each round on from where
          the last one left off, its kit (the bat and stumps, the goal, the table) out from the first to the last;
          then a break (a high five, his tries to impress her, hide and seek all over the screen...), and between
          each they chat; every game comes up before any comes again, and every outcome in turn (a six that he
          fetches from across the screen, then bowled...), and they feel it: the winner's joy, the loser's sulk.
          Ten minutes on they settle down: quiet acts, long rests;
        - the moment she's needed (you call her), they rush together from wherever they are and merge into one.
        Returns the pose, or None when her mode has its own."""
        L = getattr(self, "_life", None)
        if L is None or now - L["seen"] > 0.5:  # new, or it was away (out acting, carried about): start fresh
            L = self._life = {"act": None, "t0": now, "speed": 1.0, "duo": False, "next": now, "flip": False,
                              "q": -9.0, "away": False, "busy_at": now, "idle": 0.0, "games": 0,
                              "after": random.uniform(*BUDDY_AWAY_S), "fidget": now + random.uniform(60, 120)}
        L["seen"] = now
        mode = "idle" if mode in ("off", "loading") else mode  # her voice warming up: still nothing to do
        if mode != "idle":
            L["busy_at"], L["after"] = now, random.uniform(*BUDDY_AWAY_S)
        if calm:  # reduced motion: no acts, no twin
            L.update(act=None, duo=False)
            return None
        if now - L["q"] > 0.4:  # are you there? (the PC's last input, checked a few times a second)
            L["q"], L["idle"] = now, system_idle_s()
            L["away"] = mode == "idle" and now - L["busy_at"] >= L["after"] and screen_free()
        cur = L["act"]
        kind = cur[1] if cur else None
        tired = now - L["busy_at"] >= BUDDY_TIRED_S
        if L["duo"] and not L["away"] and kind not in ("split", "merge"):  # she's needed (or a film's on): merge,
            cur = self._life_go(L, now, "merge", speed=1.0 if mode == "idle" else 1.7)  # from wherever they are
            (ax, ay), (bx, by) = L.get("pose") or ((DUO_A, 0.0), (DUO_B, 0.0))
            far = max(abs(ax - DUO_A) + abs(ay), abs(bx - DUO_A) + abs(by))
            cur = L["act"] = cur[:2] + (cur[2] + max(0.0, far - 4) / 25,) + cur[3:4] + (
                dict(cur[4], ax=ax, ay=ay, bx=bx, by=by),)
        elif kind in ("solo", "work") and mode != "idle":  # she's needed: it drops what it was doing
            cur = L["act"] = None
        if cur is None and mode == "idle" and now >= L["next"]:
            m = L.get("match")
            if L["duo"] and m and m["left"] and not tired:  # the next ball of the over, the next kick, the next rally
                m["left"] -= 1
                cur = self._life_go(L, now, "duo", name=m["name"], kit=m["kit"], cont=True, more=m["left"] > 0)
            elif L["duo"]:  # a game played a good while, then a break; ten minutes on, quiet reading
                n = L["games"]
                L["games"] += 1
                name = self._deck("rest", self._RESTFUL) if tired else \
                    self._deck("breaks", self._BREAKS) if n % 2 else self._deck("games", self._GAMES)
                left = random.randint(*self._ROUNDS.get(name, (1, 1))) - 1
                cur = self._life_go(L, now, "duo", name=name, more=left > 0)
                L["match"] = {"name": name, "left": left, "kit": cur[4]}  # the same ball all game
            elif L["away"]:
                L["games"], L["match"] = 0, None
                cur = self._life_go(L, now, "split")
            elif now - L["busy_at"] >= BUDDY_PAUSE_S:  # a while since you used her: its acts, one after another
                cur = self._life_go(L, now, "solo", name=self._deck("pause", self._PAUSE))
            elif L["idle"] >= 3 and now >= L["fidget"]:  # while you work: rarely, small, in place
                cur = self._life_go(L, now, "solo", name=self._deck("fidget", self._FIDGETS))
        if cur:
            name, kind, D, fn, v = cur
            t = (now - L["t0"]) * L["speed"]
            if t < D:
                bodies, props = fn(t, D, v)
                if v.get("cont") and t < 0.4 and L.get("carry"):  # mid-game: on from where the last round left off
                    u = _eio(t / 0.4)
                    for bd, (x0, y0) in zip(bodies, L["carry"][0]):
                        bd["x"], bd["y"] = x0 + (bd["x"] - x0) * u, y0 + (bd["y"] - y0) * u
                    props = _carry(L["carry"][1], props, u)
                if kind == "duo":  # where they are (one may be far off): a merge starts from there
                    L["pose"], L["kit"] = [(b["x"], b["y"]) for b in bodies[:2]], props
                if L["flip"] and kind not in ("solo", "work"):
                    bodies, props = _flip(bodies, props)
                self._easing = self._easing or kind in ("split", "merge")  # the big moments get 60 fps
                return {"kind": "life", "t": t, "bodies": bodies, "props": props, "fps": 20 if name in _QUIET else 30}
            L["act"] = None
            L["duo"] = L["duo"] if kind not in ("split", "merge") else kind == "split"
            L["fidget"] = max(L["fidget"], now + random.uniform(60, 120))
            more = kind == "duo" and L["duo"] and not tired and (L.get("match") or {}).get("left", 0) > 0
            L["carry"] = (L.get("pose") or [], L.get("kit") or []) if more else None
            L["next"] = now + (0.0 if more else  # mid-game: the next round, this very frame
                               random.uniform(10, 18) if L["duo"] and tired else  # a rest between
                               random.uniform(4, 6) if L["duo"] else random.uniform(2.5, 4.5))
            L["rest0"], L["pose"] = now, None  # and in it, the pair chat
            L["chat"] = None if more else {"topic": self._deck("chat", tuple(_TOPICS)), "first": random.randrange(2)}
            if more:  # never a frame without the game's kit
                return self.buddy_life(now, mode, calm)
        if mode != "idle":
            return None
        br = math.sin(now * 2.1)  # resting between acts: breathing, and now and then a glance (at uneven times)
        glance = (-1.0 if now % 19 < 1.3 else 1.0 if (now + 7) % 29 < 1.3 else 0.0)
        if L["duo"]:  # between games they chat (a long rest: a chat, then quiet)
            tr = now - L.get("rest0", now)
            Dc = min(7.0, L["next"] - L.get("rest0", now))
            if L.get("chat") and Dc > 2.5 and tr < Dc:
                bodies, props = mv_chat(tr, Dc, L["chat"])
            else:
                a, b = _duo(a_sy=1 + 0.022 * br, a_sx=1 - 0.012 * br, b_sy=1 + 0.022 * math.sin(now * 2.1 + 1.3))
                if glance:
                    a["look"] = b["look"] = (0.0, 0.3)  # both glance out at the room
                bodies, props = [a, b], []
            if L["flip"]:
                bodies, props = _flip(bodies, props)
            return {"kind": "life", "t": tr, "bodies": bodies, "props": props, "fps": 20}
        b = _B(sy=1 + 0.022 * br, sx=1 - 0.012 * br)
        if glance:
            b["look"] = (glance, -0.15)
        return {"kind": "idle", "t": 0.0, "bodies": [b], "props": []}

    _FIDGETS = ("look around", "yawn")  # while you work: small and in place
    _PAUSE = ("read", "bubble", "sing", "juggle", "firefly", "count stars", "balloon", "gum", "plant")  # calm ones
    _GAMES = ("cricket", "football", "balloon pop", "tug of war", "ping-pong", "basketball", "keepy-uppy", "catch")
    _BREAKS = ("reading together", "high five", "bubble pass", "hide and seek", "impress", "seesaw", "leapfrog")
    _RESTFUL = ("reading together", "bubble pass")  # away a long while: quiet ones, long rests
    _ROUNDS = {"cricket": (6, 6), "football": (5, 5), "catch": (5, 7), "ping-pong": (6, 9), "basketball": (4, 6),
               "keepy-uppy": (4, 6), "balloon pop": (3, 4), "tug of war": (3, 3)}  # an over, a shoot-out, best of 3...
    _WORK = ("laptop", "gum", "notes", "plant")  # while she thinks: dealt at random, never twice running
    _TAPS = _PAUSE + _FIDGETS + ("hops", "dance", "head ball", "kick", "star catch", "slide", "sneeze", "fluff shake",
                                 "peek", "turn around", "jelly", "big jump")  # you tapped it: anything goes

    def _deck(self, key, items):
        """The next of items, dealt like a shuffled deck: each comes once before any comes again, and never the same
        twice in a row (not across a reshuffle either). Kept for as long as ZEHEN runs."""
        decks = self.__dict__.setdefault("_decks", {})
        d = decks.setdefault(key, {"left": [], "last": None})
        d["left"] = [x for x in d["left"] if x in items]
        if not d["left"]:
            d["left"] = random.sample(list(items), len(items))
            if len(d["left"]) > 1 and d["left"][-1] == d["last"]:  # dealt from the end
                d["left"][0], d["left"][-1] = d["left"][-1], d["left"][0]
        d["last"] = d["left"].pop()
        return d["last"]

    def _life_go(self, L, now, kind, name=None, speed=1.0, kit=None, **flags):
        """Start an act: the one named (else the only act of this kind: split, merge), in its next variation (a six,
        then bowled, then...). Mid-game (kit: the first round's variation) with the same kit: the same ball, and no
        frisbee in a game of catch with a ball. flags: cont (a round came before), more (another comes after)."""
        moves = [m for m in BUDDY_MOVES if (m[0] == name if name else m[1] == kind)]
        same = lambda w: (w.get("col"), w.get("style") == "disc")  # noqa: E731
        pool = [i for i, m in enumerate(moves) if kit is None or same(m[4]) == same(kit)]
        cur = self._room(moves[self._deck("v:" + moves[0][0], pool)])
        if flags:
            cur = cur[:4] + (dict(cur[4], **flags),)
        if kind == "duo":
            cur = self._out_there(L, cur)
        L.update(act=cur, t0=now, speed=speed)
        if kind == "split":  # the twin goes left, away from the pill, unless that's off the screen
            L["flip"] = AGENT["home"][0] + (1.25 - 5.2) * 15 * self.s < 0
        trace("buddy", cur[0], {k: x for k, x in cur[4].items() if k not in ("plan", "room")} or "")
        return cur

    def _out_there(self, L, cur):
        """A game that goes out over the screen, fitted to it as it is now: the room each way (a ball hit far lands
        on the screen), and hide and seek planned round the real hiding places."""
        name, kind, D, fn, v = cur
        R, fl = 15 * self.s, (-1 if L["flip"] else 1)
        hx, hy = AGENT["home"][0] + 1.25 * R, AGENT["home"][1] + 1.25 * R
        wa = work_area(self.W, self.H)
        room = ((wa[2] - hx) / R, (hx - wa[0]) / R)  # to the right, to the left
        v = dict(v, room=room if fl > 0 else room[::-1])
        if name == "hide and seek":
            v["plan"] = _seek_plan(v, self._hide_spots(hx, hy, R, fl, wa) or None, random.Random())
            D = v["plan"]["D"]
        return name, kind, D, fn, v

    def _hide_spots(self, hx, hy, R, fl, wa):
        """Places to hide on the screen as it is: behind the taskbar (or the screen's bottom), round its left and
        right edges, behind the pill, over the top of the window in front or round its side. In R from home,
        mirrored when the pair play mirrored."""
        l, tp, r, bt = wa
        BIG, rnd, spots = 1e5, random.Random(), []

        def to(x, y):
            return (x - hx) / R * fl, (y - hy) / R

        def box(x0, y0, x1, y1):
            (a0, b0), (a1, b1) = to(x0, y0), to(x1, y1)
            return min(a0, a1), b0, max(a0, a1), b1

        def under(x, e, occ):  # peeking up over a top edge e, hiding down behind it (the point pokes out)
            side = 1 if x < hx else -1  # the seeker stands on the edge, on the home side of it
            spots.append({"peek": to(x, e - 0.5 * R), "hide": to(x, e + 0.65 * R), "near": to(x + side * 2.2 * R, e - R),
                          "rect": box(*occ)})

        def beside(e, y, d, occ):  # peeking round a side edge e, hiding the way d behind it
            spots.append({"peek": to(e - d * 0.35 * R, y), "hide": to(e + d * 0.95 * R, y),
                          "near": to(e - d * 2.6 * R, y), "rect": box(*occ)})
        if r - l > 10 * R and bt - tp > 8 * R:
            under(rnd.uniform(l + 4 * R, r - 4 * R), bt, (-BIG, bt, BIG, BIG))
            beside(l, rnd.uniform(tp + 3 * R, bt - 3 * R), -1, (-BIG, -BIG, l, BIG))
            beside(r, rnd.uniform(tp + 3 * R, bt - 3 * R), 1, (r, -BIG, BIG, BIG))
        pb = getattr(self, "pill_box", None)
        if pb and pb[2] - pb[0] > 3 * R and pb[3] - pb[1] > 1.7 * R and pb[1] - tp > 2.5 * R:
            under(rnd.uniform(pb[0] + R, pb[2] - R), pb[1], pb)
        w = front_window()
        if w:
            x0, y0, x1, y1 = w
            if y0 - tp > 2.5 * R and x1 - x0 > 6 * R and y1 - y0 > 3 * R:
                under(rnd.uniform(x0 + 2 * R, x1 - 2 * R), y0, w)
            if y1 - y0 > 5 * R and x0 - l > 2.5 * R:
                beside(x0, rnd.uniform(y0 + 2 * R, y1 - 2 * R), 1, w)
            elif y1 - y0 > 5 * R and r - x1 > 2.5 * R:
                beside(x1, rnd.uniform(y0 + 2 * R, y1 - 2 * R), -1, w)
        return spots

    def _work_go(self):
        """Its next little job while she works, in its next variation, its things set out where there's room."""
        name = self._deck("work", self._WORK)
        moves = [m for m in BUDDY_MOVES if m[0] == name]
        cur = self._room(moves[self._deck("v:" + name, range(len(moves)))])
        trace("buddy", name, cur[4])
        return cur

    def _room(self, m):
        """An act whose things stand beside it, turned to the side with room on the screen."""
        name, kind, D, fn, v = m
        room, hx = 2.0 * 15 * self.s, AGENT["home"][0]
        if v.get("dir") == "left" and hx - room < 0 or v.get("dir") == "right" and hx + room > getattr(self, "W", 1e9):
            v = dict(v, dir="right" if v["dir"] == "left" else "left")
        return name, kind, D, fn, v

    def buddy_tap(self, now):
        """You tapped the resting buddy: it plays one of its acts. (It only ever splits in two when you're away.)"""
        L = getattr(self, "_life", None)
        if L is None or reduce_motion():
            return
        L["seen"] = now
        if not L["duo"] and (L["act"] is None or L["act"][1] in ("solo", "work")):
            self._life_go(L, now, "solo", name=self._deck("taps", self._TAPS))

    def buddy_stow(self, now, mode, R):
        """Off to act on the screen with its things out: it puts them away on the way (the laptop's lid snaps shut and
        it flies back into it)."""
        W = getattr(self, "_work", None)
        if W is None:
            return None
        if W["cut"] is None:
            W["cut"] = now - W["t0"]
        name, _, D, fn, v = W["act"]
        t = now - W["t0"]
        if t >= min(D, W["cut"] + 0.45):
            self._work = None
            return None
        props = fn(t, D, dict(v, cut=W["cut"]))[1]
        return self._legacy({"kind": mode, "t": t, "bodies": [_B()], "props": props}, now, R)

    def buddy_props(self, c, act, cx, cy, R):
        """The buddy's little things: the z's of a doze, sound rings."""
        px, kind, t, calm = self.px, act["kind"], act["t"], reduce_motion()
        if kind == "paused":
            for k in range(2):
                f = 0.3 + 0.4 * k if calm else (t * 0.35 + k * 0.5) % 1
                c.create_text(cx + R * (0.8 + 0.6 * f), cy - R * (0.7 + 1.1 * f), text="z", fill=L_VIOLET,
                              font=self.font(int(7 + 5 * f), True))
        elif kind == "listening":
            for k in range(2):
                f = 0.5 if calm else (t * 1.1 + k * 0.5) % 1
                rr = R * (1.15 + 0.45 * f)
                for start in (-35, 145):  # both sides, like it's all ears
                    c.create_arc(cx - rr, cy - rr, cx + rr, cy + rr, start=start, extent=70, style="arc",
                                 outline=mix(L_CYAN, L_VIOLET, f), width=max(1, px(2.2 * (1 - f) + 0.6)))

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

    def gear_img(self, on, ang):
        """The settings gear on the pill: eight teeth round a hub, cyan into violet, on its own little disc. Drawn
        smooth (4x, then scaled down) over the pill's own colours, so its edges are soft with no see-through fringe;
        cached by hover and angle (1.5 degree steps; its eight teeth repeat every 45), a few kilobytes in all."""
        key, cache = (on, round(ang / 1.5)), self.__dict__.setdefault("_gears", {})
        if key in cache:
            return cache[key]
        n, S = self.px(28), 4 * self.s
        N, c0 = n * 4, n * 2.0
        hexc = lambda h: np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], np.float32)
        img = np.empty((N, N, 3), np.float32)
        img[:] = hexc(PILL_FACE)

        def put(col, draw):
            m = np.zeros((N, N), np.uint8)
            draw(m)
            a_ = m.astype(np.float32)[..., None] * (1 / 255)
            img[:] = img * (1 - a_) + col * a_
        ctr, disc = (int(c0 * 16), int(c0 * 16)), hexc("#2c3248" if on else "#262c3f")
        yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
        f = np.clip((xx + yy) / (2 * N) * 1.6 - 0.3, 0, 1)[..., None]  # cyan at the top left into violet
        grad = hexc(L_CYAN) * (1 - f) + hexc(L_VIOLET) * f
        if on:  # pointed at: a soft halo of light round its disc
            m = np.zeros((N, N), np.float32)
            cv2.circle(m, ctr, int(12.3 * S * 16), 1.0, max(1, int(1.4 * S)), cv2.LINE_AA, 4)
            m = cv2.GaussianBlur(m, (0, 0), 0.8 * S)[..., None] * 0.9
            img[:] = img * (1 - m) + grad * m
        put(disc, lambda m: cv2.circle(m, ctr, int(12 * S * 16), 255, -1, cv2.LINE_AA, 4))
        put(hexc(L_VIOLET if on else LINE_L), lambda m: cv2.circle(m, ctr, int(12 * S * 16), 255, max(1, int(S)),
                                                                     cv2.LINE_AA, 4))
        th = np.linspace(0, 2 * np.pi, 720, endpoint=False)
        d = np.abs((th - math.radians(ang) + np.pi / 8) % (np.pi / 4) - np.pi / 8)  # from the nearest tooth's middle
        rad = np.interp(d, (math.radians(11), math.radians(17)), (7.6, 5.6)) * S  # flat tops, sloping flanks
        teeth = np.round(np.stack([c0 + rad * np.cos(th), c0 + rad * np.sin(th)], 1) * 16).astype(np.int32)
        put(grad + (255 - grad) * (0.18 if on else 0.0), lambda m: cv2.fillPoly(m, [teeth], 255, cv2.LINE_AA, 4))
        put(disc, lambda m: cv2.circle(m, ctr, int(2.5 * S * 16), 255, -1, cv2.LINE_AA, 4))  # the hub
        small = cv2.resize(img, (n, n), interpolation=cv2.INTER_AREA)
        png = cv2.imencode(".png", np.clip(small[..., ::-1] + 0.5, 0, 255).astype(np.uint8))[1]
        cache[key] = tk.PhotoImage(data=base64.b64encode(png.tobytes()).decode(), master=self.pc)
        return cache[key]

    BLOOM_S, FOLD_S = 0.5, 0.3  # the panel opening out of the gear, and folding back into it
    GEAR_SPIN = 150.0  # degrees a second the gear spins while you point at it

    def bloom_rgn(self, w, h, ox, oy, u, opening=True):
        """While the panel blooms out of the gear (u 0 -> 1 of the way) or folds back into it, only a flower of it
        shows: eight petals (the gear's teeth) round the gear, growing and turning, rounding out into the whole panel
        as they open. A window region, so Windows does the clipping (under a millisecond) and nothing is redrawn.
        u None: all of it."""
        if sys.platform != "win32":
            return
        hwnd = u32.GetParent(self.panel.winfo_id())
        if u is None:
            u32.SetWindowRgn(hwnd, None, True)
            return
        e = 1 - (1 - u) ** 3  # ease-out: quick to answer your click, soft as it lands
        k, petal = (e, 1 - u) if opening else (1 - e, u)  # the petals show the whole way, rounding out at the end
        reach, r0 = max(math.hypot(x - ox, y - oy) for x in (0, w) for y in (0, h)) + 2, self.px(13)
        r, amp = r0 + (reach - r0) * k, 0.3 * petal
        turn = math.radians(getattr(self, "_gear_a", 0.0)) + math.pi / 4 * petal  # a tooth's turn as it opens
        pts = []
        for i in range(96):
            th = i / 96 * 2 * math.pi
            rr = r * (1 - amp + amp * math.cos(8 * (th - turn)))
            pts += [round(ox + rr * math.cos(th)), round(oy + rr * math.sin(th))]
        u32.SetWindowRgn(hwnd, g32.CreatePolygonRgn((ctypes.c_long * len(pts))(*pts), 96, 2), True)  # Windows owns it

    def chip(self, x0, y0, x1, y1, r=10, fill=CHIP, outline="", tags=(), width=1, state="normal"):
        """Rounded rectangle on the side panel, with truly circular corners (tk has no rounded rectangles, and a
        smoothed polygon gives squarish ones), so a capsule is a real capsule and the rim's light follows its edge."""
        return self.pc.create_polygon(round_pts(x0, y0, x1, y1, r), fill=fill, outline=outline, width=width, tags=tags,
                                      state=state)  # "disabled": for rims and decoration, so clicks reach what's under

    def voice_mode(self, now):
        """What the voice is doing: loading | idle | listening | speaking | working | paused | off."""
        v = self.t.voice
        if self.t.paused:
            return "paused"
        if v and v.enroll_left:
            return "enrolling"
        state = v.state if v else "off"
        if state == "thinking" or (state not in ("listening", "speaking") and self.t.dl is not None
                                   and now - self.t.reply_at < 30):  # a download never hides "listening"
            return "working"
        if self.t.ai_job and state in ("idle", "off", "loading"):
            return "working"  # Claude or Antigravity is on it: the wave keeps rippling until she reads the answer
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
        job = self.t.ai_job
        if mode == "working" and job and not (v and v.state == "thinking"):
            secs = int(now - job["t0"])
            line = job.get("phase") or "Thinking…"
            quiet = now - job.get("phase_at", job["t0"])
            if quiet > 5:  # no news for a while: honest variety, the real step every other turn
                k = int(quiet // 3.5)
                line = line if k % 2 == 0 else WAIT_LINES[(k // 2) % len(WAIT_LINES)]
            head = ("THINKING", "WORKING")[int(secs // 6) % 2] if secs > 8 else "THINKING"
            return f"{head} · {secs // 60}:{secs % 60:02d}", fit(line, 25), AMBER
        st = self.t.steps
        live = [x for x in st if x["state"] in ("todo", "doing")]
        if mode == "working" and len(st) >= 2 and live:  # a chain: which step, and what it is, in full words
            i = next((k for k, x in enumerate(st) if x["state"] == "doing"), st.index(live[0]))
            return f"STEP {i + 1}/{len(st)}", fit(st[i]["text"], 24), AMBER
        if mode == "working" and v and v.state == "thinking" and getattr(v, "hearing_at", 0.0):
            return "THINKING", fit(v.rough or "on it…", 24), AMBER  # you've stopped talking: she's on it
        if mode == "working":  # never blank: short news big, longer news on the line below, cut at a word
            msg = (self.t.reply or "").strip()
            if not msg and v and v.state == "thinking":
                return "THINKING", "working out what to do…", AMBER
            if len(msg) > 17:
                return "WORKING", fit(msg, 24), AMBER
            return (msg[:26] if msg else "WORKING"), ("thinking…" if not msg else ""), AMBER
        if mode == "enrolling":
            return fit(f"SAY {v.enroll_name().upper()}", 18), f"{4 - v.enroll_left} of 3", CYAN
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
            return "VOICE ONLY", fit(f'say "{wake_phrase(self.cfg).lower()}" to talk', 26), CYAN
        idle = (v.error if v and mode == "off" else fit(f'say "{wake_phrase(self.cfg).lower()}" to talk', 26)
                if mode == "idle" else "waking up")
        return ("TRACKING", idle, GREEN) if s.hands else ("SHOW YOUR HAND", idle, AMBER)

    def draw_wave(self, c, x, cy, mode, now, col, hands=False, tags=(), grad=False):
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
            if grad:  # cyan, violet, pink: already the light palette
                fill, t = mix(mix(L_CYAN, L_VIOLET, i / 4), L_PINK, max(0.0, i / 4 - 0.5) * 2), (*tags, "raw")
            else:
                fill, t = col, tags
            self.chip(bx, cy - h / 2, bx + px(3), cy + h / 2, px(1.5), fill=fill, tags=t, state="disabled")

    def draw_rim(self, c, w, h, now, mode, col):
        """A comet of light running round the pill's edge, in ZEHEN's cyan-violet-pink: slow while she waits,
        quicker as she listens, quickest while she works; paused, it rests."""
        px = self.px
        speed = {"listening": 0.45, "speaking": 0.35, "working": 0.9, "enrolling": 0.45, "paused": 0.0,
                 "off": 0.0, "loading": 0.6}.get(mode, 0.16)
        w, r, inset = w - 1, (h - 1) / 2, 2.6  # inside the capsule's edge
        straight = max(1.0, w - 2 * r)
        total = 2 * straight + 2 * math.pi * r

        def at(d):  # a point d along the capsule's edge, clockwise from the top-left of the straight
            d %= total
            if d < straight:
                return r + d, inset
            d -= straight
            if d < math.pi * r:
                a = -math.pi / 2 + d / r
                return w - r + (r - inset) * math.cos(a), r + (r - inset) * math.sin(a)
            d -= math.pi * r
            if d < straight:
                return w - r - d, h - inset
            a = math.pi / 2 + (d - straight) / r
            return r + (r - inset) * math.cos(a), r + (r - inset) * math.sin(a)
        frac = getattr(self, "_rim_frac", None)
        if frac is not None:  # a download: the edge fills up with it, amber, from the top left
            n = max(1, int(36 * frac))
            for i in range(n):
                a, b = at(total * frac * i / n), at(total * frac * (i + 1) / n)
                c.create_line(*a, *b, fill=mix(L_CYAN, "#fbbf24", i / max(1, n)), width=px(2.2), capstyle="round",
                              state="disabled", tags=("raw", "rim", "live"))
            return
        head = (now * speed % 1.0) * total if speed else total * 0.12
        tail, seg = total * (0.32 if mode == "working" else 0.22), 18
        for i in range(seg):  # from the faint end of the tail up to the bright head
            f = (i + 1) / seg
            a, b = at(head - tail * (1 - i / seg)), at(head - tail * (1 - f))
            hue = mix(mix(L_CYAN, L_VIOLET, f), L_PINK, max(0.0, f - 0.6) * 2) if mode in ("working", "speaking") else \
                mix(L_CYAN, L_VIOLET, f * 0.6) if speed else light_ink(col)
            c.create_line(*a, *b, fill=mix(PILL_FACE, hue, 0.1 + 0.9 * f), width=px(1 + 1.2 * f),
                          capstyle="round", state="disabled", tags=("raw", "rim", "live"))  # fades into the pill's face
        if speed > 0.3:
            self._easing = True  # quick light needs 60 fps; the slow idle drift is smooth at 30

    def _two_columns(self, c, end, w):
        """The open panel, wide instead of tall: its cards drawn in one column, then the lower half moved up beside
        the upper half, breaking between two cards nearest the middle."""
        px = self.px
        cards = self._cards
        if len(cards) < 2:
            self._cols = None
            return end
        top = cards[0][1]
        half = top + (end - top) / 2
        mark, split = min(cards[1:], key=lambda k: abs(k[1] - half))
        dx, dy = w - self.col_w, top - split
        for item in c.find_all():
            if item >= mark:
                c.move(item, dx, dy)
        self._cols = (split, dx, dy)  # for the pointer (hot) and the next frame's cards
        return max(split, end + dy) + px(4)

    def _build_panel(self, c, s, now, full, label, detail, col, mode, pop, calm, sig):
        """The still layer of the pill or the panel (see draw_panel); what moves goes in self._live_parts."""
        px = self.px
        self._live_full, self._moving = self.tut is not None, False
        if full and getattr(self, "_gear_on", False):  # the panel took the gear's place: no hand left over it
            self._gear_on = False
            c.config(cursor="")
        if full:
            for again in (False, True):  # two columns unless it fits in one, decided before anything shows
                c.delete("all")
                self._hots, self._live_parts, self._cards, self._in_col2 = [], [], [], False
                two = self.tut is None and not again and not (
                    getattr(self, "_one_col", False) and getattr(self, "_one_col_tab", None) == self.tab)
                w = px(2 * 316 - 14) if two else px(316)
                if not two:
                    self._cols = None
                target_h = self.draw_full(c, s, now, w, label, col, mode)
                self._one_col_tab = self.tab
                if self.tut is None:  # one card, or short: one neat column, no empty half
                    self._one_col = len(self._cards) < 2 or target_h - self._cards[0][1] < px(300)
                if not (two and self._one_col):
                    break
            if two:
                target_h = self._two_columns(c, target_h, w)
            h = max(px(60), int(target_h))
            c.tag_lower(self.chip(0, 0, w - 1, h - 1, px(16), fill=PAPER, outline=LINE_L, state="disabled"))
            self.cw, self.ch = w, h
        else:  # the pill: one small capsule, always there, says what you're showing it. Solid, so its gear takes
            c.delete("all")  # your click (see-through pixels would pass it to the app behind); drag it to move it
            self._hots, self._live_parts = [], []
            w, h = int(self.cw), px(38)
            self.chip(0, 0, w - 1, h - 1, h, fill=PILL_FACE, outline=LINE_L, state="disabled", tags="raw")
            c.create_line(h / 2, 1.5, w - h / 2, 1.5, fill="#2e3550", state="disabled", tags="raw")
            c.create_text(px(52), h / 2 - (px(7) if detail else 0), text=label, anchor="w",
                          fill=mix(col, SUB, pop * 0.7), font=self.mono(11, True))
            if detail:
                c.create_text(px(52), h / 2 + px(8), text=detail[:20], anchor="w", fill=SUB, font=self.mono(8))
            gx, gy, on = w - px(20), h / 2, self.hot(w - px(32), 0, w, h)
            if on != getattr(self, "_gear_on", False):  # a hand over the gear: it's a button
                self._gear_on = on
                c.config(cursor="hand2" if on else "")
            frac = self.t.dl
            if frac is None and label == "SETTING UP":
                cur = self.t.setup.progress()[2]
                frac = cur["frac"] if cur else None
            self._rim_frac = frac if mode == "working" else None  # a download fills the rim, no extra line
            hands, rim = bool(s.hands) or not self.t.camera_on, not calm or self._rim_frac is not None
            grad = mode in ("idle", "listening", "speaking", "working", "enrolling")

            def moving(now):  # the five bars, the light running round the edge, and over it the gear
                self.draw_wave(c, px(13), h / 2, mode, now, col, hands=hands, tags=("live",), grad=grad)
                if rim:
                    self.draw_rim(c, w, h, now, mode, col)
                a_, w_, stop = getattr(self, "_gear_a", 0.0), getattr(self, "_gear_w", 0.0), getattr(self, "_gear_stop", None)
                dt = min(0.05, max(0.0, now - getattr(self, "_gear_t", now)))
                self._gear_t = now
                if on and not calm:  # pointed at: it spins up and keeps turning, asking for the click
                    w_ += (self.GEAR_SPIN - w_) * min(1.0, dt * 5)
                    a_, stop = (a_ + w_ * dt) % 360, None
                elif w_ or stop is not None:  # let go: it coasts on and settles with a tooth upright
                    if stop is None:
                        stop = math.ceil((a_ + w_ * 0.3) / 45) * 45
                    w_ = 0.0
                    a_ = a_ + (stop - a_) * min(1.0, dt * 7)
                    if abs(stop - a_) < 0.3:
                        a_, stop = 0.0, None
                self._gear_a, self._gear_w, self._gear_stop = a_, w_, stop
                self._easing = self._easing or bool(w_) or stop is not None
                c.create_image(gx, gy, image=self.gear_img(on, a_ % 45), tags=("live", "btn_open_pill", "raw"))
            self._live_parts.append(moving)
        if self.frosted:  # hairline rim, so the glass has an edge
            self.chip(1, 1, int(self.cw) - 2, int(self.ch) - 2, px(16) if full else px(19), fill="", outline=HAIR,
                      state="disabled")
        self._sig, self._built_at, self._dirty, self._content_moving = sig, now, False, self._moving

    def draw_panel(self, s, now):
        """The pill, or the open panel, in two layers: the still part is rebuilt only when something on it changes
        (words, a setting, what's under your pointer, a knob still gliding), the moving part (wave, rim light, shimmer)
        every frame. Resizing a see-through window costs ~40 ms, so the open panel takes its size at once and fades in."""
        c, px = self.pc, self.px
        calm = reduce_motion()
        want = self.tut is not None or (self.open and not s.mode)
        bl = getattr(self, "_bloom", None)
        if want and bl and not bl[1]:  # opened again: it blooms out of the gear (also if it was still folding)
            bl = self._bloom = (now, True) if now - bl[0] < self.FOLD_S else None
        elif not want and not calm and (bl is None or bl[1]) and getattr(self, "_shown", (False,))[0]:
            bl = self._bloom = (now, False)  # folding: it closes back into the gear before the pill shows
        full = want or bool(bl and not bl[1] and now - bl[0] < self.FOLD_S)
        mode = self.voice_mode(now)
        label, detail, col = self.status(s, now)
        if label != getattr(self, "_last_label", None):  # her status changed: the pill pops, the new word fades in
            self._last_label, self._pop_at = label, now
        pop = 0.0 if calm else max(0.0, 1 - (now - getattr(self, "_pop_at", -9)) / 0.35)
        self.mouse = pyautogui.position()  # first: what's under your pointer lights up this very frame
        was, shown = getattr(self, "_shown", None), (full, self.tab if full else None)
        turn = shown != was  # opened, folded, another tab
        opened, folded = turn and full and not (was and was[0]), turn and not full and bool(was and was[0])
        if turn:
            self._shown = shown
            if not calm and (opened or folded or was is None):  # since, starting opacity, seconds
                self._fade = (now, 0.4 if folded else 0.6 if opened else 0.0, 0.3 if opened else 0.18)
            if opened and not calm:
                self._bloom = (now, True)
            if opened and self._mics is None and not getattr(self, "_mics_asked", False):
                self._mics_asked = True  # Settings names your mic: looked up off the UI thread, before you get there
                threading.Thread(target=lambda: setattr(self, "_mics", list_input_devices()), daemon=True).start()
        self.col_w = px(316)
        if self.cw is None:
            self._born = now
        if not full:  # the pill grows out of a dot at start and swells a little on news
            tw = px(212)
            if self.cw is None or folded:
                self.cw = tw if calm or folded else px(38)
            self.cw += (tw + px(10) * pop - self.cw) * 0.34
            if abs(tw + px(10) * pop - self.cw) > 1:
                self._easing = True
            self.ch = px(38)
        t, v = self.t, self.t.voice
        sig = (shown, self.tut, label, detail, col, mode, None if full else int(self.cw), repr(self.cfg),
               None if t.cfg is self.cfg else repr(t.cfg), t.camera_on, t.paused, bool(s.hands), s.mode,
               None if t.dl is None else round(t.dl, 2), t.reply, getattr(self, "_scanning", False),
               getattr(self, "_brain_busy", None), id(getattr(self, "_found_models", None)), self._mics is None,
               getattr(v, "error", None))
        if (sig != self._sig or self._dirty or self._live_full or self._content_moving or pop > 0
                or now - self._built_at > 1.0 or not self._hover_same()):  # a second at most: news from elsewhere shows
            self._build_panel(c, s, now, full, label, detail, col, mode, pop, calm, sig)
        else:
            c.delete("live")
        for part in self._live_parts:  # what moves on its own, over the still layer
            part(now)
        w, h = int(self.cw), int(self.ch)
        # where you put the pill (top centre at first: over window titles, clear of close buttons and app headers);
        # open, the panel blooms out of its gear right there, kept on screen
        pw, ph = px(212), px(38)
        at = self.cfg.get("pill_at")
        px0, py0 = (at if isinstance(at, (list, tuple)) and len(at) == 2 else ((self.W - pw) // 2, px(6)))
        px0, py0 = min(max(0, int(px0)), self.W - pw), min(max(0, int(py0)), self.H - ph)
        low = py0 + ph / 2 > self.H / 2  # in the bottom half: the panel opens upward
        gx, gy = px0 + pw - px(20), py0 + ph / 2  # the gear on the pill
        if full:  # open: right where the pill is, its fold button on the gear you pressed (upward when it's low)
            tx, ty = gx + px(58) - w, (py0 + ph - h if low else gy - px(26))
        else:
            tx, ty = px0, py0
            if not calm and now - self._born < 0.7:  # the entrance: drops in from above with a little overshoot
                t = (now - self._born) / 0.7
                ty -= px(56) * (1 - (1 + 2.2 * (t - 1) ** 3 + 1.2 * (t - 1) ** 2))
                self._easing = True
        if opened or folded or getattr(self, "_press", None) or calm:  # it blooms in place; the pill, in your hand: there
            self._ease["px"], self._ease["py"] = tx, ty
        x0 = int(min(max(px(4), self.ease("px", tx, 0.3)), self.W - w - px(4)))
        y0 = int(min(max(0, self.ease("py", ty, 0.3)), self.H - h - px(4)))
        fade, alpha = getattr(self, "_fade", None), 1.0
        if fade:  # opening (or folding back to the pill): it fades in, ease-out
            k = min(1.0, (now - fade[0]) / fade[2])
            alpha = fade[1] + (1 - fade[1]) * (1 - (1 - k) ** 3)
            self._fade, self._easing = (None, self._easing) if k >= 1 else (fade, True)
        alpha = round(alpha, 2)
        if alpha != getattr(self, "_alpha", 1.0):  # costs nothing: no repaint
            self.panel.attributes("-alpha", alpha)
            self._alpha = alpha
        bl, k = getattr(self, "_bloom", None), None
        if bl and full and not calm:  # blooming open, or folding back into the gear
            u = (now - bl[0]) / (self.BLOOM_S if bl[1] else self.FOLD_S)
            if u < 1:
                k, self._easing = u, True
        if k is not None:
            self.bloom_rgn(w, h, gx - x0, gy - y0, k, bl[1])
        geo = f"{w}x{h}+{x0}+{y0}"
        if geo != getattr(self, "_geo", None):  # only on change: moving is cheap, a resize repaints it all
            self.panel.geometry(geo)
            self._geo = geo
        if k is None and getattr(self, "_rgn", False):  # done: all of it shows (the pill drawn first, so no flash)
            self.panel.update_idletasks()
            self.bloom_rgn(w, h, 0, 0, None)
        self._rgn = k is not None
        self.panel_xy = (x0, y0)
        self.pill_box = (x0, y0, x0 + w, y0 + h)
        self.pill_bottom = y0 + h
        self.cap_x = min(self.W - px(16), max(px(330), x0 + w))  # captions and the task list line up under it
        self.cap_low = low
        mx, my = self.mouse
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
        cur = "fleur" if self.held is not None else "hand2" if want else ""
        if cur != getattr(self, "_cursor", ""):  # only on change: setting it repaints the whole screen-wide overlay (~6 ms)
            self.c.config(cursor=cur)
            self._cursor = cur
        _hud_boxes[:] = [(x0, y0, x0 + w, y0 + h), (self.cap_x - px(324), y0 + h, self.cap_x + px(16), y0 + h + px(90)),
                         (hx - px(26), hy - px(30), hx + px(76), hy + px(56))]  # pill, captions, the buddy's patch
        if self.steps_box:  # the task list too: she never reads her own screen furniture
            _hud_boxes.append(self.steps_box)
        self.dwell(now, w, h, x0, y0)

    def dwell(self, now, w, h, x0, y0):
        """Leave the open panel (Home) alone a few seconds and it folds back into the gear. It opens only from the
        gear: pointing at the pill never opens it."""
        cx, cy = self.mouse  # the buddy's eyes follow it too
        over = x0 <= cx <= x0 + w and y0 <= cy <= y0 + h and time.monotonic() > _SELF_POINTER[0]  # not her own clicks
        if self.tut is not None or self.t.state.mode or not self.open or self.tab != "home":  # Settings, Workflows:
            self.left_at = None  # open while you configure, until you fold it
            return
        self.left_at = None if over else (self.left_at or now)
        if self.left_at and now - self.left_at > CLOSE_S:
            self.open, self.left_at = False, None

    # --- panel design system: cut-corner glass cards, sliding switches, a gliding tab light ---
    def hot(self, x0, y0, x1, y1):
        """Is your pointer over this part of the panel (panel coordinates)? Lights up what you're about to press."""
        ox, oy = self.panel_xy
        mx, my = self.mouse
        if getattr(self, "_in_col2", False):  # drawn in column one, shown in column two: map the pointer back
            _, dx, dy = self._cols
            x0, y0, x1, y1 = x0 + dx, y0 + dy, x1 + dx, y1 + dy
        on = x0 <= mx - ox <= x1 and y0 <= my - oy <= y1
        self._hots.append((x0, y0, x1, y1, on))
        return on

    def _hover_same(self):
        """Would every hover test of the last full draw come out the same with the pointer where it is now?"""
        mx, my = self.mouse[0] - self.panel_xy[0], self.mouse[1] - self.panel_xy[1]
        return all((x0 <= mx <= x1 and y0 <= my <= y1) == on for x0, y0, x1, y1, on in self._hots)

    def ease(self, key, target, k=0.32):
        """A value that glides to its target (~150 ms ease-out at 60 fps) instead of jumping: switch knobs, the tab light."""
        v = self._ease.get(key, target)
        v += (target - v) * k
        if abs(target - v) < 0.4:
            v = target
        else:
            self._easing = self._moving = True  # keeps the HUD at 60 fps until it lands
        self._ease[key] = v
        return v

    def cut(self, x0, y0, x1, y1, n, **kw):
        """A plate: soft rounded corners, the installer's shape language."""
        return self.chip(x0, y0, x1, y1, max(3, n), **{"fill": kw.pop("fill", CHIP), **kw})

    def card(self, c, y, h, w, idx, title, accent=CYAN, right="", right_tag=None):
        """A glass card: cut corners, neon corner marks, '01 · TITLE' with a dashed rule running to the right."""
        px, m = self.px, self.px(14)
        n = px(12)
        cols = getattr(self, "_cols", None)  # two columns: this card starts in the second one if it begins past the split
        self._in_col2 = bool(cols and y >= cols[0])
        self._cards.append((c.create_line(0, 0, 0, 0, fill="", state="hidden"), y))  # where a column may break
        self.cut(m, y, w - m, y + h, n, fill=CARD, outline=HAIR)
        c.create_line(m + px(14), y + px(1.5), m + px(44), y + px(1.5), fill=accent, width=px(3), capstyle="round")
        c.create_text(m + px(14), y + px(15), text=idx, anchor="w", fill=accent, font=self.mono(8, True))
        t = c.create_text(m + px(32), y + px(15), text=title, anchor="w", fill=TEXT, font=self.mono(8, True))
        x_end = c.bbox(t)[2] + px(8)
        r_end = w - m - px(12)
        if right:
            hov = right_tag and self.hot(r_end - px(90), y + px(5), r_end + px(4), y + px(25))
            rt = c.create_text(r_end, y + px(15), text=right, anchor="e", fill=(TEXT if hov else accent) if right_tag else DIM,
                               font=self.mono(8, True), tags=right_tag or ())
            r_end = c.bbox(rt)[0] - px(8)
        if r_end > x_end:
            c.create_line(x_end, y + px(15), r_end, y + px(15), fill=HAIR, dash=(2, 3))

    def row(self, c, y, w, label, hint="", tag=None, h=None):
        """One line in a card: label (and a quiet hint) on the left; the caller draws the control on the right.
        The whole line is the button, and it brightens under your pointer."""
        px, m = self.px, self.px(14)
        h = h or px(30)
        x0, x1 = m + px(6), w - m - px(6)
        hov = tag and self.hot(x0, y, x1, y + h)
        self.cut(x0, y + px(1), x1, y + h - px(1), px(6), fill=CARD_HI if hov else CARD, outline="", tags=tag or ())
        c.create_text(x0 + px(8), y + (px(11) if hint else h / 2), text=label, anchor="w", fill=TEXT,
                      font=self.font(10, True), tags=tag or ())
        if hint:
            c.create_text(x0 + px(8), y + px(23), text=hint, anchor="w", fill=SUB, font=self.mono(7), tags=tag or ())
        return hov

    def switch(self, c, x1, cy, on, tag, ok=True, hov=False):
        """A real switch: the knob slides across (~150 ms) and the track lights up green when it's on."""
        px = self.px
        tw, th = px(34), px(18)
        x0 = x1 - tw
        lit = on and ok
        self.chip(x0, cy - th / 2, x1, cy + th / 2, th / 2, fill="#0b3527" if lit else BG,
                  outline=GREEN if lit else (SUB if hov else HAIR), tags=tag)
        r = th / 2 - px(3)
        kx = self.ease("sw_" + tag, x1 - th / 2 if lit else x0 + th / 2)
        if lit:
            c.create_oval(kx - r - px(2), cy - r - px(2), kx + r + px(2), cy + r + px(2), outline="#1f7a55", tags=tag)
        c.create_oval(kx - r, cy - r, kx + r, cy + r, fill=GREEN if lit else (TEXT if hov else SUB), outline="", tags=tag)

    def button(self, c, x0, y0, x1, y1, label, tag, tone=CYAN):
        """A cut-corner button: outlined at rest, filled and brighter under your pointer."""
        hov = self.hot(x0, y0, x1, y1)
        self.cut(x0, y0, x1, y1, self.px(6), fill="#0f3a46" if hov else "#0a2630", outline=tone, tags=tag)
        c.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=label, fill=TEXT if hov else tone,
                      font=self.font(9, True), tags=tag)

    def pill_tag(self, c, x1, cy, text, col, now=0.0, pulse=False):
        """A small status capsule, right-aligned at x1: '● LINKED'. Pulses while something is working."""
        px = self.px
        t = c.create_text(x1 - px(8), cy, text=text, anchor="e", fill=col, font=self.mono(7, True))
        bx0 = c.bbox(t)[0] - px(14)
        self.chip(bx0, cy - px(8), x1, cy + px(8), px(8), fill="#08202a", outline=col, state="disabled")
        c.tag_raise(t)
        r = px(2.5) + (px(1.2) * (0.5 + 0.5 * math.sin(now * 6)) if pulse and not reduce_motion() else 0)
        self._live_full = self._live_full or (pulse and not reduce_motion())  # a pulse: the panel redraws every frame
        c.create_oval(bx0 + px(7) - r, cy - r, bx0 + px(7) + r, cy + r, fill=col, outline="")
        return bx0

    def draw_full(self, c, s, now, w, label, col, mode):
        px, m = self.px, self.px(14)
        # header: a chromatic wordmark, live status, then camera, pause, fold and quit
        for dx, tint in ((-px(1), "#00b8d4"), (px(1), VIOLET)):  # the colour fringe of a hologram
            c.create_text(m + dx, px(26), text="ZEHEN", anchor="w", fill=tint, font=self.mono(16, True))
        word = c.create_text(m, px(26), text="ZEHEN", anchor="w", fill="#f2feff", font=self.mono(16, True))
        sx = c.bbox(word)[2] + px(10)
        status = {"show your hand": "no hand", "voice only": "voice"}.get(label.lower(), label.lower())[:10]
        c.create_oval(sx, px(22), sx + px(7), px(29), fill=col, outline="")
        c.create_text(sx + px(12), px(26), text=status.upper(), anchor="w", fill=col, font=self.mono(8, True))
        cam = self.t.camera_on
        x1 = w - m
        for tag, glyph, ww, tint in (("btn_quit", "✕", 26, "#ff7a8a"), ("btn_min", "–", 26, CYAN),
                                     ("btn_pause", "▶" if self.t.paused else "❚❚", 26, CYAN),
                                     ("btn_cam", "CAM", 42, GREEN if cam else AMBER)):
            bx0 = x1 - px(ww)
            hov = self.hot(bx0, px(13), x1, px(39))
            self.cut(bx0, px(13), x1, px(39), px(6), fill="#0f3a46" if hov else "#0a2630",
                     outline=tint if (hov or tag == "btn_cam") else HAIR, tags=tag)
            c.create_text(bx0 + px(ww) / 2, px(26), text=glyph, fill=TEXT if hov else tint,
                          font=self.font(9 if tag == "btn_cam" else 11, True), tags=tag)
            if tag == "btn_cam" and not cam:
                c.create_line(bx0 + px(7), px(33), x1 - px(7), px(19), fill=AMBER, width=px(2), tags=tag)
            x1 -= px(ww + 5)
        # a light line under the header, cyan into violet, with a slow shimmer passing through it
        y_line, seg = px(47), 12
        x_a, x_b = m, w - m
        for i in range(seg):
            c.create_line(x_a + (x_b - x_a) * i / seg, y_line, x_a + (x_b - x_a) * (i + 1) / seg, y_line,
                          fill=mix(CYAN, VIOLET, (i + 0.5) / seg))
        if not reduce_motion():
            def shine(now):  # seven short strokes, brightest in the middle, every ~7 s
                p = (now * 0.22) % 1.6 - 0.3
                for k in range(-3, 4):
                    f0, f1 = max(0.0, p + (k - 0.5) * 0.035), min(1.0, p + (k + 0.5) * 0.035)
                    if f1 > f0:
                        near = 1 - abs(k) / 3.5
                        c.create_line(x_a + (x_b - x_a) * f0, y_line, x_a + (x_b - x_a) * f1, y_line, tags="live",
                                      fill=mix(mix(CYAN, VIOLET, f0), "#ffffff", near * 0.8), width=px(1.6) if near > 0.4 else 1)
            self._live_parts.append(shine)
        y = px(56)
        if self.tut is None:  # one track; a lit plate glides to the tab you're on
            tabs = (("home", "HOME"), ("ai", "AI APPS"), ("settings", "SETTINGS"), ("workflows", "WORKFLOWS"))
            tw = (w - 2 * m) / len(tabs)
            self.cut(m, y, w - m, y + px(28), px(8), fill="#061219", outline=HAIR)
            active = next(i for i, (tid, _) in enumerate(tabs) if tid == self.tab) if self.tab in dict(tabs) else 0
            ax = self.ease("tab", m + active * tw)
            self.cut(ax + px(3), y + px(3), ax + tw - px(3), y + px(25), px(6), fill="#0a2e38", outline=CYAN,
                     state="disabled")
            c.create_line(ax + tw * 0.3, y + px(27), ax + tw * 0.7, y + px(27), fill=CYAN, width=px(2))
            for i, (tid, tlabel) in enumerate(tabs):
                tx0 = m + i * tw
                on, hov = self.tab == tid, self.hot(tx0, y, tx0 + tw, y + px(28))
                if not on:  # a filled hit area: bare glass pixels can't be clicked
                    self.cut(tx0 + px(3), y + px(3), tx0 + tw - px(3), y + px(25), px(6),
                             fill="#0b1d25" if hov else "#061219", outline="", tags=f"tab_{tid}")
                c.create_text(tx0 + tw / 2, y + px(14), text=tlabel, fill=CYAN if on else TEXT if hov else SUB,
                              font=self.mono(8, True), tags=f"tab_{tid}")
            y += px(38)
            w = self.col_w  # the header spans the panel; what's under it is drawn a column wide (two_columns)
            if self.tab == "settings":
                return self.draw_settings(c, y, w, now)
            if self.tab == "ai":
                return self.draw_ai(c, y, w, now)
            if self.tab == "workflows":
                return self.draw_workflows(c, y, w, now)
        if cam or self.tut is not None:  # wireframe hands when camera is active (or during tutorial)
            bx, by, bw, bh = m, y, w - 2 * m, px(78)
            self.chip(bx, by, bx + bw, by + bh, px(12), fill=BG, outline=HAIR)
            fw = bh * 4 / 3  # camera is 4:3
            X = lambda p: bx + (bw - fw) / 2 + p[0] * fw
            Y = lambda p: by + p[1] * bh
            self._live_full = self._live_full or bool(s.hands)  # your hands move: redrawn every frame
            for hand, line, dot in zip(s.hands, (DIM, "#1f8f5a"), (CYAN, GREEN)):
                for a, b in HAND_LINKS:
                    c.create_line(X(hand[a]), Y(hand[a]), X(hand[b]), Y(hand[b]), fill=line, width=px(2))
                for p in hand:
                    c.create_oval(X(p) - 2, Y(p) - 2, X(p) + 2, Y(p) + 2, fill=dot, outline="")
            if not s.hands:
                c.create_text(bx + bw / 2, by + bh / 2, fill=DIM, font=self.mono(9),
                              text="camera off: voice only" if not cam else "raise your hand in front of the camera")
            y = by + bh + px(10)
        self._cards.append((c.create_line(0, 0, 0, 0, state="hidden"), y))  # column one starts here
        y += self.draw_voice(c, y, w, now, mode)
        y += self.draw_setup(c, y, w)
        if self.tut is not None:
            return self.draw_tutorial(c, y, w, now)
        y = self.draw_brain(c, y, w, now)
        return self.draw_guide(c, s, y, w)

    def draw_settings(self, c, y, w, now):
        """SETTINGS: 01 brain & key · 02 edge lights · 03 voice & hearing · 04 controls. Every line is a button."""
        px, m = self.px, self.px(14)
        x1 = w - m - px(14)  # where the controls end, inside the cards

        # 01 · BRAIN
        ep, saved = llm_endpoint(self.t.cfg), self.t.cfg.get("llm", {})
        prov = (provider_of(ep[2], saved) or "Custom") if ep else "Offline"
        mdl = ep[1].split("/")[-1][:20] if ep else "Qwen3 1.7B · on this PC"
        self.card(c, y, px(64), w, "01", "BRAIN & KEY", GREEN if ep else AMBER)
        c.create_text(m + px(14), y + px(36), text=prov, anchor="w", fill=GREEN if ep else TEXT, font=self.font(12, True))
        c.create_text(m + px(14), y + px(51), text=mdl, anchor="w", fill=SUB, font=self.mono(8))
        if ep:
            self.button(c, x1 - px(70), y + px(30), x1, y + px(54), "CHANGE", "btn_addkey")
        else:
            self.button(c, x1 - px(58), y + px(30), x1, y + px(54), "GET ↗", "btn_getkey", GREEN)
            self.button(c, x1 - px(130), y + px(30), x1 - px(64), y + px(54), "ADD KEY", "btn_addkey")
        y += px(72)

        # 02 · LIGHTS
        glow_on = self.cfg.get("edge_glow", True)
        self.card(c, y, px(62), w, "02", "SCREEN EDGE LIGHTS", VIOLET, "PREVIEW ▸", "set_glow_preview")
        hov = self.row(c, y + px(26), w, "Edge aura", "a soft glow while she listens and works", "set_glow")
        self.switch(c, x1, y + px(41), glow_on, "set_glow", hov=hov)
        y += px(70)

        # 03 · VOICE
        self.card(c, y, px(180), w, "03", "VOICE & HEARING", CYAN, "TEST VOICE ▸", "set_voice_test")
        ry = y + px(26)
        vspec = self.cfg.get("voice_name", VOICE_NAME)
        vlabel = next((lbl for lbl, sp in VOICE_PRESETS if sp == vspec), vspec[:12])
        hov = self.row(c, ry, w, "Voice", "tap to hear the next one", "set_voice")
        c.create_text(x1, ry + px(15), text=f"‹  {vlabel}  ›", anchor="e", fill=TEXT if hov else CYAN, font=self.font(10, True),
                      tags="set_voice")
        ry += px(30)
        self.row(c, ry, w, "Speed")
        spd = float(self.cfg.get("voice_speed", 1.02))
        cur = min(range(len(SPEED_PRESETS)), key=lambda i: abs(SPEED_PRESETS[i] - spd))
        sw_, sx0 = px(40), x1 - px(40) * len(SPEED_PRESETS)
        self.cut(sx0, ry + px(5), x1, ry + px(25), px(5), fill="#061219", outline=HAIR)
        kx = self.ease("speed", sx0 + cur * sw_)
        self.cut(kx + px(2), ry + px(7), kx + sw_ - px(2), ry + px(23), px(4), fill="#0a2e38", outline=CYAN, state="disabled")
        for i, sp in enumerate(SPEED_PRESETS):
            bx = sx0 + i * sw_
            if i != cur:
                self.cut(bx + px(2), ry + px(7), bx + sw_ - px(2), ry + px(23), px(4), fill="#061219", outline="",
                         tags=f"set_speed_{i}")
            c.create_text(bx + sw_ / 2, ry + px(15), text=f"{sp:.2f}×", fill=CYAN if i == cur else SUB,
                          font=self.mono(8, True), tags=f"set_speed_{i}")
        ry += px(30)
        mode = self.cfg.get("speak_back", "smart")
        self.row(c, ry, w, "Speak back", {"off": "silent; asks only before risky actions",
                                          "smart": "answers questions; tasks done quietly",
                                          "always": "replies out loud to everything"}[mode])
        cur = next(i for i, (m, _) in enumerate(SPEAK_MODES) if m == mode)
        bw_, bx0 = px(52), x1 - px(52) * len(SPEAK_MODES)
        self.cut(bx0, ry + px(5), x1, ry + px(25), px(5), fill="#061219", outline=HAIR)
        kx = self.ease("speak", bx0 + cur * bw_)
        self.cut(kx + px(2), ry + px(7), kx + bw_ - px(2), ry + px(23), px(4), fill="#0a2e38", outline=CYAN, state="disabled")
        for i, (m, label) in enumerate(SPEAK_MODES):
            bx = bx0 + i * bw_
            if i != cur:
                self.cut(bx + px(2), ry + px(7), bx + bw_ - px(2), ry + px(23), px(4), fill="#061219", outline="",
                         tags=f"set_speak_{i}")
            c.create_text(bx + bw_ / 2, ry + px(15), text=label, fill=CYAN if i == cur else SUB,
                          font=self.mono(8, True), tags=f"set_speak_{i}")
        ry += px(30)
        mic_id = self.cfg.get("mic_device")
        mic_name = next((nm for i, nm in self._mics or () if i == mic_id),
                        "System Default" if mic_id is None or self._mics is not None else "…")
        hov = self.row(c, ry, w, "Mic", "applies on restart", "set_mic")
        c.create_text(x1, ry + px(15), text=f"{mic_name[:18]}  ↻", anchor="e", fill=TEXT if hov else CYAN,
                      font=self.font(9, True), tags="set_mic")
        ry += px(30)
        self.row(c, ry, w, "Wake word", f"say “{fit(wake_phrase(self.cfg), 20)}”")
        self.button(c, x1 - px(158), ry + px(4), x1 - px(82), ry + px(26), "CHANGE", "set_wake")
        self.button(c, x1 - px(76), ry + px(4), x1, ry + px(26), "RETRAIN", "set_enroll")
        y += px(188)

        # 04 · CONTROLS
        self.card(c, y, px(150), w, "04", "CONTROLS", GREEN)
        tov_ok = bool(self.t.voice and self.t.voice.aec)
        ry = y + px(26)
        for tag, label, hint, on, ok in (
                ("btn_cam", "Camera", "hand gestures; off = voice only", self.t.camera_on, True),
                ("set_screen", "Screen reading", "she reads the window for \"this\"", self.cfg.get("screen", True), True),
                ("set_followup", "Follow-up listening", "keeps listening after her questions",
                 not self.cfg.get("no_follow_up", False), True),
                ("set_talkover", "Talk over her", "any speech interrupts; off: only \"Hey Zehen\"" if tov_ok else "needs the livekit package",
                 self.cfg.get("talk_over", False), tov_ok)):
            hov = self.row(c, ry, w, label, hint, tag)
            self.switch(c, x1, ry + px(15), on, tag, ok, hov)
            ry += px(30)
        return y + px(160)

    def draw_ai(self, c, y, w, now):
        """AI APPS: 01 live background connection, user plan, active model & quota limits · 02 routing · 03 memory & replies.
        Works 100% invisibly in the background on your signed-in plan without opening links or flashing windows."""
        px, m = self.px, self.px(14)
        x1 = w - m - px(14)
        if now - self._ai_at > 1.5:  # lightweight window/tray presence check every 1.5 s
            have = ai_apps(self.t.apps)
            self._ai_cache = {k: ("open" if app_window(a["exe"]) else "tray" if app_any_window(a["exe"])
                                  else "installed" if k in have else "")
                              for k, a in AI_APPS.items()}
            self._ai_at = now
        job = self.t.ai_job
        sync_lbl = "SYNCING…" if self.t.ai_syncing else "SYNC LIMITS ↻"
        self.card(c, y, px(152), w, "01", "YOUR AI APPS", VIOLET, sync_lbl, "ai_sync_all")
        ry = y + px(27)
        for k, a in AI_APPS.items():
            st, busy = self._ai_cache.get(k, ""), bool(job and job["app"] == k)
            inf = AI_TELEMETRY.get(k, {})
            limited = bool(inf.get("limited"))
            tint = a["tint"]
            x0 = m + px(6)
            edge = AMBER if (busy or limited) else HAIR
            self.cut(x0, ry, w - m - px(6), ry + px(56), px(7), fill=CARD_HI if busy else CARD, outline=edge)
            cx, cy, r = x0 + px(21), ry + px(28), px(13)  # hexagon badge
            c.create_polygon([cx + r * math.cos(math.pi / 3 * i + math.pi / 6) if j == 0 else
                              cy + r * math.sin(math.pi / 3 * i + math.pi / 6) for i in range(6) for j in (0, 1)],
                             fill="#0a1b22", outline=tint if st else DIM, width=px(1.5))
            c.create_text(cx, cy, text=a["name"][0], fill=tint if st else DIM, font=self.mono(11, True))
            # Line 1: App Name · User / Plan
            who_bits = [b for b in (inf.get("user", ""), inf.get("plan", "")) if b]
            title_txt = a["name"] + (f" · {' '.join(who_bits)}" if who_bits else "")
            c.create_text(x0 + px(40), ry + px(13), text=fit(title_txt, 22), anchor="w",
                          fill=TEXT if st else SUB, font=self.font(10, True))
            # Line 2: Active Model
            mdl_txt = inf.get("model") or (self._models()[0] if (k == "antigravity" and self._models()) else a["for"])
            c.create_text(x0 + px(40), ry + px(29), text=fit(mdl_txt, 28), anchor="w",
                          fill=CYAN if inf.get("model") else SUB, font=self.mono(7, True))
            # Line 3: Live Quota / Limit / Working Phase
            if busy:
                q_line = fit(f"{job.get('phase', 'Working…')} ({int(now - job['t0'])}s)", 32)
                q_col = AMBER
            elif st:
                q_line = fit(inf.get("quota") or "Background ready · no window popup", 32)
                q_col = AMBER if limited else GREEN
            else:
                q_line = "Not installed on this PC"
                q_col = DIM
            c.create_text(x0 + px(40), ry + px(44), text=q_line, anchor="w", fill=q_col, font=self.mono(7))
            # Right-side controls: silent SYNC (no app popup!) + status pill
            if busy:
                self.button(c, x1 - px(50), ry + px(8), x1, ry + px(28), "STOP", "ai_stop", AMBER)
                self.pill_tag(c, x1 - px(55), ry + px(18), "LIVE", AMBER, now, pulse=True)
            elif st:
                self.button(c, x1 - px(46), ry + px(8), x1, ry + px(28), "SYNC", f"ai_sync_{k}", CYAN)
                badge = ("LIMIT" if limited else "BG LINK" if st in ("open", "tray") else "READY")
                self.pill_tag(c, x1 - px(51), ry + px(18), badge, AMBER if limited else GREEN)
            else:
                self.button(c, x1 - px(50), ry + px(8), x1, ry + px(28), "GET ↗", f"ai_get_{k}", SUB)
                self.pill_tag(c, x1 - px(55), ry + px(18), "NONE", DIM)
            ry += px(61)
        y += px(160)
        y = self.draw_web(c, y, w, now, job)

        route = self.cfg.get("ai_route", "hybrid")
        self.card(c, y, px(200), w, "03", "WHO DOES THE BIG JOBS", CYAN)
        cw2 = (w - 2 * m - px(30)) / 2
        caption = {"hybrid": "auto split + fallback", "claude": "everything big", "antigravity": "everything big",
                   "chatgpt": "everything big · browser", "gemini": "everything big · browser", "zehen": "only when asked"}
        for i, (rid, rlabel) in enumerate(AI_ROUTES):
            bx0, by0 = m + px(12) + (i % 2) * (cw2 + px(6)), y + px(28) + (i // 2) * px(40)
            on, hov = route == rid, self.hot(bx0, by0, bx0 + cw2, by0 + px(34))
            self.cut(bx0, by0, bx0 + cw2, by0 + px(34), px(7), fill="#0a2e38" if on else CARD_HI if hov else "#061219",
                     outline=GREEN if on else SUB if hov else HAIR, tags=f"ai_route_{rid}")
            if on:
                c.create_line(bx0, by0 + px(7), bx0 + px(7), by0, fill=GREEN, width=px(2))
            c.create_text(bx0 + px(12), by0 + px(12), text=rlabel, anchor="w", fill=GREEN if on else TEXT,
                          font=self.font(10, True), tags=f"ai_route_{rid}")
            c.create_text(bx0 + px(12), by0 + px(25), text=caption[rid], anchor="w", fill=SUB, font=self.mono(7),
                          tags=f"ai_route_{rid}")
            if on:
                c.create_oval(bx0 + cw2 - px(14), by0 + px(13), bx0 + cw2 - px(7), by0 + px(20), fill=GREEN, outline="")
        how = {"hybrid": "code → Antigravity   writing → Claude   auto limit fallback",
               "claude": "silent background Claude   (falls back if rate-limited)",
               "antigravity": "silent background Antigravity   PC stuff → ZEHEN",
               "chatgpt": "ChatGPT in my browser, minimized   PC stuff → ZEHEN",
               "gemini": "Gemini in my browser, minimized   PC stuff → ZEHEN",
               "zehen": "say \"ask Claude…\" or \"ask ChatGPT…\""}[route]
        c.create_text(w / 2, y + px(156), text=how, fill=SUB, font=self.mono(7))
        ry, bm = y + px(164), self.cfg.get("ai_brain", "asked")
        self.row(c, ry, w, "Works your PC", {"off": "the apps only answer; ZEHEN does PC tasks",
                                             "asked": "\"ask Claude to open…\": it plans, ZEHEN does it",
                                             "always": "every PC task planned by your app, checked by screenshot"}[bm])
        cur = next(i for i, (k, _) in enumerate(BRAIN_MODES) if k == bm)
        bw_, bx0 = px(50), x1 - px(50) * len(BRAIN_MODES)
        self.cut(bx0, ry + px(5), x1, ry + px(25), px(5), fill="#061219", outline=HAIR)
        kx = self.ease("brain", bx0 + cur * bw_)
        self.cut(kx + px(2), ry + px(7), kx + bw_ - px(2), ry + px(23), px(4), fill="#0a2e38", outline=CYAN, state="disabled")
        for i, (k, label) in enumerate(BRAIN_MODES):
            bx = bx0 + i * bw_
            if i != cur:
                self.cut(bx + px(2), ry + px(7), bx + bw_ - px(2), ry + px(23), px(4), fill="#061219", outline="",
                         tags=f"ai_brain_{i}")
            c.create_text(bx + bw_ / 2, ry + px(15), text=label, fill=CYAN if i == cur else SUB,
                          font=self.mono(8, True), tags=f"ai_brain_{i}")
        y += px(208)

        n_mem = len(self.t.memory)
        self.card(c, y, px(120), w, "04", "MEMORY & REPLIES", GREEN, f"{n_mem} TURNS SAVED" if n_mem else "MEMORY ON")
        ry = y + px(26)
        for tag, label, hint, on in (
                ("ai_reply", "Silent bg & read aloud", "runs unseen in bg and speaks the answer",
                 self.cfg.get("ai_reply", "speak") == "speak"),
                ("ai_chat", "New chat each time", "off (recommended): keeps persistent memory",
                 self.cfg.get("ai_chat", "continue") == "new")):
            hov = self.row(c, ry, w, label, hint, tag)
            self.switch(c, x1, ry + px(15), on, tag, hov=hov)
            ry += px(30)
        model, known = self.cfg.get("ai_model", "auto"), self._models()
        tier = model if model in ("auto", "fast", "best") else ""
        pick = (known[pick_model(known, tier)] if tier in ("fast", "best") and known else model if not tier else "")
        self.row(c, ry, w, "Model", {"auto": "Low for questions, High for code (saves your plan)",
                                     "fast": "Low: the app's quickest model", "best": "High: the app's strongest model"}.get(
                                         tier, "a model you picked") + (f" · {fit(pick, 22)}" if pick else ""))
        cur = next((i for i, (k, _) in enumerate(MODEL_MODES) if k == tier), None)
        bw_, bx0 = px(44), x1 - px(44) * len(MODEL_MODES)
        self.cut(bx0, ry + px(5), x1, ry + px(25), px(5), fill="#061219", outline=HAIR)
        if cur is not None:
            kx = self.ease("model", bx0 + cur * bw_)
            self.cut(kx + px(2), ry + px(7), kx + bw_ - px(2), ry + px(23), px(4), fill="#0a2e38", outline=CYAN,
                     state="disabled")
        for i, (k, label) in enumerate(MODEL_MODES):
            bx = bx0 + i * bw_
            if i != cur:
                self.cut(bx + px(2), ry + px(7), bx + bw_ - px(2), ry + px(23), px(4), fill="#061219", outline="",
                         tags=f"ai_model_{i}")
            c.create_text(bx + bw_ / 2, ry + px(15), text=label, fill=CYAN if i == cur else SUB,
                          font=self.mono(8, True), tags=f"ai_model_{i}")
        y += px(128)
        c.create_text(w / 2, y + px(6), text='"Zehen, what are my AI limits?"  ·  "ask ChatGPT…"', fill=DIM,
                      font=self.mono(7))
        return y + px(20)

    def draw_web(self, c, y, w, now, job):
        """02 · AI IN YOUR BROWSER: CONNECT opens her browser on ChatGPT and Gemini; you sign in once; from then on
        she asks them in the background, in a minimized window, on your own (free) account."""
        px, m = self.px, self.px(14)
        x1 = w - m - px(14)
        if now - self._web_at > 3.0:
            self._web_at = now
            threading.Thread(target=self._refresh_web, daemon=True).start()
        linked, signing = bool(self.cfg.get("browser")), self._web_signing
        connecting = getattr(self, "_web_connecting", False)
        checking = getattr(self.t, "web_checking", False)
        self.card(c, y, px(140), w, "02", "AI IN YOUR BROWSER", GREEN,
                  "OPENING…" if connecting else "SIGNING IN…" if signing else "CHECKING…" if checking
                  else "CONNECTED" if linked else "")
        ry = y + px(27)
        for k, site in WEB_AI.items():
            st, busy = self._web_cache.get(k, "off"), bool(job and job["app"] == k)
            signed = st == "ready" or (st in ("off", "closed") and k in self.cfg.get("web_signed", []))
            tint, x0 = site["tint"], m + px(6)
            self.cut(x0, ry, w - m - px(6), ry + px(50), px(7), fill=CARD_HI if busy else CARD,
                     outline=AMBER if busy else HAIR)
            cx, cy = x0 + px(21), ry + px(25)
            c.create_oval(cx - px(12), cy - px(12), cx + px(12), cy + px(12), fill="#0a1b22",
                          outline=tint if linked else DIM, width=px(1.5))
            c.create_text(cx, cy, text=site["name"][0], fill=tint if linked else DIM, font=self.mono(11, True))
            c.create_text(x0 + px(40), ry + px(15), text=site["name"], anchor="w", fill=TEXT if linked else SUB,
                          font=self.font(10, True))
            line, col = {"ready": ("Signed in · ready", GREEN),
                         "guest": ("Works signed out · sign in for your plan", AMBER),
                         "loading": ("Loading…", SUB),
                         }.get(st, ("Signed in · opens minimized when you ask", GREEN) if signed else
                               ("Press SIGN IN once: works signed out too", AMBER) if linked else
                               ("Free on your own sign-in · no extension", SUB))
            if signing:
                line, col = "Signed in there? Press DONE", AMBER
            elif checking:
                line, col = "Checking your sign-in…", CYAN
            if busy:
                line, col = fit(f"{job.get('phase', 'Working…')} ({int(now - job['t0'])}s)", 32), AMBER
            c.create_text(x0 + px(40), ry + px(33), text=fit(line, 40), anchor="w", fill=col, font=self.mono(7))
            if busy:
                self.button(c, x1 - px(50), ry + px(14), x1, ry + px(36), "STOP", "ai_stop", AMBER)
            elif signing:
                self.button(c, x1 - px(64), ry + px(14), x1, ry + px(36), "DONE ✓", "web_done", GREEN)
            elif not linked:
                self.button(c, x1 - px(74), ry + px(14), x1, ry + px(36), "CONNECT", "web_connect", GREEN)
            else:
                self.button(c, x1 - px(64), ry + px(14), x1, ry + px(36), "OPEN" if signed else "SIGN IN",
                            f"web_open_{k}", CYAN if signed else AMBER)
            ry += px(55)
        return y + px(148)

    def _refresh_web(self):
        try:
            self._web_signing = web_signing()
            self._web_cache = st = web_status()
        except Exception:
            return  # the browser is closing or starting: next time
        signed = set(self.cfg.get("web_signed", []))  # seen signed in: remembered, so the tab shows it while closed
        now_signed = (signed | {k for k, v in st.items() if v == "ready"}) - {k for k, v in st.items() if v == "guest"}
        if now_signed != signed:
            self._set_cfg("web_signed", sorted(now_signed))

    def _connect_web(self):
        if getattr(self, "_web_connecting", False):
            return
        self._web_connecting = True

        def go():
            try:
                msg = self.t.connect_browser()
                self.t._say(msg)
                if self.t.voice and self.cfg.get("speak_back", "smart") != "off":
                    self.t.voice.say(msg)
            finally:
                self._web_connecting, self._web_at = False, -9.0
        threading.Thread(target=go, daemon=True).start()

    def _done_web(self):
        """DONE ✓: the sign-in window closes properly; her watcher then checks and tells you what she sees."""
        self.t.watch_signin()  # also when this run didn't open the window itself
        self._web_signing = False
        threading.Thread(target=web_close_signin, daemon=True).start()

    def _open_web(self, k):
        threading.Thread(target=self._show_web, args=(k,), daemon=True).start()

    def _show_web(self, k):
        try:
            signed = self._web_cache.get(k) == "ready" or k in self.cfg.get("web_signed", [])
            if not signed or self._web_signing:  # signing in: a plain window (Google refuses a driven one)
                self._connect_web()
            else:
                web_tab(k, show=True)  # in front, on that site: see the chat
        except Exception as e:
            print(f"[browser] open {k}: {e!r}", file=sys.stderr, flush=True)

    def _set_cfg(self, key, value):
        self.cfg[key] = value
        save_config(self.cfg)

    def _models(self):
        """Antigravity's real models, as read from its own menu (this run, or remembered from the last)."""
        return AI_MODELS.get("antigravity") or self.cfg.get("ai_models", {}).get("antigravity", [])

    def _cycle_model(self):
        opts, cur = ["auto", *self._models()], self.cfg.get("ai_model", "auto")
        self._set_cfg("ai_model", opts[(opts.index(cur) + 1) % len(opts)] if cur in opts else "auto")

    def _pick_route(self, r):
        """A route chip: ChatGPT or Gemini before the browser is connected connects it first."""
        self._set_cfg("ai_route", r)
        if r in WEB_AI and not self.cfg.get("browser"):
            self._connect_web()

    def _sync_ai(self, key=None):
        threading.Thread(target=self.t.sync_ai_telemetry, args=(key, True), daemon=True).start()

    def _open_ai(self, k):
        a = AI_APPS[k]
        if h := app_any_window(a["exe"]):
            ghost(h, False, bottom=False)
            if not u32.IsWindowVisible(h):
                u32.ShowWindow(h, 9)
            focus_window(h)
        elif app_id := ai_apps(self.t.apps).get(k):
            launch(app_id)

    def _stop_ai(self):
        if self.t.ai_job:  # off the UI thread: stopping the app reads its window, which takes a moment
            threading.Thread(target=self.t._stop_ai_job, daemon=True).start()

    def draw_workflows(self, c, y, w, now):
        """WORKFLOWS: your saved routines, each one tap to run (or ✕ to forget)."""
        px, m = self.px, self.px(14)
        x1 = w - m - px(14)
        if now - self._wfs_at > 1.0:
            self._wfs_cache = list(load_workflows().items())[:7]
            self._wfs_at = now
        rows = self._wfs_cache
        h = px(30) + (len(rows) * px(36) if rows else px(70))
        self.card(c, y, h, w, "01", "SAVED WORKFLOWS", VIOLET, f"{len(rows)} SAVED" if rows else "")
        ry = y + px(28)
        if not rows:
            c.create_text(m + px(16), ry + px(16), text="Nothing saved yet", anchor="w", fill=TEXT, font=self.font(11, True))
            c.create_text(m + px(16), ry + px(40), text='Do a task, then say: "Zehen, save that as chill mode"',
                          anchor="w", fill=SUB, font=self.mono(8), width=w - 2 * m - px(32))
            return y + h + px(10)
        for i, (_, wf) in enumerate(rows):
            n_steps = len(wf.get("steps", []))
            self.row(c, ry, w, wf["name"][:20], f"{n_steps} step{'s' * (n_steps != 1)}", None, px(34))  # RUN runs it
            self.button(c, x1 - px(96), ry + px(6), x1 - px(34), ry + px(28), "▶  RUN", f"wf_run_{i}", GREEN)
            self.button(c, x1 - px(28), ry + px(6), x1, ry + px(28), "✕", f"wf_del_{i}", SUB)
            ry += px(36)
        c.create_text(w / 2, y + h + px(14), text='after any task: "save that as <name>"', fill=DIM, font=self.mono(7))
        return y + h + px(28)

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
        say_it = f'Say "{fit(v.enroll_name() if v else wake_phrase(self.cfg), 18)}"'
        label, col = {"loading": ("Starting", AMBER), "idle": (say_it, CYAN), "listening": ("Listening", GREEN),
                      "working": ((self.t.reply or "Working").strip()[:26], AMBER), "speaking": ("Speaking", GREEN),
                      "enrolling": (say_it, CYAN),
                      "paused": ("Paused", AMBER), "off": ("Voice off", DIM)}[mode]
        line = ("go ahead" if mode == "listening" else f"{4 - v.enroll_left} of 3" if mode == "enrolling" else
                (v.error if v and mode == "off" else "")
                or ("or tap here" if mode == "idle" else ""))
        h = px(50)
        self.cut(m, y, w - m, y + h, px(10), fill="#0a2e38", outline=col, tags="btn_voice")
        self._live_parts.append(lambda now, x=m + px(16), cy=y + h / 2: self.draw_wave(  # moves every frame
            c, x, cy, mode, now, col, tags=("btn_voice", "live")))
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
        route = dict(AI_ROUTES).get(self.t.cfg.get("ai_route", "hybrid"), "Hybrid")
        c.create_text(m, y + used + px(5), text=fit(brain, 22), anchor="w", fill=GREEN if ep else SUB, font=self.mono(9))
        c.create_text(m, y + used + px(18), text=f"WORK GOES TO · {route.upper()}", anchor="w", fill=SUB,
                      font=self.mono(7, True))  # who answers: "use Antigravity" by voice changes it
        x1 = w - m
        for tag, text in ((("btn_addkey", "Change key"),) if ep else (("btn_addkey", "Add key"), ("btn_getkey", "Get key"))):
            ww = px(80 if text == "Change key" else 66)
            self.button(c, x1 - ww, y + used, x1, y + used + px(24), text, tag)
            x1 -= ww + px(6)
        used += px(34)
        return used

    def draw_tutorial(self, c, y, w, now):
        px, great, m = self.px, now < self.great_until, self.px(14)
        if self.tut == len(TUTORIAL):
            title, hint = "You're all set 🚀", "Point at the pill to open this panel again."
        else:
            _, _, title, hint = (say_wake(x, self.cfg) for x in TUTORIAL[self.tut])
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

    def _brain_conns(self):
        """Every brain ZEHEN can think with: each key you have verified, Ollama on this PC, Antigravity's models.
        [(id, label, models, current)]."""
        llm, keys = self.cfg.get("llm", {}), self.cfg.get("llm_keys", {})
        found = getattr(self, "_found_models", {})
        out = []
        for prov, saved in keys.items():
            ep = llm_endpoint({"llm": saved})
            if ep and prov != "Ollama":
                live = llm.get("api_key") == saved.get("api_key")
                out.append((f"key:{prov}", prov, found.get(f"key:{prov}", []), ep[1] if live else ""))
        if found.get("ollama"):
            on = llm.get("provider") == "Ollama"
            out.append(("ollama", "Ollama · PC", found["ollama"], llm.get("model", "") if on else ""))
        if self._models():
            out.append(("antigravity", "Antigravity", self._models(), self.cfg.get("ai_model", "auto")))
        return out[:4]

    def _scan_models(self, force=False):
        """Read every connection's models live, off the UI thread: on opening, every 2 minutes, or SCAN."""
        if getattr(self, "_scanning", False) or (not force and time.monotonic() - getattr(self, "_scan_at", -1e9) < 120):
            return
        self._scanning, self._scan_at = True, time.monotonic()
        jobs = [(f"key:{prov}", *llm_endpoint({"llm": saved})[::2]) for prov, saved in self.cfg.get("llm_keys", {}).items()
                if prov != "Ollama" and llm_endpoint({"llm": saved})]

        def work():
            found = {}
            try:
                for cid, url, key in jobs:
                    found[cid] = list_models(url, key)
                found["ollama"] = list_models(PROVIDER_DEFAULTS["Ollama"][0], "ollama")
                self._found_models = found
                trace("models", {k: len(v) for k, v in found.items()})
            finally:
                self._scanning = False
        threading.Thread(target=work, daemon=True).start()

    def _brain_page(self, d):
        self._brain_pg = getattr(self, "_brain_pg", 0) + d

    def _brain_conn_pick(self, i):
        self._brain_sel, self._brain_pg = i, 0

    def _pick_brain_model(self, i):
        """A model chip: think with it from now on. A key's model is checked with one tiny question first, and if the
        service turns it down the old one stays."""
        conns = self._brain_conns()
        if not conns or not (0 <= getattr(self, "_brain_sel", 0) < len(conns)):
            return
        cid, label, models, _ = conns[self._brain_sel]
        k = getattr(self, "_brain_pg", 0) * 6 + i
        if not (0 <= k < len(models)):
            return
        mdl = models[k]
        if cid == "antigravity":
            self._set_cfg("ai_model", mdl)
            return self.t._say(f"Antigravity will use {model_name(mdl)}.")
        if cid == "ollama":
            llm = {"api_key": "ollama", "provider": "Ollama", "base_url": PROVIDER_DEFAULTS["Ollama"][0]}
        else:
            llm = {k_: v for k_, v in self.cfg["llm_keys"][label].items() if k_ != "model"}
        self._brain_busy = mdl

        def work():
            res = verify_key(llm["api_key"], llm.get("provider", label), llm.get("base_url", ""), mdl)
            if res["ok"]:
                self.cfg["llm"] = {**llm, "model": mdl, "verified": True}
                save_config(self.cfg)
            self._brain_busy = None
            short = mdl.split("/")[-1].removesuffix(":free")
            self.t._say(f"Thinking with {short} now." if res["ok"] else res["message"])
        threading.Thread(target=work, daemon=True).start()

    def draw_brain(self, c, y, w, now):
        """01 · BRAIN: every connection as a chip, its models scanned live, the one in use lit. Tap a model to use it."""
        px, m = self.px, self.px(14)
        llm = self.cfg.get("llm", {})
        if llm.get("api_key") and llm.get("provider") != "Ollama":  # remember every key, so you can switch back
            keys = self.cfg.setdefault("llm_keys", {})
            prov = provider_of(llm["api_key"], llm) or "Custom"
            if keys.get(prov) != llm:
                keys[prov] = dict(llm)
                save_config(self.cfg)
                self._scan_at = -1e9
        self._scan_models()
        conns = self._brain_conns()
        sel = min(getattr(self, "_brain_sel", 0), max(0, len(conns) - 1))
        self._brain_sel = sel
        scanning = getattr(self, "_scanning", False)
        shown = len(conns[sel][2][getattr(self, "_brain_pg", 0) * 6:][:6]) if conns else 0
        h = px(58) if not conns else px(84) + max(1, (shown + 1) // 2) * px(28)  # as tall as its rows of models
        self.card(c, y, h, w, "01", "BRAIN · MODELS", VIOLET, "SCANNING…" if scanning else "SCAN ↻", "brain_scan")
        if not conns:
            c.create_text(m + px(14), y + px(36), text="Offline brain on this PC" if not scanning else "Looking for models…",
                          anchor="w", fill=TEXT, font=self.font(10, True))
            c.create_text(m + px(14), y + px(50), text="add a free key, or install Ollama", anchor="w", fill=SUB,
                          font=self.mono(7))
            return y + h + px(8)
        # the connections: a segmented track, the one you're looking at lit
        ry, x0, x1 = y + px(26), m + px(10), w - m - px(10)
        sw = (x1 - x0) / len(conns)
        self.cut(x0, ry, x1, ry + px(24), px(6), fill="#061219", outline=HAIR)
        kx = self.ease("brain_conn", x0 + sel * sw)
        self.cut(kx + px(2), ry + px(2), kx + sw - px(2), ry + px(22), px(5), fill="#0a2e38", outline=VIOLET,
                 state="disabled")
        for i, (cid, label, models, cur) in enumerate(conns):
            bx = x0 + i * sw
            if i != sel:
                self.cut(bx + px(2), ry + px(2), bx + sw - px(2), ry + px(22), px(5), fill="#061219", outline="",
                         tags=f"brain_conn_{i}")
            c.create_text(bx + sw / 2, ry + px(12), text=fit(label, 14) + (" ●" if cur and cid != "antigravity" else ""),
                          fill=VIOLET if i == sel else TEXT, font=self.mono(8, True), tags=f"brain_conn_{i}")
        # its models: six to a page, two columns
        cid, label, models, cur = conns[sel]
        pages = max(1, (len(models) + 5) // 6)
        pg = getattr(self, "_brain_pg", 0) % pages
        self._brain_pg = pg
        gy, gw = ry + px(32), (x1 - x0 - px(6)) / 2
        busy = getattr(self, "_brain_busy", None)
        if not models:
            c.create_text(x0 + px(4), gy + px(14), text="scanning…" if scanning else "it didn't list its models",
                          anchor="w", fill=SUB, font=self.mono(8))
        for i, mdl in enumerate(models[pg * 6:pg * 6 + 6]):
            bx, by = x0 + (i % 2) * (gw + px(6)), gy + (i // 2) * px(28)
            on = mdl == cur or (cid == "antigravity" and pick_model(models, cur) == models.index(mdl))
            hov = self.hot(bx, by, bx + gw, by + px(24))
            tone = AMBER if busy == mdl else GREEN if on else TEXT if hov else SUB
            self.cut(bx, by, bx + gw, by + px(24), px(6), fill="#0a2e38" if on else CARD_HI if hov else "#061219",
                     outline=tone if (on or hov or busy == mdl) else HAIR, tags=f"brain_model_{i}")
            name = model_name(mdl) if cid == "antigravity" else mdl.split("/")[-1].removesuffix(":free")
            c.create_text(bx + px(10), by + px(12), text=fit(name, 19), anchor="w", fill=tone, font=self.mono(8, True),
                          tags=f"brain_model_{i}")
            if on:
                c.create_oval(bx + gw - px(13), by + px(9), bx + gw - px(7), by + px(15), fill=GREEN, outline="")
        fy = y + h - px(13)
        c.create_text(x0 + px(4), fy, text=f"{len(models)} models" + (" · tap one to use it" if models else ""),
                      anchor="w", fill=SUB, font=self.mono(7))
        if pages > 1:
            c.create_text(x1 - px(30), fy, text=f"{pg + 1}/{pages}", fill=SUB, font=self.mono(7, True))
            for tag, glyph, gx in (("brain_prev", "‹", x1 - px(52), ), ("brain_next", "›", x1 - px(8))):
                self.cut(gx - px(9), fy - px(8), gx + px(9), fy + px(8), px(4), fill="#061219", outline=HAIR, tags=tag)
                c.create_text(gx, fy, text=glyph, fill=VIOLET, font=self.font(10, True), tags=tag)
        return y + h + px(8)

    def draw_guide(self, c, s, y, w):
        px, m = self.px, self.px(14)
        rows = [(icon, how, what, g == s.active) for g, icon, how, what in GUIDE]
        h = px(36) + sum(px(40 if on else 25) for *_, on in rows)
        self.card(c, y, h, w, "02", "HAND GESTURES", CYAN, "TUTORIAL ↻", "btn_tut")
        end, y = y + h + px(8), y + px(30)
        for icon, how, what, on in rows:
            if on:  # the row you're doing lights up and says what it does
                self.cut(m + px(6), y, w - m - px(6), y + px(38), px(6), fill=CARD_HI, outline=CYAN)
            c.create_text(m + px(16), y + px(12), text=icon, anchor="w", fill=CYAN, font=self.font(13))
            c.create_text(m + px(42), y + px(12), text=how, anchor="w", fill=CYAN if on else TEXT,
                          font=self.font(11, True))
            if on:
                c.create_text(m + px(42), y + px(29), text=what, anchor="w", fill="#9fdce6", font=self.mono(9))
            y += px(40 if on else 25)
        return end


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
            try:
                os.replace(BASE / (f + ".new"), BASE / f)
            except OSError:
                pass  # in use right now: finish_update() swaps it in at the next start, before anything opens it
        INSTALLED.write_text(json.dumps({**json.loads(INSTALLED.read_text() or "{}"), "version": tag}))
        return tag
    except (OSError, ValueError, KeyError, SyntaxError, urllib.error.URLError):
        return None  # offline, rate-limited, or a bad release: try again next start


_instance = []  # holds the mutex for as long as ZEHEN runs
SHOW_EVENT = "Local\\ZEHEN-show"  # a second start sets it: the running ZEHEN opens her panel


def show_running():
    """ZEHEN is already running (the Start menu clicked again, Setup's Open button): ask her to open her panel, so a
    click always shows something. False when she can't be reached (an older version)."""
    if sys.platform != "win32":
        return False
    k32.OpenEventW.restype = ctypes.c_void_p
    h = k32.OpenEventW(0x0002, False, SHOW_EVENT)  # EVENT_MODIFY_STATE
    if not h:
        return False
    k32.SetEvent(ctypes.c_void_p(h))
    k32.CloseHandle(ctypes.c_void_p(h))
    return True


def finish_update():
    """Files an update couldn't swap in while she ran (Windows locks files in use) go in now, before anything
    opens them."""
    if INSTALLED.exists():
        for p in BASE.glob("*.new"):
            try:
                os.replace(p, BASE / p.stem)
            except OSError:
                pass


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
    finish_update()
    gc.disable()  # garbage is collected on this (the Tk) thread only, in HUD.tick: freeing Tk's objects on another
    gc.freeze()   # thread corrupts Tcl's memory ("alloc: invalid block"); what exists now is never garbage
    if sys.platform == "win32":
        unghost_ai_apps()
    root = tk.Tk()
    root.tk.call("tk", "appname", "ZEHEN")  # Tk names every window "tk" otherwise (taskbar, Alt+Tab)
    if (BASE / "zehen.ico").exists():
        root.iconbitmap(default=str(BASE / "zehen.ico"))  # her icon on every window she opens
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
    watch_escape(t.escape)  # Esc on your keyboard stops whatever she's doing
    _hud = HUD(root, t, cfg)  # kept alive on main's frame for the life of mainloop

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

# --- MCP server: Claude Desktop, Claude Code, Antigravity, Cursor, VS Code... can use ZEHEN's hands and eyes. ---
# Run by the AI app itself over stdio (python zehen.py --mcp). Every tool goes through the same Tracker._do as her
# voice does, so her safety rules hold: catastrophic commands are blocked, destructive ones need "confirm": true.

MCP_TOOLS = [  # (tool name, ZEHEN action, the argument, what the AI is told)
    ("open_app", "open_app", "name", "Open an installed Windows app by name (e.g. Spotify, Excel, Paint)."),
    ("open_url", "open_url", "url", "Open a web page in the default browser."),
    ("search_web", "search_web", "query", "Search the web in the browser."),
    ("type_text", "type", "text", "Type text into whatever has focus (replaces a selection)."),
    ("press_keys", "press", "keys", "Press a key or shortcut, e.g. enter, ctrl+t, win+d, alt+tab."),
    ("click_text", "click_text", "text", "Click words visible on screen, even inside pictures or apps without "
                                         "accessible names (found with on-device OCR)."),
    ("read_screen", "read_screen", None, "Return the visible text of the window in front."),
    ("ui_map", "ui_map", None, "List the clickable controls and input fields of the front window as numbered [id] "
                               "items, for click_element and fill_field."),
    ("click_element", "click_id", "id", "Click a numbered element from ui_map."),
    ("fill_field", "fill_id", "id", "Type into a numbered input field from ui_map. Also needs 'text'."),
    ("focus_window", "focus_window", "title", "Bring an open window to the front by part of its title."),
    ("switch_to", "switch", "title", "Switch to a window or browser tab by words from its title."),
    ("window", "window", "action", "Maximise, minimise or close the front window: max, min or close."),
    ("scroll", "scroll", "amount", "Scroll the front window: 'down 6', 'up 6', 'top' or 'bottom'."),
    ("media", "media", "action", "Media keys: playpause, nexttrack or prevtrack."),
    ("volume", "volume", "direction", "System volume: up or down."),
    ("run_powershell", "powershell", "command", "Run a PowerShell command hidden, as the user, and return its "
                                                "output. Deleting, killing processes or shutting down needs "
                                                "'confirm': true, which you set only after the user agreed."),
    ("draw", "draw", "script", "Draw in Paint (or the Excalidraw tab in front): one shape per line on a 1600x900 "
                               "canvas: circle cx cy r | ellipse cx cy rx ry | line x1 y1 x2 y2 | arrow x1 y1 x2 y2 | "
                               "rect x y w h | poly x1 y1 ... | polygon x1 y1 ... | text x y words."),
]


def mcp_tool_list():
    out = []
    for name, _, arg, desc in MCP_TOOLS + [("screenshot", None, None, "A picture of the window in front.")]:
        props, req = {}, []
        if arg:
            props[arg], req = {"type": "string"}, [arg]
        if name == "fill_field":
            props["text"], req = {"type": "string"}, [arg, "text"]
        if name == "run_powershell":
            props["confirm"] = {"type": "boolean", "description": "true only after the user agreed to a risky step"}
        out.append({"name": name, "description": desc,
                    "inputSchema": {"type": "object", "properties": props, "required": req}})
    return out


def mcp_call(t, name, args):
    """One tool call -> (MCP content list, is_error)."""
    if name == "screenshot":
        import base64
        import io
        img, _ = screen_shot()
        img.thumbnail((1600, 1600))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "PNG")
        return [{"type": "image", "data": base64.b64encode(buf.getvalue()).decode(), "mimeType": "image/png"}], False
    tool = next((x for x in MCP_TOOLS if x[0] == name), None)
    if not tool:
        return [{"type": "text", "text": f"unknown tool '{name}'"}], True
    _, kind, arg, _ = tool
    v = str(args.get(arg, "")) if arg else ""
    if name == "fill_field":
        v = f"{v}: {args.get('text', '')}"
    try:
        out = t._do(kind, v, confirmed=bool(args.get("confirm")))
    except Exception as e:
        return [{"type": "text", "text": f"{type(e).__name__}: {e}"}], True
    out = "done" if out is None else str(out)
    return [{"type": "text", "text": out}], out.startswith(("Action blocked", "Warning: This will"))


def mcp_handle(t, msg):
    """One JSON-RPC message -> the reply object, or None for a notification."""
    mid, method, params = msg.get("id"), msg.get("method", ""), msg.get("params") or {}
    if mid is None:
        return None  # notifications/initialized and friends need no answer
    if method == "initialize":
        res = {"protocolVersion": params.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
               "serverInfo": {"name": "zehen", "version": VERSION},
               "instructions": "ZEHEN's tools act on the user's real Windows PC: look first (read_screen, ui_map or "
                               "screenshot), then act, then check the result."}
    elif method == "ping":
        res = {}
    elif method == "tools/list":
        res = {"tools": mcp_tool_list()}
    elif method == "tools/call":
        content, err = mcp_call(t, params.get("name", ""), params.get("arguments") or {})
        res = {"content": content, "isError": err}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": res}


def run_mcp():
    """stdio MCP server: newline-delimited JSON-RPC on stdin/stdout. Anything ZEHEN prints goes to stderr."""
    rx, tx = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr
    t = Tracker(None, load_config(), start=False)
    threading.Thread(target=t._load_apps, daemon=True).start()
    for line in rx:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        reply = mcp_handle(t, msg)
        if reply is not None:
            tx.write(json.dumps(reply, ensure_ascii=False).encode("utf-8") + b"\n")
            tx.flush()


def mcp_config():
    """The block to paste into Claude Desktop, Antigravity, Cursor or VS Code."""
    py = Path(sys.executable)
    py = py.with_name("python.exe") if py.name.lower() == "pythonw.exe" else py
    return json.dumps({"mcpServers": {"zehen": {"command": str(py), "args": [str(Path(__file__).resolve()), "--mcp"]}}},
                      indent=2)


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
    assert qc("keep scrolling")[1] == [{"autoscroll": "down"}] and qc("Keep scrolling up.")[1] == [{"autoscroll": "up"}]
    assert qc("stop scrolling")[1] == [{"autoscroll": "off"}] and qc("skip scrolling")[1] == [{"autoscroll": "off"}]
    assert auto_scroll("off") == "not scrolling"
    yt = lambda q: [{"open_url": YT_SEARCH + urllib.parse.quote(q)}]
    for said in ("search on the youtube about how jarvis works", "Search on YouTube about how Jarvis works.",
                 "search youtube for how jarvis works", "youtube search how jarvis works", "on youtube how jarvis works",
                 "open youtube and search for how jarvis works", "open youtube about how jarvis works",
                 "go to youtube and search how jarvis works", "find how jarvis works on youtube",
                 "search how jarvis works on youtube", "look up how jarvis works on you tube",
                 "show me videos about how jarvis works on youtube", "search for how jarvis works in youtube"):
        assert qc(said)[1] == yt("how jarvis works"), (said, qc(said))
    assert qc("search youtube for salt and pepper")[1] == yt("salt and pepper")  # its "and" is part of the search
    assert qc("play arijit singh on youtube")[1][0] == yt("arijit singh")[0]  # still played, not just searched
    assert qc("search amazon for running shoes")[1] == [{"open_url": SEARCH_SITES["amazon"] + "running%20shoes"}]
    assert qc("find lofi music on spotify")[1][0]["open_url"] == "spotify:search:lofi%20music"  # the app is installed
    assert qc("search for cats")[1] == [{"search_web": "cats"}] and qc("google cats on google")[1] == [{"search_web": "cats"}]
    assert qc("what's the weather")[1] == [{"search_web": "weather"}]
    assert qc("what is the weather in delhi tomorrow")[1] == [{"search_web": "weather in delhi tomorrow"}]
    office = [("Excel", "x"), ("Word", "w"), ("PowerPoint", "p")]
    assert quick_command("open the spreadsheet", office)[1] == [{"open_app": "Excel"}]
    assert quick_command("open excel", office)[1] == [{"open_app": "Excel"}]
    for said in ("open a blank spreadsheet", "Open a new blank spreadsheet.", "create a spreadsheet", "new excel sheet",
                 "blank spreadsheet", "make a new excel file", "i need a new workbook"):
        got = quick_command(said, office)[1]
        assert "Workbooks.Add()" in got[0]["powershell"] and got[1] == {"switch": "Excel"}, (said, got)
    assert "Documents.Add()" in quick_command("create a new word document", office)[1][0]["powershell"]
    assert "Presentations.Add()" in quick_command("make a presentation", office)[1][0]["powershell"]
    assert quick_command("open a blank spreadsheet", [])[1] == [{"open_url": "https://docs.google.com/spreadsheets/create"}]
    assert quick_command("open the spreadsheet", [])[1] == [{"open_url": "https://docs.google.com/spreadsheets/"}]
    assert quick_command("new google doc", office)[1] == [{"open_url": "https://docs.google.com/document/create"}]
    assert quick_command("open a blank spreadsheet and type hello", office)[1][-1] == {"type": "hello"}
    assert qc("deck") is None and qc("word") is None  # a stray word is not a command
    assert qc("open bluetooth settings")[1] == [{"open_url": "ms-settings:bluetooth"}]
    assert qc("wifi settings")[1] == [{"open_url": "ms-settings:network-wifi"}] and qc("open settings")[1] == [{"press": "win+i"}]
    assert qc("open documents")[1] == [{"open_folder": "documents"}]  # the folder, not Word
    assert qc("show me the youtube tab")[1] == [{"tab": "youtube"}]  # a tab to switch to, not a search
    assert qc("lock screen")[1] == [{"press": "win+l"}]
    assert qc("what is 25 plus 15")[0] == "It's 40." and qc("what is 25 plus 15")[1] == []
    assert qc("calculate 100 divided by 4")[0] == "It's 25."
    assert qc("15 percent of 80")[0] == "15% of 80 is 12."
    assert isinstance(qc("battery")[0], str)
    assert qc("memory usage")[0].startswith("Memory usage is at") if sys.platform == "win32" else isinstance(qc("memory usage")[0], str)
    assert isinstance(qc("read clipboard")[0], str)
    assert qc("set timer 10 seconds")[0] == "Timer set for 10 seconds." and qc("set timer 10 seconds")[1] == []
    assert _voice_timer.status().startswith("You have")
    assert _voice_timer.cancel() == "Timer cancelled."
    assert isinstance(qc("network status")[0], str)
    _real_startfile = getattr(os, "startfile", None)
    if _real_startfile is not None:
        os.startfile = lambda *a, **k: None  # never launch a real installer/file from ~/Downloads during --test
    try:
        assert isinstance(qc("open latest download")[0], str)
    finally:
        if _real_startfile is not None:
            os.startfile = _real_startfile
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
    assert qc("skip the ad")[1] == [{"click": "Skip"}] and qc("skip this ad")[1] == [{"click": "Skip"}]
    assert qc("play the first video")[1] == [{"play": "first"}] and qc("play second video")[1] == [{"play": "second"}]
    assert qc("play arijit singh on youtube")[1][0]["open_url"].endswith("arijit%20singh") and qc("play arijit singh on youtube")[1][-1] == {"play": "1"}
    assert qc("play jaan e jaan")[1] == [{"play": "jaan e jaan"}] and qc("play some relaxing music on spotify") is None
    assert qc("click on the search bar")[1] == [{"focus_input": "search"}] and qc("click in the message box")[1] == [{"focus_input": "message"}]
    assert qc("start typing")[1] == [{"dictate": "on"}] and qc("click on trending")[1] == [{"click": "trending"}]
    assert qc("what time is it")[1] == [] and qc("what time is it")[0].startswith("It's ")
    assert qc("move my downloads to d drive") is None  # this needs the AI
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
    assert tts_phonemes(fake, "I'm नूर. Say Zehen!") == "<en-us:I'm> <hi:नूर> <en-us:. Say> <hi:ज़ेहेन> <en-us:!>"
    assert SECRET_NAME.search("hey nur") and SECRET_NAME.search("is your name nour") and not SECRET_NAME.search("tour journal")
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
        assert ctypes.sizeof(_MINPUT) == ctypes.sizeof(_INPUT)  # SendInput checks the size: mouse and keys alike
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
        assert list_windows() is not None and window_pid(u32.GetForegroundWindow()) >= 0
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
        assert zehen_setup.missing_libs(sys.executable, "pip==0.0.1\nnot-a-real-package-zz==1.0") == ["not-a-real-package-zz"]
        sys.path.remove(str(setup_src.parent))
    assert strip_wake_prefix("Hey Zehem, open Spotify") == ("open Spotify", True)
    assert strip_wake_prefix("Wake up, open Notepad") == ("open Notepad", True)
    assert strip_wake_prefix("Hey Zehen, wake up.") == ("", True)
    assert strip_wake_prefix("wake me up at 7") == ("wake me up at 7", False)
    assert is_prompt_echo("Zehen, Claude, Antigravity.", "") and is_prompt_echo("Claude, Antigravity.", "the hen")
    assert not is_prompt_echo("ask Claude to review this file", "ask claude")
    assert "1600 x 900" in DRAW_SHORT and "circle cx cy r" in DRAW_SHORT and len(DRAW_SHORT) < len(DRAW_BRIEF) / 2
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
    assert strip_wake_prefix("He Zehen opens Spotify.") == ("opens Spotify.", True)
    # brain mode sends only the apps that match the task, never the whole list
    fake_apps = [("Spotify", "s"), ("Defragment and Optimize Drives", "d"), ("VLC media player", "v"), ("Notepad", "n")]
    assert brain_apps(fake_apps, "open Spotify and play lofi beats") == ["Spotify"]
    assert brain_apps(fake_apps, "open notepad and write a list") == ["Notepad"]
    assert brain_apps(fake_apps, "play some music") == []
    # brain mode: the plan as lines, as Claude (read by OCR) or Antigravity writes it
    say_l, acts_l, done_l = parse_plan("SAY: Opening Spotify.\nDO: open_app Spotify\nD0: wait 2\nDO: click text Search\n"
                                       "DO: type lofi beats\nDONE: no")
    assert say_l == "Opening Spotify." and done_l is False
    assert acts_l == [{"open_app": "Spotify"}, {"wait": "2"}, {"click_text": "Search"}, {"type": "lofi beats"}]
    assert parse_plan("SAY: Done, it's playing.\nDONE: yes") == ("Done, it's playing.", [], True)
    assert parse_plan("SAY: Redrawing it. DO: draw circle 500 500 300 DO: wait 1 DONE: no") == (
        "Redrawing it.", [{"draw": "circle 500 500 300"}, {"wait": "1"}], False)  # Antigravity's one-line reply
    assert parse_plan("DO: `open app` Notepad\nDO: fly to the moon\nDO: fill_id 3: hello")[1] == [
        {"open_app": "Notepad"}, {"fill_id": "3: hello"}]
    assert parse_plan('{"say": "Hi.", "do": [{"press": "ctrl+t"}], "done": true}') == ("Hi.", [{"press": "ctrl+t"}], True)
    # drawing: a forgiving script, the same shapes as strokes and as Excalidraw's clipboard
    clock = parse_draw("Here you go:\ncircle 500 500 400; line 500 500 500 250\narrow 500,500 650,500\ntext 500 140 12\n"
                       "rectangle 100 100 50 50\npoly 1 2 3 4 5 6\nbanana 1 2 3\ncircle 5O0 500 l00\ntext 10 10")
    assert [k for k, _, _ in clock] == ["circle", "line", "arrow", "text", "rect", "poly", "circle"]
    assert clock[3] == ("text", [500.0, 140.0], "12") and clock[6][1] == [500.0, 500.0, 100.0]
    st, tx = draw_paths(clock)
    assert len(st) == 8 and len(st[0]) == 73 and tx == [(500.0, 140.0, "12")]  # the arrow adds two head strokes
    ex = json.loads(excalidraw_clip(clock))
    assert ex["type"] == "excalidraw/clipboard" and [e["type"] for e in ex["elements"]][:4] == ["ellipse", "line", "arrow", "text"]
    assert ex["elements"][3]["originalText"] == "12" and ex["elements"][2]["points"][-1] == [120.0, 0.0]
    assert DRAW_JOB.search("ask claude to draw a cat") and not DRAW_JOB.search("open the drawer")
    assert DRAW_JOB.search("c make a perfect circle in my painting and make a clock")
    assert BASIC_SHAPE.search("open the painting and make a perfect circle") and not BASIC_SHAPE.search("draw a house")
    assert DRAW_JOB.search("now make a square") and not DRAW_JOB.search("make a list of my files")
    assert DRAW_JOB.search("zehen drawhouse this should be") and not DRAW_JOB.search("open the drawer") and not DRAW_JOB.search("they were drawn in")
    assert ai_route("now make a square and a circle", "antigravity", ("claude", "antigravity")) is None
    assert ai_route("paint an amazing space scene with a rocket and planets", "antigravity", both2 := ("claude", "antigravity"))[:2] \
        == ("antigravity", "paint an amazing space scene with a rocket and planets")
    assert ai_route("draw a bar chart of the most used programming languages", "claude", both2)[0] == "claude"
    sent = "draw how ZEHEN works: voice, wake word, speech to text, AI brain" + DRAW_BRIEF
    assert not _echo("rect 0 0 1000 1000 fill white text 500 50 HOW ZEHEN WORKS circle 120 200 50 text 120 280 voice "
                     "rect 300 150 200 100 text 400 200 wake word arrow 220 200 300 200", sent)
    assert ai_route("ask antigravity to draw a cat", "antigravity", ("claude", "antigravity"))[0] == "antigravity"
    for said in ("Hello C Call Mom", "Hello, as you can see on my screen on the WhatsApp, so call the mom",
                 "hello message mom that i will be late", "open whatsapp and click on mom",
                 "See the screen and find the perfect reel I want to watch."):
        assert ai_route(said, "gemini", ("gemini", "chatgpt")) is None, said  # PC work: ZEHEN's own hands
    assert ai_route("explain how black holes form in simple words", "gemini", ("gemini",))[0] == "gemini"
    assert ai_route("Open painting and make a beautiful house.", "gemini", ("gemini",))[0] == "gemini"
    assert ai_route("open paint and make a square", "gemini", ("gemini",)) is None
    assert ai_route("Hello! See these image and send to Gemini in the browser and fix this image.", "gemini",
                    ("claude", "gemini"))[:3:2] == ("gemini", True)  # named mid-sentence: it goes there
    one_line = parse_draw("line 80 820 920 820 rect 240 450 520 370 polygon 620 300 620 225 685 225 circle 685 140 20 text 500 60 My house")
    assert [k for k, _, _ in one_line] == ["line", "rect", "polygon", "circle", "text"] and one_line[4][2] == "My house"
    piped = parse_draw("rect 200 300 400 200 | line 200 300 400 300 | poly 1 2 3 4 | text 300 250 House")
    assert piped[0][1] == [200.0, 300.0, 400.0, 200.0] and piped[2][1] == [1.0, 2.0, 3.0, 4.0] and piped[3][2] == "House"
    soft = parse_draw("curve 0 500 250 400 500 500 750 600 1000 500 blob 400 300 600 300 600 500 400 500")
    assert [k for k, _, _ in soft] == ["curve", "blob"]
    wave, ring = draw_paths(soft)[0]
    assert wave[0] == (0.0, 500.0) and wave[-1] == (1000.0, 500.0) and (250.0, 400.0) in wave and len(wave) > 30
    assert ring[0] == ring[-1] == (400.0, 300.0) and min(x for x, _ in ring) < 400  # rounded, bulging past the points
    assert json.loads(excalidraw_clip(soft))["elements"][1]["roundness"] == {"type": 2}
    assert is_hallucination("I will, but I'm not going to be. I'm not going to be.", 2.85)
    set_wake(DEFAULT_WAKE)
    assert strip_wake_prefix("As a hand, what you can do?") == ("what you can do?", True)
    assert SELF_Q.search("what you can do") and ai_route("what you can do", "antigravity", ("claude", "antigravity")) is None
    assert not is_hallucination("Open Chrome and play some music", 1.8) and not is_hallucination("make it bigger, make it bigger", 1.4)
    assert real_escape(0x1B, 0) and not real_escape(0x1B, 0x10) and not real_escape(0x41, 0)  # only your own Esc
    assert NEW_PICTURE.search("paint a new picture of a cat") and not NEW_PICTURE.search("make the sun bigger")
    assert ai_route("make the sun bigger", "antigravity", ("claude", "antigravity"), drew_recently=True)[0] == "antigravity"
    from PIL import Image as _Bi, ImageDraw as _Bd
    board = _Bi.new("RGB", (1200, 800), "white")
    _Bd.Draw(board).rectangle([300, 300, 500, 450], outline="black")
    spot = board_spot(board, (200, 150), 150)
    assert spot and 500 < spot[0] < 800 and abs(spot[1] - 375) < 3  # beside it, level with it
    assert board_spot(board, (900, 150), 150) is None  # no room for a wide one: zoom out first
    assert board_spot(_Bi.new("RGB", (1200, 800), (18, 18, 18)), (200, 150), 150) == (600, 442)  # empty, dark theme
    _Bd.Draw(board).rectangle([300, 120, 500, 680], fill=(242, 245, 254))  # a chart with a pale backdrop, top to bottom
    assert board_spot(board, (200, 150), 560)  # still room beside it: the board is white, not the backdrop
    tinted = parse_draw("circle 500 500 100 fill gold color dark red\npolygon 1 2 3 4 5 6 fill #228B22\n"
                        "text 500 700 HOME color red\nrect 10 10 50 50 fill sky blue")
    assert tinted[0][2] == "color=#8b0000 fill=#ffd700" and tinted[1][1] == [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    assert tinted[2] == ("text", [500.0, 700.0], "HOME") and draw_style(tinted[3][2]) == (None, "#87ceeb")
    ex = json.loads(excalidraw_clip(tinted))["elements"]
    assert ex[0]["backgroundColor"] == "#ffd700" and ex[0]["strokeColor"] == "#8b0000" and ex[1]["polygon"]
    from PIL import Image as _Im, ImageDraw as _Dr
    box = _Im.new("RGB", (200, 200), "white")
    _Dr.Draw(box).rectangle([50, 50, 150, 150], outline="black")
    _Dr.Draw(box).line([100, 50, 100, 150], fill="black")
    square = [(50, 50), (150, 50), (150, 150), (50, 150)]
    paint20 = [(0, 0, 0), (136, 0, 21), (185, 122, 87), (34, 177, 76), (153, 217, 234), (255, 255, 255)]
    assert [nearest_color(c, paint20) for c in ((139, 69, 19), (135, 206, 235), (34, 139, 34), (178, 34, 34))] == [2, 4, 3, 1]
    assert [nearest_color(c, paint20) for c in ((27, 67, 50), (15, 45, 30), (61, 61, 61), (250, 250, 250))] == [3, 3, 0, 5]  # Gemini's dark greens
    from PIL import Image, ImageGrab
    page = Image.new("RGB", (1000, 700), (32, 32, 32))  # Paint's dark surround, its white page, her task card on it
    page.paste((255, 255, 255), (100, 150, 900, 600))
    page.paste((10, 20, 40), (120, 250, 420, 450))
    grab, ImageGrab.grab = ImageGrab.grab, lambda bbox=None: page
    _hud_boxes[:] = [(120, 250, 420, 450)]
    try:
        assert paint_canvas((0, 0, 1000, 700)) == (104, 154, 896, 596)  # the whole page, not the part right of the card
    finally:
        ImageGrab.grab, _hud_boxes[:] = grab, []
    assert len(paint_fill_seeds(box, square)) == 2  # both halves of a box cut in two
    leaky = _Im.new("RGB", (200, 200), "white")
    _Dr.Draw(leaky).line([50, 50, 150, 50, 150, 150, 50, 150, 50, 120], fill="black")
    assert paint_fill_seeds(leaky, square) == []
    diamond = [(100, 40), (160, 100), (100, 160), (40, 100)]
    thin = _Im.new("RGB", (200, 200), "white")
    _Dr.Draw(thin).line(diamond + diamond[:1], fill="black")
    assert paint_fill_seeds(thin, diamond) == []  # a one-pixel diagonal line: Paint's fill slips through its steps
    _Dr.Draw(thin).line([(x + 1, y) for x, y in diamond + diamond[:1]], fill="black")
    assert len(paint_fill_seeds(thin, diamond)) == 1  # gone over the same way a pixel apart, as her pen does: it holds
    blob = [(round(100 + 60 * math.cos(t / 40 * 6.283) + 10 * math.sin(t / 40 * 18.85)),
             round(100 + 45 * math.sin(t / 40 * 6.283))) for t in range(41)]
    curvy = _Im.new("RGB", (200, 200), "white")
    for dx in (0, 1):
        _Dr.Draw(curvy).line([(x + dx, y) for x, y in blob], fill="black")
    assert len(paint_fill_seeds(curvy, blob)) >= 1  # a curvy blob, the same: every diagonal step sealed
    night = _Im.new("RGB", (200, 200), "black")
    _Dr.Draw(night).rectangle([50, 50, 150, 150], outline="yellow")
    assert len(paint_fill_seeds(night, square)) == 1  # a planet on a black sky fills too
    poured = box.copy()
    _Dr.Draw(poured).rectangle([51, 51, 99, 149], fill="gold")
    assert not fill_spilled(box, poured, square)
    _Dr.Draw(poured).rectangle([0, 0, 40, 200], fill="gold")
    assert fill_spilled(box, poured, square)  # colour outside the shape: undone  # a gap in the outline: never poured, or Paint floods the page
    small = fit_drawing(parse_draw("rect 300 300 200 200; line 300 300 400 200; line 500 300 400 200"))
    xs = [v for _, n, _ in small for v in (n[0::2] if _ != "rect" else [n[0], n[0] + n[2]])]
    assert round(min(xs)) == 520 and round(max(xs)) == 1060 and round(small[1][1][3]) == 60  # fills the canvas, centred
    assert not DRAW_JOB.search("make a new folder in documents") and not DRAW_JOB.search("open paint")
    # speak back: smart answers questions and trouble, does tasks quietly
    assert not speak_back("smart", "open spotify", "Opened Spotify.")
    assert not speak_back("smart", "Can you open Notepad?", "Opened Notepad.")
    assert not speak_back("smart", "search for flights to Goa", "Searching flights to Goa.")
    assert speak_back("smart", "what time is it", "It's five o'clock.")
    assert speak_back("smart", "open spotify", "I couldn't find Spotify on this PC.")
    assert speak_back("smart", "play lofi on youtube", "Which one should I play? Say one, two or three?")
    assert speak_back("smart", "read this", "The page says the meeting moved to Friday.")
    assert speak_back("smart", "मौसम कैसा है", "आज मौसम साफ़ है।") and speak_back("smart", "weather kaisa hai", "Sunny.")
    assert speak_back("smart", "I'm feeling tired today", "Take a short break.")
    assert not speak_back("smart", "youtube kholo", "Opened YouTube.") and not speak_back("smart", "गाना चलाओ", "Playing.")
    assert speak_back("smart", "kya time hai", "Five o'clock.")
    assert not speak_back("off", "what time is it", "Five o'clock.")
    assert speak_back("off", "delete my downloads", "That deletes 5 files. Say confirm or cancel.")
    assert speak_back("always", "open spotify", "Opened Spotify.") and not speak_back("smart", "open spotify", "")
    assert speak_back("smart", "click on the search bar", "Ready to type.")
    assert not sane_transcript("PowerShell Prompt", ["Anaconda PowerShell Prompt"], "the house")
    assert sane_transcript("open Spotify", ["Spotify"], "open spot if i") and sane_transcript("Spotify", ["Spotify"], "spotify")
    assert strip_wake_prefix("He is going home") == ("He is going home", False)
    # your own wake phrase: checked, learned word by word, and taken off the front of what Whisper heard
    assert check_wake_phrase("Hey Jarvis") is None and check_wake_phrase("Hey Zehen") is None
    assert all(check_wake_phrase(x) for x in ("hi", "hey", "open", "Hey you", "नूर", "Jarvis 2", "a b c d e"))
    assert wake_core("Hey Jarvis") == ["jarvis"] and wake_core("Okay Mister Robot") == ["mister", "robot"]
    assert wake_vosk_words({"wake_phrase": "Hey Jarvis"})[:4] == ["jarvis", "hey jarvis", "ok jarvis", "okay jarvis"]
    assert "hey sky dive" in wake_vosk_words({"wake_phrase": "hey skydive"})  # a word Vosk doesn't know, split
    assert wake_vosk_words({}) == WAKE_WORDS and wake_vosk_words({"wake_phrase": "Hey Zehen"}) == WAKE_WORDS
    assert say_wake("Just say Zehen.", {"wake_phrase": "Hey Jarvis"}) == "Just say Hey Jarvis."
    assert say_wake("Just say Zehen.", {}) == "Just say Hey Zehen."
    lw = Voice.__new__(Voice)
    lw.words = wake_vosk_words({"wake_phrase": "Okay Mister Robot"})
    assert lw._wake_start(["mister", "robot", "open"]) and lw._wake_start(["hey", "mister", "robot"])
    assert not lw._wake_start(["mister", "open"])
    try:
        set_wake("Hey Jarvis")
        assert strip_wake_prefix("Hey, Jarvis. Open Notepad") == ("Open Notepad", True)
        assert strip_wake_prefix("Jervis, what time is it?") == ("what time is it?", True)
        assert strip_wake_prefix("Jarvis") == ("", True)
        assert strip_wake_prefix("open notepad") == ("open notepad", False)
        assert strip_wake_prefix("Hey Zehen, open Spotify") == ("Hey Zehen, open Spotify", False)  # Zehen no longer
        set_wake("Okay Mister Robot")
        assert strip_wake_prefix("OK, Mister Robot, play some music") == ("play some music", True)
        assert strip_wake_prefix("Mr. Robot play some music") == ("play some music", True)
        set_wake("Hey Zehen")
        assert WAKE_CORE == [] and strip_wake_prefix("Hey Zehen, open Spotify") == ("open Spotify", True)
        set_wake("Hey skydive")  # your own phrase, said twice: woken, nothing to do (it once opened Spotify)
        assert strip_wake_prefix("Skydive, Hey Skydive") == ("", True)
        assert strip_wake_prefix("Hey Skydive, Open your browser and search about YouTube.") == \
            ("Open your browser and search about YouTube.", True)
        assert WEB_FAIL.search("I seem to be encountering an error. Can I try something else for you?")
        assert WEB_FAIL.search("I encountered an error doing what you asked.") and not WEB_FAIL.search("Tokyo")
        assert strip_wake_prefix("Space Skydive.") == ("", True)  # Whisper's "hey": just woken, not "play Space Skydive"
        assert strip_wake_prefix("Play Skyline") == ("Play Skyline", False)  # a request near the name stays one
        set_wake("Hey Zehen")
    finally:
        set_wake(DEFAULT_WAKE)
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
    assert vision_ok(gem) and vision_ok(groq) and not vision_ok({}) and not vision_ok({**gem, "vision": False})
    assert cloud_ears(groq) and not cloud_ears(gem) and not cloud_ears({}) and cloud_ears({"llm": {"api_key": "sk-" + "x" * 40}})
    assert not vision_ok({"llm": {**groq["llm"], "vision": False}}) and not vision_ok({**groq, "vision": False})
    assert _has_image([{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]}])
    assert not _has_image([{"role": "user", "content": "hi"}])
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
        assert "Error 404" in screen and image.startswith("data:image/jpeg")  # Groq sees it through its picture model
        lt.cfg = {"llm": {**groq["llm"], "vision": False}}
        screen, image = lt._look("summarise this page")
        assert "Error 404" in screen and image is None  # pictures kept local: words only
        screen, image = lt._look("open spotify")
        assert "Error 404" not in screen and image is None  # not about the screen: nothing is read or sent
    finally:
        globals().update(real)

    # the task list under the pill, and text that fits
    assert fit("Opening youtube, then playing the first video", 24) == "Opening youtube, then…"
    assert fit("Scrolling", 24) == "Scrolling" and mix("#000000", "#ffffff", 0.5) == "#808080"
    lt = Tracker(None, {}, start=False)
    lt._do = lambda kind, v, confirmed=False: "no video here" if v == "second" else None
    lt._run_steps([{"open_url": "https://www.youtube.com"}, {"wait": "0"}, {"play": "first"}, {"play": "second"}])
    assert [(x["text"], x["state"]) for x in lt.steps] == [
        ("Opening youtube.com", "done"), ("Playing the first video", "done"), ("Playing the second video", "fail")]

    # your AI apps: who gets which request, found how, and the answer read back
    both = ("claude", "antigravity")
    assert ai_route("ask Claude to write a cover letter", "zehen", both) == ("claude", "write a cover letter", True)
    # ChatGPT and Gemini in her browser: by name once connected, as the picked route, or when no app is here
    web = ("claude", "antigravity", "chatgpt", "gemini")
    assert ai_route("ask ChatGPT to write a poem about rain", "hybrid", web) == ("chatgpt", "write a poem about rain", True)
    assert ai_route("Chat GPT, what's a good name for my cat?", "hybrid", web)[:2] == ("chatgpt", "what's a good name for my cat?")
    assert ai_route("ask Gemini what the weather means for hiking", "zehen", web)[0] == "gemini"
    assert (ai_route("ask Gemini what the weather means for hiking", "zehen", both) or ("",))[0] != "gemini"  # not connected
    assert ai_route("write an email to my boss saying I'm late", "chatgpt", web)[0] == "chatgpt"
    for said in ("Hello, which tabs you can see open in my desktop.", "what apps are running right now",
                 "can you see my screen and tell me what's there", "what's on my screen right now"):
        assert ai_route(said, "gemini", web) is None, said  # about this PC: she reads it herself
    assert ai_route("write a short blog post about remote work for my team", "gemini", web)[0] == "gemini"
    assert ai_route("write an email to my boss saying I'm late", "hybrid", ("gemini",))[0] == "gemini"
    assert ai_route("open notepad and type hello", "gemini", web) is None  # working the PC stays with ZEHEN
    assert ai_switch("use chat gpt") == "chatgpt" and ai_switch("switch to Gemini from now on") == "gemini"
    assert CLEAR_DRAWING.fullmatch("delet this painting") and CLEAR_DRAWING.fullmatch("clear the canvas")
    assert not CLEAR_DRAWING.fullmatch("delete the sun") and not CLEAR_DRAWING.fullmatch("remove the tree from the painting")
    now = datetime.datetime(2026, 12, 17, 22, 30)  # a Thursday night
    assert parse_when("tomorrow at 4 pm for 30 minutes", now)[:2] == (datetime.datetime(2026, 12, 18, 16, 0), 30)
    assert parse_when("at 4", now)[0] == datetime.datetime(2026, 12, 18, 16, 0)  # 4 pm, and today's is gone
    assert parse_when("in 10 minutes to stretch", now) == (datetime.datetime(2026, 12, 17, 22, 40), None, "to stretch")
    assert parse_when("on monday at 9:30 am", now)[0] == datetime.datetime(2026, 12, 21, 9, 30)
    assert parse_when("on the 5th of january at noon", now)[0] == datetime.datetime(2027, 1, 5, 12, 0)
    assert parse_when("about the budget", now)[0] is None
    for said, kind in (("Email Rahul saying the invoice is ready", "mail"), ("Message Mom on WhatsApp I'll be late", "wmsg"),
                       ("Call Mom on WhatsApp", "wcall"), ("Open WhatsApp and call Mom", "wcall"),
                       ("Remind me at 5 pm to call the bank", "remind"), ("Mom's number is 98765 43210", "save"),
                       ("Book a call with Priya tomorrow at 4 pm for 30 minutes", "meet"), ("What are my reminders", "reminders"),
                       ("Rahul's email is rahul dot sharma at gmail dot com", "save"), ("Cancel my reminders", "unremind")):
        assert (parse_comm(said) or {}).get("kind") == kind, said
    for said in ("call the function again with new data", "open gmail", "Draw a village in Paint", "Send it", "email",
                 "call me back", "message me"):
        assert parse_comm(said) is None, said
    assert parse_comm("Video call Rahul")["video"] and parse_comm("Email Rahul saying the invoice is ready")["msg"] == "the invoice is ready"
    assert spoken_email("rahul dot sharma at gmail dot com") == "rahul.sharma@gmail.com" and spoken_email("hello there") is None
    assert phone_digits("98765 43210") == "919876543210" and phone_digits("+1 415 555 0100") == "14155550100" and not phone_digits("42")
    assert parse_comm("Hello, Call Mom on the WhatsApp.") == {"kind": "wcall", "video": "", "who": "Mom"}
    assert yes_no("hello call here") == "yes" and yes_no("send it") == "yes" and yes_no("no don t send") == "no"
    assert yes_no("call mom on whatsapp now please") == "" and parse_comm("Hello. Call here.") is None
    assert wa_row_is("View status Mom 9:34 pm Hi", "mom") and wa_row_is("Mom 9:34 pm", "My Mom")
    assert not wa_row_is("4 unread messages SEM_VIII 10:55 am ~ Abid Momin & Mom are also in", "Mom")
    assert not wa_row_is("Momin Mariyam 9:00 am", "mom") and not wa_row_is("", "mom")
    assert parse_comm("Hello. Call Mom. Thank you Mom.") == {"kind": "wcall", "video": "", "who": "Mom"}
    assert parse_comm("Hello, delete your saved memory.")["kind"] == "forget" and parse_comm("forget everything")["kind"] == "forget"
    assert parse_comm("Hello, Open WhatsApp, Call Mom.") == {"kind": "wcall", "video": "", "who": "Mom"}
    assert parse_comm("Hello. Call on open whatsapp and call mom.") == {"kind": "wcall", "video": "", "who": "mom"}
    assert split_send("your Hawaii and send it") == ("your Hawaii", True) and split_send("hello, send it.") == ("hello", True)
    assert split_send("send it") == ("send it", False) and split_send("the email to send") == ("the email to send", False)
    assert quick_command("type hi how are you and send it", [])[1] == [{"type": "hi how are you"}, {"send": ""}]
    assert quick_command("send it", [])[1] == [{"send": ""}] and quick_command("type hello", [])[1] == [{"type": "hello"}]
    assert SEND_BUTTON.fullmatch("Send") and SEND_BUTTON.fullmatch("Send \u202a(Ctrl-Enter)\u202c") and not SEND_BUTTON.fullmatch("Send document")
    assert NOT_CHAT.search("whisper-large-v3") and NOT_CHAT.search("text-embedding-004") and not any(
        NOT_CHAT.search(m) for m in ("llama-3.3-70b-versatile", "gemini-flash-latest", "openai/gpt-oss-120b", "qwen3:4b"))
    assert light_ink(CYAN) == L_CYAN and light_ink(TEXT) == INK and light_ink(CARD) == "#232839"
    assert 0x18 < int(light_ink("#0f3a46")[1:3], 16) < 0x40 and light_ink(KEY) == KEY and light_ink("red") == "red"
    assert parse_comm("Hello Cut the call.")["kind"] == "hangup" and parse_comm("hang up")["kind"] == "hangup"
    assert parse_comm("end the whatsapp call")["kind"] == "hangup" and parse_comm("call mom") ["kind"] == "wcall"
    assert contact_key("My Mom") == "mom" and parse_comm("Hello, C Call Mom.") == {"kind": "wcall", "video": "", "who": "Mom"}
    assert parse_comm("Hello! Hello! Mom's number is 968704265") == {"kind": "save", "who": "Mom", "v": "968704265"}
    assert "dates=20261218T160000%2F20261218T163000" in calendar_link("Call", datetime.datetime(2026, 12, 18, 16, 0))
    assert mail_link("a@b.co", "Hi there", "Hi there") == "https://mail.google.com/mail/?view=cm&fs=1&to=a%40b.co&su=Hi%20there&body=Hi%20there"
    assert mail_subject("The invoice is ready. Please pay by Friday.") == "The invoice is ready"
    assert CONNECT_BROWSER.fullmatch("connect my browser") and CONNECT_BROWSER.fullmatch("please connect to chatgpt")
    assert not CONNECT_BROWSER.fullmatch("connect my phone to wifi")
    # an answer is finished only once Stop is gone and its words hold still
    assert web_settled("", False, "", 0, True) == (False, 0) and web_settled("ChatGPT said: Thinking…", False, "", 0, True)[0] is False
    assert web_settled("Tokyo.", True, "Tokyo.", 3, True) == (False, 4)  # still writing
    assert web_settled("Tokyo.", True, "Tokyo.", 19, True) == (True, 20)  # a stale Stop button in a minimized tab
    assert web_settled("Tokyo.", False, "Tok", 0, True) == (False, 0) and web_settled("Tokyo.", False, "Tokyo.", 0, True) == (True, 1)
    assert web_settled("Tokyo.", False, "Tokyo.", 1, False) == (False, 2)  # never saw Stop: waits longer
    assert "__z.read" not in WEB_JS and WEB_JS.rstrip().endswith("})();") and BROWSER_DIR.parent == DATA
    assert ai_route("tell anti-gravity to fix the failing tests", "hybrid", ())[:2] == ("antigravity", "fix the failing tests")
    assert ai_route("Claude, what's a good name for my cat?")[:2] == ("claude", "what's a good name for my cat?")
    for mine in ("open Claude", "open spotify", "use cloud storage", "write hello in notepad", "what time is it",
                 "play lofi music on youtube", "close antigravity"):
        assert ai_route(mine, "hybrid", both) is None, mine  # PC things stay with ZEHEN
    assert ai_route("fix the bug in my login page", "hybrid", both) == ("antigravity", "fix the bug in my login page", False)
    assert ai_route("write an email to my boss saying I'm late", "hybrid", both)[0] == "claude"
    assert ai_route("fix the bug in my login page", "claude", both)[0] == "claude"  # you picked one: it does all
    assert ai_route("fix the bug in my login page", "hybrid", ("claude",))[0] == "claude"  # the one that's here
    assert ai_route("fix the bug in my login page", "zehen", both) is None
    assert ai_route("fix the bug in my login page", "hybrid", ()) is None
    assert ai_route("what is the capital of Peru", "antigravity", both) == ("antigravity", "what is the capital of Peru", False)
    assert ai_route("explain how black holes form", "claude", both)[0] == "claude"  # your plan answers
    for mine in ("open youtube and play the first video", "write hello in notepad", "scroll down a bit",
                 "turn the volume up", "can you close this window"):
        assert ai_route(mine, "antigravity", both) is None, mine  # working the PC is still hers
    assert model_name("Gemini 4 Carbon High For your hardest, long-horizon tasks") == "Gemini 4 Carbon High"
    ms = [model_name("Gemini 4 Neon Medium New"), "Gemini 4 Carbon High", "Gemini 4 Flash Low"]
    assert ms[0] == "Gemini 4 Neon Medium" and pick_model(ms, "fast") == 2 and pick_model(ms, "best") == 1
    assert pick_model(ms, "Gemini 4 Neon Medium") == 0 and pick_model(ms, "nope") is None
    for hi in ("how are you", "hi, how are you?", "hello how are you doing today", "thank you so much", "good morning zehen"):
        assert ai_route(hi, "antigravity", both) is None, hi  # small talk: she answers at once
    assert ai_route("open my Cloud AI app and see what limit I have", "antigravity", both)[0] == "claude"
    assert ai_route("I'm talking about the Cloud AI app. Open it and tell me what limits I have.", "antigravity", both)[0] == "claude"
    assert ai_route("hey what is quantum computing", "antigravity", both)[0] == "antigravity"
    assert ai_route("yes yes yes yes", "antigravity", both) is None  # noise, not a job
    assert LOOK_Q.search(fold("white screen you can see")) and not LOOK_Q.search(fold("write a poem"))
    assert ai_route("can you play this video of our station channel", "antigravity", both) is None
    assert ai_route("I'm closing the tab", "antigravity", both) is None
    assert ai_route("what video you can see on my screens", "antigravity", both)[0] == "antigravity"
    vn = ["close call (freestyle) by JANI 135,421 views 5 days ago 4 minutes, 18 seconds",
          "JANI - Kabhi Nahi (Official Music Video) by JANI 2M views 1 year ago 3 minutes, 35 seconds",
          "Jani mashup by DJ 10K views 2 weeks ago 5 minutes"]
    assert video_title(vn[0]) == "close call (freestyle)" and video_title(vn[1]) == "JANI - Kabhi Nahi (Official Music Video)"
    for said, want in (("2", 1), ("two", 1), ("the second one", 1), ("number three", 2), ("kabhi nahi", 1),
                       ("close call", 0), ("open notepad", None)):
        assert video_pick(said, vn) == want, said
    assert choice_question(vn).startswith("I found these. One: close call (freestyle). Two: JANI - Kabhi Nahi")
    assert site_word("https://www.youtube.com/results?search_query=x") == "youtube"
    assert site_word("https://en.wikipedia.org/wiki/X") == "wikipedia" and site_word("https://bbc.co.uk") == "bbc"
    for me in ("how you work", "what stuff can you do for me", "tell me about yourself please"):
        assert ai_route(me, "antigravity", both) is None, me  # about her: she answers herself
    for said, to in (("now let's use anti-gravity, right?", "antigravity"), ("use Claude", "claude"),
                     ("switch to Claude from now on", "claude"), ("ok go back to hybrid", "hybrid"),
                     ("use auto mode", "hybrid"), ("use Claude to write a poem", None), ("use cloud storage", None),
                     ("open antigravity", None)):
        assert ai_switch(said) == to, said
    assert ai_apps([("Antigravity", "electron.app.Antigravity"), ("Antigravity", "Google.Antigravity"),
                    ("Antigravity IDE", "Google.AntigravityIDE"), ("Claude", "Claude_x!Claude"), ("Notepad", "n")]) == {
        "antigravity": "Google.Antigravity", "claude": "Claude_x!Claude"}
    txt = lambda n: ("TextControl", n, None)
    chat_ui = [txt("older question"), txt("Answer to that"), ("GroupControl", "Response actions", None),
               txt("Fix the failing tests please"), ("ButtonControl", "Undo to this point", None),
               ("ButtonControl", "Worked for 9s", None), txt("Fixed 2 tests in auth.py."), txt("Fixed 2 tests in auth.py."),
               txt("All 40 pass now."), ("ComboBoxControl", "Message input", None)]
    real_ag = _ag_controls
    globals()["_ag_controls"] = lambda h: chat_ui
    try:
        assert ag_reply(1, "Fix the failing tests please") == (False, "Fixed 2 tests in auth.py. All 40 pass now.")
        chat_ui.insert(-1, ("GroupControl", "Response actions", None))
        assert ag_reply(1, "Fix the failing tests please") == (True, "Fixed 2 tests in auth.py. All 40 pass now.")
        assert ag_reply(1, "never asked") == (None, "")  # not in the chat: she stops waiting for it
        btn = lambda n: ("ButtonControl", n, None)
        chat_ui[:] = [txt("do my verification."), txt("just now"), btn("Copy"), btn("Undo to this point"),
                      txt("Agent said"), txt("Checking."),
                      ("GroupControl", "Response actions", None), btn("Copy"), txt("just now"),
                      btn("Running search ZEHEN for verification references 31s")]
        assert ag_reply(1, "do my verification.") == (False, "")  # a step row isn't the end
        chat_ui += [btn("Worked for 40s"), txt("All verified."), ("GroupControl", "Response actions", None), btn("Good response"),
                    txt("just now"), ("ComboBoxControl", "Message input", None), txt("Gemini 4 Flash Low")]
        assert ag_reply(1, "do my verification.") == (True, "All verified.")
        chat_ui[:] = [txt("do it"), btn("Undo to this point"), btn("Worked for 52s"), txt("User cancelled agent execution."),
                      ("GroupControl", "Response actions", None), ("ComboBoxControl", "Message input", None)]
        assert ag_reply(1, "do it") == (True, "Stopped.")
        chat_ui[:] = [txt("hi there"), btn("Undo to this point"), btn("Worked for 2s"), txt("Agent working"), txt("Hello!"), ("GroupControl", "Response actions", None),
                      ("ComboBoxControl", "Message input", None), btn("Cancel (Ctrl+D)")]
        assert ag_reply(1, "hi there") == (False, "Hello!")  # its Cancel button is up: still working
        chat_ui.pop()
        assert ag_reply(1, "hi there") == (True, "Hello!")
        chat_ui[:] = [txt("which model?"), txt("(Asked by voice through ZEHEN, my assistant...)"), txt("just now"),
                      btn("Copy"), btn("Undo to this point"), btn("Worked for 3s"), txt("I run on my own brain."),
                      ("GroupControl", "Response actions", None), ("ComboBoxControl", "Message input", None)]
        assert ag_reply(1, "which model?") == (True, "I run on my own brain.")
        chat_ui[:] = [txt("tell me the research"), txt("What's on my screen (YouTube)"), txt("Only Dose")]
        assert ag_reply(1, "tell me the research") == (False, "")  # still being drawn: her screen text isn't an answer
        chat_ui += [btn("Undo to this point"), btn("Worked for 9s"), txt("Skydive is trending."), ("GroupControl", "Response actions", None),
                    ("ComboBoxControl", "Message input", None), ("GroupControl", "Notifications", None),
                    txt("tell me the research"), txt("pop-up text")]
        assert ag_reply(1, "tell me the research") == (True, "Skydive is trending.")  # not the pop-up below the box
        chat_ui[:] = [txt("is zehen good"), btn("Undo to this point"), txt("Thinking for 1s (Asked by voice through ZEHEN)"),
                      btn("Worked for 4s"), txt("Yes."), ("GroupControl", "Response actions", None)]
        assert ag_reply(1, "is zehen good") == (False, "")  # the read never reached the message box: not finished
        chat_ui.append(("ComboBoxControl", "Message input", None))
        assert ag_reply(1, "is zehen good") == (True, "Yes.")
        chat_ui[:] = [txt("tell me about skydive"), btn("Undo to this point"), txt("Thinking 15s ›"),
                      txt("like that? What's on my screen (ZEHEN): 0)"), ("GroupControl", "Response actions", None),
                      ("ComboBoxControl", "Message input", None)]
        sent = 'tell me about skydive or things like that?\n\nWhat\'s on my screen (ZEHEN):\n"""\n0)\n"""'
        assert ag_reply(1, "tell me about skydive", sent) == (False, "")  # its changeover moment: not an answer
        chat_ui.insert(4, txt("Skydive watches your screen live."))
        chat_ui.insert(4, btn("Worked for 15s"))
        assert ag_reply(1, "tell me about skydive", sent) == (True, "Skydive watches your screen live.")
        ask = "how are you? Can you do research on skydive or our Zehen is perfect?"
        chat_ui[:] = [txt(ask), btn("Undo to this point"), btn("Worked for 9s"),
                      txt("or our Zehen is perfect? (Asked by voice through ZEHEN, my assistant, who says your reply "
                          "aloud. Be fast: the answer first, in one to three short plain sentences, no markdown unless ask"),
                      ("GroupControl", "Response actions", None), ("ComboBoxControl", "Message input", None)]
        assert ag_reply(1, ask, ask + AI_BRIEF) == (False, "")  # her own words, however they're cut: never the answer
        chat_ui[:] = [txt(ask), btn("Undo to this point"), txt("Thinking 9s"), ("GroupControl", "Response actions", None),
                      ("ComboBoxControl", "Message input", None)]
        assert ag_reply(1, ask, ask + AI_BRIEF) == (False, "")  # active "Thinking 9s" step: not finished
        # Direct/fast reply without any "Worked for Xs" accordion (the exact screenshot case): finishes immediately!
        chat_ui[:] = [txt("Hi, how are you?"), txt("(Asked by voice through ZEHEN...)"), txt("just now"),
                      btn("Copy"), btn("Undo to this point"),
                      txt("Doing great, thanks for asking! How can I help you today?"),
                      ("GroupControl", "Response actions", None), btn("Copy"), btn("Good response"),
                      ("ComboBoxControl", "Message input", None)]
        assert ag_reply(1, "Hi, how are you?", "Hi, how are you?" + AI_BRIEF) == (
            True, "Doing great, thanks for asking! How can I help you today?")
        # Polite stop phrase ("Okay, now stop it.") stops an active AI job immediately
        stop_t = Tracker(None, {}, start=False)
        stop_t.ai_job = {"app": "claude", "t0": 0.0, "cancel": threading.Event(), "hwnd": None}
        assert stop_t._agent("Okay, now stop it.") == "Okay, stopped." and stop_t.ai_job is None
        # her other name gets the secret line; with a request after it, the request is what runs
        assert stop_t._agent("Hey Nur") in SECRET_REPLIES and stop_t._agent("Is your name Nour?") in SECRET_REPLIES
        assert stop_t._agent("Nour, stop") not in SECRET_REPLIES
        # brain mode: "ask Claude to <a PC task>" is planned round by round by the app (a fake one here) and done by ZEHEN
        rounds, brain_t = [], Tracker(None, {}, start=False)
        brain_t.ai_have = lambda: {"claude"}
        replies = iter(["SAY: Opening it.\nDO: wait 0\nDONE: no", "SAY: Spotify is open.\nDONE: yes"])
        brain_t._brain_chat = lambda key, msgs: (rounds.append((key, len(msgs))), next(replies))[1]
        assert brain_t._agent("Ask Claude to open Spotify") == "Spotify is open."
        assert rounds == [("claude", 2), ("claude", 4)] and brain_t.last_acts == [{"wait": "0"}]
        g, plans = globals(), iter(['{"say": "On it", "do": [{"wait": "0"}], "done": false}',
                                    '{"say": "Lined them up.", "do": [{"wait": "0"}], "done": true}'])
        own_chat, g["chat"] = g["chat"], lambda cfg, msgs, note=None: (rounds.append(("zehen", len(msgs))), next(plans))[1]
        try:  # her own planner: a round whose actions print nothing does not end a task it says isn't done
            rounds.clear()
            assert brain_t._agent("line up the open windows neatly side by side") == "Lined them up."
            assert rounds == [("zehen", 2), ("zehen", 4)], rounds
        finally:
            g["chat"] = own_chat
        assert WEB_LABEL.sub("", "Read the guide (opens in a new window) here.\nOpens in a new window") == "Read the guide here.\n"
        brain_t.cfg["ai_brain"] = "off"  # switched off: the same request is not planned by the app
        brain_t._hand_off = lambda key, req: f"handed {key}: {req}"
        assert brain_t._agent("Ask Claude to open Spotify") == "handed claude: open Spotify"
        # Live step extraction, standalone "and Zehen." wake strip, and Claude telemetry parser
        assert strip_wake_prefix("and Zehen.") == ("", True)
        step_probe = []
        chat_ui[:] = [txt("research skydive"), btn("Undo to this point"),
                      btn('Searching "skydive" AI assistant 11s'), ("ComboBoxControl", "Message input", None),
                      btn("Cancel (Ctrl+D)")]
        assert ag_reply(1, "research skydive", out_step=step_probe) == (False, "") and "Searching" in step_probe[-1]
        chat_ui[:] = [txt("look at my screen"), btn("Undo to this point"),
                      btn("Error Your AI credits balance is too low to continue."), txt("Error ID: 82cc-3-2008"),
                      ("GroupControl", "Response actions", None), txt("Insufficient AI Credits"),
                      ("ComboBoxControl", "Message input", None)]
        assert ag_reply(1, "look at my screen") == (True, NO_CREDITS)  # out of credits: she answers it herself
        ct = parse_claude_telemetry([
            "What's up next, priyanshu?",
            "@ 5-hour limit reached Get more usage to keep working • Resets at4:10 PM",
            "opus 5.5", "High v"])
        assert ct["user"] == "priyanshu" and ct["limited"] and ct["reset"] == "4:10 PM" and "Opus 5.5 High" in ct["model"], ct
        assert "Claude" in spoken_summary("Your Claude 5-hour limit resets at 4:10 PM.", "what is my Claude limit?")
    finally:
        globals()["_ag_controls"] = real_ag
    said = spoken_summary("I can see your code editor with the ZEHEN project open. Antigravity is idle. "
                          "Three tests failed. ```x = 1``` The rest pass. And more.")
    assert said == "I can see your code editor with the ZEHEN project open. Three tests failed. The rest pass.", said
    assert spoken_summary("") == "Done."
    # Claude window: never her own brief, the usage banner or a step still running as the answer
    shot = SimpleNamespace(size=(1000, 1000))
    row = lambda t, y: (t, (300, y, 900, y + 20), 1.0)
    sent_c = "Riel, Mona Lisa." + AI_BRIEF
    seen = [row("Riel, Mona Lisa.", 100), row("(Asked by voice through ZEHEN, my assistant, who says your reply", 130),
            row("For real work, do it, then say in one line what you did.)", 160), row("(T)", 200),
            row("The Mona Lisa is a portrait by Leonardo da Vinci.", 230), row("You've used 97% of your weekly limit", 800),
            row("Get more usage", 820)]
    assert claude_reply(shot, "real mona lisa", sent_c, seen) == "The Mona Lisa is a portrait by Leonardo da Vinci."
    assert CLAUDE_STEP_TAIL.search(claude_reply(shot, "what's my ram", "what's my ram",
                                                [row("I'll check your memory now.", 300), row("(T) • Checking computer status 6s >", 330)]))
    assert all(MEMORY_JUNK.search(x) for x in (
        "Riel, Mona Lisa. => Be fast: the answer first, in one to three short plain sentences",
        "Create a new Google sheet file => (T) You've used 97 percent of your weekly limit Get more usage x",
        "What's MyRAM is using? => I'll check your computer's memory usage now. (T) • Checking computer status 6s > You've"))
    assert not MEMORY_JUNK.search("My laptop. => Your HP Victus laptop runs Windows 11, has 16 GB RAM.")
    brief_echo = ("Thinking for 2s (Asked by voice through ZEHEN, my assistant, who says your reply aloud as her own. "
                  "Be fast: the answer first, in one to three short plain sentences, no markdown or lists unless I ask.")
    assert spoken_summary(brief_echo, "is zehen good?" + AI_BRIEF) == "Done."  # her own message is never said
    assert spoken_summary(brief_echo + " Skydive streams your screen live.", "is zehen good?" + AI_BRIEF) == \
        "Skydive streams your screen live."
    from PIL import ImageDraw, ImageFont
    a_pic, b_pic = Image.new("RGB", (800, 450), "white"), Image.new("RGB", (800, 450), "white")
    ImageDraw.Draw(b_pic).line([(400, 200), (400, 218)], fill="black", width=2)  # a blinking text cursor
    assert image_change(a_pic, b_pic) < 0.03 and image_change(a_pic, a_pic) == 0
    ImageDraw.Draw(b_pic).text((100, 100), "Canberra is the capital", fill="black",
                               font=ImageFont.load_default(size=28))  # new words
    assert image_change(a_pic, b_pic) > 0.03 and image_change(a_pic, None) == 255
    assert end_of_turn(b"") is None and end_of_turn(b"\0\0" * 8000, load=False) in (None, True, False)
    try:
        aec = EchoCanceller()
        aec.played(np.zeros(2400, np.float32), 24000)
        out = [aec.clean(b"\1\0" * 512) for _ in range(3)]
        assert all(len(o) == 1024 for o in out)  # same length in, same length out
    except ImportError:
        pass  # no livekit: she still hears you, talking over her needs "Zehen"
    assert len(BUDDY_MOVES) >= 200 and {m[1] for m in BUDDY_MOVES} == {"solo", "duo", "split", "merge", "work"}
    for topic in _TOPICS:  # between games the pair chat
        assert all(len(mv_chat(t, 4.5, {"topic": topic, "first": 1})[0]) == 2 for t in (0.0, 1.7, 4.4))
    for name, kind, D, fn, v in BUDDY_MOVES:  # every act plays start to end, and stays inside the buddy's window
        out = "far" in v or name == "hide and seek"  # (unless it goes out over the screen)
        for t in (0.0, D * 0.37, D * 0.81, D - 1e-3):
            bods, things = fn(t, D, v)
            assert (len(bods) == 1 if kind == "solo" else 1 <= len(bods) <= 2) and all(abs(b["x"]) + b["k"] < (60 if out else 5.2) and -4.5 < b["y"] < 0.6 for b in bods), (name, v, t)
            assert all(abs(q[1]) < (60 if out else 5.2) and (-15 if out else -5.5) < q[2] < 3 for q in things), (name, v, t)
    hb, hp, outs = far_split([_B(), _B(x=20.0, floor=True)], [("ball", 20.3, .5, .2, (1, 2, 3)), ("ball", 1, 0, .2, (1, 2, 3)),
                                                              ("ball", -30, -2, .2, (1, 2, 3))])
    assert hb[1]["away"] and outs[0] is None and outs[1][0] == 20.0 and outs[1][2][0]["twin"] and len(outs[1][3]) == 1
    assert len(hp) == 1 and outs[2][0] == -30 and outs[2][3][0][1] == 0  # a ball alone gets a window of its own
    for w in "ab":
        for e in ("found", "home free"):
            pl = _seek_plan({"who": w, "end": e}, None, random.Random(3))
            assert all(k1[0] >= k0[0] for tr in pl["keys"] for k0, k1 in zip(tr, tr[1:])), (w, e)
    assert len(mv_split(1.29, 1.3, {"style": "ease"})[0]) == 2 and len(mv_merge(1.09, 1.1, {"style": "rush"})[0]) == 1
    art = BuddyArt(1.25)
    every = [("ball", 1, -1, .2, (1, 2, 3)), ("note", 1, -1, .3, (1, 2, 3), 1), ("star", 1, -1, .3, (1, 2, 3), 1),
             ("bubble", 0, -2, .4, 1), ("puff", 1, 0, .3, 1), ("glow", 0, -2, .14, (1, 2, 3)),
             ("balloon", 1, -2, .4, (1, 2, 3), .5, -.6), ("balloon", -1, -2, .6, (1, 2, 3), None, None, .1),
             ("z", 1, -1, .2, 1), ("shadow", 1, GROUND, .3, 1), ("bat", -2, .2, 40, 1, 1), ("paddle", 0, .2, -70, .55, 1),
             ("stumps", -3.6, .5, 1), ("table", -1.6, -.4, .35, 1), ("hoop", -4.1, -2.3, 1, .3, 1),
             ("rope", -.4, .3, -1.7, .3, .2, 1), ("disc", 0, -1.5, 10, (1, 2, 3), 1), ("burst", -1, -1.8, .9, .3, (1, 2, 3)),
             ("book", 0, .9, 1, .5, (1, 2, 3), 1), ("easel", 2, .7, 1), ("brush", .8, .15, 115, .75, 1, (1, 2, 3)),
             ("drops", 0, 0, [(.5, -.5, 2, -1, .05, (1, 2, 3), 1, False), (1, .97, 0, 0, .05, (1, 2, 3), 1, True)], 1),
             ("gum", 0, .3, .45, .02, .8, 0, (1, 2, 3)), ("gum", 0, .3, 0, 0, .9, 1, (1, 2, 3)),
             ("laptop", 1.3, GROUND, 1, 1, 7.5, .5, 1, 1), ("plant", -1.15, GROUND, 1, .8, 1, (1, 2, 3), .05),
             ("flower", 1, -.5, .3, (1, 2, 3), 1, 10),
             ("goal", -3.5, -1, .3, 1)]
    for k in range(3):  # two bodies, every toy, her voice on the mouth: a picture with something in it
        img = art.frame(k * 0.03, {"bodies": [_B(mouth="grin", spots=[(.3, -.2, .17, (1, 2, 3), 1)]),
                                              _B(x=DUO_B, k=DUO_K, mirror=True, mouth="talk", talk=1),
                                              _B(x=2.6, k=DUO_K, eyes="sad", mouth="frown", twin=True)],
                                   "props": every, "kind": "life", "t": 0.0, "ball": (0, 0), "mode": "speaking",
                                   "level": 0.0, "voice": (0.8, 1800.0, 0.05), "tip": None, "calm": False, "home": True}, 18.75)
    assert img.shape == (art.N, art.N, 4) and img[..., 3].max() == 255 and (img[..., 3] > 0).mean() < 0.6
    assert art.frame(1.0, {"bodies": [_B()], "props": [], "kind": "idle", "t": 0.0, "ball": (0, 0), "mode": "idle",
                           "level": 0.0, "voice": None, "tip": None, "calm": True, "home": True}, 18.75).shape[2] == 4
    assert not any(k.startswith("1:") for k in art.sm)  # the twin merged back: its state is gone
    deal = HUD.__new__(HUD)
    picks = [deal._deck("t", "abcde") for _ in range(30)]
    assert all(sorted(picks[i:i + 5]) == list("abcde") for i in range(0, 30, 5))  # each once a round
    assert all(x != y for x, y in zip(picks, picks[1:]))  # never twice running
    assert {m[0] for m in BUDDY_MOVES} >= set(HUD._TAPS + HUD._GAMES + HUD._BREAKS + HUD._WORK)  # every act exists
    assert set(HUD._ROUNDS) == set(HUD._GAMES)
    assert parse_comm("what's up my mom said call her when you get free and remind me at 6 pm")["before"] == \
        "my mom said call her when you get free"  # what to remember came before "remind me"
    life = HUD.__new__(HUD)
    life.s, life.W, life.H, life._easing = 1.0, 1920, 1080, False
    life._decks = {"games": {"left": ["cricket"], "last": None}}
    t_ = 1000.0
    life._life = {"act": None, "t0": t_, "speed": 1.0, "duo": True, "next": t_, "flip": False, "q": 1e18, "seen": t_,
                  "away": True, "busy_at": t_, "idle": 0.0, "games": 0, "after": 30.0, "fidget": 1e18}
    acts, gaps, bats = [], 0, []
    while len(acts) < 9 and t_ < 1600:
        life._life["busy_at"] = t_  # never tired
        pose = life.buddy_life(t_, "idle", False)
        a_ = life._life["act"]
        if a_ and (not acts or acts[-1] is not a_):
            acts.append(a_)
        gaps += 1 <= len(acts) <= 5 and a_ is None
        if 2 <= len(acts) <= 5:
            bats.append(next((p[5] for p in pose["props"] if p[0] == "bat"), 0.0))
        t_ += 0.25
    assert not gaps and bats and min(bats) == 1.0, (gaps, min(bats or [0]))  # the bat never leaves mid-over
    names = [a[0] for a in acts]
    assert names[:7] == ["cricket"] * 6 + [names[6]] and names[6] in HUD._BREAKS, names  # an over, then a break
    assert len({a[4]["col"] for a in acts[:6]}) == 1  # the same ball all over
    assert names[7] in HUD._GAMES and names[8] == names[7], names  # and the next game is played a while
    for m in BUDDY_MOVES:  # cut short anywhere, a job at work puts its things away in under half a second
        if m[1] == "work":
            assert all(not m[3](c + 0.45, m[2], dict(m[4], cut=c))[1] for c in (0.5, m[2] * 0.4, m[2] * 0.7)), m
    assert _flip([_B(x=-2.0, look=(1, 0))], [("balloon", 1, 2, .4, (1, 2, 3), .5, -.6)]) == \
        ([_B(x=2.0, look=(-1, 0), mirror=True)], [("balloon", -1, 2, .4, (1, 2, 3), -.5, -.6)])
    class _T:  # MCP: the protocol, and ZEHEN's safety answers come back as errors the AI must respect
        def _do(self, kind, v, confirmed=False):
            return "Warning: This will delete files" if kind == "powershell" and not confirmed else f"{kind}={v}"
    ok = lambda r: r["result"]
    assert ok(mcp_handle(_T(), {"id": 1, "method": "initialize", "params": {}}))["serverInfo"]["name"] == "zehen"
    assert mcp_handle(_T(), {"method": "notifications/initialized"}) is None
    names = [x["name"] for x in ok(mcp_handle(_T(), {"id": 2, "method": "tools/list"}))["tools"]]
    assert len(names) == len(set(names)) == len(MCP_TOOLS) + 1 and "screenshot" in names, names
    call = lambda n, a: ok(mcp_handle(_T(), {"id": 3, "method": "tools/call", "params": {"name": n, "arguments": a}}))
    assert call("run_powershell", {"command": "x"})["isError"] and not call("run_powershell", {"command": "x", "confirm": True})["isError"]
    assert call("fill_field", {"id": "4", "text": "hi"})["content"][0]["text"] == "fill_id=4: hi"
    assert call("nope", {})["isError"] and mcp_handle(_T(), {"id": 4, "method": "x"})["error"]["code"] == -32601
    make_detector()  # model + mediapipe binaries load (catches broken .exe bundles)
    print("selftest ok")


if __name__ == "__main__":
    com_start()  # before Tk or any helper touches COM
    arg = sys.argv[1] if len(sys.argv) > 1 else None
    if arg == "--test":
        selftest()
    elif arg == "--setup":
        run_setup_cli()
    elif arg == "--mcp":
        run_mcp()
    elif arg == "--mcp-config":
        print(mcp_config())
    elif arg is None or arg.isdigit():
        if only_one():
            DATA.mkdir(exist_ok=True)
            if sys.stderr is None:  # pythonw: what she prints goes to ~/.zehen/zehen.log (restarted past 2 MB)
                log = DATA / "zehen.log"
                big = log.exists() and log.stat().st_size > 2_000_000
                sys.stderr = open(log, "w" if big else "a", buffering=1, encoding="utf-8", errors="replace")
                print(f"--- ZEHEN {VERSION} started {time.strftime('%Y-%m-%d %H:%M:%S')}", file=sys.stderr)
            for f in (sys.stdout, sys.stderr):  # a word the console's code page lacks ("नमस्ते", "—") once broke her ears
                with contextlib.suppress(Exception):
                    f.reconfigure(errors="backslashreplace")
            crash_log = open(DATA / "crash.log", "a", buffering=1)  # a hard crash in native code leaves its stacks here,
            crash_log.write(f"--- ZEHEN {VERSION} started {time.strftime('%Y-%m-%d %H:%M:%S')}\n")  # kept across restarts
            faulthandler.enable(crash_log, all_threads=True)
            main(int(arg) if arg else None)
        elif not show_running():
            box = tk.Tk()
            box.tk.call("tk", "appname", "ZEHEN")
            box.withdraw()
            messagebox.showinfo("ZEHEN", "ZEHEN is already running: look for her pill at the top right of your screen.")
    else:
        sys.exit(__doc__)  # --help or a typo: show usage instead of a traceback

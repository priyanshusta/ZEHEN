"""A pretend PC for the tests: windows, a keyboard, a clipboard and a clock. ZEHEN's real code runs against it, so
nothing here touches your screen, your settings, your keys or the network."""
import contextlib
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.argv = sys.argv[:1]
import zehen as z  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="zehen-test-"))
z.CONFIG, z.DATA = TMP / "config.json", TMP
z.WAKE_FILE, z.WAKE_NAMES = TMP / "wake.npz", TMP / "wake_names.json"  # never your own voice samples
z._real_save, z.save_config = z.save_config, lambda cfg, plain=False: None
z.trace = lambda *a: None


class Win:
    def __init__(self, hwnd, exe, title, visible=True, minimised=False, text=""):
        self.h, self.exe, self.title, self.vis, self.ico, self.text = hwnd, exe, title, visible, minimised, text
        self.sent, self.alpha, self.chat = [], 255, title


class Desk:
    """Windows in z-order (first is on top). Keys go to the window in front, as on a PC."""

    def __init__(self, *wins, fg):
        self.w, self.order, self.fg, self.sel = {w.h: w for w in wins}, [w.h for w in wins], fg, False
        self.clip, self.log, self.hooks = "(your clipboard)", [], []

    def top(self, h):
        self.order.remove(h)
        self.order.insert(0, h)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a: 0

    def GetForegroundWindow(self):
        return self.fg

    def IsWindow(self, h):
        return int(h) in self.w

    def IsWindowVisible(self, h):
        return self.w[int(h)].vis

    def IsIconic(self, h):
        return self.w[int(h)].ico

    def ShowWindow(self, h, c):
        w = self.w[int(h)]
        if c == 0:
            w.vis = False
        elif c == 9:
            w.ico, w.vis = False, True
        elif c == 7:
            w.ico = True
        else:
            w.vis = True

    def key(self, *k):
        z.aim_ok()  # what _send does just before every key
        w = self.w[self.fg]
        self.log.append((w.exe, k))
        if k == ("ctrl", "v"):
            w.text, self.sel = (self.clip if self.sel else w.text + self.clip), False
        elif k == ("ctrl", "a"):
            self.sel = True
        elif k == ("backspace",):
            w.text, self.sel = ("" if self.sel else w.text[:-1]), False
        elif k == ("enter",) and w.text:
            w.sent.append(w.text)
            w.text = ""
        elif k == ("ctrl", "n"):
            w.drafts = [*getattr(w, "drafts", []), w.text]  # Claude keeps the other chat's draft in that chat
            w.text, w.chat = "", f"new {len(self.log)}"
        for f in list(self.hooks):
            f(k)


class Control:
    """An accessibility control on a window's message box or button."""

    def __init__(self, d, h, kind):
        self.d, self.h, self.kind, self.IsEnabled = d, h, kind, True

    def GetValuePattern(self):
        w = self.d.w[self.h]
        return type("P", (), {"Value": property(lambda p: w.text), "SetValue": lambda p, v: setattr(w, "text", v)})()

    def SetFocus(self):
        pass

    def GetInvokePattern(self):
        w, kind = self.d.w[self.h], self.kind

        def invoke(p):
            if kind == "send" and w.text:
                w.sent.append(w.text)
                w.text = ""
        return type("P", (), {"Invoke": invoke})()


def antigravity_controls(d):
    return lambda h: [("HyperlinkControl", "New Conversation", Control(d, h, "new")),
                      ("ComboBoxControl", "Message input", Control(d, h, "box")),
                      ("ButtonControl", "Send message", Control(d, h, "send"))]


class Clock:
    """Time that runs as fast as it is slept. .on: called with the time after every sleep."""

    def __init__(self):
        self.t, self.on = 1000.0, []
        fake = types.SimpleNamespace(**{k: getattr(time, k) for k in dir(time) if not k.startswith("__")})

        def sleep(s):
            self.t += s
            for f in list(self.on):
                f(self.t)
        fake.monotonic, fake.sleep = (lambda: self.t), sleep
        z.time = fake


def install(d):
    """Make this pretend desktop the one ZEHEN sees."""
    from PIL import Image, ImageDraw
    z.u32 = d
    z.process_exe = lambda h: d.w[int(h)].exe if int(h) in d.w else ""
    z.window_text = lambda h, fn="GetWindowTextW": d.w[int(h)].title if h and int(h) in d.w else ""
    z.list_windows = lambda: [(h, d.w[h].title) for h in d.order if d.w[h].vis]

    def focus(h):
        h = int(h)
        d.w[h].ico, d.w[h].vis, d.fg = False, True, h
        d.top(h)
    z.focus_window = focus
    z.app_any_window = lambda exe: next((h for h in d.order if d.w[h].exe == exe), None)
    z.app_window = lambda exe: next((h for h in d.order if d.w[h].exe == exe and d.w[h].vis), None)
    z.app_windows = lambda exe: [h for h in d.order if d.w[h].exe == exe and d.w[h].vis]
    z.pyautogui = types.SimpleNamespace(hotkey=lambda *k: d.key(*k), press=lambda k: d.key(k), click=lambda *a, **k: None,
                                        KEYBOARD_KEYS=z._Input.KEYBOARD_KEYS)
    z.clipboard_text = lambda: "(your clipboard)"
    z.set_clipboard_text = lambda t: setattr(d, "clip", t)

    def typed(t):
        z.aim_ok()
        d.w[d.fg].text += t
    z.type_text = typed

    def picture(h):  # the chat it shows, and what is typed in its box at the bottom
        w = d.w[int(h)]
        if w.ico:
            return None
        im = Image.new("L", (900, 700), 245)
        ImageDraw.Draw(im).text((200, 150), f"{w.chat} " * 6, fill=20)
        ImageDraw.Draw(im).text((250, 640), w.text[:90] or "Reply to Claude...", fill=20 if w.text else 150)
        return im
    z.window_image = picture
    z.GHOST.clear()

    class User32:  # ctypes.windll.user32, as ghost() uses it
        def SetLayeredWindowAttributes(self, h, c, a, f):
            d.w[int(h)].alpha = a

        def SetWindowPos(self, h, after, *a):
            d.order.remove(int(h))
            d.order.insert(0, int(h)) if after == 0 else d.order.append(int(h))

        def IsWindowVisible(self, h):
            return d.w[int(h)].vis

        def ShowWindow(self, h, c):
            d.ShowWindow(h, c)

        def __getattr__(self, name):
            return lambda *a: 0
    real = getattr(z.ctypes, "_real", z.ctypes)
    shim = types.ModuleType("ctypes")
    shim.__dict__.update(real.__dict__)
    shim._real, shim.windll = real, types.SimpleNamespace(user32=User32(), ole32=real.windll.ole32)
    z.ctypes = shim
    return d


def job(app, **k):
    return {"app": app, "cancel": threading.Event(), "t0": z.time.monotonic(), "fresh": "", **k}


quiet = contextlib.suppress(Exception)

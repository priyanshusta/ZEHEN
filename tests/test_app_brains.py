"""ChatGPT, Gemini and the AI apps as her brain: most people connect one of them and never paste a key. A 3D job is
built in Blender whichever AI writes it; an AI that can't answer is never the end of a request; a sign-in window left
open doesn't stop her. The AIs, Blender and the browser are pretend ones."""
import io
import threading
import time

from fake_desktop import Desk, Win, install, z

KEY = {"llm": {"api_key": "gsk_" + "x" * 30}}
ASKED = []  # (who, prompt) in the order they were asked


def tracker(cfg, web=lambda key, prompt: "Hello from the web.", have=("gemini",), local=False):
    """Her, with these AIs connected. web(key, prompt) is what a site answers, or raises."""
    install(Desk(Win(1, "msedge.exe", "Chat"), fg=1))
    ASKED.clear()
    t = z.Tracker(None, cfg, start=False)
    t.shown, spoken = [], []
    t.voice = type("V", (), {"say": lambda self, s: spoken.append(s), "alts": [], "state": "idle", "shush": lambda self, **k: None})()
    t.spoken, t.did = spoken, []
    t._load_apps = t._remember = lambda *a: None
    t._say = lambda s, frac=None: (t.shown.append(s), setattr(t, "reply", s))[0]
    t.ai_have = lambda: set(have)
    t._do = lambda kind, v: (t.did.append((kind, v)), "built it in Blender, saved as mountain.blend" if kind == "blender" else "opened Notepad")[1]
    z.AI_TELEMETRY.clear()
    z.load_config, z.probe_ai_app = lambda: dict(t.cfg), lambda *a, **k: {}
    z.agy_ready, z.claude_exe = lambda fresh=False: False, lambda: ""
    z.LOCAL_FILE = z.TMP_LOCAL if local else z.DATA / "not-here.gguf"

    def send(key, prompt, new_chat=False, image=None):
        ASKED.append((key, prompt))
        return {"key": key, "answer": web(key, prompt)}
    z.web_send = send
    z.web_wait = lambda handle, stop, step: (handle["answer"] is not None, handle["answer"] or "")

    def chat(cfg, msgs, note=None, **k):
        ASKED.append(("own", msgs[-1]["content"]))
        return '{"say": "Rain is water that falls from clouds.", "do": [], "done": true}'
    z.chat = chat
    return t


z.TMP_LOCAL = z.DATA / "local.gguf"
z.TMP_LOCAL.write_bytes(b"x")


def ask(t, words, secs=5):
    before = set(threading.enumerate())
    said = t._agent(words)
    end = time.monotonic() + secs
    while set(threading.enumerate()) - before and time.monotonic() < end:  # its watcher answers on its own thread
        time.sleep(0.02)
    return said


def closed(key, prompt):
    raise z.WebError("My browser didn't start.")


def test_blender_is_built_whoever_is_picked():
    for route in ("gemini", "chatgpt", "hybrid", "zehen", "antigravity", "claude"):
        for cfg in ({}, KEY):
            t = tracker({"ai_route": route, "browser": True, **cfg}, have=("gemini", "chatgpt", "claude", "antigravity"))
            for words in ("Hello, can you open Blender and make a realistic mountain?", "make a red sports car in 3D",
                          "open blender and create a snowy village"):
                t.did.clear()
                said = ask(t, words)
                assert t.did == [("blender", words)] and said.startswith("Built it in Blender"), (route, words, t.did, said, ASKED)
    assert not ASKED  # seen at once: no AI is asked what to do
    for words in ("how do I make a mountain in blender", "what is blender", "can you tell me how to make a car in 3d"):
        assert not z.build_3d_ask(words), words


def test_a_change_to_the_open_scene():
    """With Gemini picked, "make our rocket move up" is a change to her scene, not a chat."""
    (z.DATA / "s.scene.json").write_text('{"objects": [{"name": "Rocket Body"}, {"name": "HoldArm_0"}, {"name": "Camera"}]}', encoding="utf-8")
    live = {"stem": "rocket-launch-1607", "box": str(z.DATA / "s"), "proc": None}
    for front, words, mine in (
            (2, "Hello, Add some surrounding like real NASA type.", True), (2, "make it red", True), (2, "add trees and a road", True),
            (1, "Hello, Can you make our rocket move up and blast?", True), (1, "make the rocket red and add big fire under it", True),
            (1, "make it red", False), (1, "make a poem about rain", False), (2, "what is a rocket", False),
            (2, "open youtube and play music", False), (2, "make the volume louder", False), (1, "tell me about rockets", False)):
        t = tracker({"ai_route": "gemini", "browser": True})
        d = install(Desk(Win(1, "msedge.exe", "Chat"), Win(2, "blender.exe", "rocket-launch-1607 - Blender"), fg=front))
        t._blender_live = lambda: live
        if mine:
            ask(t, words)
            assert t.did == [("blender", words)] and not ASKED, (words, t.did, ASKED)
        else:
            assert not t._scene_ask(words), words
        assert d.log == []
    t._made = ("scene", time.monotonic())
    assert t._scene_ask("make it red") and not t._scene_ask("make it louder in youtube")  # what she made last, whatever is in front


def test_a_real_picture():
    """"Paint..." is a real picture from the image maker of the AI you connected, in Paint; "make it night" changes that one."""
    from PIL import Image
    asked, opened, buf = [], [], io.BytesIO()
    Image.new("RGB", (64, 36), "blue").save(buf, "PNG")
    z.Path.home = staticmethod(lambda: z.DATA)
    real = z.subprocess
    z.subprocess = type("S", (), {"Popen": staticmethod(lambda a, **k: opened.append(a)), "run": real.run})

    def paint(key, prompt, change=False, cancel=None, step=None, timeout=150):
        asked.append((key, change, prompt))
        if key == "chatgpt":
            raise z.WebError("You've reached your limit for images.")
        return buf.getvalue()
    z.web_picture = paint
    try:
        t = tracker({"ai_route": "gemini", "browser": True})
        said = ask(t, "open paint and make a beautiful realistic house with a garden")
        assert "open in Paint" in said and opened[0][0] == "mspaint.exe" and "house-garden" in opened[0][1] and not ASKED, (said, opened)
        assert asked[0][:2] == ("gemini", False) and "look real" in asked[0][2]
        assert len(list((z.DATA / "Pictures/ZEHEN").glob("*.png"))) == 1
        ask(t, "make it night time with warm lights in the windows")  # another window is in front
        assert asked[1][:2] == ("gemini", True) and len(opened) == 2 and not ASKED, (asked, ASKED)
        ask(t, "draw a cartoon cat")
        assert asked[2][1] is False and "look real" not in asked[2][2]  # a cartoon stays a cartoon
        for words in ("draw a circle", "draw a flowchart of a login", "how do I draw a cat"):
            n = len(asked)
            assert t._picture(words) == "" and len(asked) == n, words
        t = tracker({"ai_route": "chatgpt", "browser": True}, have=("chatgpt", "gemini"))
        ask(t, "paint a lion")
        assert [a[0] for a in asked[-2:]] == ["chatgpt", "gemini"]  # out of pictures there: the other one
        t = tracker({"ai_route": "zehen", "browser": True}, have=("gemini",))
        assert t._picture("paint a lion") == ""
    finally:
        z.subprocess = real


def test_two_brains():
    """A quick one in the browser, an app for the big jobs: each gets what is its own; ZEHEN only asks neither."""
    have = ("gemini", "chatgpt", "antigravity", "claude")
    for said, who in (("what is the capital of Peru", "gemini"), ("write an email to my boss saying I'm late", "gemini"),
                      ("fix the bug in my login page", "claude"), ("write a python function that sorts a list", "claude")):
        assert z.ai_route(said, "gemini", have, False, "claude")[0] == who, said
    assert z.ai_route("fix the bug in my login page", "gemini", ("gemini",), False, "claude")[0] == "gemini"  # that app isn't here
    assert z.ai_route("fix the bug in my login page", "hybrid", have, False, "claude")[0] == "claude"
    cfg = {"ai_route": "claude"}  # picked for everything, before there were two slots
    assert z.big_brain(cfg) == "claude"
    z.pick_brain(cfg, "gemini")
    assert cfg == {"ai_route": "gemini", "ai_big": "claude"}
    z.pick_brain(cfg, "antigravity")
    assert cfg == {"ai_route": "gemini", "ai_big": "antigravity"}
    z.pick_brain(cfg, "zehen")
    assert z.big_brain(cfg) == "" and cfg["ai_route"] == "zehen"
    z.pick_brain(cfg, "claude")
    assert cfg == {"ai_route": "hybrid", "ai_big": "claude"}
    z.pick_brain(cfg, "hybrid")
    assert z.big_brain(cfg) == ""
    t = tracker({"ai_route": "gemini", "ai_big": "antigravity", "browser": True}, have=("gemini", "antigravity"))
    z.agy_ready = lambda fresh=False: True
    assert t._script_brain() == "antigravity" and t._project_makers() == ["antigravity"]
    t._app_rest = {"antigravity": time.monotonic() + 60}  # stuck: the next one takes over
    assert t._script_brain() == "gemini" and t._project_makers() == []
    t = tracker({"ai_route": "gemini", "browser": True}, have=("gemini", "antigravity"))
    z.agy_ready = lambda fresh=False: True
    assert t._script_brain() == "gemini"  # none picked for big jobs: the quicker one


def test_the_model_you_pick():
    z._AGY_LIST[:] = [("neon-high", "Gemini Neon (High)"), ("neon-low", "Gemini Neon (Low)"), ("orch", "Orchestrator (Neon)")]
    pick = lambda who, **k: (z._BIG_PICK.clear(), z._BIG_PICK.update({who: k}))
    pick("none")
    assert z.big_model_args("antigravity", "medium") == ["--effort", "medium"]  # left to her
    pick("antigravity", family="Gemini Neon", level="Low")
    assert z.big_model_args("antigravity", "high") == ["--model", "neon-low"]  # yours, whatever she would have taken
    pick("antigravity", family="Gemini Neon", level="")
    assert z.big_model_args("antigravity", "medium") == ["--model", "neon-high"]  # no medium there: the nearest up
    pick("antigravity", family="Orchestrator (Neon)")
    assert z.big_model_args("antigravity", "low") == ["--model", "orch"]
    pick("antigravity", family="A model that is gone", level="High")
    assert z.big_model_args("antigravity", "low") == ["--effort", "high"]
    pick("claude", family="Opus", level="High")
    assert z.big_model_args("claude", "medium") == ["--model", "opus", "--effort", "high"]
    z._BIG_PICK.clear()


def test_what_is_read_off_a_page():
    assert z.web_lines("Sure\n```\nfor i in x:\n    a = 1\n\n    b\n```\nok   then") == "Sure\n```\nfor i in x:\n    a = 1\n    b\n```\nok then"
    assert z.WEB_WAIT.fullmatch("Creating your image with Nano Banana 3") and not z.WEB_WAIT.fullmatch("Paris.")


def test_no_blender_is_said_plainly():
    t = tracker({"ai_route": "gemini", "browser": True})
    t._do = lambda kind, v: "no 'Blender' on this PC: get it free from blender.org"
    assert "install it" in ask(t, "open blender and make a realistic mountain")


def test_the_ai_you_picked_answers():
    t = tracker({"ai_route": "gemini", "browser": True})
    ask(t, "explain how rain forms in the clouds")
    assert [a[0] for a in ASKED] == ["gemini"] and t.spoken == ["Hello from the web."], (ASKED, t.spoken, t.shown)


def test_an_ai_that_cannot_answer_is_not_the_end():
    ways = {"no browser": closed, "no answer": lambda key, prompt: None, "empty": lambda key, prompt: z.WEB_EMPTY}
    for how, web in ways.items():
        t = tracker({"ai_route": "gemini", "browser": True, **KEY}, web)
        said = ask(t, "explain how rain forms in the clouds")
        heard = " ".join([said or "", *t.spoken])
        assert ASKED[-1][0] == "own" and "Rain is water" in heard, (how, [a[0] for a in ASKED], said, t.spoken, t.shown)
        n = len(ASKED)
        ask(t, "explain how snow forms in the clouds")
        assert [a[0] for a in ASKED[n:]] == ["own"], (how, ASKED[n:])  # and it isn't waited for again straight away
        t = tracker({"ai_route": "gemini", "browser": True}, web)  # no key, no brain of her own: why, and no crash
        said = ask(t, "explain how rain forms in the clouds")
        assert (said or " ".join(t.spoken)) and "own" not in [a[0] for a in ASKED], (how, said, t.spoken, ASKED)


def test_no_key_the_ai_you_connected_plans_pc_tasks():
    plan = "SAY: Opening Notepad.\nDO: open_app Notepad\nDONE: yes"
    site = lambda key, prompt: plan if z.BRAIN_BRIEF in prompt else "ON MY PC."
    for route in ("gemini", "hybrid"):
        for words in ("get me my plain text writing thing going please", "start my plain text writing thing please"):
            t = tracker({"ai_route": route, "browser": True}, site)
            t.apps = [("Notepad", "n")]
            ask(t, words)
            assert {a[0] for a in ASKED} == {"gemini"} and t.did == [("open_app", "Notepad")], (route, [a[0] for a in ASKED], t.did, t.shown)
    t = tracker({"ai_route": "hybrid", "browser": True, **KEY}, site)
    ask(t, "get me my plain text writing thing going please")
    assert ASKED[0][0] == "own"  # none picked, and a key works: it plans
    t = tracker({"ai_route": "gemini", "browser": True, **KEY}, site)
    t.apps = [("Notepad", "n")]
    ask(t, "get me my plain text writing thing going please")
    assert {a[0] for a in ASKED} == {"gemini"} and t.did == [("open_app", "Notepad")]  # one picked: it does the work, not your key
    t = tracker({"ai_route": "gemini", "browser": True, **KEY})
    assert t._chat([{"role": "user", "content": "x"}]) == "Hello from the web." and [a[0] for a in ASKED] == ["gemini"]
    t = tracker({"ai_route": "gemini", "browser": True, **KEY}, closed)
    assert t._chat([{"role": "user", "content": "x"}]) and [a[0] for a in ASKED] == ["gemini", "own"]  # stuck: then your key
    t = tracker({"ai_route": "hybrid", "browser": True}, closed, local=True)
    ask(t, "get me my plain text writing thing going please")
    assert [a[0] for a in ASKED] == ["gemini", "own"], ASKED  # the browser fails: her offline brain goes on


def test_who_writes_the_script():
    script = "```python\nbox('A')\n```"
    msgs = [{"role": "system", "content": "KIT"}, {"role": "user", "content": "Build: a car"}]
    t = tracker({"ai_route": "hybrid", "browser": True}, lambda key, p: script if key == "gemini" else None, have=("chatgpt", "gemini"))
    assert t._heavy(list(msgs)) == script and [a[0] for a in ASKED] == ["chatgpt", "gemini"]  # one fails: the next
    t = tracker({"ai_route": "chatgpt", "browser": True}, closed, have=("chatgpt",))
    try:
        assert not t._heavy(list(msgs))
    except RuntimeError as e:
        assert "didn't start" in str(e)
    t = tracker({"ai_route": "antigravity"}, have=("antigravity",))
    z.agy_ready, z.agy_ask = lambda fresh=False: True, lambda p, chat="", stop=None, best=False, timeout=900: (ASKED.append(("agy", chat)), (script, "c-1"))[1]
    assert t._heavy(list(msgs)) == script
    assert t._heavy([*msgs, {"role": "assistant", "content": script}, {"role": "user", "content": "Fix: NameError"}]) == script
    assert ASKED == [("agy", ""), ("agy", "c-1")]  # through its own command tool, the fix in the same chat
    t.cfg.update(ai_route="hybrid", **KEY)
    assert t._script_brain() is None  # Hybrid with a key: the key, as always


def test_a_sign_in_window_left_open():
    shut, started = [], []
    install(Desk(Win(1, "msedge.exe", "Chat"), Win(5, "chrome.exe", "Google Gemini - Google Chrome"), fg=1))
    z._signin_windows = lambda: [(5, z.window_text(5))]
    z.web_profile, z.web_port = lambda: ("chrome.exe", z.DATA), lambda: 9222 if started else None
    z.web_signing = lambda: not shut
    z.web_close_signin = lambda: (shut.append(1), True)[1]
    real, z.subprocess = z.subprocess, type("S", (), {"Popen": staticmethod(lambda *a, **k: started.append(a))})
    try:
        assert LAUNCH(["https://gemini.google.com/app"]) == 9222 and shut  # finished with: closed, and she goes on
        for title, front in (("Sign in - Google Accounts - Google Chrome", 1), ("Google Gemini - Google Chrome", 5)):
            shut.clear(), started.clear()
            install(Desk(Win(1, "msedge.exe", "Chat"), Win(5, "chrome.exe", title), fg=front))
            try:
                LAUNCH(["x"])
                raise AssertionError("it was closed under your hands")
            except z.WebError as e:
                assert "press DONE" in str(e) and not shut and not started
    finally:
        z.subprocess = real


LAUNCH = z._real_launch

if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok  ", name[5:].replace("_", " "), flush=True)

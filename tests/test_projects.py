"""A developer's work by voice: "make a folder called shop and start a website project". The folder and every file are made,
it is run, an error goes back to be fixed, and what came out is shown and said. The AI is a pretend one; the programs,
the folder and the runs are real."""
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from fake_desktop import Desk, Win, install, z

READY, HIDDEN = z.agy_ready, z.run_hidden
HOME = Path(tempfile.mkdtemp(prefix="zehen-home-"))
SHOWN, CONSOLES = [], []


def her(*answers):
    """Her, in a home folder of her own; the AI answers with these, one after another."""
    install(Desk(Win(1, "msedge.exe", "Chat"), fg=1))
    SHOWN.clear(), CONSOLES.clear()
    z.Path.home = staticmethod(lambda: HOME)
    t = z.Tracker(None, {}, start=False)
    t._load_apps = t._remember = lambda *a: None
    t._say, t.ai_have, t.asked = lambda s, frac=None: None, lambda: set(), []
    t.voice = type("V", (), {"follow": False, "expects": False, "alts": [], "state": "idle", "say": lambda s, x: None, "shush": lambda s, **k: None})()
    said = iter(answers)
    t._heavy = lambda msgs, n=0, form="": (t.asked.append(msgs[-1]["content"]), next(said))[1]
    __import__("webbrowser").open = SHOWN.append
    z.os.startfile = SHOWN.append
    real = subprocess.Popen

    def popen(cmd, *a, **k):  # the console it opens for you: written down, not opened
        if k.get("creationflags") == 0x10:
            return CONSOLES.append((cmd, k.get("cwd")))
        return REAL(cmd, *a, **k)
    REAL = getattr(z, "_real_popen", real)
    z._real_popen, z.subprocess.Popen = REAL, popen
    (z.DATA / "project.json").unlink(missing_ok=True)
    return t


def project(run, files, folder="demo", says="A small demo.", install=""):
    return (f"```text\nFOLDER: {folder}\nRUN: {run}\n" + (f"INSTALL: {install}\n" if install else "") + f"SAYS: {says}\n"
            + "\n".join(f"=== FILE: {k} ===\n{v}" for k, v in files.items()) + "\n```")


def test_a_python_project():
    t = her(project("python main.py", {"main.py": "import os\nfor i in range(3):\n    print('prime', i)\nprint(os.getcwd())", "README.md": "# Primes"}))
    said = t._agent("Make a folder called Prime Finder and start a python project that prints prime numbers")
    at = HOME / "ZEHEN-Projects/prime-finder"
    assert sorted(p.name for p in at.iterdir()) == ["README.md", "main.py"], list(at.iterdir())
    assert "ran without errors" in said and "prime 0" in said and "prime-finder" in said, said
    assert CONSOLES and CONSOLES[0][1] == str(at) and "main.py" in CONSOLES[0][0][-1]  # you see it run
    assert [s["state"] for s in t.steps] == ["done"] * len(t.steps)
    assert "prime 2" in t._agent("what is the output") and "prime 1" in t._agent("run it again")
    t._agent("open the folder")
    assert SHOWN[-1] == str(at)


def test_an_error_is_fixed():
    t = her(project("python main.py", {"main.py": "print(totl)"}), project("python main.py", {"main.py": "total = 7\nprint('total', total)"}))
    said = t._agent("write a program that adds up my sales")
    assert "total 7" in said and "NameError" in t.asked[1] and "Fixing an error" in [s["text"] for s in t.steps], (said, t.asked)
    t = her(*[project("python main.py", {"main.py": "print(totl)"})] * 3)
    said = t._agent("write a program that adds up my sales")
    assert "still stops with an error" in said and "NameError" in said  # said as it is, never "done"


def test_a_website_and_its_changes():
    good = {"index.html": "<!doctype html><title>Bakery</title><h1>Bakery</h1><script src='script.js'></script>", "script.js": "document.title = 'Open';"}
    t = her(project("index.html", {**good, "script.js": "document.titel.x = 1;"}, "bakery"), project("index.html", {"script.js": good["script.js"]}, "bakery"),
            project("index.html", {"contact.html": "<h1>Contact</h1>"}, "bakery"))
    said = t._agent("make a website for my bakery")
    at = HOME / "ZEHEN-Projects/bakery"
    if z.web_profile()[0]:  # a browser is here to check it with
        assert len(t.asked) == 2 and "TypeError" in t.asked[1], t.asked  # its script error was seen before you saw it
    assert "open in your browser" in said and SHOWN == [(at / "index.html").as_uri()], (said, SHOWN)  # the result, and nothing else
    t._agent("add a contact page")
    assert (at / "contact.html").exists() and (at / "index.html").exists() and "=== FILE: index.html ===" in t.asked[2]


def test_never_over_a_folder_that_is_there():
    old = HOME / "ZEHEN-Projects/shop"
    old.mkdir(parents=True)
    (old / "main.py").write_text("mine", encoding="utf-8")
    t = her(project("python main.py", {"main.py": "print('hi')", "../../evil.txt": "x", "C:/evil.txt": "x"}, "shop"))
    t._agent("build a python script for my shop")
    assert (old / "main.py").read_text(encoding="utf-8") == "mine" and (HOME / "ZEHEN-Projects/shop-2/main.py").exists()
    assert not list(HOME.rglob("evil.txt"))


def test_dangerous_code_waits_for_you():
    t = her(project("python main.py", {"main.py": "import shutil\nprint('cleaned')\nif 0: shutil.rmtree('x')"}, "cleaner"))
    said = t._agent("write a python script that cleans a folder")
    assert "haven't run it" in said and not CONSOLES and "cleaned" not in said, said
    assert "cleaned" in t._agent("yes")
    t = her(project("python main.py && del /s C:\\x", {"main.py": "print('x')"}, "odd"))
    assert "Start it with" in t._agent("write a python script that says x")  # not a command she starts by herself


def test_what_it_needs_is_asked_first():
    t = her(project("python app.py", {"app.py": "print('flask')"}, "api", install="pip install flask"))
    ran = []
    z.run_powershell = lambda cmd, *a, **k: (ran.append(cmd), "ok")[1]
    said = t._agent("build a flask api")
    assert "It needs flask" in said and "Say yes" in said and not ran
    t._agent("yes")
    assert ".venv" in ran[0] and "flask" in ran[0]  # into its own folder
    t = her(project("python app.py", {"app.py": "print(1)"}, "api2", install="pip install x; Remove-Item C:/"))
    assert "Run that yourself" in t._agent("build a flask api") and len(ran) == 1


def test_a_server_keeps_running():
    code = "import http.server, sys\nprint('Serving on http://localhost:0/', flush=True)\nimport time\ntime.sleep(40)"
    t, wait = her(project("python main.py", {"main.py": code}, "server")), z.run_project
    began = time.monotonic()
    z.run_project = lambda cmd, folder, stop=None: wait(cmd, folder, 2.0, stop)
    said = t._agent("make a small web server project in python")
    z.run_project = wait
    assert "It's running" in said and SHOWN[-1].startswith("http://localhost") and time.monotonic() - began < 10, (said, SHOWN)
    subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | ? { $_.CommandLine -match 'X utf8 -u main.py' } | % { Stop-Process -Id $_.ProcessId }"], check=False)


def agent(writes):
    """An AI app that works in the folder itself: writes(turn) -> ({file: text}, its last words)."""
    calls = []

    def ask(prompt, chat="", stop=None, best=False, timeout=900, folder=None):
        files, said = writes(len(calls))
        calls.append((prompt, chat, folder))
        for k, v in files.items():
            (Path(folder) / k).write_text(v, encoding="utf-8")
        return said, "chat-7"
    return ask, calls


def test_an_ai_app_builds_it_in_the_folder():
    """With Antigravity here, projects are its job, whatever answers your questions: no browser, no key."""
    t = her()
    t.cfg.update(ai_route="gemini", browser=True)
    t.apps = [("Antigravity", "ag")]
    t.ai_have, z.agy_ready = lambda: {"gemini", "antigravity"}, lambda fresh=False: True
    z.agy_ask, calls = agent(lambda n: [({"main.py": "print(scor)", "README.md": "x"}, "RUN: python main.py\nSAYS: A score board."),
                                        ({"main.py": "print('score 5')"}, "RUN: python main.py\nSAYS: A score board."),
                                        ({"main.py": "print('score 9')"}, "Done.\nRUN: python main.py")][n])
    said = t._agent("make a folder called score board and start a python project")
    at = HOME / "ZEHEN-Projects/score-board"
    assert "score 5" in said and "A score board" in said and calls[0][2] == at and not t.asked, (said, calls)
    assert "NameError" in calls[1][0] and calls[1][1] == "chat-7"  # the error went back into the same chat
    assert "Building it" in [s["text"] for s in t.steps]
    assert not SHOWN and len(CONSOLES) == 1, (SHOWN, CONSOLES)  # Antigravity worked unseen: what you see is the program
    assert "score 9" in t._agent("make the score nine") and "score nine" in calls[2][0] and calls[2][1] == "chat-7"


def test_the_ai_app_gives_up():
    def gone(*a, **k):
        raise RuntimeError("Antigravity isn't signed in for this.")
    t = her(project("python main.py", {"main.py": "print('hello')"}, "other"))
    t.ai_have, z.agy_ready, z.agy_ask = lambda: {"antigravity"}, lambda fresh=False: True, gone
    said = t._agent("make a folder called greeter and start a python project")
    assert "hello" in said and (HOME / "ZEHEN-Projects/greeter/main.py").exists(), said  # another brain, the same folder
    assert not (HOME / "ZEHEN-Projects/greeter-2").exists() and not (HOME / "ZEHEN-Projects/other").exists()
    z.claude_exe, z.claude_ask = lambda: "claude", agent(lambda n: ({"main.py": "print('by claude')"}, "RUN: python main.py"))[0]
    z.claude_ask = (lambda f: lambda prompt, chat="", stop=None, timeout=900, folder=None: f(prompt, chat, stop, False, timeout, folder))(z.claude_ask)
    t._app_rest = {}
    assert "by claude" in t._agent("build a python script that greets")  # Antigravity out: Claude Code
    z.claude_exe, t.cfg["ai_route"] = lambda: "claude", "zehen"
    assert t._project_makers() == []  # ZEHEN only means ZEHEN only
    z.claude_exe, z.agy_ready = lambda: "", lambda fresh=False: False


def test_is_it_ready():
    t = her()
    t.apps, z.find_blender, z.agy_ready = [("WhatsApp", "w")], lambda: r"C:\\Program Files\\Blender Foundation\\Blender 4.4\\blender.exe", lambda fresh=False: True
    t.ai_have = lambda: {"gemini", "antigravity"}
    assert t._agent("is Blender ready?") == "Yes. Blender 4.4 is ready, and Gemini writes the 3D."
    assert t._agent("what do you need?").endswith("Nothing is missing.") and "Antigravity builds projects" in t._agent("are you ready for projects")
    z.find_blender, t.ai_have, z.agy_ready, t.apps = lambda: "", lambda: set(), lambda fresh=False: False, []
    said = t._agent("what do you need?")
    assert "Still needed" in said and "blender.org" in said and "Gemini or ChatGPT" in said and "WhatsApp" in said, said
    assert t._agent("is Blender ready?").startswith("Not yet: 3D needs Blender")


def test_the_project_you_choose():
    """Any project of yours: by its name, or from the AI APPS tab; changed there, and a change taken back whole."""
    shop = HOME / "Documents/Cake-Shop"
    shop.mkdir(parents=True)
    (shop / "index.html").write_text("<title>Cakes</title><h1>Old</h1>", encoding="utf-8")
    (shop / "notes.txt").write_text("mine", encoding="utf-8")
    t = her(project("index.html", {"index.html": "<title>Cakes</title><h1>New</h1>", "login.html": "<h1>Login</h1>"}, "x"))
    assert "Cake-Shop is the project now" in t._agent("switch to my cake shop project") and t._project_live()["run"] == "index.html"
    assert "can't find a project called zebra" in t._agent("open the zebra project")
    said = t._agent("add a login page")
    assert (shop / "login.html").exists() and "New" in (shop / "index.html").read_text(encoding="utf-8") and "open in your browser" in said, said
    (shop / "later.txt").write_text("yours, made after", encoding="utf-8")
    assert "as it was before" in t._agent("undo that")
    assert not (shop / "login.html").exists() and "Old" in (shop / "index.html").read_text(encoding="utf-8")
    assert (shop / "later.txt").exists() and (shop / "notes.txt").read_text(encoding="utf-8") == "mine"  # yours stay
    assert "We're on Cake-Shop" in t._agent("what are my projects")
    for name, run in (("package.json", "npm run dev"), ("main.py", "python main.py")):
        d = HOME / ("p-" + name[:4])
        d.mkdir()
        (d / name).write_text('{"scripts": {"dev": "vite"}}' if name.endswith("json") else "print(1)", encoding="utf-8")
        assert z.project_run(d) == run


def test_a_check_under_way_is_waited_for():
    """Asked twice at once: the second was told "not ready" and typed into the app's window."""
    z.agy_ready, z.agy_exe = READY, lambda: "agy.exe"
    z._AGY.update(at=-1e9, ok=False)
    z.run_hidden = lambda *a, **k: (time.sleep(0.6), (0, '{"status": "SUCCESS", "command": {"data": {"groups": []}}}', ""))[1]
    got = []
    ts = [threading.Thread(target=lambda: got.append(z.agy_ready())) for _ in range(3)]
    for x in ts:
        x.start()
        time.sleep(0.1)
    for x in ts:
        x.join(5)
    assert got == [True] * 3, got
    z.agy_exe, z.run_hidden = lambda: "", HIDDEN


def test_the_way_people_ask():
    """From the log: "in Jarvis folder make a game" was taken for a question, and its files went where nobody looks."""
    mine = HOME / "Desktop/Jarvis"
    mine.mkdir(parents=True)
    t = her(project("python main.py", {"main.py": "print('monkey')"}, "monkey"), project("python main.py", {"main.py": "print('chess')"}, "chess"))
    assert "monkey" in t._agent("Jarvis, in Jarvis folder make a game name monkey on the table type of game") and (mine / "main.py").exists()  # that empty folder
    assert "chess" in t._agent("in my Jarvis folder build a chess game") and (mine / "chess/main.py").exists() and "monkey" in (mine / "main.py").read_text(encoding="utf-8")
    t.voice.alts = ["open that file"]
    n = len(CONSOLES)
    t._agent("Luke opened that file.")  # what one ear wrote; the other had it right
    assert len(CONSOLES) == n + 1


def test_stopped_and_done_again():
    """Stopped half way: nothing goes on turning, the pill says so, and "do it again" is that whole job, in the same folder."""
    t = her(project("python main.py", {"main.py": "print('jump')"}, "monkey"))
    t.ai_have, z.agy_ready, t.apps = lambda: {"antigravity"}, lambda fresh=False: True, []

    def stopped(*a, **k):
        t.escape()
        return "", ""
    z.agy_ask = stopped
    t._agent("I want to make a new folder in my Explorer name it Monkey Land and make a small game of a monkey jumping on the table")
    assert not [s for s in t.steps if s["state"] in ("doing", "todo")] and t.outcome[0] == "STOPPED", (t.steps, t.outcome)
    z.agy_ready = lambda fresh=False: False
    assert "jump" in t._agent("What I said to build, do that") and (HOME / "ZEHEN-Projects/monkey-land/main.py").exists()
    assert not (HOME / "ZEHEN-Projects/monkey-land-2").exists() and t.outcome is None
    t = her()
    assert "nothing to do again" in t._agent("do it again")
    did = []
    t._do = lambda kind, v, **k: (did.append((kind, v)), setattr(t, "_worked", True))[0] and None
    t.apps = [("Calculator", "c")]
    t._agent("open calculator")
    t._agent("do it again")
    assert did == [("open_app", "Calculator")] * 2, did


def test_an_answer_that_is_no_project():
    t = her("Sure! What should it do?", "I can't.")
    assert "didn't get a whole project" in t._agent("build a snake game") and t.steps[-1]["state"] == "fail"


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok  ", name[5:].replace("_", " "), flush=True)

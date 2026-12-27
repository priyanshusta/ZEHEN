"""Everyday requests that need no AI: heard right, done at once, and her typing never lands in the window you are using."""
from fake_desktop import Clock, Desk, Win, install, z

z._GUIDES_LIVE[0] = False
APPS = [("Notepad", "n"), ("Google Chrome", "c"), ("Spotify", "s"), ("Calculator", "k")]


def acts(said):
    got = z.quick_command(said, APPS)
    return got[1] if got else None


def test_what_people_say():
    install(Desk(Win(1, "claude.exe", "Chat"), fg=1))
    for said, want in {
            "Open a new tab.": {"press": "ctrl+t"}, "Close this tab.": {"press": "ctrl+w"}, "Go to the next tab.": {"press": "ctrl+tab"},
            "switch to previous tab": {"press": "ctrl+shift+tab"}, "Play the video": {"media": "playpause"}, "pause this video": {"media": "playpause"},
            "Play the next song.": {"media": "nexttrack"}, "stop the music": {"media": "playpause"}, "save this file": {"press": "ctrl+s"},
            "copy this": {"press": "ctrl+c"}, "undo that": {"press": "ctrl+z"}, "Press Ctrl+C.": {"press": "ctrl+c"}, "press space": {"press": "space"},
            "press the down arrow": {"press": "down"}, "press control shift T": {"press": "ctrl+shift+t"}, "press f11": {"press": "f11"},
            "press page down": {"press": "pagedown"}, "press play": {"click": "play"}, "press sleep": {"click": "sleep"}, "press submit": {"click": "submit"},
            "click space": {"click": "space"}, "Set the volume to 50.": {"volume": "50"}, "volume fifty": {"volume": "50"}, "volume 30 percent": {"volume": "30"},
            "increase the volume to eighty five": {"volume": "85"}, "turn the volume down to 20": {"volume": "20"}, "increase the volume": {"volume": "up 5"},
            "turn up the volume": {"volume": "up 5"}, "lower the volume by 20": {"volume": "down 10"}, "reduce the volume a little": {"volume": "down 2"},
            "mute the volume": {"volume": "mute"}, "volume up": {"volume": "up"}, "switch to chrome": {"switch": "chrome"}, "play the first video": {"play": "first"},
            "play jaan e jaan": {"play": "jaan e jaan"}}.items():
        assert acts(said) == [want], (said, acts(said))
    for said in ("switch to dark mode", "search my files for invoice", "close the deal", "volume 500", "press the red button and wait for me"):
        got = acts(said)
        assert not got or "click" in got[0] and said.startswith("press the red"), (said, got)  # a brain works these out


def test_timers():
    got = []
    z._voice_timer = type("T", (), {"start": lambda self, s: (got.append(s), "set")[1], "cancel": lambda self: "", "status": lambda self: ""})()
    for said, secs in {"Set a 10 minute timer.": 600, "Set a 10-minute timer": 600, "Start a timer for 30 seconds.": 30, "set a timer for one minute": 60,
                       "Set a timer for two hours.": 7200, "set a timer for half an hour": 1800, "timer for one minute thirty": 90,
                       "set a timer for a minute and 30 seconds": 90, "set a timer for an hour and a half": 5400, "give me a twenty five minute timer": 1500,
                       "set timer for ten minutes": 600, "one hour twenty timer": 4800, "set me a timer for one and a half minutes": 90, "half a minute timer": 30}.items():
        got.clear()
        z.quick_command(said, APPS)
        assert got == [secs], (said, got)
    got.clear()
    for said in ("set a timer", "cancel the timer", "what is a timer", "the oven timer is broken", "set a timer for my mother"):
        z.quick_command(said, APPS)
    assert not got, got
    now = z.datetime.datetime(2026, 12, 17, 10, 30)
    assert z.parse_when("in twenty five minutes to call two people", now)[::2] == (now + z.datetime.timedelta(minutes=25), "to call two people")


def test_the_time_is_the_clock_s():
    """However it is asked, never a brain's guess."""
    for said in ("what time is it", "What's the time now?", "what is the time right now", "tell me the time please", "can you tell me what time it is", "time",
                 "do you know what time it is", "current time", "kya time hai", "abhi time kya hua hai", "kitne baje hain", "time kya ho raha hai", "say the time"):
        got = z.quick_command(said, APPS)
        assert got and not got[1] and z.re.fullmatch(r"It's \d{1,2}:\d\d [AP]M\.", got[0]), (said, got)
    for said in ("what is the date", "what's today's date", "what day is it today", "tell me the date", "aaj kya date hai", "aaj kaunsa din hai", "what is the day today"):
        got = z.quick_command(said, APPS)
        assert got and not got[1] and got[0].startswith("Today is "), (said, got)
    for said in ("what time does the train leave", "what is the best time to visit goa", "what time is it in new york", "what is the release date of windows 11", "save the date"):
        assert not (got := z.quick_command(said, APPS)) or got[1], (said, got)  # a brain's work: it is told the date and time
    small = z.small_messages([{"role": "system", "content": z.ASK_SYSTEM}, {"role": "user", "content": "Installed apps: a\n" + z.ASKED + "what time is it in new york"}])
    assert z.right_now()[:20] in small[-1]["content"] and small[-1]["content"].endswith("what time is it in new york")


def test_volume_lands_on_the_number():
    level = [70]
    d = install(Desk(Win(1, "claude.exe", "Chat"), fg=1))
    z.pyautogui.press = lambda k, presses=1: level.__setitem__(0, max(0, min(100, level[0] + {"volumeup": 2, "volumedown": -2}[k] * presses)))
    t = z.Tracker(None, {}, start=False)
    for v, want in (("50", 50), ("0", 0), ("set 85%", 84), ("100", 100), ("up 5", 100), ("down 5", 90)):
        assert t._do("volume", v) is None and level[0] == want, (v, level)
    assert t._do("volume", "loud and clear").startswith("no ") and level[0] == 90  # shown as failed, never as done
    assert d.log == []


def test_message_to_someone():
    c = lambda s: {k: v for k, v in (z.parse_comm(s) or {}).items() if v}
    for said in ("send a message to John", "Send a WhatsApp message to John.", "send a text to john on whatsapp", "open whatsapp and send a message to John"):
        assert {k: v.lower() for k, v in c(said).items()} == {"kind": "wmsg", "who": "john"}, (said, c(said))
    assert c("send a message to John saying I am late")["msg"] == "I am late" and c("message Mom I'll be late")["who"] == "Mom"
    for said in ("open the message from rahul", "write a birthday message for my friend", "play a message to you"):
        assert not c(said) or c(said)["kind"] != "wmsg", (said, c(said))


def test_typing_never_lands_in_your_window():
    """"Open Notepad and write good evening", while you are typing in a chat."""
    for case in ("comes up", "opens behind", "never opens", "you go back"):
        chat, d = Win(1, "msedge.exe", "Chat - Microsoft Edge"), None
        d = install(Desk(chat, fg=1))
        clock = Clock()

        def launch(app):
            if case != "never opens":
                d.w[2] = Win(2, "notepad.exe", "Untitled - Notepad")
                d.order.append(2)
            if case in ("comes up", "you go back"):
                d.fg = 2
        z.launch = launch
        if case == "you go back":
            clock.on.append(lambda t: setattr(d, "fg", 1) if t > 1002 and d.fg == 2 and not d.w[2].text and not getattr(d, "went", 0) and not setattr(d, "went", 1) else None)
        t = z.Tracker(None, {}, start=False)
        t.apps, t._remember, t.ai_have = APPS, lambda *a: None, lambda: set()
        said = t._agent("open notepad and write good evening everyone")
        assert chat.text == "", (case, chat.text)
        if case == "never opens":
            assert said.startswith("Sorry, Notepad didn't come to the front"), said
        else:
            assert d.w[2].text == "good evening everyone" and not said, (case, said, d.w[2].text)


def test_typing_stops_when_you_leave():
    chat, note = Win(1, "msedge.exe", "Chat"), Win(2, "notepad.exe", "Untitled - Notepad")
    d = install(Desk(note, chat, fg=2))
    t = z.Tracker(None, {}, start=False)

    def typed(text):
        d.fg = 1  # you click into your chat just as she starts
        z.aim_ok()
        d.w[d.fg].text += text
    z.type_text = typed
    assert t._do("type", "hello").startswith("Sorry, another window") and chat.text == note.text == ""
    d.fg = 2
    t.stop_now.set()
    assert t._do("type", "hello") is None and note.text == ""  # you said stop: nothing more, no complaint


def test_closing_an_app_by_name():
    wins = [Win(1, "msedge.exe", "WhatsApp - Personal - Microsoft\u200b Edge"), Win(2, "chrome.exe", "Notepad tips - Google Chrome"),
            Win(3, "notepad.exe", "todo.txt - Notepad"), Win(4, "spotify.exe", "Kesariya")]
    d = install(Desk(*wins, fg=1))
    shut = []
    d.PostMessageW = lambda h, m, *a: shut.append((h, m))
    t = z.Tracker(None, {}, start=False)
    for said, h in (("close chrome", 2), ("close Notepad", 3), ("quit spotify", 4), ("close microsoft edge", 1)):
        shut.clear()
        assert t._run_steps(acts(said)) and shut == [(h, 0x10)], (said, shut)
    assert acts("close whatsapp") is None  # only a page in your browser: never the whole browser


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok  ", name[5:].replace("_", " "), "|", (f.__doc__ or "").strip().split("\n")[0])

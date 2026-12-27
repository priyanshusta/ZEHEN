"""Messages, emails, texts and calls: the AI writes it, she reads it to you, you change it as often as you like, and it
goes only when you say so, to the right person. WhatsApp, Gmail, Phone Link and the AI are pretend ones."""
import os
import time
import urllib.parse

from fake_desktop import Desk, Win, install, z

ASKED, OPENED = [], []


def her(cfg=None, brain=None, contacts=()):
    """Her, with WhatsApp open behind your browser. brain(system, request) is what the AI writes."""
    d = install(Desk(Win(1, "chrome.exe", "Work - Google Chrome"), Win(2, "whatsapp.root.exe", "WhatsApp"),
                     Win(3, "phoneexperiencehost.exe", "Phone Link"), fg=1))
    ASKED.clear(), OPENED.clear()
    t = z.Tracker(None, {"contacts": {k: dict(v) for k, v in contacts}, **(cfg or {})}, start=False)
    t._load_apps = t._remember = lambda *a: None
    t._say, t.ai_have, t.heard = lambda s, frac=None: None, lambda: set(), []
    t.voice = type("V", (), {"follow": False, "expects": False, "alts": [], "state": "idle", "say": lambda s, x: None, "shush": lambda s, **k: None})()

    def find(who):  # WhatsApp's own search opens the chat, by the name it knows
        if who.lower() not in ("mom", "rahul", "aniqet", "my boss"):
            return ""
        d.fg, t._wa_h = 2, 2
        d.top(2)
        return "Aniket" if who.lower() == "aniqet" else who
    t._wa_find = find

    def chat(c, msgs, note=None, **k):
        ASKED.append(msgs)
        return (brain or (lambda s, r: "Hi Mom, I'll be a little late today. See you soon!"))(msgs[0]["content"], msgs[-1]["content"])
    z.chat = chat
    z.go_url = lambda url, load=True: OPENED.append(url)
    z.load_facts, z.rules_note, z.load_rules = lambda: ["My name is Asha"], lambda: "", lambda: []

    def key(*k):  # ctrl+a then typing replaces what is in the box; Enter sends it
        z.aim_ok()
        w = d.w[d.fg]
        if k == ("ctrl", "a"):
            w.text = ""
        elif k == ("enter",) and w.text:
            w.sent.append(w.text)
            w.text = ""
        d.log.append(k)
    z.pyautogui.hotkey, z.pyautogui.press = key, lambda k: key(k)
    os.startfile = lambda link: (OPENED.append(link), box(d, link))[0]
    z.time.sleep = lambda s: REAL_SLEEP(min(s, 0.01))
    return t, d


def box(d, link):
    """An app opened by a link: in front, with the link's words in its box."""
    h = 2 if link.startswith("whatsapp") else 3
    q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
    d.fg = h
    d.top(h)
    d.w[h].text = (q.get("text") or q.get("body") or [""])[0]


REAL_SLEEP = time.sleep


def test_written_read_changed_and_sent():
    lines = iter(["Hi Mom, I'll be a little late today. See you soon!", "Hi Mom, sorry, I'll be a little late.", "Hi Mom, sorry, late today!"])
    t, d = her(brain=lambda s, r: next(lines))
    said = t._agent("Draft a perfect message to mom that I will be late")
    assert d.w[2].text == "Hi Mom, I'll be a little late today. See you soon!" and d.w[2].text in said and "Say send it" in said, said
    assert not d.w[2].sent and t.voice.expects  # nothing has gone, and your answer needs no wake word
    assert "perfect" in ASKED[0][0]["content"] and "I will be late" in ASKED[0][1]["content"]
    d.fg = 1  # you went back to your work meanwhile
    said = t._agent("add that I'm sorry")
    assert d.w[2].text == "Hi Mom, sorry, I'll be a little late." and said.startswith("Changed.") and d.w[1].text == "", (said, d.w[1].text)
    assert "I'll be a little late today" in ASKED[1][1]["content"] and "add that I'm sorry" in ASKED[1][1]["content"]
    assert "sorry, I'll be a little late" in t._agent("read it again") and len(ASKED) == 2
    assert "send it" in t._agent("it's perfect") and not d.w[2].sent
    t._agent("no, make it shorter")  # "no" with a change isn't a cancel
    assert d.w[2].text == "Hi Mom, sorry, late today!"
    assert t._agent("perfect, send it") == "Sent to Mom." and d.w[2].sent == ["Hi Mom, sorry, late today!"], d.w[2].sent
    assert t.pending_action is None


def test_cancel_sends_nothing():
    for no in ("cancel", "no", "don't send it", "leave it"):
        t, d = her()
        t._agent("write a nice message to mom that I will be late")
        assert "not sent" in t._agent(no) and not d.w[2].sent, no


def test_your_own_words_stay_yours():
    t, d = her()
    said = t._agent("send a message to Rahul that I'm on my way")
    assert d.w[2].text == "I'm on my way" and not ASKED and "ready" in said  # no "nice", no "write": word for word
    assert t._agent("make it more polite") and len(ASKED) == 1  # unless you ask
    assert t._agent("send it") == "Sent to Rahul." and len(d.w[2].sent) == 1


def test_no_brain_your_words_stand():
    def out(s, r):
        raise RuntimeError("no internet")
    t, d = her(brain=out)
    said = t._agent("draft a message to mom that I will be late")
    assert d.w[2].text == "I will be late" and "ready" in said, (d.w[2].text, said)


def test_the_name_whatsapp_knows_and_nobody_else():
    t, d = her(brain=lambda s, r: "Hi!")
    t._agent("draft a message to Aniqet saying hello")
    assert "to Aniket" in ASKED[0][0]["content"]  # misheard by the ear, right in the chat
    said = t._agent("draft a message to Zoltan saying hello")
    assert "couldn't find Zoltan" in said and not d.w[2].sent


def test_an_ai_s_chatter_is_taken_off():
    for raw, want in (('Sure! Here is a message:\n\n"Hi Mom,\nI\'ll be late."', "Hi Mom, I'll be late."), ("```\nHi there\n```", "Hi there"),
                      ('{"say": "Hi Mom, late.", "do": [], "done": true}', "Hi Mom, late."), ("**Hi** Rahul [Your Name]", "Hi Rahul")):
        assert z.clean_message(raw) == ("", want), (raw, z.clean_message(raw))
    assert z.clean_message("Subject: Leave tomorrow\n\nDear Sir,\n\nI need leave.\n\nBest regards,\n[Your Name]", True) == (
        "Leave tomorrow", "Dear Sir,\n\nI need leave.\n\nBest regards,")


def test_an_email():
    mail = "Subject: Leave tomorrow\n\nDear Rahul,\n\nMay I take tomorrow off?\n\nBest regards,\nAsha"
    t, d = her(brain=lambda s, r: mail.replace("tomorrow off", "Monday off") if "Monday" in r else mail, contacts=[("rahul", {"email": "r@x.com"})])
    said = t._agent("write a professional email to Rahul about leave tomorrow")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(OPENED[-1]).query)
    assert q["to"] == ["r@x.com"] and q["su"] == ["Leave tomorrow"] and "May I take tomorrow off?" in q["body"][0], q
    assert "Say send it" in said and "Asha" in ASKED[0][0]["content"] and "professional" in ASKED[0][0]["content"]
    t._agent("change it to Monday")
    assert "Monday off" in urllib.parse.parse_qs(urllib.parse.urlparse(OPENED[-1]).query)["body"][0]
    t, d = her()
    assert "don't have Rahul's email" in t._agent("draft an email to Rahul about leave") and not ASKED  # nothing written for nobody


def test_a_text_and_a_call_from_your_phone():
    t, d = her(contacts=[("dad", {"phone": "919800000000"})])
    said = t._agent("send an sms to dad I will be late")
    assert OPENED == ["sms:+919800000000?body=I%20will%20be%20late"] and "Phone Link" in said and not d.w[3].sent
    assert t._agent("send it") == "Sent to Dad from your phone." and d.w[3].sent == ["I will be late"]
    pressed = []
    z.ui_controls = lambda *a, **k: [("button", "Calls", 1), ("button", "Call", 2)]
    z.ui_press = lambda c: pressed.append(c) or True
    said = t._agent("call dad on my phone")
    assert OPENED[-1] == "tel:+919800000000" and "Say call" in said and not pressed  # asked first
    assert "Calling Dad" in t._agent("call") and pressed == [2]
    assert "number yet" in t._agent("dial Rahul")


def test_something_else_said_is_something_else():
    for said in ("what time is it", "open youtube", "remind me at 6 pm to call dad", "message Rahul hello"):
        t, d = her()
        t._agent("draft a message to mom that I will be late")
        n = len(ASKED)
        t._do = lambda kind, v: "done"
        try:
            t._agent(said)
        except Exception:
            pass
        assert not d.w[2].sent and not any("What they want changed" in m[-1]["content"] for m in ASKED[n:]), said


def test_the_ai_you_picked_writes_it():
    t, d = her({"ai_route": "gemini", "browser": True})
    t.ai_have, web = lambda: {"gemini"}, []
    z.web_send = lambda key, prompt, new_chat=False, image=None: web.append((key, prompt)) or {}
    z.web_wait = lambda h, stop, step: (True, "Hi Mom, running late!")
    t._agent("draft a message to mom that I will be late")
    assert web[0][0] == "gemini" and d.w[2].text == "Hi Mom, running late!" and not ASKED

    def gone(*a, **k):
        raise z.WebError("My browser didn't start.")
    z.web_send = gone
    t._agent("draft a message to mom that I will be late")
    assert d.w[2].text == "Hi Mom, I'll be a little late today. See you soon!"  # the next brain writes it


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok  ", name[5:].replace("_", " "), flush=True)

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


def test_message_her_and_type_a_message():
    """Once you have called, opened or written to someone, "her" is them, and only your words go in the box."""
    for book in ([("mom", {"phone": "919800000000"})], []):  # her number saved, or found by name
        for first in ("call mom on WhatsApp", "open WhatsApp and call mom", "open mom's chat on WhatsApp", "message mom hello"):
            for said, want in (("Hello. Can you type a message? How are you?", "How are you?"), ("type a message how are you", "How are you"),
                               ("message her I will be late", "I will be late"), ("msg her, I'm coming home.", "I'm coming home."),
                               ("tell her that dinner is ready", "Dinner is ready"), ("Send her a message saying good night.", "Good night."),
                               ("can you send a message to her that I reached", "I reached"), ("write a message: call me when you are free", "Call me when you are free"),
                               ("type how are you", "How are you"), ("send a message how are you?", "How are you?"), ("message her what time will you come?", "What time will you come?")):
                t, d = her(contacts=book)
                t._agent(first)
                t.pending_action = None
                d.w[2].text = "left over from before"
                got = t._agent(said)
                assert d.w[2].text == want and not d.w[2].sent, (book, first, said, d.w[2].text, got)
                assert "to Mom is ready" in got and want.rstrip("?.") in got, got  # she reads out who and what
                assert t._agent("send it") == "Sent to Mom." and d.w[2].sent == [want], (said, d.w[2].sent)
                assert not ASKED, said  # your own words: no AI touched them


def test_she_asks_what_to_say():
    for said in ("type a message", "message her", "can you send her a message?", "message mom", "send a message to mom"):
        t, d = her(contacts=[("mom", {"phone": "919800000000"})])
        t._agent("open mom's chat")
        t.voice.expects = False
        assert t._agent(said) == "What should I say to Mom?" and t.voice.expects and not d.w[2].text, said
        got = t._agent("How are you?")
        assert d.w[2].text == "How are you?" and "ready" in got and not d.w[2].sent, (said, got)
        assert t._agent("send it") == "Sent to Mom." and d.w[2].sent == ["How are you?"]
    t, d = her(contacts=[("mom", {"phone": "919800000000"})])
    t._agent("message mom")
    assert t._agent("never mind") == "Okay, no message." and not d.w[2].text
    t._agent("message mom")
    t._agent("Okay.")  # a short answer is a message too, not small talk
    assert d.w[2].text == "Okay."


def test_her_call_style_and_the_open_chat():
    t, d = her(contacts=[("mom", {"phone": "919800000000"})])
    t._agent("open mom chat")
    assert "Say call" in t._agent("call her") and t.pending_action["desc"] == "calling Mom"
    t._agent("cancel")
    t._agent("send her a sweet message about dinner tonight")
    assert len(ASKED) == 1 and "sweet" in ASKED[0][0]["content"] and d.w[2].text.startswith("Hi Mom")  # asked for written words
    t, d = her()
    d.fg = 2  # a chat you opened yourself
    got = t._agent("type a message: see you soon")
    assert d.w[2].text == "See you soon" and "this chat" in got and not d.w[2].sent


def test_not_a_message():
    t, d = her()
    assert t._agent("message her I am late") == "Who is it for?" and not d.w[2].text  # nobody yet: she asks
    assert "to Mom is ready" in t._agent("Yes, to my mom.") and d.w[2].text == "I am late" and not d.w[2].sent
    t, d = her(contacts=[("mom", {"phone": "919800000000"})])
    t._agent("message mom hello")
    t._agent("cancel")
    d.fg, d.w[2].text = 1, ""
    for said in ("write a poem about rain", "write a text file with my notes", "create a message box in python", "send an email to Rahul saying hi",
                 "open the gemini chat", "open a new chat", "what did she say", "type a letter to my boss"):
        assert z.to_last(said) is None and (z.parse_comm(said) or {}).get("kind") in (None, "mail"), (said, z.to_last(said), z.parse_comm(said))
    t._agent("message Rahul how are you")  # a new person, by name
    assert d.w[2].text == "How are you" and t._last_who[1] == "Rahul"
    t._last_who = (t._last_who[0] - 1000, *t._last_who[1:])
    d.fg = 1
    t.pending_action = None
    assert t._agent("message her hi") == "Who is it for?"  # a quarter of an hour later, not by guess


def test_sent_to_someone_by_name():
    for said in ("Hello, can you send to my mom? How are you?", "send to mom how are you?", "say how are you to my mom", "can you send how are you to mom"):
        t, d = her(contacts=[("mom", {"phone": "919800000000"})])
        got = t._agent(said)
        assert d.w[2].text.rstrip("?") == "How are you" and "to Mom is ready" in got and not d.w[2].sent, (said, d.w[2].text, got)
    t, d = her(contacts=[("mom", {"phone": "919800000000"})])
    assert t._agent("Hello, send a message, how are you?") == "Who is it for?"
    t._agent("Yes, to my mom.")
    assert d.w[2].text == "How are you?" and not d.w[2].sent
    for said in ("send the report to mom", "send to printer two copies", "say hi to everyone", "send a photo to mom"):
        assert (t._comm(said) if z.parse_comm(said) else "") == "" , said  # a file, a printer, nobody you know: not a message


def test_a_plan_never_sends_by_itself():
    """An AI that works the chat itself may write in it; sending waits for your yes, whatever step it picks."""
    import json
    for last in ({"press": "enter"}, {"press": "ctrl+enter"}, {"send": ""}, {"click_text": "Send"}, {"press": "tab, enter"}):
        t, d = her({"llm": {"api_key": "gsk_" + "x" * 30}}, brain=lambda s, r: json.dumps({"say": "Sending it.", "do": [{"press": "ctrl+a"}, {"type": "How are you?"}, last], "done": True}))
        d.fg, t._type, did = 2, lambda x: setattr(d.w[2], "text", x), []
        z.ui_controls = lambda *a, **k: []
        z.in_search_box = lambda: False
        real = t._do
        t._do = lambda kind, v, **k: did.append(kind) or (real(kind, v, **k) if kind in ("press", "type") else "")
        got = t._agent("please finish the little thing we talked about in this window")
        assert not d.w[2].sent and did == ["press", "type"] and "How are you? Say send it" in got, (last, did, got)
        assert t._agent("send it") == "Sent." and d.w[2].sent == ["How are you?"], (last, d.w[2].sent)
    d.fg, z.in_search_box = 2, lambda: True
    assert not z.sends_message("press", "enter") and z.sends_message("send", "")  # Enter in the search box opens a chat
    d.fg = 1
    assert not z.sends_message("press", "enter")  # a browser on a page that is no chat


def test_small_talk_is_hers():
    """A hello or "how are you" is answered by her at once: no AI, no browser. Anything more still goes to a brain."""
    for said in ("How are you?", "Hello! How are you?", "how's it going", "Good morning!", "What's up?", "who are you", "what's your name?", "कैसे हो?", "kaise ho"):
        t, d = her({"ai_route": "gemini", "browser": True})
        t.ai_have, spoken = lambda: {"gemini"}, []
        t.voice.say = spoken.append
        z.web_send = lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked the browser"))
        t._agent(said)
        assert spoken and not ASKED, (said, spoken)
    for said in ("how are you going to fix my printer", "who are you texting", "good morning message for mom", "how do I cook rice"):
        assert not z.small_reply(said), said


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

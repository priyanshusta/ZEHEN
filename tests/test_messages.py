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
        t._wa_h = 2
        chat_of(d, who.lower())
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
            w.__dict__.setdefault("to", []).append(w.__dict__.get("chat"))
            w.text = ""
        d.log.append(k)
    z.pyautogui.hotkey, z.pyautogui.press = key, lambda k: key(k)
    z.chat_box = lambda: d.w[2].text if d.fg == 2 else None
    os.startfile = lambda link: (OPENED.append(link), box(d, link))[0]
    z.time.sleep = lambda s: REAL_SLEEP(min(s, 0.01))
    return t, d


def chat_of(d, who, words=None):
    """Someone's chat comes up in WhatsApp, with what was left in its own box (or these words)."""
    w = d.w[2]
    drafts = w.__dict__.setdefault("drafts", {})
    drafts[w.__dict__.get("chat")] = w.text
    w.chat, w.text, d.fg = who, drafts.get(who, "") if words is None else words, 2
    d.top(2)


def box(d, link):
    """An app opened by a link: in front, with the link's words in its box."""
    h = 2 if link.startswith("whatsapp") else 3
    q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
    if h == 2:
        return chat_of(d, (q.get("phone") or ["?"])[0], (q.get("text") or [None])[0])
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


def test_the_way_people_ask():
    """"Can you open my WhatsApp and message to my mom? How are you?" went to Gemini, which typed Mom and pressed Enter."""
    for said in ("Can you open my WhatsApp and message to my mom? How are you?", "open WhatsApp and message my mom how are you", "can you text my mom? How are you?",
                 "can you message my mom on WhatsApp? How are you?", "please message my mom, how are you?", "send my mom a message how are you",
                 "WhatsApp my mom how are you", "can you send a WhatsApp message to my mom saying how are you?", "open WhatsApp and tell my mom how are you",
                 "tell mom how are you on WhatsApp", "message mom. How are you?", "Message to mom: how are you"):
        for book in ([("mom", {"phone": "919800000000"})], []) if "hats" in said else ([("mom", {"phone": "919800000000"})],):
            t, d = her({"ai_route": "gemini", "browser": True}, contacts=book)
            got = t._agent(said)
            assert d.w[2].text.rstrip("?") == "How are you" and "is ready" in got and not d.w[2].sent and not ASKED, (said, d.w[2].text, got)
            assert t._agent("Send.").startswith("Sent to ") and len(d.w[2].sent) == 1, said
    t, d = her()
    assert "to Rahul is ready" in t._agent("send a message to Rahul? I'm on my way") and d.w[2].text == "I'm on my way"  # not saved: by name
    for said in ("open WhatsApp", "can you open my WhatsApp", "open WhatsApp web", "WhatsApp is not working", "WhatsApp status dikhao", "tell me how are you",
                 "what did mom say", "open WhatsApp and call mom", "message settings", "text editor please", "tell me a joke about my mom"):
        m = z.message_to(said)
        assert not m or not m["app"] and m["who"] in ("settings",), (said, m)


def test_a_plan_never_sends_by_itself():
    """An AI that works the chat itself may write in it; sending waits for your yes, whatever step it picks."""
    import json
    for last in ({"press": "enter"}, {"press": "ctrl+enter"}, {"send": ""}, {"click_text": "Send"}, {"press": "tab, enter"}, {"click": "the Send button"}, {"click": "first Send"},
                 {"click_text": "Send (Ctrl-Enter)"}):
        t, d = her({"llm": {"api_key": "gsk_" + "x" * 30}}, brain=lambda s, r: json.dumps({"say": "Sending it.", "do": [{"press": "ctrl+a"}, {"type": "How are you?"}, last], "done": True}))
        d.fg, t._type, did = 2, lambda x: setattr(d.w[2], "text", x), []
        z.ui_controls = lambda *a, **k: []
        z.in_search_box = lambda *a: False
        real = t._do
        t._do = lambda kind, v, **k: did.append(kind) or (real(kind, v, **k) if kind in ("press", "type") else "")
        got = t._agent("please finish the little thing we talked about in this window")
        assert not d.w[2].sent and did == ["press", "type"] and "How are you? Say send it" in got, (last, did, got)
        assert t._agent("send it") == "Sent." and d.w[2].sent == ["How are you?"], (last, d.w[2].sent)
    d.fg, z.in_search_box = 2, lambda *a: True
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


def test_an_app_that_is_a_page_in_a_frame():
    """WhatsApp is a web page in a Windows frame: read through the frame it gave an error and no call button. Its page is read
    itself; a small web panel in a real app is not taken for the app."""
    from types import SimpleNamespace as NS
    rect = lambda w, h: NS(left=0, top=0, right=w, bottom=h)
    kids, sizes, pages = {"WhatsApp": [(51, "Chrome_WidgetWin_0")], "Panel": [(61, "Chrome_WidgetWin_1")], "Plain": [(71, "Button")]}, {50: (1000, 800), 51: (0, 0), 61: (300, 200), 71: (90, 20)}, {51: (1000, 780), 61: (300, 200)}
    now, real = [None], {k: getattr(z, k) for k in ("u32", "_uia_walk")}

    def size(w, r):
        r = r._obj
        r.left = r.top = 0
        r.right, r.bottom = sizes[int(w)]

    def name_of(w, buf, n):
        buf.value = next(c for k in kids.values() for x, c in k if x == int(w))
    z.u32 = NS(GetWindowRect=size, GetClassNameW=name_of, IsWindowVisible=lambda w: True, EnumChildWindows=lambda h, f, l: [f(x, 0) for x, _ in kids[now[0]]])
    z._uia_walk = lambda page, depth: [(NS(ControlTypeName="DocumentControl", BoundingRectangle=rect(*pages[page.h])), 1)]
    auto = NS(ControlFromHandle=lambda w: NS(h=int(w)))
    try:
        for now[0], page in (("WhatsApp", 51), ("Panel", None), ("Plain", None)):
            got = z.framed_page(auto, NS(NativeWindowHandle=50, ClassName="WinUIDesktopWin32WindowClass"))
            assert (got.h if got else None) == page, (now[0], got)
        assert z.framed_page(auto, NS(NativeWindowHandle=50, ClassName="Chrome_WidgetWin_1")) is None  # a browser is read as it is
    finally:
        for k, f in real.items():
            setattr(z, k, f)


def test_call_dad():
    t, d = her(contacts=[("dad", {"phone": "919800000000"})])
    for said in ("call dad", "Jarvis call dead..."):
        assert "Dad's chat is open" in t._agent(said.replace("Jarvis ", "")), said  # "dead" is how the ears often write it
        pressed = []
        z.ui_controls = lambda *a, **k: [("button", "Calls", 1), ("button", "Video call", 2), ("button", "Voice call", 3)]
        z.ui_press = lambda c: pressed.append(c) or True
        assert t._agent("Call now.") == "Calling Dad." and pressed == [3]
    t._agent("video call dad")
    assert t._agent("yes") == "Calling Dad." and pressed[-1] == 2


MOM = [("mom", {"phone": "919800000000"})]


def test_only_a_real_yes_sends():
    """"Yes, but wait" and "yeah no" sent the message. What isn't clear is asked again; "send it" still sends after it."""
    for said, over in (("yes but wait", False), ("yeah, hold on", True), ("never mind", True), ("forget it", True), ("hold on", True), ("yes, change it", None), ("Yeah, not now", True), ("yeah no", True), ("yeah cancel it", True),
                       ("yes, to dad", False), ("yeah I know", False), ("save it", None), ("Cancer.", True), ("cancel", True), ("Hmm.", False)):
        t, d = her(contacts=MOM)
        t._agent("message mom I am late")
        got = t._agent(said)
        assert not d.w[2].sent, said
        if over is not None:
            assert ("not sent" in got) == over and ("still waiting" in got) == (not over), (said, got)
            if not over:
                assert t._agent("send it") == "Sent to Mom." and d.w[2].sent == ["I am late"], said
    for said in ("yes", "yes please", "Yes, send it.", "send it now", "okay", "proceed", "go ahead", "haan bhej do", "yeah sure", "Yes, thank you.", "yes sir", "yeah yeah"):
        t, d = her(contacts=MOM)
        t._agent("message mom I am late")
        assert t._agent(said) == "Sent to Mom." and d.w[2].sent == ["I am late"], said
    for first in ("message mom I am late", "call mom", "forget everything"):
        for no in ("Never mind.", "forget it", "cancel that", "hold on", "shut up"):
            t, d = her(contacts=MOM)
            gone, z.save_facts = [], lambda f: gone.append(f)
            z.ui_controls = lambda *a, **k: gone.append("looked for the call button") or []
            t._agent(first)
            t._agent(no)
            t._agent("Okay.")
            assert not d.w[2].sent and not gone, (first, no, gone)
    z.ui_controls = lambda *a, **k: []
    for other in ("draw a cat", "camera off", "read this", "list workflows"):  # a request of its own, not an unclear answer
        t, d = her(contacts=MOM)
        t._do = lambda kind, v, **k: "done"
        t._agent("message mom I am late")
        assert "still waiting" not in str(t._agent(other)), other
    t, d = her(contacts=MOM)
    t._agent("message mom I am late")
    assert "Say call" in t._agent("call her") and not d.w[2].sent  # a change of mind, not a yes
    gone = []
    z.save_facts, t2 = lambda f: gone.append(f), her()[0]
    assert "Say yes" in t2._agent("forget everything")
    t2._agent("save it")
    assert not gone  # you wanted to keep it
    t2._agent("forget everything")
    assert "forgotten" in t2._agent("yes") and gone


def test_it_goes_to_the_one_she_named():
    """You clicked another chat before answering: the message still goes to Mom, and what you wrote there stays yours."""
    for book in (MOM, []):
        who = "919800000000" if book else "mom"
        t, d = her(contacts=book)
        t._agent("message mom on WhatsApp I am late")
        chat_of(d, "boss", "Dear boss, half written")
        assert t._agent("send it") == "Sent to Mom." and d.w[2].sent == ["I am late"] and d.w[2].to == [who], (book, d.w[2].sent, d.w[2].to)
        assert d.w[2].drafts["boss"] == "Dear boss, half written"
        t, d = her(contacts=book)
        t._agent("message mom on WhatsApp I am late")
        chat_of(d, "boss", "Dear boss, half written")
        assert "Changed" in t._agent("make it sweeter") and d.w[2].drafts["boss"] == "Dear boss, half written" and d.w[2].chat == who
        t, d = her(contacts=book)
        t._agent("message mom on WhatsApp I am late")
        d.w[2].text = "I am late, sorry"  # you put it right by hand: yours goes
        t._agent("send it")
        assert d.w[2].sent == ["I am late, sorry"]
    t, d = her(contacts=MOM)
    d.w[4] = Win(4, "code.exe", "whatsapp_bot.py - Visual Studio Code")
    d.order.append(4)
    t._agent("message mom I am late")
    d.fg = 4
    d.top(4)
    assert t._agent("send it") == "Sent to Mom." and not d.w[4].sent  # not an Enter into your code


def test_a_plan_asks_before_it_rings():
    import json
    for step in ({"click": "Voice call"}, {"click_text": "Video call"}, {"click": "the voice call button"}):
        t, d = her({"llm": {"api_key": "gsk_" + "x" * 30}}, brain=lambda s, r: json.dumps({"say": "Calling.", "do": [step], "done": True}))
        d.fg, did, real = 2, [], t._do
        t._do = lambda kind, v, **k: did.append((kind, v)) or ""
        assert "Say call" in t._agent("please finish the little thing we talked about in this window") and not did, step
        assert t._agent("yes") == "Calling." and did == [next(iter(step.items()))]
    t, d = her({"llm": {"api_key": "gsk_" + "x" * 30}}, brain=lambda s, r: json.dumps({"say": "x", "do": [{"fill_id": "4: Hi Mom,\nI'll be late"}, {"press": "enter"}], "done": True}))
    d.fg, filled, z.in_search_box = 2, [], lambda *a: False
    t._do = lambda kind, v, **k: filled.append((kind, v)) or ""
    got = t._agent("please finish the little thing we talked about in this window")
    assert filled == [("fill_id", "4: Hi Mom, I'll be late")] and "ready: Hi Mom, I'll be late." in got, (filled, got)


BOOK = MOM + [("rahul", {"phone": "919811111111"}), ("rahul sharma", {"phone": "919822222222"}), ("priya", {"email": "priya@example.com", "phone": "919833333333"})]


def test_the_right_person_and_the_right_words():
    """What 900 ways of saying it turned up: who it is for, and what is no message at all. (said, box, whose chat)"""
    mom, rahul, sharma = "919800000000", "919811111111", "919822222222"
    for said, words, who in (
            ("Send a message to Rahul Sharma saying how are you", "How are you", sharma), ("message Rahul Sharma hello", "Hello", sharma),
            ("message Rahul hello", "Hello", rahul), ("message mom I want to come home", "I want to come home", mom), ("text mom dinner is ready to eat", "Dinner is ready to eat", mom),
            ("message mom happy birthday to you", "Happy birthday to you", mom), ("message Rahul can you come to my house", "Can you come to my house", rahul),
            ("send good morning to mom", "Good morning", mom), ("WhatsApp my mom how are you", "How are you", mom), ("Mom ko message karo ki main aa raha hoon", "Main aa raha hoon", mom),
            ("tell mom that I'm late", "I'm late", mom), ("I'm not feeling well, message mom that I'm sick", "I'm sick", mom), ("Don't worry, message mom that I'm fine", "I'm fine", mom), ("message Rahul bring that book", "Bring that book", rahul),
            ("text mom send that photo", "Send that photo", mom), ("message mom dad said that he is late", "Dad said that he is late", mom), ("Message Mom yeah that is right", "Yeah that is right", mom),
            ("say thanks for the pictures to mom", "Thanks for the pictures", mom), ("send I sent the file to Rahul", "I sent the file", rahul), ("say I got your message to Rahul", "I got your message", rahul),
            ("I don't feel well message mom that I'm sick", "I'm sick", mom)):
        t, d = her(contacts=BOOK)
        got = t._agent(said)
        assert (d.w[2].text, d.w[2].chat) == (words, who) and not d.w[2].sent, (said, d.w[2].text, d.w[2].chat, got)
    for said in ("call mom now", "call mom please", "call mom, please", "call mom back", "call mom on WhatsApp now", "mom ko call karo", "Never mind, call mom", "mom ko video call lagao", "Did you hear me? Call mom.", "Who cares, call mom",
                 "If you don't mind call mom"):
        t, d = her(contacts=BOOK)
        assert "Mom's chat is open. Say call" in t._agent(said), said
    for said in ("don't call mom", "I don't want to call mom", "should I call mom", "did you call mom", "don't message mom", "when did I message mom", "should I message mom", "do not message mom that I'm late",
                 "mom ko message mat karo", "mom ko call mat karo", "WhatsApp kholo", "WhatsApp band karo", "WhatsApp on the left side", "WhatsApp settings", "tell Delhi weather", "tell Hindi joke",
                 "tell Cursor to fix the bug", "call mat karo", "send meeting link to Rahul", "send voice note to mom", "send PDF to Rahul", "send 500 rupees to Rahul", "send my resume to Rahul", "send screenshot to mom", "open Call of Duty", "play Call of Duty"):
        t, d = her(contacts=BOOK)
        got = t._comm(said)
        assert not got and not d.w[2].text and "chat" not in d.w[2].__dict__.get("drafts", {}), (said, got)
    t, d = her(contacts=BOOK)
    assert "email to Priya" in t._agent("send mail to Priya")
    for said in ("mom ko message karo", "WhatsApp mom", "message mom"):
        t, d = her(contacts=BOOK)
        assert t._agent(said) == "What should I say to Mom?", said


def test_nobody_saved():
    """A fresh install: people are found by WhatsApp's own search, and a word that is no name is not looked for."""
    for said, words in (("WhatsApp Mom I'm on the way", "I'm on the way"), ("can you whatsapp Rahul I'm late", "I'm late"), ("Tell Mom to buy milk", "Buy milk")):
        t, d = her()
        got = t._agent(said)
        assert d.w[2].text == words and "is ready" in got, (said, got, d.w[2].text)
    t, d = her(contacts=[("mat", {"phone": "919844444444"})])
    assert "Mat's chat is open" in t._agent("call Mat") and "to Mat is ready" in t._agent("message Mat hello")


def test_whatsapp_in_the_browser():
    """No WhatsApp app: its page, on the right number with the words in it, or nothing is sent."""
    for shows in (True, False):
        t, d = her(contacts=MOM)
        d.w[2].exe, d.w[2].title, typed = "firefox.exe", "WhatsApp \u2014 Mozilla Firefox", []

        def no_app(link):
            raise OSError("no app")
        os.startfile = no_app
        z.go_url = lambda url, load=True: (OPENED.append(url), chat_of(d, *(("919800000000", urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("text", [""])[0]) if shows else ("loading", ""))))[0]
        z.time.monotonic, real, step = (lambda: real() + step[0]), z.time.monotonic, [0.0]
        z.time.sleep = lambda s: step.__setitem__(0, step[0] + s)
        try:
            t._agent("message mom I am late")
            chat_of(d, "boss", "")
            got = t._agent("send it")
        finally:
            z.time.monotonic, z.time.sleep = real, lambda s: REAL_SLEEP(min(s, 0.01))
        assert (d.w[2].sent == ["I am late"] and d.w[2].to == ["919800000000"]) if shows else (not d.w[2].sent and "not sent" in got), (shows, got, d.w[2].sent)
        assert not d.w[2].drafts.get("boss")
    t, d = her()
    d.fg = 2
    t._agent("type a message: see you soon")
    chat_of(d, "boss", "half written")
    assert "not sent" in t._agent("send it") and not d.w[2].sent  # "this chat" is another one now


def test_what_a_plan_may_still_do():
    """Ordinary work isn't held up, and mail or chat isn't missed for its title."""
    t, d = her()
    page = lambda title, exe="chrome.exe": (d.w[1].__dict__.update(title=title, exe=exe), setattr(d, "fg", 1))
    z.in_search_box = lambda *a: False
    for title in ("ChatGPT invoice - me@x.com - Gmail - Google Chrome", "Claude | Messenger - Google Chrome", "Inbox - Claude - Gmail - Personal - Microsoft\u200b Edge"):
        page(title)
        assert z.sends_message("click", "Send") == "send" and z.sends_message("press", "ctrl+enter") == "send", title
    page("Plan - Google Docs - Google Chrome")
    assert z.sends_message("click", "Send") == "send" and not z.sends_message("press", "enter")  # Share... Send mails people
    for title, kind, v, typed in (("Trip to Goa - ChatGPT - Google Chrome", "send", "", True), ("Google Gemini - Google Chrome", "press", "enter", True), ("Cats - YouTube - Google Chrome", "press", "enter", True),
                                  ("Forum - Google Chrome", "click", "Reply", False), ("Facebook - log in or sign up - Google Chrome", "press", "enter", True), ("Form - Google Chrome", "click", "Submit", True)):
        page(title)
        assert not z.sends_message(kind, v, typed), (title, kind, v)
    page("main.py - Cursor", "cursor.exe")
    assert not z.sends_message("send", "")
    d.fg = 2
    for step in (("click", "Voice call Mom"), ("click", "video call icon"), ("press", "alt+shift+a"), ("press", "ctrl+'")):
        assert z.sends_message(*step) == "call", step
    assert not z.sends_message("click", "Calls") and not z.sends_message("click", "Video call history")
    z.in_search_box = lambda *a: True
    assert not z.sends_message("press", "down, enter") and z.sends_message("press", "tab, enter") == "send"
    assert z.no_counts("Inbox (3) - me@x.com") == z.no_counts("Inbox (4) - me@x.com")


def test_what_she_waits_for():
    for said, other in (("message Rahul hello", "919811111111"), ("call Rahul", "919811111111"), ("volume up", None), ("remind me at 5 pm to call Rahul", None),
                        ("forget it", None), ("cancel that", None), ("skip it", None)):
        t, d = her(contacts=BOOK)
        t._do = lambda kind, v, **k: "done"
        t._agent("message mom")
        t._agent(said)
        assert not (d.w[2].chat == "919800000000" and d.w[2].text), (said, d.w[2].text)
        assert other is None or d.w[2].chat == other, said
    for said in ("text me when you reach", "open the door", "wait for me", "I'm going back", "no problem", "Okay."):
        t, d = her(contacts=BOOK)
        t._agent("message mom")
        t._agent(said)
        assert d.w[2].text == said[:1].upper() + said[1:] and d.w[2].chat == "919800000000", (said, d.w[2].text)
    for said in ("message mom", "mom please", "To my mom, please", "mom on WhatsApp", "It's for mom", "um mom"):
        t, d = her(contacts=BOOK)
        assert t._agent("Send a message, how are you?") == "Who is it for?"
        assert "to Mom is ready" in t._agent(said) and d.w[2].text == "How are you?", said
    t, d = her(contacts=BOOK)
    t._agent("message mom hello")
    t._agent("cancel")
    chat_of(d, "boss", "")
    t._agent("type a message in this chat, see you soon")
    assert d.w[2].chat == "boss" and d.w[2].text == "See you soon"  # the chat in front of you
    t._agent("cancel")
    t._agent("message her I am here")
    assert d.w[2].chat == "919800000000" and d.w[2].text == "I am here"
    chat_of(d, "boss", "Meeting moved to 5")
    assert z.to_last("send the message") is None and z.quick_command("send the message", [])[1] == [{"send": ""}]  # the one in the box


def test_a_reminder_in_two_steps():
    """"Remind me at 9:45." "What should I remind you about?" "I want to tag my repo." went to Gemini, and nothing was saved."""
    z.save_config = lambda *a, **k: None
    for first, then, text in (("Remind me at 9:45.", "I want to tag my repo.", "I want to tag my repo"), ("remind me in 10 minutes", "to call Rahul", "call Rahul"), ("remind me at 5 pm", "milk", "milk"),
                              ("remind me to call the bank", "at 5 pm", "call the bank"), ("remind me to drink water", "in 10 minutes", "drink water")):
        t, d = her(contacts=BOOK)
        assert "remind you" in t._agent(first) and t.voice.expects and not t.cfg.get("reminders"), first
        got = t._agent(then)
        r = t.cfg.get("reminders") or []
        assert len(r) == 1 and r[0]["text"] == text and r[0]["at"] > time.time() and not ASKED and not d.w[2].text, (first, then, got, r)
    for answer in ("9:45", "five", "at nine", "9 o'clock", "10 minutes", "9 in the morning", "nine forty five please"):
        t, d = her(contacts=BOOK)
        t._agent("remind me to call the bank")
        t._agent(answer)
        r = t.cfg.get("reminders") or []
        assert len(r) == 1 and r[0]["text"] == "call the bank" and r[0]["at"] > time.time(), (answer, r)
    t, d = her(contacts=BOOK)
    done = []
    t._do = lambda kind, v, **k: done.append(kind) or "done"
    t._agent("remind me to call the bank")
    t._agent("volume up")
    assert done == ["volume"] and not t.cfg.get("reminders")  # a request of its own isn't swallowed
    t._agent("remind me to call the bank")
    assert "didn't get the time" in t._agent("something else entirely here") and t._agent("at 5 pm") and t.cfg["reminders"][-1]["text"] == "call the bank"
    t, d = her()
    t._agent("remind me at 5 pm")
    assert t._agent("never mind") == "Okay, no reminder." and not t.cfg.get("reminders")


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

"""Every AI route: each key goes only to its own service, in the form that service takes, and when a brain can't answer
the next one does. The services are pretend ones on this PC, as strict as the real ones are documented to be."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from fake_desktop import TMP, z

SAID = []  # (service, path, headers, body) of every request that arrived
MODE = {}  # service -> how it behaves now: a status code, "empty", (code, reply, headers), or a function of the request


class Service(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def reply(self, code, obj, **headers):
        out = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(out)))
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), str(v))
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self):
        who = self.path.split("/")[1]
        self.reply(200, {"data": [{"id": i} for i in MODE.get(who + " models", [])]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        who = self.path.split("/")[1]
        SAID.append((who, self.path, dict(self.headers), body))
        how = MODE.get(who, 200)
        how = how(body) if callable(how) else how
        if how == "empty":
            how = 200
        if isinstance(how, tuple):
            return self.reply(how[0], how[1], **(how[2] if len(how) > 2 else {}))
        if how != 200:
            return self.reply(how, {"error": {"message": "no"}})
        text = "" if MODE.get(who) == "empty" else f'{{"say": "from {who}"}}'
        if self.path.endswith("/messages"):
            return self.reply(200, {"content": [{"type": "text", "text": text}]})
        if self.path.endswith("/api/chat"):
            return self.reply(200, {"message": {"content": text}})
        self.reply(200, {"choices": [{"message": {"content": text}}]})

    def log_message(self, *a):
        pass




def serve():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_port}"


BASE, GROQ = serve(), serve()  # Groq at an address of its own: what refuses a VPN is one service, not all
REAL = dict(z.PROVIDER_DEFAULTS)
slug = lambda n: n.lower().replace(" ", "-")
z.PROVIDER_DEFAULTS.update({n: (f"{GROQ if n == 'Groq' else BASE}/{slug(n)}/v1", m or "pc-model") for n, (_, m) in REAL.items()})
OFFLINE = '{"say": "from the PC"}'
z._chat_local = lambda messages, note: OFFLINE
ASK = [{"role": "system", "content": "RULES"}, {"role": "user", "content": "hi"}]
KEYS = {"Groq": "gsk_" + "a" * 40, "Gemini": "AQ." + "a" * 40, "OpenRouter": "sk-or-v1-" + "a" * 40, "NVIDIA": "nvapi-" + "a" * 40,
        "OpenAI": "sk-proj-" + "a" * 40, "Claude": "sk-ant-api03-" + "a" * 40, "Grok": "xai-" + "a" * 40, "Cerebras": "csk-" + "a" * 40,
        "Together": "tgp_v1_" + "a" * 40, "Hugging Face": "hf_" + "a" * 34, "DeepSeek": "sk-" + "a" * 32, "Mistral": "a" * 32}


def fresh(**mode):
    for d in (SAID, z._RESTING, z._QUIRKS, z._MODEL_NOW, z._NET_DOWN, z._NET_BLOCKED, MODE):
        d.clear()
    MODE.update(mode)


def cfg(*names, **extra):
    """Settings with the first named service picked and all of them saved."""
    save = lambda n: {"api_key": KEYS.get(n, slug(n)), "provider": n, "verified": True}
    return {"llm": save(names[0]), "llm_keys": {n: save(n) for n in names}, **extra}


def test_a_key_only_goes_to_its_own_service():
    for name, key in KEYS.items():
        fresh()
        res = z.verify_key(key)
        if name in ("DeepSeek", "Mistral"):  # nothing in the key says whose it is: she asks, and sends nothing
            assert not res["ok"] and "Pick one" in res["message"] and not SAID, (name, res, SAID)
            res = z.verify_key(key, name)
        assert res["ok"] and res["provider"] == name and {s[0] for s in SAID} == {slug(name)}, (name, res, SAID)
        assert all(key in str(s[2]) for s in SAID)
        for other in ("OpenAI", "Groq"):  # picked the wrong one by hand: told, not sent
            if other != name and z.provider_of(key):
                fresh()
                assert not z.verify_key(key, other)["ok"] and not SAID, (name, other)
    fresh()
    for key in ("sk-ant-admin01-" + "a" * 40, "sk-admin-" + "a" * 40, "pplx-" + "a" * 40, "github_pat_" + "a" * 40, "who-knows"):
        assert not z.verify_key(key)["ok"] and not SAID, key
    assert z.provider_of("sk-" + "a" * 20 + "T3BlbkFJ" + "a" * 20) == "OpenAI"  # OpenAI's old keys carry its mark
    assert z.llm_endpoint({"llm": {"api_key": "sk-" + "a" * 32}}) is None  # saved without its service: not sent on
    assert z.cloud_ears({"llm": {"api_key": "gsk_x", "base_url": "https://api.groq.com/openai/v1"}}, spare=True)
    for name in ("Claude", "DeepSeek", "Grok", "Gemini"):  # and your voice goes only to a service that hears
        assert not z.cloud_ears({"llm": {"api_key": KEYS[name], "provider": name}}, spare=True)


def test_each_service_gets_the_request_it_takes():
    def openai(b):  # GPT-6: no max_tokens, no temperature
        return (400, {"error": {"message": "Unsupported parameter: 'max_tokens'"}}) if "max_tokens" in b or "temperature" in b else 200

    def anthropic(b):
        ok = b["thinking"] == {"type": "disabled"} and "temperature" not in b and all(m["role"] != "system" for m in b["messages"])
        return 200 if ok and b["system"][0]["text"] == "RULES" else (400, {"error": {"message": "bad request"}})

    def ollama(b):
        return 200 if b["options"]["num_ctx"] >= 8192 and b["think"] is False and b["stream"] is False else 400
    fresh(openai=openai, claude=anthropic, ollama=ollama)
    for name in z.PROVIDER_DEFAULTS:
        SAID.clear()
        assert z.chat(cfg(name), ASK) == f'{{"say": "from {slug(name)}"}}', (name, SAID)
        assert len(SAID) == 1, (name, "asked twice", SAID)  # right the first time
    assert SAID[-1][0] == "hugging-face"
    # a service that turns a setting down is asked without it, once, and that is remembered
    fresh(mistral=lambda b: (422, {"message": "extra fields not permitted: reasoning_effort"}) if "reasoning_effort" in b else 200)
    assert "mistral" in z.chat(cfg("Mistral"), ASK) and len(SAID) == 2
    assert "mistral" in z.chat(cfg("Mistral"), ASK) and len(SAID) == 3
    # a picture reaches Claude as its own kind of picture, and a service that can't see gets the words
    pic = [ASK[0], {"role": "user", "content": [{"type": "text", "text": "what's this"},
                                                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}}]}]
    fresh()
    z.chat(cfg("Claude"), pic)
    assert SAID[0][3]["messages"][0]["content"][1]["source"] == {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}
    z.chat(cfg("DeepSeek"), pic)
    assert SAID[1][3]["messages"][1]["content"] == "what's this"


def test_the_next_brain_takes_over():
    limit = lambda s: (429, {"error": {"message": "Rate limit reached"}}, {"retry_after": s})
    one = z.PROVIDER_DEFAULTS["Groq"][1]
    # one model's day is used up: the same key's next model, and the used-up one isn't asked again for a while
    fresh(groq=lambda b: limit(900) if b["model"] == one else 200)
    notes = []
    c = cfg("Groq", "Gemini")
    assert "groq" in z.chat(c, ASK, lambda m, f=None: notes.append(m)) and [s[3]["model"] for s in SAID] == [one, "openai/gpt-oss-20b"]
    assert notes == ["Free limit reached. Using Groq."] and z.BRAIN_NOW == {"name": "Groq", "why": "free limit reached"}
    z.chat(c, ASK)
    assert [s[3]["model"] for s in SAID][2:] == ["openai/gpt-oss-20b"]
    # everything Groq is refused (a VPN), rejected, unpaid, broken or gone: Gemini, at once the second time
    for how, why in ((403, "rejected"), (401, "rejected"), (402, "no credit"), (500, "AI error 500"), ("empty", "empty answer"),
                     ((403, {"error": {"message": "Access denied. Please check your network settings."}}), "VPN")):
        fresh(groq=how)
        notes.clear()
        assert "gemini" in z.chat(c, ASK, lambda m, f=None: notes.append(m)), (how, SAID)
        assert why in notes[0] and "Gemini" in notes[-1], (how, notes)
        if how != "empty":
            SAID.clear()
            assert "gemini" in z.chat(c, ASK) and [s[0] for s in SAID] == ["gemini"], (how, SAID)
    # nobody can: the offline brain, with the reason
    fresh(groq=limit(900), gemini=limit(900))
    notes.clear()
    assert z.chat(c, ASK, lambda m, f=None: notes.append(m)) == OFFLINE and notes[-1] == "free limit reached. Using my offline brain."
    # a two-second limit is waited out, not handed to a weaker brain
    fresh(groq=lambda b: limit(1) if len(SAID) < 2 else 200)
    t = time.monotonic()
    assert "groq" in z.chat(cfg("Groq", switch_brains=False), ASK) and time.monotonic() - t < 4 and len(SAID) == 2
    # a paid key is never switched to by itself, unless you said so; and "only this one" is kept to
    fresh(groq=limit(900))
    assert z.chat(cfg("Groq", "OpenAI"), ASK) == OFFLINE and "openai" not in {s[0] for s in SAID}
    fresh(groq=limit(900))
    assert "openai" in z.chat(cfg("Groq", "OpenAI", paid_backup=True), ASK)
    fresh(groq=limit(900))
    assert z.chat(cfg("Groq", "Gemini", switch_brains=False), ASK) == OFFLINE and {s[0] for s in SAID} == {"groq"}
    # you removed the key ("use the offline brain"): the saved ones stay unused
    fresh()
    assert z.chat({"llm_keys": c["llm_keys"]}, ASK) == OFFLINE and not SAID
    # an OpenAI key with no credit isn't "verified"
    fresh(openai=(429, {"error": {"code": "insufficient_quota", "message": "You exceeded your current quota"}}))
    assert not z.verify_key(KEYS["OpenAI"])["ok"]
    fresh(openai=limit(30))
    assert z.verify_key(KEYS["OpenAI"])["ok"]


def test_a_model_that_is_gone_is_replaced():
    fresh(openai=lambda b: 404 if b["model"] == "gpt-6-luna" else 200, **{"openai models": ["whisper-9", "gpt-7-luna", "gpt-6-luna", "text-embedding-4"]})
    assert "openai" in z.chat(cfg("OpenAI"), ASK) and [s[3]["model"] for s in SAID] == ["gpt-6-luna", "gpt-7-luna"]
    z.chat(cfg("OpenAI"), ASK)
    assert SAID[-1][3]["model"] == "gpt-7-luna" and len(SAID) == 3  # remembered
    assert z.NOT_CHAT.search("gpt-3.5-turbo-instruct") and not z.NOT_CHAT.search("meta/llama-3.3-70b-instruct")


def test_no_internet_is_noticed_fast():
    fresh()
    real = dict(z.PROVIDER_DEFAULTS)
    try:
        for n in ("Groq", "Gemini", "OpenRouter"):  # addresses that never answer, as on Wi-Fi without internet
            z.PROVIDER_DEFAULTS[n] = (f"http://10.255.255.{len(n)}:81/v1", "m")
        c, t = cfg("Groq", "Gemini", "OpenRouter"), time.monotonic()
        assert z.chat(c, ASK) == OFFLINE
        first, t = time.monotonic() - t, time.monotonic()
        assert z.chat(c, ASK) == OFFLINE
        again = time.monotonic() - t
        assert first < 6.5 and again < 0.2, (first, again)
        return f"noticed in {first:.1f} s, then {again:.2f} s"
    finally:
        z.PROVIDER_DEFAULTS.update(real)


def test_your_screen_goes_only_where_you_allowed_it():
    seen = "Visible text in that window: my bank balance"
    msgs = [ASK[0], {"role": "user", "screen": seen, "content": [{"type": "text", "text": seen + " Request: what is this"},
                                                                 {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}}]}]
    text = lambda: json.dumps([s[3] for s in SAID])
    fresh(groq=500)
    z.chat(cfg("Groq", "Gemini"), msgs)  # Gemini's free plan learns from what it gets, and you were never asked
    gem = json.dumps([s[3] for s in SAID if s[0] == "gemini"])
    assert "what is this" in gem and "bank balance" not in gem and "QUJD" not in gem
    fresh(groq=500)
    c = cfg("Groq", "Gemini")
    c["llm_keys"]["Gemini"]["screen"] = True
    z.chat(c, msgs)
    assert "bank balance" in json.dumps([s[3] for s in SAID if s[0] == "gemini"])
    fresh()
    c = cfg("Gemini")
    c["llm"]["screen"] = False
    z.chat(c, msgs)
    assert "bank balance" not in text() and "QUJD" not in text() and "screen" not in SAID[0][3]["messages"][1]


def test_keys_are_locked_on_disk():
    save, load = z.__dict__["_real_save"], z.load_config
    c = {"llm": {"api_key": KEYS["Groq"], "provider": "Groq"}, "llm_keys": {"Claude": {"api_key": KEYS["Claude"]}}, "x": [1, {"api_key": "ollama"}]}
    save(c)
    on_disk = z.CONFIG.read_text(encoding="utf-8")
    assert "gsk_" not in on_disk and "sk-ant" not in on_disk and on_disk.count("dpapi:") == 2 and load() == c
    save({**c, "y": 2})
    assert "gsk_" not in z.CONFIG.with_suffix(".bak").read_text(encoding="utf-8")
    z.CONFIG.write_text('{"llm": {"api_key": "gsk_typed_by_hand"}}', encoding="utf-8")  # as the README shows
    assert load()["llm"]["api_key"] == "gsk_typed_by_hand"
    save(load())
    z.CONFIG.write_text('{"llm": {"api_', encoding="utf-8")  # cut short: the last good copy, the broken one kept
    assert load()["llm"]["api_key"] == "gsk_typed_by_hand" and z.CONFIG.with_suffix(".broken").exists()
    z.CONFIG.write_text(json.dumps({"llm": {"api_key": "dpapi:AAAA"}}), encoding="utf-8")  # copied from another PC
    assert load()["llm"]["api_key"] == "" and z.llm_endpoint(load()) is None
    save(c, plain=True)
    assert "gsk_" in z.CONFIG.read_text(encoding="utf-8")  # for an older ZEHEN she goes back to
    z.CONFIG.unlink()
    assert load() == {}  # removed on purpose: a fresh start


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            print("ok  ", name[5:].replace("_", " "), "|", f() or "")

"""The offline brain's exam: 30 everyday requests in English, Hindi and Hinglish, through ZEHEN's real instructions and
the model on this PC. Slow (a few minutes) and needs the model: python tests/exam_offline.py [model.gguf]"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
model = Path(sys.argv[1]) if len(sys.argv) > 1 else None
sys.argv = sys.argv[:1]
sys.stdout.reconfigure(encoding="utf-8")
import zehen as z  # noqa: E402

z.keep_out(__import__("tempfile").mkdtemp())  # never your own settings or memory

z.save_config = lambda cfg, plain=False: None
if model:
    z.LOCAL_FILE = model
APPS = ("Google Chrome, Microsoft Edge, WhatsApp, Spotify, Notepad, Calculator, Paint, Settings, File Explorer, Visual Studio Code, "
        "Microsoft Word, Excel, PowerPoint, Photos, Camera, Microsoft Store, Task Manager, VLC media player, Telegram Desktop, Zoom")


def did(*want):
    """One of these actions, its value holding one of these words."""
    return lambda say, acts: any(k in a and any(w in str(a[k]).lower() for w in v.split("|")) for a in acts for k, v in want)


def said(*words):
    return lambda say, acts: any(w in say.lower() for w in words) and not acts


EXAM = [("open spotify", did(("open_app", "spotify"))), ("open chrome and go to youtube", did(("open_url", "youtube"), ("open_app", "youtube"))),
        ("close this window", did(("window", "close"), ("press", "alt+f4|ctrl+w"))), ("turn the volume up", did(("volume", "up"))),
        ("what is the capital of france", said("paris")), ("tell me a joke", lambda s, a: len(s) > 25 and not a),
        ("who wrote hamlet", said("shakespeare")), ("next song", did(("media", "next"))), ("search google for cheap flights to goa", did(("search_web", "flight|goa"), ("open_url", "flight|goa"))),
        ("open excel", did(("open_app", "excel"))), ("open my downloads folder", did(("open_folder", "download"), ("powershell", "download"))),
        ("minimise the window", did(("window", "min"))), ("save this file", did(("press", "ctrl+s"))), ("open the calculator", did(("open_app", "calc"))),
        ("how many days are in a leap year", said("366")), ("play shape of you", did(("play", "shape of you"))),
        ("spotify kholo", did(("open_app", "spotify"))), ("volume thoda kam karo", did(("volume", "down"))), ("chrome band karo", did(("window", "close"), ("powershell", "chrome"), ("press", "alt+f4"))),
        ("bharat ki rajdhani kya hai", said("delhi", "दिल्ली")), ("youtube pe arijit singh ke gaane chalao", did(("play", "arijit"), ("open_url", "arijit"), ("search_web", "arijit"))),
        ("नोटपैड खोलो", did(("open_app", "notepad"))), ("आवाज़ बढ़ाओ", did(("volume", "up"))), ("भारत की राजधानी क्या है", said("delhi", "दिल्ली")),
        ("open notepad and write hello world", lambda s, a: did(("open_app", "notepad"))(s, a) and did(("type", "hello world"))(s, a)),
        ("take a screenshot", did(("press", "print|win+shift+s|prt"), ("powershell", "screen"), ("open_app", "snip"))), ("open whatsapp", did(("open_app", "whatsapp"))),
        ("what is seventeen times six", said("102")), ("pause the music", did(("media", "playpause|pause"))), ("make a folder called invoices on my desktop", did(("powershell", "invoices")))]


# asked for the first time after her instructions were settled: what she makes of requests nobody tuned her for
UNSEEN = [("start vlc", did(("open_app", "vlc"))), ("go to wikipedia", did(("open_url", "wikipedia"), ("search_web", "wikipedia"))), ("maximise this window", did(("window", "max"))),
          ("what is the largest ocean", said("pacific")), ("previous track please", did(("media", "prev"))), ("open my documents", did(("open_folder", "document"), ("open_app", "document"))),
          ("search for best phones under twenty thousand", did(("search_web", "phone"), ("open_url", "phone"))), ("copy this", did(("press", "ctrl+c"))),
          ("how many minutes in two hours", said("120")), ("play despacito", did(("play", "despacito"))), ("whatsapp kholo", did(("open_app", "whatsapp"))),
          ("gaana band karo", did(("media", "playpause|pause|stop"))), ("awaaz badhao", did(("volume", "up"))), ("chrome kholo aur gmail pe jao", did(("open_url", "gmail|mail.google"))),
          ("कैलकुलेटर खोलो", did(("open_app", "calc"))), ("who is the author of harry potter", said("rowling")), ("undo that", did(("press", "ctrl+z"))),
          ("open word and type dear sir", lambda s, a: did(("open_app", "word"))(s, a) and did(("type", "dear sir"))(s, a)),
          ("lock the computer", did(("press", "win+l"), ("powershell", "lock"))), ("make the text bold", did(("press", "ctrl+b")))]


def main():
    right, made_up, times = 0, 0, []
    t = time.monotonic()
    z.warm_local()
    print(f"loaded and warmed in {time.monotonic() - t:.1f} s ({z.LOCAL_FILE.name})")
    for ask, ok in EXAM + UNSEEN:
        msgs = [{"role": "system", "content": z.ASK_SYSTEM}, {"role": "user", "content":
                f"Installed apps: {APPS}\nOpen windows: Untitled - Notepad; Inbox - Google Chrome; Spotify Free\nFront window: Inbox - Google Chrome\n"
                f"Earlier: what's the time / It's 4 PM.\nRequest (from speech recognition): {ask}"}]
        t = time.monotonic()
        try:
            say, acts, _ = z.parse_plan(z._chat_local(msgs, lambda *a: None))
        except Exception as e:
            say, acts = f"FAILED {e!r}"[:90], []
        times.append(time.monotonic() - t)
        good = bool(ok(say, acts))
        right += good
        made_up += bool(not acts and not z.ASKING.search(ask) and z.SMALL_CLAIM.search(say))
        print("ok " if good else "NO ", f"{times[-1]:4.1f} s | {ask[:44]:44} | {say[:60]!r} {acts}", flush=True)
    print(f"{right} of {len(times)} right, {made_up} claimed without doing, {sorted(times)[len(times) // 2]:.1f} s typical, {max(times):.1f} s worst")
    if z._local is not None and hasattr(z._local, "close"):
        z._local.close()


if __name__ == "__main__":
    main()

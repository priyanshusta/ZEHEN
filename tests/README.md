# ZEHEN's tests

```
python tests/board.py          # about three minutes: run this before every commit
python tests/board.py --full   # about half an hour: wake word on many voices, the offline brain's exam
```

The tests run ZEHEN's real code against a pretend desktop, microphone and AI services. They never click, type, play a
sound, open your microphone, read your settings or use your keys.

| File | What it proves |
|---|---|
| `test_ai_windows.py` | Text for an AI app lands there or nowhere, 500 times, whatever window you switch to; your drafts stay yours |
| `test_ai_answers.py` | Answers are read when they are there; limits, sign-in pages and stuck apps are dealt with |
| `test_brains.py` | Every AI key goes only to its own service; the next brain takes over; keys are locked on disk |
| `test_offline.py` | The offline brain's requests fit, it never claims what it didn't do, nothing big is fetched unasked |
| `test_phrases.py` | Everyday requests that need no AI; her typing never lands in the window you are using |
| `test_speech.py` | Whole sentences, numbers and prices read as a person says them, Hindi, never an error dump |
| `test_first_run.py` | Broken downloads go on and are checked; the tutorial waits for you; "check yourself" |
| `test_wake_name.py` | How her name is learned and matched, by sound, with no key and no internet |
| `test_talk_key.py` | Right Ctrl: tap, hold, ordinary shortcuts; "undo that"; "what can I say?" |
| `test_agy.py` | Antigravity through its own command tool: no window, no typing, stop ends it |
| `test_app_brains.py` | ChatGPT, Gemini and the AI apps as her two brains: who does what, the model you pick, real pictures, 3D changes, and the next one taking over |
| `test_messages.py` | Messages, emails, texts and calls: written, read to you, changed, and sent only when you say so |
| `test_projects.py` | A project by voice: folder, files, run, errors fixed, output said; dangerous code waits for your yes |
| `test_kit3d.py` | Her 3D toolbox in real Blender: people and animals whole in every movement, land, fire, smoke (skipped without Blender) |
| `test_voice.py` | The real listening loop on a pretend microphone: plugging in, muting, dictation, "stop" while she works |
| `test_mcp.py` | Both MCP bridges against the real app side: stuck commands, long jobs, Stop, Esc |
| `test_update.py` | An update that can't start goes back by itself |
| `exam_offline.py` | 50 everyday requests to the offline brain, in English, Hindi and Hinglish |
| `wake/` | Learning a wake phrase and waking, on 16 voices, 9 phrases and 5 kinds of room, and an hour of ordinary talk (`make_voices.py`, `made.py`, then `bench.py`) |

By hand before a big release, because no computer can: a real account with each AI service, real people's voices, an
install on a laptop that never had ZEHEN, and one with Smart App Control on.

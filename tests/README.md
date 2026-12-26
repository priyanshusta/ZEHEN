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
| `test_voice.py` | The real listening loop on a pretend microphone: plugging in, muting, dictation, "stop" while she works |
| `test_mcp.py` | Both MCP bridges against the real app side: stuck commands, long jobs, Stop, Esc |
| `test_update.py` | An update that can't start goes back by itself |
| `exam_offline.py` | 50 everyday requests to the offline brain, in English, Hindi and Hinglish |
| `wake/` | Learning a wake phrase and waking, on 16 voices, 9 phrases and 5 kinds of room |

By hand before a big release, because no computer can: a real account with each AI service, real people's voices, an
install on a laptop that never had ZEHEN, and one with Smart App Control on.

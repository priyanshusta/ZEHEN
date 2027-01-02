<div align="center">

<img src="docs/media/banner.svg" alt="ZEHEN: the open-source J.A.R.V.I.S. that runs your whole Windows PC, and an open-source alternative to OpenAI Skydive" width="100%">

<h1>ZEHEN — a Real J.A.R.V.I.S. That Runs Your Whole Windows PC</h1>

**The free, open-source J.A.R.V.I.S. for Windows 10 and 11. ZEHEN is not just a voice assistant: it is a J.A.R.V.I.S.-style AI agent that runs your whole PC. It opens apps and files, clicks, types, fills forms, reads your screen, knows the shortcuts of 46 apps, writes code and draws, step by step until the job is done. Ask by voice ("Hey Zehen", in English, Hindi or Hinglish), let Claude, Codex, Cursor or Antigravity drive it over MCP, or point with your hands. It runs on the Claude, Antigravity, ChatGPT or Gemini you already use, a free key, or fully offline: no API key needed.**

**New in 0.6.2: she wakes when you call, and only your yes sends.** Two listeners for her name, WhatsApp calls that find their button, messages in your own words, and a check of the right person right before anything goes.

**From 0.6.1: she hears you far better.** New ears (TinyASR) make half the mistakes with real English speakers, cope with people talking nearby, and make Hindi and Hinglish really work. "Message her I'll be late" now just works, and nothing is ever sent without your yes.

**From 0.6.0: say it, and it's done.** Real pictures in Paint, whole 3D scenes with people and animations in Blender, complete coding projects (folder, code, run, result) and messages she writes, reads back and sends only when you say so. Two brains to pick: Gemini or ChatGPT in the browser for quick things, Antigravity or Claude for big jobs, no API key needed. Her wake name is learned in three tries. Full list in the [changelog](CHANGELOG.md).

<a href="https://github.com/priyanshusta/ZEHEN/releases/latest/download/ZEHEN-Setup.exe"><img src="https://img.shields.io/badge/%E2%AC%87%20Download%20for%20Windows-free%20%C2%B7%20one%20click-00e5ff?style=for-the-badge&labelColor=08121a" alt="Download ZEHEN for Windows 10 and 11: free, installs in one click" height="40"></a>

<sub>Windows 10 and 11 · no account · no admin rights · <a href="#quick-start">install notes</a> · if ZEHEN helps you, a ⭐ helps others find it</sub>

[![GitHub stars](https://img.shields.io/github/stars/priyanshusta/ZEHEN?style=flat-square&labelColor=08121a&color=00e5ff)](https://github.com/priyanshusta/ZEHEN/stargazers)
[![GitHub forks](https://img.shields.io/github/forks/priyanshusta/ZEHEN?style=flat-square&labelColor=08121a&color=00e5ff)](https://github.com/priyanshusta/ZEHEN/network/members)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-00e5ff?style=flat-square&labelColor=08121a)](LICENSE)
![Windows 10 and 11](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-00e5ff?style=flat-square&labelColor=08121a)
![Python 3.12 or 3.13](https://img.shields.io/badge/python-3.12%20%7C%203.13-00e5ff?style=flat-square&labelColor=08121a)
![Camera stays local](https://img.shields.io/badge/camera-never%20leaves%20PC-3dff9a?style=flat-square&labelColor=08121a)
[![Featured on Medium](https://img.shields.io/badge/featured%20on-Medium-3dff9a?style=flat-square&labelColor=08121a)](https://medium.com/ai-decode/10-crazy-github-projects-that-turn-your-devices-into-computer-controllers-778b1c478d78)

[Website](https://zehen.cloud/) &nbsp;|&nbsp; [Commands](https://zehen.cloud/commands/) &nbsp;|&nbsp; [Quick Start](#quick-start) &nbsp;|&nbsp; [Why ZEHEN](#why-zehen) &nbsp;|&nbsp; [AI Agent](#voice--ai-desktop-agent) &nbsp;|&nbsp; [Claude &amp; Antigravity](#use-your-claude-or-antigravity-subscription) &nbsp;|&nbsp; [Gestures](#hand-gestures-webcam-virtual-mouse) &nbsp;|&nbsp; [Architecture](#architecture) &nbsp;|&nbsp; [Privacy](#privacy--security) &nbsp;|&nbsp; [FAQ](#faq) &nbsp;|&nbsp; [Roadmap](ROADMAP.md)

<br>

<a href="https://zehen.cloud/#new"><img src="docs/media/zehen-film.jpg" alt="Meet ZEHEN: your PC, by voice. Say Hey Zehen, and ZEHEN fills in the spreadsheet, writes the email, attaches the file and sends it" width="100%"></a>

<b><a href="https://zehen.cloud/#new">▶ Watch “Meet ZEHEN” (1 min)</a></b><br><sub>One spoken request: ZEHEN updates the invoice tracker, emails the total with the file attached, then moves on to the rest of the day’s work.</sub>

<br><br>

<img src="docs/media/zehen-buddy.webp" alt="ZEHEN's furry mascot: its mouth follows her voice sound by sound; it reads a little ZEHEN book and paints a rainbow, then shakes the paint off; left alone it splits in two, its blue twin wears a bow tie, and the pair play cricket, tug of war and balloon pop, then merge back into one when you call her" width="100%">

<sub><b>Meet the buddy.</b> ZEHEN's furry mascot lives on your desktop and its mouth follows her voice, sound by sound. It reads, it paints (then shakes the paint off like a wet dog). Leave ZEHEN be for half a minute or so and it splits in two, its twin a little blue fellow in a bow tie: cricket and football with the ball flying across your screen, hide and seek behind your taskbar and windows, tug of war, and chats in between. Call her and they merge back into one. <a href="#the-buddy">More about the buddy</a></sub>

<br><br>

<table>
<tr>
<td width="50%" align="center"><a href="https://zehen.cloud/#demo"><img src="docs/media/zehen-paints.webp" alt="ZEHEN demo: one sentence, and ZEHEN paints a colourful outer-space scene across a whole Microsoft Paint page with the real mouse" width="100%"></a><br><sub><b>“Hey Zehen, paint an outer-space scene”</b><br>A whole page in Paint: real strokes, colours, fills.</sub></td>
<td width="50%" align="center"><a href="https://zehen.cloud/#demo"><img src="docs/media/zehen-excalidraw.webp" alt="ZEHEN demo: ZEHEN keeps listening and draws a bar chart, a pie chart and a flowchart side by side in Excalidraw" width="100%"></a><br><sub><b>Keep talking. Keep drawing.</b><br>Bar chart, pie chart, flowchart: one board in Excalidraw.</sub></td>
</tr>
</table>

<sub>Real screen recordings of ZEHEN on Windows 11. Your own Claude plan thinks inside Antigravity, hidden in the background. <a href="https://zehen.cloud/#demo">Watch them in 1080p</a></sub>

<br><br>

<a href="https://zehen.cloud/#demo"><img src="docs/media/zehen-demo.gif" alt="ZEHEN bonus: hand-gesture mouse on Windows, moving the cursor, clicking, scrolling, zooming and writing in the air with a webcam" width="100%"></a>

<sub><b>Bonus: your webcam becomes a mouse.</b> Point, pinch to click, scroll, zoom with two hands, write in the air. Recorded live on a standard laptop webcam.</sub>

</div>

<br>

## Overview

**ZEHEN** is a free, open-source **J.A.R.V.I.S. / Iron Man–inspired AI agent that runs your whole Windows 10 or Windows 11 PC**. It turns an ordinary microphone into an **AI desktop agent** that sees your screen and works your apps for you, and, as a bonus, an ordinary laptop webcam into a precision **hand-gesture virtual mouse**. No extra hardware.

Say **"Hey Zehen"** (or a wake name you choose, like "Hey Jarvis") and the voice agent takes over: **seeing the window in front of you**, hearing you on your PC with TinyASR (the text is ready about 0.1 s after you stop), planning multi-step actions via **Windows UI Automation** and **PowerShell**, and speaking back through an offline **Kokoro 82M** neural voice. Big jobs can go to the **Claude** or **Google Antigravity** app you already pay for, and it works the other way round too: as an **MCP server**, ZEHEN lets Claude, Antigravity, Codex, Cursor or any MCP app do jobs on your PC while you watch ([how it works](#let-claude-antigravity-codex-or-cursor-use-zehen-mcp)). Prefer your hands? MediaPipe tracks **21 landmarks per hand** for cursor movement, pinch clicks, scrolling, two-hand zoom, app switching, a launcher, and mid-air handwriting.

> Featured at **#9 on Medium** in [*"10 Crazy GitHub Projects That Turn Your Devices Into Computer Controllers"*](https://medium.com/ai-decode/10-crazy-github-projects-that-turn-your-devices-into-computer-controllers-778b1c478d78).

<table>
<tr>
<td width="33%" valign="top">

**J.A.R.V.I.S. Voice &amp; Computer Use**

One offline wake word, then plain language. The agent sees your screen (selected text, on-device OCR, and a screenshot for vision keys), inspects clickable UI controls by name via Windows UI Automation, opens apps, types, runs PowerShell, reads command output, and keeps going (up to 8 rounds) until the whole request is done. Common commands run locally in milliseconds with zero LLM calls.

</td>
<td width="33%" valign="top">

**Webcam Virtual Mouse**

Point to move, pinch to click or drag, double-pinch to open, two fingers to scroll, both hands to zoom, swipe to switch apps, three fingers to write in the air. One Euro smoothing and click-lock keep cursor targeting steady, and touching your real mouse yields control immediately.

</td>
<td width="33%" valign="top">

**Frosted-Glass Stark HUD**

A small Windows acrylic pill displays live hand state, wake waveform, and spoken captions. Point at the gear on the pill and it starts to spin (and the pointer turns into a hand) so you know it's the way in; click it and the full panel blooms open right there, petal by petal out of the gear (it folds back into it the same way); pointing at the pill never opens it. You can switch to voice-only mode with a single click or `"turn off the camera"` — turning the physical webcam stream off completely.

</td>
</tr>
</table>

## Say It, and It's Done

What ZEHEN does with one sentence, who does the thinking, and what it needs. Ask "what do you need?" and she checks your PC and tells you.

| You say | What happens | It needs |
|---|---|---|
| "Paint a lion resting under a tree" | Gemini or ChatGPT makes a real picture; it opens in Paint and is kept in your Pictures | Gemini or ChatGPT, signed in once in her browser |
| "Make it sunset with an orange sky" | The same picture, changed | The same |
| "Draw a flowchart of the login" | Drawn live in Paint or Excalidraw, stroke by stroke | Nothing more |
| "Open Blender and make a realistic mountain" | A real 3D scene opens in Blender: ridges, rock, snow, fir trees, sky and camera | [Blender](https://www.blender.org) (free) |
| "Make two men fighting in a boxing ring with people watching" | Whole, moving people (they walk, run, wave, dance, fight, sit) and animals, never loose parts | The same |
| "Animate a rocket launch", then "make it red and add big fire" | It plays in Blender; each change is made in the scene you have open and shown through its camera | The same |
| "Make a folder called shop and start a website project" | Antigravity or Claude Code writes the files unseen in the background, she runs it, sends errors back to be fixed, and opens the result, in about a minute | Antigravity, or Claude Code, or a free key. Python or Node to run programs |
| "Add a contact page", "what's the output?", "run it again" | The project you have open is changed, run and shown again | The same |
| "Switch to my bakery project", "what are my projects?", "undo that" | Any project folder on your PC, by name or with CHOOSE in the AI APPS tab; a change can be taken back whole | The same |
| "Do it again", "stop" | The last job once more, whole; or it ends at once, and the pill says so | Nothing more |
| "Draft a nice message to Mom that I'll be late" | She opens the chat, writes it, reads it to you and waits. "Make it shorter", "add that I'm sorry", then "send it" | WhatsApp for Windows |
| "Write an email to Rahul about leave tomorrow" | The same, in Gmail or Outlook | His address, told to her once |
| "Call Mom", "send an SMS to Dad", "call Dad on my phone" | WhatsApp, or your own phone through Windows Phone Link. She asks before she calls or sends | Phone Link for SMS and phone calls |

Nothing is sent, called or bought without your yes.

## Why ZEHEN

Most open-source "Jarvis" repositories are keyword `if/elif` scripts using robotic `pyttsx3` voices, and most "virtual mouse" repositories are raw 50-line OpenCV demos with jittery cursors and constant misclicks. ZEHEN combines real HCI smoothing with a genuine multi-step desktop agent in a single file ([`zehen.py`](zehen.py)).

| Capability | ZEHEN | Typical Python "Jarvis" Scripts | Basic OpenCV Virtual Mouse |
|---|---|---|---|
| **Hand tracking &amp; cursor feel** | 21-point MediaPipe × 2 hands, One Euro filter, pinch click-lock, gesture debounce, yields to real mouse | None | Raw landmarks, cursor jitter, frequent false clicks |
| **Screen awareness** | Reads the front window, your selection and all visible text on-device (Windows OCR, ~0.25 s); sends a screenshot to vision-capable keys; clicks any words it can see | None | None |
| **Desktop automation (Computer Use)** | Multi-step AI agent via Windows UI Automation (`ui_list`, `click` by control name) + PowerShell | Hardcoded `if/elif` commands or basic `webbrowser` calls | Cursor movement only |
| **Wake word &amp; hearing** | Your own wake name, heard on your PC with no key, no AI and no internet: a keyword spotter that has learned how many voices say it, surer still after 3 samples of yours + local TinyASR ears (~0.1 s) for English, Hindi and Hinglish | Cloud-only STT or noisy keyword triggers | None |
| **Spoken replies** | Offline Kokoro 82M (`int8`) neural TTS | Robotic `pyttsx3` system voice | None |
| **Your existing AI plan** | Hands big jobs to the **Claude** or **Google Antigravity** desktop app you already pay for, no API key | None | None |
| **Hands for your AI app (MCP)** | Claude, Antigravity, Codex, Cursor, Kiro and VS Code use 47 ZEHEN tools on your PC (open, click, type, fill forms, read the screen, draw, run PowerShell) through a 0.4 MB native bridge, connected in one click, with a live view of the plan | None | None |
| **AI brain flexibility** | Free cloud (Groq, Gemini, OpenRouter, NVIDIA), Ollama or LM Studio on your PC, OpenAI, Claude, DeepSeek, Grok, Mistral, custom **or** offline Qwen3 1.7B via `llama.cpp`; when one is full, the next takes over | Single paid OpenAI key hardcoded | None |
| **Setup &amp; footprint** | Single file `zehen.py`, automatic first-run checklist, about 0.1 GB RAM when idle, AGPL-3.0 license | Fragile manual dependencies | Toy script |

## Quick Start

### Download (easiest)

**[⬇ Download ZEHEN-Setup.exe](https://github.com/priyanshusta/ZEHEN/releases/latest/download/ZEHEN-Setup.exe)** and double-click it. No admin rights needed.

- It uses the Python 3.13 on your PC, or installs Python 3.13 just for you, next to any other.
- It downloads the latest ZEHEN release and its libraries (a few minutes the first time), adds a Start menu shortcut (and a desktop one, if Windows allows it) with ZEHEN's icon, and opens ZEHEN.
- **It updates itself:** about a minute after it starts, an installed ZEHEN checks GitHub for a newer release. It downloads it, checks that the new code compiles and that any new libraries install, then swaps every file at once, so it is never half updated. The new version runs from the next start. Turn this off with `"auto_update": false`.
- Uninstall from **Settings › Apps › ZEHEN**. Your downloaded voices and models stay unless you tick the box to remove them.
- The installer isn't code-signed yet, so Windows SmartScreen may say *"Windows protected your PC"*: click **More info › Run anyway**. Every line of it is in [`installer/zehen_setup.py`](installer/zehen_setup.py), and it is built with the steps in [`.github/workflows/release.yml`](.github/workflows/release.yml) (for now on the developer's own PC, not by GitHub), so you can build the same one yourself.

### From source

**Requirements:** Windows 10 or Windows 11, Python 3.12 or 3.13, and a microphone. A webcam is optional: without one (or with **Voice only** on the first screen) everything except hand gestures works by voice.

```bash
git clone https://github.com/priyanshusta/ZEHEN.git
cd ZEHEN
.\ZEHEN.bat
```

`ZEHEN.bat` locates Python (even if it is not on `PATH`), installs dependencies on first run, and launches ZEHEN in the background. On first start, a **setup checklist** downloads only missing components with live progress bars (a broken download goes on where it stopped), checks that it can hear you, records three samples of your voice saying the name so it wakes reliably for your accent, and helps you pick a brain.

- Run `python zehen.py --setup` to trigger the dependency/model checklist from a terminal (or say `"run setup"`).
- Run `python zehen.py --test` to execute the built-in self-test suite without a camera.
- Run [`build.bat`](build.bat) to bundle a standalone `dist\ZEHEN.exe` via PyInstaller (requires ~3 GB free disk space while building).
- **Releasing (maintainers):** bump `VERSION` in `zehen.py` and push to `main`. GitHub Actions builds `ZEHEN-Setup.exe` and publishes release `v<VERSION>`, and every installed copy updates itself.

Models are stored locally in `%USERPROFILE%\.zehen`:

| Component | Size | Role | License |
|---|---|---|---|
| MediaPipe Hand Landmarker | 8 MB | 21-point two-hand tracking on CPU | Apache-2.0 |
| Vosk small English (`en-us`) | 40 MB | Offline wake word &amp; backup speech recognition | Apache-2.0 |
| TinyASR English (Telegram) | 41 MB | Her English ear: the text is ready about 0.1 s after you stop | Apache-2.0 |
| TinyASR Hindi + language detector (downloaded only when you turn on Settings › Hindi) | 47 MB | Hindi &amp; Hinglish, with English words kept in English letters | Apache-2.0 |
| Moonshine v2 base (`sherpa-onnx`, spare) | 141 MB | English where TinyASR can't run (a PC without AVX, or Windows blocks it) | MIT |
| Wake-name keyword spotter (`sherpa-onnx` zipformer, 3.3M parameters) | 5.5 MB | Hears the wake name you type, like "Hey Jarvis", in anyone's voice, with no training | Apache-2.0 |
| Whisper `base.en` (`faster-whisper`) | 145 MB | Spare English ear, if the others can't load (`"ear": "whisper"` makes it her only ear) | MIT |
| Whisper `small` (`faster-whisper`, spare) | 480 MB | Hindi &amp; Hinglish where TinyASR can't run | MIT |
| Silero VAD v6.3 (`16k` ONNX) | 1.3 MB | Knows when you start and stop talking (near-zero end-of-speech delay) | MIT |
| Smart Turn v3.2 (CPU ONNX) | 8.7 MB | Hears from how you speak, not only the silence, that you have finished | BSD-2-Clause |
| openWakeWord feature models + your `hey_zehen.onnx` (optional) | 2.4 MB + 0.2 MB | Trained "Hey Zehen" detector: [train it in Colab](tools/train_hey_zehen.md) | Apache-2.0 |
| Kokoro 82M (`int8` ONNX) | 120 MB | Offline neural text-to-speech voice | Apache-2.0 |
| Qwen3 1.7B (`Q4_K_M`, optional) | 1.1 GB | Fully offline AI planning via `llama.cpp`, for simple requests. Downloaded only when you ask: say `"get the offline brain"` (runs in a process of its own) | Apache-2.0 |

## Voice &amp; AI Desktop Agent

After ZEHEN greets you, say **"Zehen"** at the start of a phrase followed by a plain-language request:

```text
"Zehen, open Spotify."
"Zehen, search for flights to Goa on Edge."
"Zehen, what is using my CPU?"
"Zehen, move everything in Downloads older than a month to D drive."
"Zehen, open Notepad and write a shopping list."
"Zehen, search on YouTube about how Jarvis works."
"Zehen, open a blank spreadsheet."
```

### How a Request Executes

1. **Wake.** Say `"Hey Zehen"`, or a wake name you choose in **Settings › Wake word** (`"Hey Jarvis"`, or a single word like `"Hello"`): it is heard by an on-device keyword spotter that knows how the name can sound, English and Indian accents included (for a name of your own she works that out by herself, in the background), and you can go straight on to the request (`"Hello, open WhatsApp"`). It works untrained, and much better once she has three samples of *your* voice: she compares how they sound, so it doesn't matter how a recogniser would spell the name. In our tests with computer voices she heard more than 8 of 10 untrained calls in a normal room; from far away, teach her your voice, and with a TV on tap **Right Ctrl** instead. The pill shows the name to say, big (`SAY "HEY JARVIS"`). A name only counts at the start of what you say, so ordinary conversation (`"say hello to everyone"`, `"that is insane"`) does not wake it: in testing, 1 false wake in 180 sentences with `"Hello"` as the name.
2. **Hear.** Your request is transcribed on your PC by TinyASR, about 0.1 s after you stop, in English, Hindi or Hinglish. It is told your open window and app names, so terms like `"Jupyter"` stay accurate. A mumble gets "Sorry, say that again?" instead of a guessed action. Your voice stays on your PC, even with a Groq key: Groq's Whisper hears you only where TinyASR can't run, or if you ask for it with `"ear": "cloud"`. Vosk serves as a backup transcript to recover common mishearings (`"like"` → `"click"`).
3. **Plan.** The language model first writes down what you actually mean (what "this" or "the first one" refers to, what a mishearing probably was), shown on the HUD while it works, then responds with strict JSON actions; anything outside the supported action schema is discarded.
4. **Act.** Opens apps, focuses windows or browser tabs by name, opens URLs, runs web searches, types text, triggers keyboard shortcuts, adjusts volume/media, clicks UI elements by accessible name, and executes PowerShell.
5. **Look.** PowerShell stdout and accessible UI control lists are fed back to the model so it can verify progress and continue, round after round, until every part of the request is done (up to 8 rounds).
6. **Answer.** It speaks the outcome aloud via Kokoro 82M, retains recent conversation context, and listens briefly for a follow-up reply without repeating the wake word. Say **"Zehen"** while it is talking to cut it off mid-sentence and give a new request (after voice enrollment, so its own voice never interrupts itself).

### Screen Awareness

Ask about what you are looking at, and ZEHEN looks first:

```text
"Zehen, what's on my screen?"
"Zehen, summarise this page."
"Zehen, explain this error."
"Zehen, reply to this email saying I'll call tomorrow."
"Zehen, rewrite the selected text more politely."
"Zehen, click on Download now."
"Zehen, read this."
```

- **What it reads:** the front window's title, the text you have selected (UI Automation, no clipboard), and every visible line of text in that window via **Windows' built-in OCR** (offline, free, about 0.25 s). ZEHEN's own HUD is painted out so it never reads itself.
- **When it can see pictures:** with a **Gemini**, **OpenAI** or **Groq** key, a downscaled screenshot is attached too, so the model understands layout, charts and images (Groq's main model is text-only, so ZEHEN sends the picture to Groq's own picture model; when that one is busy, the OCR text still goes). The offline brain gets the OCR text.
- **Clicking what it sees:** `"click on <words>"` tries the accessible name first and falls back to finding those words on screen, so it works on canvas apps, images with text, and buttons with no accessibility label. When neither finds it, the planner maps the screen (every control numbered, plus a screenshot when the brain can see) and picks the right one.
- **Its own cursor:** from the moment ZEHEN starts, a little glass orb with a face rests beside the HUD pill: wide-eyed while listening, its mouth moving while it speaks, eyes closed when paused. Before ZEHEN clicks, plays or types, it glides to the spot (its point is exactly where it acts), looks where it is going, squints happily as it clicks, and shows a small label of what it is doing. You always see the action before it happens. Turning off Windows' *Animation effects* stops the gliding.
- **"Click on the first Priyanshu":** order words (first, second, last) pick which match, and a stray number from speech is ignored. "Move the mouse to <words>" moves without clicking.
- **Rewriting in place:** for "rewrite", "fix" or "translate" with text selected, the new text is typed over the selection.
- **Only when you ask:** screen text is gathered only for requests about the screen (`this`, `screen`, `summarise`, `explain`, `reply`, `read`...). Everything else gets the window title alone. Set `"screen": false` to turn it off, or `"vision": false` to never send a picture.

### The Buddy

ZEHEN's mascot is a small furry drop with a point. It is ZEHEN's own cursor: it glides to whatever ZEHEN is about to click, and between jobs it rests by the pill and lives a little life of its own. It is painted live with soft light, real fur and true transparency in about 3 milliseconds a frame, so it stays light on your PC.

- **It talks with her voice.** While ZEHEN speaks it turns to look right at you, and only its mouth moves, shaped by every sound: it opens wide for loud vowels, rounds into an *o* for dark ones, widens into an *e* for bright ones, shows its teeth on an *s*, and closes between words.
- **It thinks along with her.** While she thinks it does one little job after another, dealt at random and never the same twice running:
  - **Its laptop.** It crouches, pops a laptop out of its belly, tosses it to its side and flips the lid up, turned to itself: you see the lid's back, never the screen, only the screen's light on its face. It works a story or two: it types, stops to think with its eyes up while the light goes warm, gets it (an *o*), and its eyes run down the lines as the answer streams in; or it sends a prompt and leans back to watch; or the light flashes red, it jolts back, leans in, squints and types the fix. Each ends in green light and a proud look at you, and the laptop goes back into its belly.
  - **Bubble gum,** blown slowly, breath by breath, until it pops all over its face (a deadpan look at you, then it sucks it back in).
  - **A checklist** on a clipboard turned to itself: a pencil writes each line, taps the board while it thinks, and a green tick pops up for every line done.
  - **A seedling** that grows into a flower; it leans in to smell it.
- **Then it does what she does.** The moment ZEHEN clicks or types on your screen it puts its things away (the laptop's lid snaps shut and it flies back into it) and rides her cursor; while she draws in Paint it paints at its easel. When she's done it puts everything away at once and gives a happy squish. It perks up while she listens and dozes while paused.
- **Its own little shows.** Just after ZEHEN has done something for you it only breathes, blinks and follows your mouse with its eyes. Five seconds after you last used her it starts its acts, one after another with a short rest between: a book, bubbles, a song, juggling, fireflies, counting stars, a balloon, bubble gum, a seedling. Tap it any time for one (and many more).
- **Never the same act twice in a row.** Acts are dealt like cards: every one comes round once before any comes again, and each game's endings (a six, a four, bowled, caught; who wins the tug) take their turns too.
- **Its point stays put.** Whatever it does, its point stays on its own side. Only now and then, when it hops right about to face the other way, does the point swing over the top to trail behind it, its fur swishing after it, its face just as it is.
- **It reads.** A little book held up in front of it, the cover to you (*ZEHEN, Workflows* on the front, a blurb and a barcode on the back), its eyes peeking over the top, each page rising over the top edge as it turns. Now and then it chuckles at a good bit.
- **It paints while ZEHEN draws.** While her pen draws in Paint, it stays home at a little easel and paints along, dab by dab, for as long as she draws: a sky, the sun, a green hill, a rainbow band by band, flecks of each colour landing on its fur. Then it shakes like a wet dog and the paint whooshes off into the air. (Each outline in Paint is drawn twice, a pixel apart, so the fills stay inside the lines.)
- **Left alone, it splits in two.** Somewhere between 20 and 40 seconds after you last used ZEHEN (a new pick each time, so it never feels like a timer) it finishes its act and splits in two, as long as nothing is full screen. Its twin is a little blue fellow with brows and a red bow tie. They pick a game and really play it, round after round with the same ball, each round on from where the last one left off, the bat and stumps, the goal or the table out from the first round to the last (a whole six-ball over of cricket, a five-kick penalty shoot-out, rally after rally of ping-pong, best of three at tug of war), then take a break (reading together, a high five, bubble pass, hide and seek, his tries to impress her, seesaw or leapfrog), and between each they chat like two friends: one talks, leaning in, the other nods along, eyes going wide at the good bit, and a punchline has them both laughing. They feel every result: the winner jumps for joy, the loser hangs its head, brows up, a little frown.

| Game | What happens |
|---|---|
| Cricket | A full over, six balls, the run-up every time: a dot ball blocked dead (the bowler walks up, scoops it up and goes back to its mark), a six or a four that flies far across your screen while the bowler runs after it, scoops it onto its head and brings it home, bowled (stumps flying), or caught. |
| Football | A shoot-out, five penalties, the twin in goal: top corner over his dive (the net bulges), a save he holds on to, off the crossbar, or over the bar and far across the screen, and he trots off to fetch it. |
| Catch | Throw after throw: lobs, fast ones, bounce passes, sky-high ones, a frisbee. |
| Balloon pop | Blown up, batted back and forth, bigger with every hit, until it trembles and pops. |
| Tug of war | Best of three, and every pull sways its own way and either can win: a last yank sends the loser tumbling head over heels, or the rope snaps and both roll away. They sit up dizzy, stars round their heads, and laugh. |
| Ping-pong, keepy-uppy, basketball | Rallies that speed up to a smash, headers, swishes and rim-outs. |
| Reading together | Side by side with their books; one chuckles and the other leans over to see. |
| Hide and seek | All over your screen: the seeker shuts its eyes and counts while the other hops off and hides behind the taskbar, the pill, the window in front or the screen's edge, peeking out now and then. The seeker checks a place or two and finds it, or the hider slips out and races home first. |
| Impressing her | He fluffs himself up and walks over: a flower (she smells it, or sneezes all over it), a song (his voice cracks, or she sways along), a big flip (a perfect landing, or flat on his face), or a little speech, chest out. |

- **The moment you call ZEHEN**, they rush together from wherever they are and merge into one.
- **Light on your PC.** Nothing is drawn while your PC is locked, quiet acts are drawn 20 times a second, and whoever is out on the screen gets a little window of its own only while it's out there. Ten minutes after you last used ZEHEN the pair slow right down: reading together and passing bubbles, with long rests.
- **Play with it.** Drag it anywhere and it stays there. Tap it for a random act.
- **Calm when you want calm.** With Windows' *Animation effects* turned off (Settings, Accessibility, Visual effects), it stands still and only blinks.

### Built-In Capabilities

- **Video playback:** Say `"play the first video"`, `"play the third one"`, or `"play lo-fi beats on YouTube"`. ZEHEN inspects visible browser controls via UI Automation, skips ads, and launches the matching video (or searches YouTube when the title is not on screen).
- **A talk key:** tap **Right Ctrl** and talk, no name needed; hold it and what you say is typed where your cursor is when you let go. Ctrl+C and the like still work as always.
- **Undo and help:** `"undo that"` puts back the last thing she did, `"what can I say?"` lists six things for the app in front, and `"check yourself"` tests her microphone, files and brain.
- **Voice dictation:** Say `"click on the search bar"` (or `"message box"`, `"address bar"`). ZEHEN focuses the field, says `"Ready to type."`, and dictates with punctuation and capitalization until you say `"send"` or `"stop typing"`.
- **Instant zero-AI commands:** `"scroll down"`, `"scroll up a lot"`, `"click"`, `"double click"`, `"right click"`, `"go back"`, `"new tab"`, `"copy"`, `"paste"`, `"zoom in"`, `"volume down"`, `"pause"`, `"close window"`, `"type hello"`, `"search for flights"`, `"open YouTube"`, and chains joined by `"and"` or `"then"` execute locally in milliseconds without calling an LLM.
- **Everyday tasks, in your own words:** `"search on YouTube about how Jarvis works"`, `"open YouTube and search for lo-fi"`, `"search Amazon for running shoes"`, `"find lo-fi music on Spotify"`, `"open the spreadsheet"` (Excel), `"open a blank spreadsheet"`, `"create a new Word document"`, `"make a presentation"` (a new, empty one, ready to type in; Google Sheets, Docs or Slides when Office isn't installed), `"open bluetooth settings"`, `"what's the weather tomorrow"`, and `"keep scrolling"` (hands-free, at a reading pace, until you say `"stop"`).
- **Your standing rules:** `"from now on, never open TikTok"`, `"always open links in Edge"`, `"what are my rules"`, `"forget rule 2"`. Every brain gets them (her own planner, Claude, Antigravity, ChatGPT and Gemini hand-offs, and AI apps over MCP), and a "never open" rule holds on every open, whoever asks.
- **Research:** `"research the best budget earbuds"`, `"find out who won the match"`, `"fact check that the moon is shrinking"`. She searches, reads the best pages, answers out loud from them, names her sources and keeps what she found, so she knows it next time. `"show my research"` opens it all, sources linked.
- **Shopping, up to the cart:** `"add milk, bread and eggs to my cart on Amazon"` (your country's Amazon), `"find the cheapest USB C cable on Flipkart"`, then `"add it to my cart"`. Her browser searches, skips the ads, picks the match (the cheapest or best rated when you ask) and presses its own *Add to cart*, then checks the cart took it. Amazon, Flipkart, eBay, Walmart, Target and Best Buy. She never pays: *Place order*, *Buy now*, *Checkout* and *Pay* are refused for every brain and every AI app.
- **Show me where, teach me:** `"where's the bold button"` puts a ring round it, nothing clicked. `"teach me how to make a chart in Excel"` plans the steps from the window's own controls and the app guide, then points at each one and says it, going on when you've done it. Esc ends it.
- **Type instead of talking:** tap the pill for a box; Enter runs what you typed exactly as if you'd said it.
- **Voice first, camera when you want it:** ZEHEN starts voice only and never touches the camera. Turn hand gestures on with `CAM` in the panel or say `"turn on the camera"`; the first time, it asks your permission. `"turn off the camera"` shuts the webcam off completely. Say `"learn my voice"` anytime to re-enroll the wake word.
- **UI Automation first, OCR when needed:** Clicking inside apps reads Windows UI Automation control trees (buttons, tabs, text fields, list items) as text. When a control has no accessible name, ZEHEN finds the words on screen with on-device OCR and clicks them. No local vision model is loaded, so memory stays low.

### Use Your Claude or Antigravity Subscription

Already pay for **Claude** (Pro or Max) or **Google Antigravity**? ZEHEN can hand them the big jobs, so you get those models by voice at no extra cost: no API key, nothing new to buy.

```text
"Zehen, ask Claude to write a cover letter for this job."
"Zehen, tell Antigravity to fix the login bug in my app."
"Zehen, use Claude from now on."
```

- **How it works:** Antigravity gets the job through `agy`, Google's own command tool that comes with it: no window is touched and nothing is typed. For Claude (and for Antigravity when `agy` isn't signed in), ZEHEN types your request into the desktop app on your PC, waits for the answer, and speaks it back; that is a switch in the AI APPS tab, off for new users, because the app's makers may object to it (off, your question is copied for you to send). The app keeps working out of sight; if it is closed, ZEHEN opens it in the background. If you have the app open on screen, ZEHEN leaves your window alone.
- **Two brains, your choice (AI APPS tab, or just say "use Gemini"):**
  - **Quick:** Gemini or ChatGPT in her own browser window, on your free sign-in. Questions, writing, messages and pictures.
  - **Big jobs:** Antigravity or Claude. Code, projects and Blender. Under it are the models your plan really has and how hard they think (Low, Medium, High): she uses exactly what you pick.
  - **Automatic:** she picks. **ZEHEN only:** your own API key does everything.
  - If one gets stuck, is out of credits or isn't open, the next one takes over.
- **Thinking until it's done:** the pill shows `THINKING` with a timer until the answer arrives. Say "stop" or press stop to cancel.
- **Out of credits?** ZEHEN tells you, then answers with your API key or the offline brain, so you are never stuck.
- **They can work your PC too (brain mode):** "ask Claude to open Spotify and play lo-fi". Claude or Antigravity plans the steps, ZEHEN does them, and reports back what happened (with a small screenshot only when the app asks to look or a step failed), until it's done. It is built to spare your plan: a typical task uses about 800 tokens. **AI APPS › Works your PC:** Off, Asked (default: only when you say "ask Claude to…") or Always (every PC task).
- **They can draw:** "ask Claude to draw a cat". The app answers with a drawing script and ZEHEN draws it: stroke by stroke in Paint, or instantly in an Excalidraw tab.
- **Setup:** install [Claude](https://claude.com/download) or [Antigravity](https://antigravity.google/download), sign in once, and ZEHEN finds it.
- **Good to know:** this works the app through Windows UI Automation, the same way a screen reader does. Anthropic and Google don't officially support that, so check their terms of use before relying on it.

### Let Claude, Antigravity, Codex or Cursor Use ZEHEN (MCP)

ZEHEN is also an [MCP](https://modelcontextprotocol.io) server: your AI app is the brain and ZEHEN is the hands on your PC. Ask Claude "make me a little game and open it", "draw a sunset in Paint" or "fill this form from my notes": Claude plans the job, ZEHEN does each step on your screen while you watch, and she tells you out loud when it's done.

**How it works**

```mermaid
flowchart LR
    You["You ask your AI app"] --> App["Claude · Antigravity · Codex · Cursor<br/>plans the job (show_plan)"]
    App -- "one MCP tool call per step" --> Bridge["ZEHEN bridge<br/>zehen-mcp.exe"]
    Bridge -- "private Windows pipe" --> Z["ZEHEN app<br/>safety check, then acts on your PC"]
    Z -- "the result, or a screenshot" --> App
```

1. The AI app starts ZEHEN's bridge (`zehen-mcp.exe`, a 0.4 MB native program that answers in about 16 ms and uses about 4.5 MB of memory; `python -m zehen --mcp` stands in if it is missing) the way it starts any MCP server, and reads ZEHEN's tools and her skill: plan first, look before acting, check each step, respect the user's own work.
2. For a job of two or more steps it shows its plan through ZEHEN (`show_plan`), then makes one tool call per action: open an app, click, type, fill a form, write a file, run a command, look at the screen.
3. The bridge hands each call to the running ZEHEN app over a private Windows named pipe (a fresh secret each time she starts, so only your own apps get in), and starts ZEHEN first if she isn't open.
4. ZEHEN checks the call against her safety rules, does it on your screen, and sends back what happened: text, or a screenshot the AI app can look at before its next step.
5. When the job is done, the AI app marks the plan finished and ZEHEN says the result out loud ("Done: your sunset is open in Paint").

**What you see:** the pill steps aside and the screen edges glow in ZEHEN's aurora. The buddy stays in its place, busy at its own little jobs, and beside it a small chip shows the AI app's own icon (read from the app itself), its name, the plan's steps as a bar and the time. Click the chip, or **tap Ctrl** once, to open the whole workflow: what is happening now and every step ticking off; click or tap Ctrl again to fold it. The tap only counts while the chip is on screen, and every key still reaches your apps.

**Connect:** open the panel › **AI APPS** › **05 · Let AI apps use ZEHEN** › **CONNECT** (or run `python zehen.py --connect` in the ZEHEN folder; an installed copy lives in `%LOCALAPPDATA%\ZEHEN`), then quit the AI app and open it again (Claude keeps running in the tray: right-click its icon › Quit). It adds ZEHEN to whichever of Claude Desktop, Claude Code, Antigravity, Codex, Cursor, Windsurf, Kiro and VS Code you have, keeps their other servers and settings, and installs ZEHEN's skill (how to plan, act and check) in `~/.zehen/skills` and for Claude Code. The **MCP ↗** button beside it opens the [setup guide](https://zehen.cloud/#mcp). To paste it in by hand instead, `python zehen.py --mcp-config` prints the block (Codex takes the same command under `[mcp_servers.zehen]` in `~/.codex/config.toml`).

**Light on your AI plan:** everything the AI app reads costs it tokens, so ZEHEN keeps that small. Her 47 tools and playbook come to about 2,900 tokens per chat, she reads the screen on-device as text (`read_screen`, `ui_map`) before anyone needs a picture, and a `screenshot` is a 1280-pixel JPEG (about 1,200 image tokens instead of about 1,900).

**What the AI app gets** (47 tools):
- Plan and talk: `show_plan`, `speak`, `ask_user` (asks you out loud and returns your spoken or typed answer; never passwords, codes or payment details), `app_guide` (the shortcuts and how-tos of the app in front)
- Work in one go: `do_steps` (several actions in one call, with a report of what changed), `job` (a long job goes on with a number: ask how it is going, or stop it)
- Make things: `write_file`, `read_file`, `list_folder`, `open_file` (its files go in `%USERPROFILE%\ZEHEN-Projects`), `run_powershell` (python, node, git, `blender --background`…), `draw` (Paint, in colour), `build_3d` (a Blender model from her 3D kit, opened live; an edit changes the open scene)
- See: `read_screen`, `screenshot`, `ui_map`, `ui_list`, `extract`, `system_info`, `network`, `clipboard`
- Act: `open_app`, `open_url`, `search_web`, `click_element`, `click_name`, `click_text`, `fill_field`, `fill_form`, `type_text`, `press_keys`, `focus_input`, `send`, `focus_window`, `switch_to`, `window`, `scroll`, `zoom`, `move_to`, `wait`, `play_video`, `media`, `volume`, `open_folder`, `open_download`, `timer`, `workflow`

ZEHEN's safety rules stay in charge: disk formats and similar commands are blocked; deleting, killing processes, shutting down, replacing a file that already exists and clicking Don't save, Discard or Delete need your OK first, and what the AI app makes stays open for you to keep or not; the file tools never touch Windows, program folders, app data or settings folders, and `open_file` never runs a program. Press **Esc**, or just take the keyboard or mouse, to stop her: the AI app is told to stop and ask you. Only your own Windows user can reach her over MCP. It runs from the Python version of ZEHEN (ZEHEN-Setup.exe or from source); an installed copy fetches `zehen-mcp.exe` from the release by itself and relinks your AI apps to it.

### Choose Your AI Brain (Cloud, Local Server, or Built-In Offline)

| | Cloud or Local API Key (`llm`) | Built-In Offline Brain |
|---|---|---|
| **Setup** | HUD Panel → `Get key` → `Paste key` (or set `ZEHEN_API_KEY`) | Automatic one-time download (1.1 GB) |
| **Supported Providers** | **Groq** (`openai/gpt-oss-120b`), **Gemini** (`gemini-3.5-flash-lite`), **OpenRouter** (free models), **NVIDIA** (`nemotron-3.5-lightning`), **Ollama** and **LM Studio** on your PC (no key), **OpenAI** (`gpt-6-luna`), **Claude** (`claude-haiku-5-5`), **DeepSeek**, **Grok**, **Mistral**, or **Custom** OpenAI-compatible | **Qwen3 1.7B** (`Q4_K_M`) via `llama.cpp` on CPU |
| **Speed &amp; Reasoning** | Fast multi-step planning and complex PowerShell | Slower, tuned for simpler tasks |
| **Cost** | Free tiers on Groq, Gemini, OpenRouter and NVIDIA; Ollama is free forever | Free forever, zero rate limits |
| **Data Leaving PC** | Spoken text after wake word, window/app names, and tool outputs | Nothing leaves your PC |

She recognises whose key it is without sending it anywhere, asks when she can't tell, and tests it with a real request. A key only ever goes to its own service. If one is full, refused or offline, the next of your keys takes over, and the pill says which one is answering and why; the offline brain comes last, if you have it. A long job (a 3D model, a long piece of writing) first waits out the free minute.

#### Free AI brains you can plug in (checked December 2026)

Open the HUD panel → **Add key** → pick a service in the dropdown. Each one shows its own **Get a free key** link and its catch, then **Verify and save** asks the service a real question before anything is saved.

| Service | Get it | Free? | The catch |
|---|---|---|---|
| **Ollama** (open source, [github.com/ollama/ollama](https://github.com/ollama/ollama)) | [ollama.com/download](https://ollama.com/download), then `ollama pull qwen3:4b` | Free forever, on your PC | Needs a PC strong enough for the model you pull. No key: pick **Ollama** and press Verify, ZEHEN uses the model you pulled |
| **Groq** | [console.groq.com/keys](https://console.groq.com/keys) | Free tier, no card | Daily request limits; also a spare ear where TinyASR can't run |
| **Gemini** | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | Free tier, no card | Google may use free-tier prompts to improve its products. Can see your screen |
| **OpenRouter** | [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys) | Free `:free` models | A small number of free requests per day |
| **NVIDIA** | [build.nvidia.com/settings/api-keys](https://build.nvidia.com/settings/api-keys) | Free to prototype | About 40 requests/minute, phone verification, for trying rather than business use |
| **OpenAI** | [platform.openai.com/api-keys](https://platform.openai.com/api-keys) | Paid | Pay per use. Can see your screen |

Only a brain on your own PC (Ollama, or ZEHEN's built-in Qwen3) is free for life: cloud free tiers are the providers' to change, so if one changes, switch services in the same dropdown. Left out on purpose after checking: GitHub Models (retired July 30, 2026), Mistral (free mode has no API use), Cerebras (now trial credits needing a card), Cohere (1,000 calls a month), Ollama Cloud (paid per token).

> **Safety guardrails:** ZEHEN's built-in safety firewall (`audit_action_safety`) blocks catastrophic commands (disk formatting, deleting `C:\Windows` / `System32` / user directories, or disabling Windows Defender) and requires explicit spoken confirmation (`"confirm"` / `"cancel"`) before destructive actions such as deleting files, terminating processes, emptying the Recycle Bin, or shutting down. Standard PowerShell and UI actions run under your Windows user account; make a **fist** (or press Pause on the HUD) to halt between steps, or set `"voice": false` in `.zehen.json` to disable voice input completely.

## Hand Gestures (Webcam Virtual Mouse)

| Gesture | Action | Notes |
|---|---|---|
| **Index finger up** | Move cursor | Smoothed via One Euro filter; cursor freezes briefly on pinch so clicks land accurately |
| **Pinch (thumb + index)** | Left-click / drag | Quick tap clicks; hold to drag files or windows |
| **Pinch twice quickly** | Double-click / open | Opens apps, files, and folders |
| **Index up + thumb to middle finger** | Right-click | Opens context menus |
| **Two fingers up** | Scroll | Raise hand to scroll up, lower to scroll down |
| **Open palm, hold** | App &amp; window launcher | Shows running windows, favorite apps, full Start menu search, and system controls |
| **Three fingers, hold** | Air-writing pad | Write in the air; Windows offline ink recognition types into the active window |
| **Both hands pinch, then stretch** | Zoom in / out | Spread apart to zoom in, bring together to zoom out |
| **Other hand swipe** | Switch app | Quick sideways wave jumps between recent windows |
| **Fist** | Pause | Halts gesture input and interrupts running voice steps |

The right hand controls the cursor by default and the left issues two-hand commands (set `"main_hand": "Left"` in `.zehen.json` for left-handed control). Either hand works solo. Touching your physical mouse or touchpad yields cursor control immediately, and pointing at the HUD pill expands the full panel.

## Architecture

```mermaid
flowchart LR
    subgraph Hands ["Hands Pipeline (33 ms loop)"]
      A["Webcam (skipped if virtual)"] --> B["MediaPipe (21 landmarks x 2 hands)"]
      B --> C["Gesture Engine &amp; Debounce"]
      C --> D["One Euro Filter + Click Lock"]
      D --> E["Win32 Mouse, Wheel &amp; Keys"]
      C --> F["Launcher &amp; Air-Writing Pad"]
      F --> G["Windows Ink Recognition"] --> E
    end
    subgraph Voice ["Voice &amp; Agent Pipeline"]
      M["Microphone"] --> W["Wake-Name Spotter + Vosk + MFCC/DTW"]
      W --> S["TinyASR / Groq Whisper"]
      S --> L["LLM Planner (Strict JSON)"]
      L --> X["Apps, Keys, UIA &amp; PowerShell"]
      X -->|stdout &amp; UI tree| L
      L --> T["Kokoro 82M Neural TTS"]
    end
    C --> H["Frosted-Glass Stark HUD"]
    W --> H
```

The entire application lives in a single readable file, [`zehen.py`](zehen.py):
- Camera tracking runs on a background thread and publishes an immutable frame snapshot; the Tkinter acrylic HUD only renders state.
- Voice capture, transcription, planning, and TTS run asynchronously on dedicated threads.
- Every sensitivity threshold, smoothing coefficient, and timing constant is documented at the top of `zehen.py`.

## Configuration

Settings live in `%USERPROFILE%\.zehen.json`:

| Key | Default | Purpose |
|---|---|---|
| `main_hand` | `"Right"` | Primary hand that drives the cursor (`"Right"` or `"Left"`) |
| `apps` | Built-in list | Launcher favorites matched by Start menu name |
| `camera` | Auto | Camera index; ZEHEN automatically skips virtual cameras (OBS, PRISM) |
| `tutorial_done` | `false` | Set to `false` to replay the guided onboarding tutorial |
| `voice` | `true` | Set to `false` to disable the microphone and voice assistant entirely |
| `camera_on` | `false` | `true` turns hand gestures on (`CAM` button or `"turn on the camera"`; asks your permission the first time) |
| `tutorial_voice` | `true` | Set to `false` to mute voice narration during the tutorial |
| `offline_brain` | `false` | Set by `"get the offline brain"`: 1.1 GB, never downloaded unasked |
| `switch_brains` | `true` | When a service is full or down, use your next key |
| `paid_backup` | `false` | Let that next key be a paid one |
| `talk_key` | `true` | Right Ctrl: tap to talk, hold to dictate |
| `no_follow_up` | `false` | Set to `true` to require `"Zehen"` before every follow-up reply |
| `greeting` | `true` | Set to `false` to disable the startup voice greeting |
| `speak_back` | `"smart"` | When she talks back: `"smart"` answers questions and speaks up when something needs you, but does tasks quietly; `"always"`; or `"off"` (still asks before risky actions). Also in Settings, or say "talk less" / "always talk back" / "work silently" |
| `hindi` | `false` | English only by default. `true` (Settings › Hindi, or say "turn on Hindi"): Hindi and Hinglish are heard and answered too; a 36 MB download, once |
| `language` | `"auto"` | `"auto"` follows the Hindi switch; `"en"` always English; `"hi"` always Hindi |
| `wake_threshold` | `0.5` | How sure the trained "Hey Zehen" detector must be (raise to `0.6`–`0.7` for fewer false wakes) |
| `wake_phrase` | `"Hey Zehen"` | Your own wake phrase: set it in **Settings › Wake word › CHANGE**, then say it three times |
| `wake` | `["zane"]` | Extra wake spellings for the older Vosk check |
| `ear` | TinyASR | Her English ear; `"whisper"` hears everything with Whisper instead, `"cloud"` asks Groq or OpenAI first (with your key) |
| `stt_model` | `"base.en"` | The Whisper English model (`tiny.en` for speed, `small.en` at 480 MB for higher accuracy) |
| `voice_name` | `"af_heart"` | Kokoro voice (`af_bella`, `af_nicole`, `af_sarah`, `af_sky`, `bf_emma`) |
| `screen` | `true` | Set to `false` so ZEHEN never reads your screen |
| `auto_update` | `true` | Installed copies update themselves from GitHub Releases; `false` turns it off |
| `vision` | `true` | Set to `false` to never send a screenshot, even to a vision-capable key (OCR text is still used) |
| `ai_route` | `"hybrid"` | The quick brain: `"hybrid"` (she picks), `"gemini"`, `"chatgpt"` or `"zehen"` (your key only) |
| `ai_big` | `""` | The app for big jobs: `"antigravity"`, `"claude"` or `""` (she picks) |
| `llm` | None | `{ "api_key", "base_url", "model" }` for cloud APIs or local OpenAI-compatible servers |

## Privacy &amp; Security

- **Zero camera persistence:** Frames are processed strictly in RAM and discarded immediately. Video is never displayed, saved, or uploaded.
- **Local wake word:** Microphone audio is buffered only on your machine and only transcribed after the wake word fires. Audio leaves your PC only if you have a Groq or OpenAI key and either TinyASR can't run there or you chose `"ear": "cloud"`.
- **Offline or BYO LLM:** With the local Qwen3 1.7B model (or a local Ollama/LM Studio server via `llm`), zero data leaves your computer. With cloud keys, requests and active window names are sent only to your chosen provider.
- **Screen only when asked:** Visible text is read on your PC with Windows OCR, and only for requests about the screen. It goes to your cloud provider only when you use a cloud key; a screenshot is sent only to vision-capable keys (Gemini, OpenAI) and never with `"vision": false`. With the offline brain nothing leaves your PC.
- **Keys locked to your Windows account:** API keys in `.zehen.json` are encrypted with Windows' own data protection (DPAPI), so a copy of the file is no use on another PC or account. No accounts, telemetry, analytics, or ads exist anywhere in ZEHEN.

Report vulnerabilities or review full security guidelines in [SECURITY.md](SECURITY.md).

## Requirements &amp; Performance

| Resource | Requirement / Typical Usage |
|---|---|
| **OS** | Windows 10 or Windows 11 (x64) |
| **Memory** | About 0.1 GB RAM when idle and up to ~0.6 GB while hearing and speaking (her voice and ear unload after five idle minutes); the offline brain runs in a process of its own and is freed after three idle minutes; hand tracking loads only with the camera |
| **Disk** | ~0.3 GB base models (+1.1 GB optional offline Qwen3 1.7B model) |
| **CPU** | Any modern laptop CPU — runs at native camera frame rate (~33 ms loop) without a GPU |
| **Network** | First-run dependency/model download and optional cloud LLM inference |

## FAQ

<details>
<summary><b>Is ZEHEN a copy of OpenAI Skydive?</b></summary>
<br>
No. ZEHEN came first: it has been free and open source on GitHub since October 19, 2026, two months before OpenAI launched Skydive on December 14, 2026. It is its own project, made independently and not affiliated with OpenAI. If you are looking for an open-source alternative to OpenAI Skydive on Windows, ZEHEN does that kind of work today: it sees your screen, clicks, types, opens apps and runs multi-step jobs, free, on the Claude, Antigravity, ChatGPT or Gemini you already use, or fully offline.
</details>

<details>
<summary><b>Is ZEHEN just a voice assistant?</b></summary>
<br>
No. Voice is one way to ask. ZEHEN is a computer-use AI agent, built like J.A.R.V.I.S., that runs your whole PC: it opens apps, files and Settings, clicks buttons and any words on screen, types, fills forms, runs PowerShell, reads the screen, uses the keyboard shortcuts of 46 apps, writes code and draws, and keeps going step by step until the job is done. Claude, Codex, Cursor and Antigravity can also drive it through its MCP server with 43 tools, and a webcam hand-gesture mouse is built in.
</details>

<details>
<summary><b>Is ZEHEN a free, open-source Tony Stark / J.A.R.V.I.S. for Windows?</b></summary>
<br>
Yes. ZEHEN is open source under AGPL-3.0, completely free with no paid tier or account, and inspired by Tony Stark's J.A.R.V.I.S. and holographic HUD. It runs your whole PC: ask by voice, let your AI app drive it over MCP, or move the cursor with hand gestures through your webcam, with local or cloud AI planning.
</details>

<details>
<summary><b>Can I control my computer as a webcam virtual mouse without gloves or Leap Motion?</b></summary>
<br>
Yes. ZEHEN uses MediaPipe to track 21 landmarks per hand from any standard laptop or USB webcam and drives the real Windows mouse cursor, clicks, dragging, scrolling, zoom, app switching, and air-writing. No gloves, IR sensors, or depth cameras are required.
</details>

<details>
<summary><b>Does ZEHEN work offline with a local LLM or Ollama?</b></summary>
<br>
Yes. Hand tracking, handwriting recognition, wake-word detection, local speech-to-text (TinyASR), neural TTS (Kokoro 82M), and planning (via the built-in 1.1 GB Qwen3 1.7B model) all run 100% offline. You can also point the <code>llm</code> config at any local OpenAI-compatible server such as Ollama or LM Studio.
</details>

<details>
<summary><b>Can ZEHEN see my screen?</b></summary>
<br>
Yes, when you ask about it. For requests like "what's on my screen", "summarise this page" or "explain this error", ZEHEN reads the front window's title, your selected text and the visible text (Windows' built-in OCR, offline, about a quarter of a second) and gives them to the assistant. With a Gemini, OpenAI or Groq key it also sends a screenshot so the model can see layout and images. "Click on Download now" finds the words on screen even in pictures or apps with no accessible names. Turn it off with "screen": false, or keep pictures local with "vision": false.
</details>

<details>
<summary><b>Is ZEHEN really free and private?</b></summary>
<br>
Yes. Camera frames are never saved, shown, or uploaded. All telemetry, ads, and accounts are absent. Using the offline Qwen3 model keeps 100% of voice and system context on your device.
</details>

<details>
<summary><b>It does not wake when I say "Zehen" — how do I fix it?</b></summary>
<br>
Run voice enrollment (say <code>"learn my voice"</code>) so ZEHEN matches your personal three-sample MFCC profile, and speak <code>"Zehen"</code> at the start of a phrase rather than mid-sentence. Before enrollment, you can also add phonetic spellings to <code>wake</code> in <code>.zehen.json</code>. Prefer another phrase? Open <b>Settings › Wake word › CHANGE</b>, type it (for example "Hey Jarvis") and say it three times.
</details>

<details>
<summary><b>Does ZEHEN work on macOS or Linux?</b></summary>
<br>
Not yet. Window automation, Start menu lookup, Windows ink handwriting recognition, and UI Automation are currently Windows-specific. Cross-platform support is tracked in the <a href="ROADMAP.md">roadmap</a>.
</details>

## Contributing, Roadmap &amp; License

- [ROADMAP.md](ROADMAP.md) — Mark I through v1.0 Stark vision (calibration, custom gestures, multi-monitor, AR/holo-table).
- [CONTRIBUTING.md](CONTRIBUTING.md) — Dev setup, architecture map, and pull request checklist.
- [CHANGELOG.md](CHANGELOG.md) — Release notes and development history.
- [SECURITY.md](SECURITY.md) — Local execution risks and responsible disclosure.
- [AGPL-3.0 License](LICENSE) — Free to use, change and share; every copy you share or run for others stays open under the same licence.
- [TRADEMARKS.md](TRADEMARKS.md) — The ZEHEN name, logo and mascot belong to the author: forks say "based on ZEHEN".

If ZEHEN inspired an experiment or saved you clicks, star the repository to help more Windows users find it, or [fork ZEHEN](https://github.com/priyanshusta/ZEHEN/fork) to add custom gestures, HUD widgets, or macOS/Linux support.

## Acknowledgements

[MediaPipe](https://github.com/google-ai-edge/mediapipe) (hand landmarks), [Vosk](https://alphacephei.com/vosk/) (offline wake word), [TinyASR](https://github.com/dkaraush/tinyasr) by Telegram (local speech-to-text, [Apache-2.0](licenses/TinyASR-Apache-2.0.txt), trained primarily on [YODAS v3](https://huggingface.co/datasets/espnet/yodas3), CC BY 3.0), [Moonshine](https://github.com/moonshine-ai/moonshine) &amp; [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (spare ears), [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (wake-name spotting and Moonshine), [Smart Turn](https://github.com/pipecat-ai/smart-turn) (end-of-turn detection), [Kokoro](https://github.com/hexgrad/kokoro) &amp; [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) (offline neural voice), [Qwen3](https://github.com/QwenLM/Qwen3) &amp; [llama.cpp](https://github.com/ggml-org/llama.cpp) (local CPU inference), [Python-UIAutomation-for-Windows](https://github.com/yinkaisheng/Python-UIAutomation-for-Windows) (accessible UI control), and the One Euro filter by Casiez, Roussel, and Vogel. The launch film uses "Inspiring Advertising – Upbeat Summer Corporate" by Rafael Krux ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), via [Wikimedia Commons](https://commons.wikimedia.org/w/index.php?curid=84678522)), a voice-over made with ElevenLabs, the spoken request voiced by Kokoro, and sound effects made with [earshot](https://github.com/Leonxlnx/earshot).

<div align="center">
<sub>Created by <a href="https://github.com/priyanshusta">@priyanshusta</a> · <a href="LICENSE">AGPL-3.0 License</a></sub>
</div>

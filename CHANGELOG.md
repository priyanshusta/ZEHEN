# Changelog

All notable changes to ZEHEN. Format: [Keep a Changelog](https://keepachangelog.com), versions: [SemVer](https://semver.org).

## [Unreleased]

## [0.4.0] · 2026-12-16 · "Your own plan"

### Added
- **Works with your Claude or Google Antigravity subscription, no extra cost.** "Ask Claude to...", "tell Antigravity
  to..." or "use Claude from now on": ZEHEN types the request into the desktop app out of sight (opening it in the
  background if it is closed), waits for the answer and reads it to you. Hybrid mode sends code to Antigravity,
  writing to Claude, and keeps quick PC tasks. Pick the route and model in the new AI APPS tab
- Out of credits: ZEHEN says so and answers with your API key or the offline brain for the next 30 minutes
- Talk over her: WebRTC echo cancelling (the `livekit` package) lets you interrupt just by speaking
- Set-of-Marks UI map, verify-and-recover loop, data extraction, form filling and saved workflows
- Settings, Keys and Workflows side panel, and a soft glow around the screen edge while she works

### Changed
- Voice pipeline rebuilt: Silero VAD, streaming Kokoro speech, barge-in and a microphone watchdog
- While an app works on your request the pill shows one line, `THINKING` with a timer, until the answer comes; say
  "stop" to cancel it
- An AI app you have open on screen is left alone: ZEHEN never hides or moves your window
- The installer opens the Start menu folder when Windows' ransomware protection blocks the desktop shortcut

## [0.3.2] · 2026-12-15

### Changed
- The installer checks before every step and skips what is already right: Python, each ZEHEN file (compared by its
  git id with the release) and every library at its pinned version. A re-run takes about 5 s instead of 2.5 minutes,
  and the window shows a checklist of what was done and what was skipped

### Fixed
- Only one ZEHEN runs at a time: a second launch says she is already running instead of putting a second pill and
  buddy on screen

## [0.3.1] · 2026-12-15

### Changed
- Every AI brain gets the same request that works everywhere: thinking models are asked to think briefly (Groq's
  gpt-oss now answers in about 0.6 s instead of 1.4 s), a service that refuses that setting or a screenshot gets one
  plain retry and is remembered, an empty answer falls back to the offline brain, and a retired model says so
- Website: a "Set up your free AI" guide with every provider's free-key link and its catch, and a Free AI menu link

## [0.3.0] · 2026-12-15 · "Her own cursor"

### Added
- **ZEHEN-Setup.exe**: a one-click installer (no admin) that finds or installs Python, downloads the latest release,
  installs the libraries, adds Start menu and desktop shortcuts and a Settings › Apps uninstaller
- **Self-update**: installed copies check GitHub Releases after starting and update all-or-nothing; the new version
  runs from the next start. `"auto_update": false` turns it off
- Releases build themselves: bumping `VERSION` and pushing to `main` publishes `v<VERSION>` with the installer
- A new icon: the cursor buddy itself, drawn at every Windows size (`tools/make_icon.py`)
- Free AI brains in the key dialog with their free-key links and limits: NVIDIA and Ollama (on your PC, no key) join
  Groq, Gemini and OpenRouter
- Drag the cursor buddy anywhere and it stays there; its eyes follow your mouse
- Website: the buddy is the page's cursor, a "What's new" section, a Download for Windows button, and a
  ChatGPT Skydive alternative note

### Fixed
- `click_through()` could switch click-through on but never off
- "Open YouTube and click on the first video" ran as a YouTube search instead of two steps

### Also in this release
- Screen awareness: for requests about the screen ("what's on my screen", "summarise this", "explain this error",
  "reply to this"), ZEHEN reads the front window's title, the selected text and all visible text with Windows' built-in
  OCR (offline, about 0.25 s), and attaches a screenshot for vision-capable keys (Gemini, OpenAI). `"screen": false`
  and `"vision": false` turn it off
- The camera is optional: the first screen has **Voice only**, and with the camera off ZEHEN starts without ever
  touching it. Everything except hand gestures works by voice
- The cursor buddy is there from the start, resting beside the pill (listening, speaking and paused faces), flies out to
  act and glides home afterwards
- Interrupt by voice: say "Zehen" while she is talking and she stops mid-sentence and listens. Replies are spoken on
  their own thread so the ear stays open; only your enrolled voice counts over hers
- Understand first: the planner writes one line of what you actually meant before acting, shown in the pill
- ZEHEN's own cursor: before it clicks, plays or types, a bevelled arrow glides to the spot (strong ease-in-out,
  at most 0.3 s, retargets mid-glide), opens a ripple where it clicks and carries a chip with a drawn icon saying what
  it is doing. Windows' "Animation effects" off means no gliding
- "Click on the first Priyanshu", "the second Download", "the last Reply": order words pick which match, and a stray
  number from speech no longer spoils the match. "Move the mouse to <words>" moves without clicking
- Groq Whisper is told the language (English by default, `"language"` in the config), so "Zehen" is no longer heard
  as Urdu or Arabic and written in Arabic script; a wrong-script transcript falls back to the PC's own ear
- "Click on <words>" falls back to finding the words on screen, so it works in pictures, canvas apps and controls with
  no accessible name; new `click_text` and `read_screen` actions for the planner; "read this" reads the selection or
  the window aloud with no AI

### Added
- Voice control: say "Zehen" and ask for anything. An AI model plans, runs actions (including PowerShell),
  reads the output and continues, then answers out loud in a natural female voice (Kokoro, offline). Wake word runs offline (Vosk)
- Free cloud key (Groq, Gemini, OpenRouter) or a small offline model that downloads once; Groq Whisper for
  better speech recognition when the key is Groq's
- Voice chip in the panel with a live orb: listening, thinking, speaking
- Click and type inside any app by name through Windows UI Automation (`ui_list`, `click`), no vision model
- Her name is Noor: she greets you at start-up and replies in a calm, quick style
- The wake word only counts at the start of a phrase, so ordinary talk never wakes her
- She learns how you say "Zehen" (three samples, MFCC and dynamic time warping, fully on the PC): accent-proof
  and far fewer false wakes than a speech model that has never heard the word
- Instant commands with no AI: scroll, click, double and right click, go back, tabs, copy and paste, zoom, volume,
  media, window controls, "type ...", "search ...", "open YouTube", and chains joined by "and" or "then"
- "Click on <name>" works inside any app through UI Automation; "open <site>" knows the common sites
- Conversation: she answers like a person, remembers the last few requests and keeps listening for your reply
- Camera toggle (CAM button, or "turn off the camera") for voice-only use: the camera really stops
- The tutorial is spoken, step by step, then teaches her your voice; first run sets up the offline brain with a
  progress bar and says when it is ready
- Fluid glass pill: a live waveform follows your voice, replies appear as a small caption under it, panel size
  eases instead of snapping, and every panel button now responds to clicks
- Funnier, still professional greetings
- First-run setup checklist: packages, hand model, wake-word ear, voice, hearing and brain, each skipped when
  already on the PC, downloaded with progress when missing, retried next launch if it failed.
  `python zehen.py --setup` runs it from a terminal
- "Play the first video", "play <title>" and "play <anything> on YouTube" click the right video through UI
  Automation (ads skipped), searching YouTube when the title is not on the page
- "Click on the search bar" (or any text box) says "Ready to type" and starts dictation: what you say is typed
  with punctuation until you say "stop typing" or "send"
- Hearing: Whisper on the PC transcribes what you say (accent-tolerant, knows your app and window names, 0.4 s),
  with the wake-word model as a backup transcript; mishearings like "like" for "click" are recovered, one stray
  word is ignored, and the language model is told the request came from speech
- Bring your own AI key (Groq, Gemini, OpenRouter, OpenAI or any OpenAI-compatible service) with a verify step,
  and a clean fall back to the offline brain when a key is missing, rejected or out of free requests
- Switch tabs and windows by name ("switch to the SAM 7 TFPB tab"), live caption of what you said

### Changed
- Side panel is now frosted glass (Windows acrylic blur) and starts as a small pill showing what your hand or voice is doing; point at it to open the full panel, which folds back on its own. The tutorial gains a voice step

## [0.1.0] · 2026-10-19 · "Mark I"

First release: control Windows with your hands through the laptop camera.

### Added
- Hand tracking with MediaPipe, camera hidden, see-through HUD overlay with a glowing cursor ring
- Gestures: move, click, double-pinch to open, drag, right-click, scroll, pause
- Two hands: stretch to zoom, swipe the other hand to switch apps
- Launcher (hold an open palm): open windows, favourite apps, search all apps, system controls
- Writing pad (hold three fingers): air-writing typed through Windows' offline handwriting recognition,
  with "did you mean" suggestions, ⌫, ⌫ word, space, enter
- Writing pad cleans each stroke as the pen lifts: the pen follows the pinched fingertips, tremor is
  smoothed, pinch hooks are trimmed, near-straight lines snap straight and loops snap round
- On-screen keyboard
- Guide panel with live wireframe hands and a step-by-step tutorial
- Camera permission screen with help when the camera is blocked
- `ZEHEN.bat` launcher that finds Python without PATH and installs libraries on first run
- `python zehen.py --test` self-test
- Demo video recorded and edited with WinScreen Studio, plus `demo/record_demo.py` to re-record it
- Project website (`docs/index.html`), MIT license, roadmap, contributing guide, templates

### Fixed during development
- Picks the real webcam instead of virtual cameras (PRISM Lens, OBS) that send a black placeholder
- Camera opens in about 1 second instead of 23 (Media Foundation hardware transforms off)
- Handwriting recognition no longer freezes: results are polled instead of awaited
- Touching the real mouse near a screen corner no longer stops the app; ZEHEN yields the cursor instead
- Double-pinch lands as a real double-click, even though hand clicks drift a few pixels
- Typing from the writing pad no longer drops letters in apps like Notepad

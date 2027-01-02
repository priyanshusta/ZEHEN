# Changelog

All notable changes to ZEHEN. Format: [Keep a Changelog](https://keepachangelog.com), versions: [SemVer](https://semver.org).

## [0.6.3] - 2027-01-02

### Security
- Pillow, the picture library, is 13.0.0 now instead of 12.3.0: 43 of its 44 published holes are closed. The last one is in a part
  ZEHEN doesn't use, and its fix came out today; it follows once it has been out for a while.
- A picture from Gemini or ChatGPT is opened only as PNG, JPEG or WebP, and only at a sensible size. Most of those holes are in rare
  kinds of file that a picture can pretend to be.

### Fixed
- Running from source needs Python 3.12 or 3.13, as its libraries do; the README said 3.10. The installer always brought 3.13.
- An update that brings a new Pillow while she runs no longer leaves a kind of picture she can't open until the next start.

## [0.6.2] - 2027-01-02

### Added
- Two listeners for her name, as phones and smart speakers have: the small name spotter and now her English ear as well. Of five
  real "Hey Jarvis" the spotter heard one and the ear all five; none of it leaves the PC. 33 minutes of other talk woke her not once.
- A picture needs your own Gemini or ChatGPT account: signed out, she opens that sign-in page and paints what you asked for as
  soon as you are in. "Never mind" ends it.
- Messages in your own words: "Can you open my WhatsApp and message to my mom? How are you?", "send good morning to mom",
  "mom ko message karo", "call mom back", "message Rahul Sharma ...", and a dozen more ways.

### Changed
- Her own ears hear you first, always. With a Groq key she used to ask Groq first, and with no internet that took 12 s and
  lost the request: now it is half a second. Groq is the spare where TinyASR can't run, or first with `"ear": "cloud"`.

### Fixed
- WhatsApp calls: the call button was never found, because WhatsApp is a page in a Windows frame that answered with an error
  after 12 s. Its page is read itself now, in 0.1 s. The same goes for other apps built like it.
- **Only a real yes sends.** "Yes, but wait", "yeah no", "call her" or "save it" counted as a yes to whatever was waiting.
  What she doesn't understand is asked again.
- **A message goes to the person she named**, even when you clicked another chat before you said "send it". Theirs is opened
  again first, and what you wrote elsewhere stays yours.
- An AI working in a chat or mail app can't send, post or ring by any other name for the button either.
- "Don't call mom", "should I message mom" and "WhatsApp kholo" are no message and no call; "send PDF to Rahul" isn't one that
  reads "PDF"; "send mail to Priya" is an email again.
- A new command after "What should I say to Mom?" is that command, not the message.
- "Painting it" no longer stays for minutes when Gemini or ChatGPT is signed out, or when you close her browser.
- "What screen can you see" was taken for "watch screen" and searched YouTube: a sentence she heard is hers, and the small wake
  ear's version counts only for a word or three.
- With no internet, a brain that can't be reached is given up after 3 to 4 s instead of 12 to 30.
- "Remind me at 9:45." "What should I remind you about?" Your answer is the reminder now; it went to an AI and nothing was saved.
  And "at 9:45", said at 9:42 in the evening, is in three minutes, not tomorrow morning.
- Her own voice in the room, a hum, and "behen" (sister) no longer wake her or count as words, and with Hindi on her name is heard
  in every way her Hindi ear writes it.

## [0.6.1] - 2027-01-02

### Added
- "Message her I'll be late", "type a message, how are you?", "call her": once you have written to or called someone, she
  knows who you mean. Only your words go in the box, she reads them back, and "send it" sends them.
- "Message Mom" or "send a message" on its own: she asks what to say, or who it is for. "Open Mom's chat" opens it.
- The people you saved are spelled right when you say their names.
- "How are you?", "good morning" and "who are you?" are answered by her at once, without opening a browser.

### Fixed
- An AI working in a chat or mail app can write your message but never send it: that waits for your own yes.
- Noise or a TV in the room is no longer taken for a request when her ear heard no words, and a yes she only guessed at
  ("send it" said very quietly) is asked again instead of acted on.

### Changed
- New ears: Telegram's TinyASR hears you on your PC. On 100 recordings of real English speakers it got 7% of words wrong
  where Moonshine got 14%; on real Hindi speakers 10% where Whisper got 58%. It uses about a quarter of the processor
  time and memory, and writes nothing for silence, a fan or music. Moonshine and Whisper stay as spares.
- Hinglish works: "Downloads folder open karo" keeps its English words in English letters, so apps and folders are found.
  Hindi is a 36 MB download now instead of 480 MB, and is heard in well under a second instead of several.
- She spells her own name, and the names of your open apps and windows, much more often right.
- Site: the tab icon is still again, and the page is lighter for it. The hero's turning circle and the buddy cursor run as
  layers of their own, so they stay smooth and cost almost nothing while the page rests.

## [0.6.0] - 2026-12-27

### Added
- Two brains to pick under AI APPS: a quick one (Gemini or ChatGPT in her browser) for questions, writing, messages and
  pictures, and an app for big jobs (Antigravity or Claude) for code, projects and Blender, with its real models and
  thinking levels under it. ZEHEN only leaves everything to your key. One that gets stuck hands over to the next.
- Projects by voice: "make a folder called shop and start a website project". Antigravity (through `agy`) or Claude Code
  writes the files in the background, with no window of theirs on your screen; she runs it, gives an error back to be fixed, and
  shows and says what came out. "Add a contact page", "run it again" and "what's the output?" go on with it. A program that
  could delete files or needs a download waits for your yes.
- Real pictures: "paint a lion under a tree" is made by Gemini's or ChatGPT's own image maker, opened in Paint and kept in
  your Pictures; "make it sunset" changes that picture. Shapes and diagrams are still drawn live.
- Messages written for you: "draft a nice message to Mom that I'll be late". She writes it into the chat, reads it to you,
  changes it as often as you like, and sends it only when you say so. Emails too, and SMS and phone calls through Phone Link.
- Whole people and animals in 3D, one body each, that walk, run, wave, talk, sit, dance, fight, kick or jump: a man, a
  woman, a child, a dog, a horse, a lion, an elephant and more, and crowds of a hundred.
- Her 3D kit has real land (mountains, hills, islands, forests), fire, smoke and explosions, and a sky with depth.
- "Is Blender ready?" and "What do you need?" say what each big job needs and what is missing.
- Real 3D in Blender: "make a red sports car in Blender", "build a robot waving its arm". She builds it with her
  own 3D kit (rounded bodies, wheels, lathe, loft, tubes) and opens it, animated where it moves, in its own Blender
  window. "Make it blue" or "add two trees" then changes the scene you have open and saves it, instead of starting
  over.
- "Add a tree in this picture" draws on the Paint picture in front of you, with no wipe and no new window.
- Right Ctrl talks to her: tap it instead of saying her name, or hold it to dictate into any app. Nothing is typed until
  you let go, and never into another window than the one you were in.
- "Undo that" puts back the last thing she did; "What can I say?" gives six things for the app in front; "Check yourself"
  really tries the microphone, her files and her brain, and says what is wrong in plain words.
- Claude, DeepSeek, Grok, Mistral and LM Studio as brains. When a service is full, refused or offline, your next key
  takes over within about two seconds, and the pill says who is answering and why.
- Antigravity gets whole jobs through `agy`, Google's own command tool: no window is touched and nothing is typed.
- Hindi, when you turn it on (Settings › Hindi, or "turn on Hindi"): Hindi and Hinglish requests are heard and answered in
  Hindi, by a Hindi voice.
- Four MCP tools, 47 in all. `do_steps` does several actions in one call and reports what changed. A long job gets a
  number after 45 seconds and goes on; `job` asks how it is going or stops it. `ask_user`: Claude or Antigravity asks you something out loud and gets your spoken or
  typed answer, never a password, code or payment detail. `build_3d`: a Blender model built or edited with her kit.

### Fixed
- Gemini's answers froze half way: Chrome stops drawing a minimized window. Her browser now stays awake while she reads.
- "Open Blender and make..." went to the AI you picked as a chat instead of to Blender, and changes to an open scene too.
- A sign-in window left open, a refusal or a hung answer ended the request. She now does it with the next brain she has.
- A job you stop ends at once and the pill says "Stopped": it stayed on "Building it". One that fails says so too.
- "Switch to my bakery project" or CHOOSE in the AI APPS tab: she works on any project folder of yours. "Undo that" takes
  her last change to it back, file by file, and never deletes one of yours.
- Two checks of Antigravity at once no longer end in typing into its window; with its command here, it is never touched.
- "Do it again", "try again" or "what I said to build, do that" does your last job again, whole.
- The line with her steps shows only when you tap Ctrl; the pill counts the seconds of a long job.
- With a quick brain picked, it plans your PC's tasks and does the research, not your key.
- "In my shop folder make a game" is a project too, in that folder; a game or page comes as one file, in about a minute.
- The pill says what she is doing ("Building it", "Painting it"), not which AI she asks.
- After "say send it, or cancel" she listens for your answer without her name.
- Real voices were refused while learning a name: the check of their sound had been set on computer voices.
- When the cloud ear says "too many requests" it is left alone for a while, and the ears on the PC do the work.
- Talk or a TV in the room is no longer taken for a request when her two ears hear nothing alike.

### Changed
- Her wake name needs no key, no AI, no internet and no training: the on-device spotter now knows how a name sounds in
  many voices, Indian accents included, and works that out for any name you choose. "Hey Zehen" uses it too.
- English is the default for hearing and answering; Hindi only when you turn it on. She no longer answers English in Hindi.
- Learning your wake name: three tries an ear heard as the name are enough, whatever a check of their sound says; good ones
  are never thrown away. Three ears on your PC listen, so it needs no cloud. When every ear spells the name wrong, three
  tries that sound alike count. With a TV on she finds the name in the talk, or tap her pill and say it.
- The first run starts with the microphone and ends with choosing a brain. The offline brain (1.1 GB) comes only when you
  ask for it.
- She waits for a clear ending before she answers, instead of cutting in at a pause.
- She speaks when you can't see the result (a reminder, a moved file), in a few words, and stays quiet when you can.
- The buddy tries to impress her once, then not again for 3 to 6 hours. When they split again before that, they simply play.
- API keys are encrypted with Windows' data protection. OpenAI's retired gpt-4o-mini is replaced.
- A long job that hits your key's free limit waits out the minute instead of falling back to the small offline brain.
- Shopping and phone numbers follow your Windows region: Amazon.in and +91 in India.
- Research and shopping catch more ways of asking, and an answer is said out loud, never typed into your window.
- What she is doing shows as one thin line under the pill (the step she's on and 3/6) instead of a card with a list, and
  the panel folds away when you click outside it or open something.
- Learning your wake phrase takes only real samples, with the real recording time counting down on the pill.

### Fixed
- Her typing could land in the window you were using when the app she opened stayed behind yours. Now it never does.
- "Send a message to John" looked for a person called "to". Timers, "volume 50", "open a new tab", "play the video",
  "press Ctrl C" and many more everyday phrases work at once, with no AI.
- "7–9 minutes" was read as "79 minutes", ₹ and Hindi letters were dropped, answers stopped at 200 characters, and "J. K.
  Rowling" ended at "J. K.". Prices, decimals, times, lists, links and file paths are read the way a person says them.
- Her offline brain could make up the time. The time and date now always come from the PC's clock, however you ask.
- A key could be sent to the wrong company. Now it only ever goes to its own service.
- A download cut off half way counted as finished for good. It goes on where it stopped, and every file is checked.
- "Stop" is heard while she works, commands can't hang her, and an update that doesn't start goes back by itself.
- The "Hey" of "Hey Jarvis" or "Hey Zehen" is no longer cut off, and a pause after her name no longer ends your turn.
- After opening an app, typing lands only in that app: she waits for its window and types nothing if it never
  comes up. In Notepad, her text goes in a new tab when it brings back your notes, and no longer comes out with
  repeated letters.
- "Open Notepad and write..." opens Notepad when it isn't open yet.
- Blender opens without a console window beside it, and its view is set even when its window comes up late.
- A drawing or 3D job is always made, even when the plan only opened the app.

## [0.5.13] - 2026-12-21

### Added
- AI apps reach ZEHEN through `zehen-mcp.exe`, a 0.4 MB native bridge: its first reply comes in about 16 ms instead
  of 1.5 s, and it uses about 4.5 MB of memory instead of 38 MB. An installed copy downloads it from the release,
  checks it against her own tool list, and relinks your AI apps to it; `python -m zehen --mcp` stays as the fallback
  and takes over by itself if the bridge is missing, out of date or can't reach her.
- Her own English ear is Moonshine: the text is ready about 0.1 s after you stop instead of 0.7 s, with about as few
  mistakes. Whisper still hears Hindi and Hinglish, and anything the quick ear isn't sure of when Hindi may come.
- The pill shows the wake name you chose, big (`SAY "HEY JARVIS"` / then ask me anything).
- Take over any time: a key, click, scroll or mouse move from you stops her at once, as Esc does.
- `ZEHEN_STATS=1` logs memory, CPU per thread and any lost microphone audio every 30 s.
- Antigravity's models with every thinking effort (Low, Medium, High, Extra High) and the Orchestrator's own
  models, read from its menu; the one you pick, effort included, is set there for real.
- Standing rules: "from now on...", "always..." or "never...", "what are my rules", "forget rule 2". Every brain
  gets them, and a "never open" rule holds on every open, whoever asks.
- Research: "research...", "find out...", "fact check...". She reads the best pages, answers from them out loud,
  names her sources and remembers what she found; "show my research" opens it all, sources linked.
- Shopping up to the cart on Amazon (your country's), Flipkart, eBay, Walmart, Target and Best Buy: "add milk, bread
  and eggs to my cart", "find the cheapest USB C cable on Flipkart", then "add it to my cart". She never pays: Place
  order, Buy now, Checkout and Pay are refused for every brain and every AI app.
- "Where's the bold button?" rings it; "teach me how to make a chart in Excel" points at each step and says it,
  going on when you've done it.
- Type instead of talking: tap the pill for a box.

### Changed
- The offline brain (Qwen3 1.7B) runs in a process of its own: its 2 GB no longer sit inside ZEHEN, it is freed
  after three idle minutes, and if it stops, ZEHEN carries on and starts a fresh one next time.
- Replies start sooner: the connection to your AI service stays open between turns (about 0.23 s instead of 0.87 s).
- Short replies she has said before play at once; apps are read through one cached UI Automation query (a big
  window in 0.12 s instead of 1.27 s).
- Typing is exact everywhere, Notepad included (Hindi, accents and symbols, undone in one step, clipboard untouched),
  and her keys and clicks go out as one batch each, without pyautogui.
- Whisper needs 1 GB less memory; ZEHEN starts as a module, so Python reuses its compiled copy.

### Fixed
- A wake name you set yourself ("Hey Jarvis", "Hello") often took two or three tries: it now works the first time,
  even when you go straight on to the request, with far fewer false wakes (1 in 180 test sentences for "Hello",
  24 before).
- A mumble or a short request heard as foreign-sounding words gets "Sorry, say that again?" instead of a guess.
- Screenshots show the real screen under her pill and cards instead of black boxes.
- The Esc watcher repairs itself if Windows drops it; she never types into a password box.
- Only your own Windows user can reach her MCP pipe; a line that isn't a JSON object no longer stops the bridge.
- A model picked for Antigravity never reached it in the background send; Antigravity's "Insufficient AI
  Credits" now counts as a limit (she uses Claude, or says so).
- A long Gemini or ChatGPT chat answered with whole guides, all read aloud: every message now asks for a short
  spoken answer, and a guide is said up to its opening paragraph, then "The rest is in the app."

## [0.5.12] - 2026-12-20

### Added
- 46 app guides with 1,577 official shortcuts (Word, Excel, Outlook, Chrome, Gmail, VS Code, Photoshop, Figma,
  CapCut and more): "make it bold" or "go to inbox" presses that app's own keys at once, never for anything that
  deletes, sends or leaves. Every brain gets them, and MCP has a new `app_guide` tool.
- Your own wake name, like "Hey Jarvis", through a small on-device keyword spotter (5.5 MB).
- Memory by voice ("remember that...", "what do you remember about me?", "forget..."), and WhatsApp messages by
  name through the WhatsApp app.

### Changed
- Paint: real headings with sizes and bold, colours picked by their swatch names, titles kept on the page.
- ChatGPT and Gemini replies are read to the end (very long ones up to about 1,400 characters).

## [0.5.11] - 2026-12-19

### Fixed
- A new user's first launch froze the whole screen ("Python is not responding"): the welcome tutorial crashed while
  drawing its first step, so her window stopped while the app kept running. Fixed, and her window can no longer
  freeze: a bad frame is logged and the next one still comes, and a startup problem shows a message and closes.
- A new user's ZEHEN closed by itself about a minute in, once her voice was downloaded: Windows' OCR library brings an
  old Microsoft C++ runtime that crashes the voice engine. ZEHEN now loads Windows' own newer runtime first, and the
  installer adds Microsoft's runtime when a PC's is too old.
- Fresh installs got two copies of OpenCV and newer, untested versions of the voice libraries: they now get one
  OpenCV and exactly the versions ZEHEN is tested with. The installer uses Python 3.13 (what they are built for).
- A camera problem no longer closes ZEHEN: she switches to voice only and says so.

### Changed
- The camera is off until you turn it on (Settings › Camera, or "turn on the camera"); it asks your permission then,
  never at start, and opens off her window's thread. Hand tracking loads only with the camera.
- First run: the pill drops in, then the panel opens out of it, with one friendly setup card (what she's doing in
  plain words, one overall % that fills smoothly, steps ticking off) while her buddy plays just below it.
- The voice step of the tutorial has Choose my name, to wake her with your own name; voice-only users get only the
  voice steps; the last card says what to set up next (connect an AI app, or a ChatGPT / Gemini key).
- Hindi hearing (480 MB) downloads only when you turn it on in Settings › Controls.

## [0.5.10] - 2026-12-19

### Fixed
- Connect now adds ZEHEN to Claude Code inside the Claude desktop app (its Code tab) too: the app ships its own
  Claude Code, which isn't on PATH, so it was skipped before.
- After Connect, the panel says "quit and reopen" first, so it isn't cut off when many apps are listed; the README
  and the site say how to fully quit Claude (it keeps running in the tray).

## [0.5.9] - 2026-12-19

### Added
- ZEHEN is an MCP server: Claude Desktop, Claude Code, Antigravity, Codex, Cursor, Windsurf, Kiro, VS Code and other MCP apps plan
  a job and ZEHEN does it on the PC, with 42 tools: open apps and sites, click, type, fill forms, read and see the
  screen, run PowerShell, draw in colour, and create, read and open files (in `%USERPROFILE%\ZEHEN-Projects`), so an
  AI app can build a one-file game, SVG art or a Blender scene and open it. Her safety rules stay in charge: blocked
  commands stay blocked, risky ones and replacing an existing file need the user's OK, the file tools keep out of
  Windows, programs, app data and settings, and Esc stops the AI app.
- While an AI app works through her, the pill steps aside and the screen edges glow in ZEHEN's own aurora (cyan,
  violet, pink). The buddy stays in its place at its own little jobs instead of flying to every click, and beside it
  a small, quiet chip shows the AI app's own icon (read from the app's program, so any MCP app gets its real logo),
  its name, the AI's plan (`show_plan`) as a bar of steps, and the time. A click, or one tap of Ctrl, opens the whole
  workflow (the card grows out of the chip in a fifth of a second): what is happening now and every step ticking
  off; another click or tap folds it. The tap only counts while the chip shows, and every key still reaches your
  apps. A frame costs under a millisecond.
- When the job is done, the AI app says what it made and where, out loud in ZEHEN's voice.
- Connect in one click: panel › AI APPS › 05 › CONNECT (or `python zehen.py --connect`) adds ZEHEN to every
  installed AI app, Codex's `config.toml` included, keeps their other servers and settings, and installs her skill
  (plan, look, act, check; respect the user's own work). The MCP button beside it opens the setup guide on
  zehen.cloud. `python zehen.py --mcp-config` prints the block to paste in by hand.
- Light on the AI app's plan: the tools and playbook it reads in every chat are about a quarter smaller (about 2,800
  tokens), and a screenshot is a 1280-pixel JPEG, about a third fewer image tokens.
- The MCP bridge is tiny (about 18 MB) and starts the ZEHEN app when it isn't running, so the glow, the buddy and the
  live card always show; if the app can't start, the job still runs, just without them.
- Her work is the user's to keep: what an AI app makes stays open, and clicking Don't save, Discard, Delete and the
  like through MCP needs the user's OK (`confirm`).

### Fixed
- In Chrome, Edge and Electron apps, `ui_map` and the other screen readers saw only the browser's own tabs and
  buttons until the page's accessibility woke up: ZEHEN now wakes the page first and lists it before the browser's
  bar.
- An AI app that stopped in the middle of a job no longer leaves its plan stuck under the pill.
- After filling a field, the browser's own dropdown (saved addresses, suggestions) is closed, so the next click lands
  instead of only closing it.
- Playing a video when YouTube puts an ad or a channel's card above the results: ZEHEN scrolls down to the videos.
- "Click Green button" no longer clicks a look-alike such as "Split screen": words matched exactly win over
  near-spellings.
- The list of clickable things reaches past a browser's own toolbar to the page, and video search finds live streams
  and waits longer for a slow first YouTube visit. Scrolling to the top or bottom lets the page settle before the next
  step reads it.

## [0.5.8] - 2026-12-18

### Added
- The installer plays a short silent film while it works: the furry buddy wakes up under a heap of ball-pit balls when
  a star lands on it, then learns to hop, play ball, dance, play catch with a twin and build, paced by the install.
  If ZEHEN is installed before the story ends, the film pauses under "Watch the rest" (click to play on); when it
  ends, ZEHEN opens.
- Silent install and uninstall for winget, Scoop and scripts: `ZEHEN-Setup.exe --silent` (also `/silent`, `/S`,
  `/quiet`) installs with no window, and the uninstall entry has a quiet uninstall command.

### Changed
- ZEHEN's icon, on the app, its windows and the installer, is the furry buddy now, painted by her own renderer.

### Fixed
- "My mom said call her when you get free, and remind me at 6 pm": the reminder keeps what you said before "remind
  me", instead of asking what to remind you about.

## [0.5.7] - 2026-12-18

### Fixed
- Closing ZEHEN after a long session could crash it on the way out (Tcl's "alloc: invalid block"). Every one of these
  crashes happened while Tk tore down its windows one by one; closing now restores the AI apps she made see-through,
  lets a settings save in progress finish, and ends the process without that teardown.

## [0.5.6] - 2026-12-18

### Fixed
- Questions about what is open on this PC ("which tabs can you see open?", "what apps are running?", "what's on my
  screen?") went to Gemini or ChatGPT in the browser when one was picked as the brain, and they can't see your PC.
  ZEHEN answers them herself now, from the windows and tabs she can read.

## [0.5.5] - 2026-12-18

### Added
- Everyday commands that work in any phrasing, instantly and with no AI: YouTube searches ("search on YouTube about
  how Jarvis works", "open YouTube and search for lo-fi", "find cat videos on YouTube"), and the same for Amazon,
  Flipkart, Wikipedia, GitHub, Reddit, Google Maps, Spotify (in the app when it is installed) and more.
- Spreadsheets, documents and slides: "open the spreadsheet" opens Excel; "open a blank spreadsheet", "create a new
  Word document" and "make a presentation" open a new, empty one, ready to type in. Without Office they open in
  Google Sheets, Docs or Slides.
- Windows settings pages by name ("open bluetooth settings", "wifi settings", "sound settings") and the weather
  ("what's the weather in Delhi tomorrow").
- "Keep scrolling": hands-free scrolling at a reading pace until you say "stop".
- She sees on a free Groq key too: screenshots go to Groq's own picture model (about half a second), so questions
  about the screen and hard-to-find buttons get a real look, not only the screen's text.

### Changed
- When you stop talking, the pill says THINKING with the words she caught, instead of HEARING.
- A click that finds nothing by name or by its words goes to the planner, which maps the screen and picks it out.
- Hand-offs to Claude, Antigravity, Gemini and ChatGPT lead with your request. Earlier turns follow it, and only
  when you refer back to them ("that", "it", "the same").
- Lighter on the PC, about 1.4 GB less memory reserved: with a Groq or OpenAI key the PC's own Whisper stays on disk
  as a spare until the cloud one fails, hand tracking loads with the camera, and numpy no longer reserves a maths
  buffer for every CPU thread.

### Fixed
- "Search on the YouTube about ..." became a Google search of the whole sentence.
- Tasks stopped half way when a step's actions printed nothing (typing, keys, a web search), even though the plan
  said there was more to do.
- An answer read from Gemini or ChatGPT could come back as a link's hidden label ("Opens in a new window").
- "Show me the YouTube tab" looked for a tab called "me the YouTube".

## [0.5.4] - 2026-12-18

### Added
- Cricket's dot ball: blocked dead, and the bowler walks up, picks it up and goes back to its mark.

### Changed
- The pair really play a game now, round after round with the same ball before they take a break: a whole
  six-ball over of cricket, a five-kick penalty shoot-out, rally after rally of ping-pong, best of three at tug of
  war. Each round goes on from where the last one left off: the bat and stumps, the goal, the table and the rope
  stay out from the first round to the last, and the ball is tossed back for the next. Before, they swapped games
  after every round.

## [0.5.3] - 2026-12-18

### Added
- The buddy, reborn: ZEHEN's cursor is a furry mascot painted live (soft light, real fur, true transparency, about
  3 ms a frame) with over 200 acts, dealt like cards so none comes twice running.
- Its mouth follows her voice sound by sound, and it looks right at you while she speaks.
- While she thinks it pops a laptop out of its belly and works at it side on (you see the lid's back and the screen's
  light on its face, never the screen). When she goes off to click, the laptop flies back in; between her steps it
  works down a checklist, blows bubble gum or grows a seedling. While she draws in Paint it paints at its easel.
- Its own life: acts start 5 s after you last used ZEHEN; 20 to 40 s on it splits in two and the pair play games
  (cricket, catch, tug of war, ping-pong, balloon pop and more), merging back the moment you call her.
- Mail, meetings, WhatsApp messages and calls, and reminders by voice (reminders survive a restart).
- Brains: each key's live model list, and a model is checked with one tiny question before ZEHEN switches to it.
- Panel: it blooms open out of the gear like a flower, the gear spins when you point at it, softer colours, and a
  wide two-column layout.
- Site and README: the launch film and an animated buddy showcase star the new mascot.

### Changed
- While she thinks, the buddy's jobs are dealt at random (its laptop for a story or two, bubble gum, a checklist,
  a seedling); the moment she acts on the screen it puts them away and rides her cursor, and while she draws in
  Paint it paints at its easel.
- Site: the page's cursor and the swing game's player are the furry buddy, painted by ZEHEN's own renderer.
- The pair never sit idle: between games they chat (one talks, the other nods along, a punchline and they both
  laugh), and they feel every result: the winner jumps for joy, the loser hangs its head with a little frown.
- The pair play over the whole screen: a six or a four in cricket flies far across it and the bowler runs to fetch
  it; hide and seek goes behind the taskbar, the pill, the window in front or the screen's edges. Whoever is out
  there is drawn in a small window of its own, only while it's out.
- New: football (a penalty: goal, save, off the bar, or over and far away), and the twin's tries to impress her
  (a flower, a song, a flip, a little speech), each landing or not.

### Fixed
- The buddy never split in two: Windows counted ZEHEN's own edge glow (a window the size of the screen) as a full
  screen app. The window in front is checked instead; a maximized window doesn't count.
- Drawings that came from Claude, Antigravity or a browser AI didn't show the buddy at its easel.
- Fills near the screen's edges were undone as "spills": the edge glow shifting over the canvas read as paint. The
  glow stays off while she paints, and a spill has to be a real change of colour.
- "mailto:" and "tel:" links opened as broken web addresses; they open in the app that handles them.
- Paint fills stay inside their shapes: outlines are drawn twice, a pixel apart, because Paint's fill slips through
  the diagonal steps of a one-pixel line; the spill check matches how Paint pours.
- When the offline brain can't load or crashes, she reports the cloud error instead of failing silently.
- A click never lands on ZEHEN's own panel or pill.

## [0.5.2] - 2026-12-17

### Fixed
- Drawing follow-ups to Claude or Antigravity now carry a compact version of the drawing format, so a request
  that lands in a chat that never saw the format (for example after you switched conversations) still gets a
  drawing script back instead of "paste the format first".

### Changed
- Installer: light theme in ZEHEN's colours, the mascot acting out each task live, and a finish that always
  reaches 100%. Site: the swing game's trail is a short motion blur.


## [0.5.1] - 2026-12-17

### Changed
- Wake-up: after "Hey Zehen" (or "Wake up") on its own, she keeps listening for what you say next instead of
  ending the turn; more ways of hearing her name; Whisper reading back its own spelling prompt is ignored.
- Antigravity: requests are sent through UI Automation in the background; your open window is never hidden,
  moved, minimised or taken off the taskbar.
- First run is faster: models download in parallel, and the 1.1 GB offline brain is skipped when Claude or
  Antigravity is installed (it still downloads on demand).
- Installer: files download in parallel, copies already on the PC are reused, only missing libraries are installed
  (with uv when present), and a live demo, spinner, percentage and timer show it working.
- Site: the footer wordmark reacts when you rest the pointer on it.


### Added
- Site and README: a "ZEHEN vs ChatGPT Skydive" comparison (table and FAQ), clearer film captions.
- "Meet ZEHEN", a one-minute launch film (Remotion), on the site and in the README: one spoken request fills a
  spreadsheet, writes and sends an email with the file attached, then books meetings, messages the team, files
  receipts and takes notes. Every word on screen appears as it's spoken, and you hear the request itself said aloud; ElevenLabs voice-over, music by Rafael Krux
  (CC BY 4.0). Sound checked with earshot against professional launch films: launch-grade, 22 of 22 in range

### Changed
- Licence: ZEHEN is now under the GNU AGPL-3.0 (it was MIT). Free to use, change and share; every copy
  shared or run for others stays open under the same licence. The name, logo and mascot are covered by
  TRADEMARKS.md. The hand-gesture demo's closing card now reads AGPL-3.0 too

### Added
- Stop anything: press Esc (your own key; hers don't count) or say "stop". A drawing ends at its next stroke,
  a job in Claude or Antigravity is cancelled, and the pill says "Stopped."
- Change the same picture: "make the sun bigger", "add a cloud", "erase the tree" go back to your AI app, which
  sends the whole new version; ZEHEN repaints it on her own canvas. "A new painting" opens a fresh Paint window,
  and a picture of yours is never painted over
- Shorter prompts: the AI app gets the full drawing brief once per chat, then a one-line reminder
- Colour: "paint a colourful…" gives every shape a fill and outline colour (`fill gold color orange`). In Excalidraw
  they're solid fills; in Paint ZEHEN picks the nearest palette colour by eye and pours the Fill bucket, checking on
  a screenshot first that it can't spill, and undoing it at once if it ever does
- Full-page painting: drawings use a 1600 x 900 canvas, the shape of a screen, so a scene fills Paint's whole page
- Excalidraw keeps going: ask for another drawing and it goes beside the last one, and the board zooms to show all
- The pill counts the work ("Painting 12/45" with a bar) instead of sitting on "Thinking"
- With Claude or Antigravity as your AI app, "paint a space scene" or "draw a bar chart" goes to it silently
  (simple shapes like "make a square" stay with ZEHEN, instantly)
- Two real demo videos on the site and README: a painting in Paint, and charts one after another in Excalidraw
- Drawing in curves: the script gains `curve` (a smooth line through points) and `blob` (a smooth closed shape),
  so clouds, trees, hills, smoke and water come out hand-sketched instead of boxy, in Paint and in Excalidraw

### Fixed
- The pill could stay on SPEAKING forever after a long answer: the end of her speech was dropped when the audio
  queue was full, and the player waited for it in silence
- Custom wake phrases ("Hey Jarvis", "Hey Nova"...) are judged only once the name itself is heard, not after
  "hey" alone: 10 of 12 test wakes now, against 3 of 12, still with no false wakes in 84 other sentences
- "What can you do?" gets her full answer at once (apps, clicking, typing, forms, screen, files, multi-step tasks,
  your Claude or Antigravity for big jobs, drawing), even when Whisper writes "Hey Zehen" as "As a hand"
- A question sent to an AI-app chat that has been drawing is answered in plain words, not as a drawing
- Noise heard as made-up Hindi is dropped: Hindi only when it's clearly Hindi
- Your own wake phrase (Settings > Wake word) never woke her: she judged it while you were still saying it
  ("hey sky…" isn't "hey skydive") and then ignored the rest. Now she waits for the whole word; a word her
  quick listener doesn't know is also listened for in parts ("sky dive")
- While she talks, only "Hey Zehen" interrupts her. "Talk over her" (any speech cuts her off) is now off by
  default (Settings > Controls), and "stop" / "quiet" must be heard twice in a row, never on one guess
- Whisper looping on background noise ("I'm not going to be. I'm not going to be.") is ignored, not sent to your app
- A drawing script from Claude or Antigravity was thrown away as an "echo" of the request when it reused its words
- Drawing stops the moment Paint isn't the window in front, so the mouse never draws on anything else
- Excalidraw ignored Shift+1 and Shift+0 from ZEHEN (they now carry the real key codes)
- Text in Excalidraw drawings was cut off at both ends; an answer already used is never taken for a new one
- Antigravity hand-off: when its message box ignores a paste, ZEHEN types the message instead (new lines never
  send early), checks it really landed, and says so honestly if it didn't
- A picture left attached by a message that never left is removed, so it never rides along with the next one
- The model check read "Claude Sonnet 5.5 Medium" as "Claude Sonnet 5" and reopened the model menu every time
- Labels in Paint ("HOME" on a drawing) were thrown away when switching back to the pencil: now they stay
- Drawings no longer put full-canvas sky boxes or hill lines across the house (Paint draws outlines only)

## [0.5.0] · 2026-12-16 · "Brain and hands"

### Added
- Drawing: "draw a clock", or "ask Claude to draw a cat". A short drawing script (one shape per line, safe to read
  back by OCR) is pasted into Excalidraw as real shapes, or drawn stroke by stroke in Paint with the pencil and text tool
- Brain mode: "ask Claude to <a PC task>" has Claude or Antigravity plan it while ZEHEN does it, with a screenshot
  when it asks to look (or a step failed), so the app checks the result, until it says done. AI APPS › Works your PC:
  Off / Asked / Always. Token diet: a typical task costs about 800 tokens of your plan, not 32,000: small
  screenshots only when needed, only the apps that match the task, at most 5 rounds, a repeated plan stops it
- Speak back: Off / Smart / Always (Settings, or say "talk less", "always talk back", "work silently"). Smart, the
  default, answers questions in English or Hindi, speaks up when something went wrong or needs you, and does tasks
  quietly with a tick in the pill
- Hindi and Hinglish hearing offline: the quick English ear stays first (0.4 s); when it can't make sense of what
  you said, Whisper small hears it again in Hindi (~2 s on a laptop CPU). Downloaded in the background after start
- Groq hears English or Hindi by itself (`whisper-large-v3-turbo`); anything in another script falls back to the PC
- Silero VAD v6.3, pinned by SHA-256: notices the end of a sentence over fan noise in 64 ms instead of 1.3 s
- openWakeWord support for a trained "Hey Zehen" model (tools/train_hey_zehen.md), run on onnxruntime directly
- Your own wake phrase: Settings › Wake word › CHANGE, type it, say it three times. It takes over only once all
  three samples are in, and an unfinished try gives up after 90 s, so she is never left deaf
- Website: a rope-swing game for the buddy in the Free AI grid, and a voice-first headline

### Fixed
- "Hey Zehen" now wakes her through the offline check too (before, only plain "Zehen" did until you trained
  your voice), and sound-alike starts such as "He's going..." or "Hey, can you..." wake her only when Whisper
  confirms the wake word
- Drawing in Paint uses real mouse input, so no stroke is lost; a drawing fills the canvas, her own last drawing is
  redrawn cleanly and yours is never drawn over (she opens a fresh Paint window instead)
- Antigravity's replies arrive as one line: brain-mode steps and drawings in them are no longer lost
- A bare "Zehen" can no longer make the online ear invent a request, and app names read back from Whisper's hints
  are ignored instead of opened
- Unclear English is no longer heard as Hindi: the multilingual model decides the language first
- The pill says HEARING while it turns your words into text and THINKING while it plans, not WORKING
- An AI app you have in front stays where it is; one behind your windows works unseen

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
- She greets you at start-up and replies in a calm, quick style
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

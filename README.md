<div align="center">

# ULTRON

### A little more science fiction. A lot more `open WeChat`.

**A bilingual, local-first voice assistant for macOS—with a theatrical personality, actual app controls, and very clear boundaries.**

<br>

![macOS 13+](https://img.shields.io/badge/macOS-13%2B-11131b?style=flat-square&logo=apple&logoColor=white)
![Python 3.11–3.13](https://img.shields.io/badge/Python-3.11%E2%80%933.13-3776AB?style=flat-square&logo=python&logoColor=white)
![English + Mandarin](https://img.shields.io/badge/Voice-English%20%2B%20Mandarin-e04b67?style=flat-square)
![Build on Mac](https://img.shields.io/badge/Build-on%20your%20Mac-676c7f?style=flat-square)

**[Features](#-what-it-does) · [Install](#-install-on-your-mac) · [Try it](#-say-this) · [Privacy](#-privacy--safety) · [Development](#-project-map)**

</div>

---

> **Status:** personal macOS project. The installer builds `Ultron.app` on your own Mac; this repository does not contain a prebuilt or Apple-notarized application. Computer input depends on macOS permissions and the focused app. Review every proposed action.

## Meet Ultron

Ultron listens for a wake word, turns speech into text **on your Mac**, and uses GPT for conversation and requested actions. It can launch apps, report the weather, help with a study session and—when you explicitly enable it—propose reviewed mouse and keyboard steps.

The personality is **Mercurial Wildcard**: curious, theatrical, witty, gently exasperated by bugs, and fundamentally pacifist. The humour is fictional flavour, not consciousness. Accuracy comes before the punchline.

- “Ultron, open WeChat.”
- “Ultron, why is this Python exception happening?”
- “奥创，明天达连的天气怎么样？”
- “奥创，打开微信。”

English and Mandarin voice recognition default to automatic language detection. Ultron's interface and voice can answer in either language.

## ✦ What it does

| | Capability | How it works |
|---|---|---|
| 🎙️ | Voice, wake word and conversation | Local Whisper speech recognition; GPT replies; macOS voices included |
| 🇨🇳 | English + Mandarin | Multilingual recognition, Chinese wake-word aliases, matching text-to-speech voice |
| 🧠 | Natural-language skills | Allow-listed tools for apps, folders, weather, time zones, calculations, timers and reminders |
| 🖥️ | Mac desktop controls | Opens supported apps and sites; optional Computer Control for reviewed input |
| 👀 | Selected-screen help | You select a crop, inspect it, then explicitly choose whether to send it to GPT |
| 🎭 | Optional ElevenLabs voice | Preview English and Mandarin voices; macOS speech remains available as fallback |
| 📚 | Voluntary Study Protocol | Reversible site redirection in supported browsers; pause, unlock and emergency off |
| 🔒 | Local-first defaults | Mic audio is transcribed locally; ambient listening starts off; memory is opt-in |

<details>
<summary><strong>Under the hood</strong></summary>

```mermaid
flowchart LR
  M[Mac microphone] --> W[Local Whisper]
  W --> G{Wake mode or
  explicitly enabled Ambient?}
  G -->|Addressed message| R[GPT Responses API]
  G -->|Selected ambient speech| A[GPT · no action tools]
  R --> T{Allow-listed tool}
  T -->|Ordinary skill| O[Mac app, browser or utility]
  T -->|Computer input| H[Review exact steps]
  H -->|Manual approval| X[One focused Mac app]
  G -->|Privacy mode| P[Microphone closed]
  R --> V[Mac speech or optional ElevenLabs]
  A --> V
```

</details>

## 🚀 Install on your Mac

**Supported setup:** macOS 13+, Python 3.11–3.13 and an internet connection during installation. The app is built for your current Mac. First launch downloads the local Whisper Base speech model. API usage may cost money separately from ChatGPT subscriptions.

1. Download and extract this repository or the project ZIP.
2. On your Mac, open **`Install Ultron.command`**. Or open Terminal, type `bash ` (keep the space), drag in the installer, then press Return. Keep the setup window open.
3. The installer creates a private build environment, builds the native app and verifies its certificate bundle. Continue only after **`Certificate check passed.`**
4. Open **`Ultron 3.3.app`** in your `~/Applications` folder. Drag it to the Dock if you want. The app window embeds the dashboard—no browser tab or Terminal is needed for regular use.
5. Grant only the macOS permissions you choose. The microphone is needed for voice. Accessibility is needed for Computer Control. Screen & System Audio Recording is needed only to select a screen crop.
6. Add an OpenAI API key in the secure dialog, or choose offline mode. To switch models, set `OPENAI_MODEL` before launching the installer-built app. API access, credits and regional availability are separate from ChatGPT.

> If macOS asks you to install Apple's Command Line Tools while building, follow its prompt and run the installer again. This app is compiled locally and is **not Apple-notarized**. Only install software you trust.

### Upgrade an existing install

Quit older versions with **⌘Q**. Keep the old app as a backup while checking the new build. Run `Install Ultron.command`; the 3.3 installer installs alongside the older `Ultron.app`. Launch **Ultron 3.3.app**, not an old Dock shortcut. User data is in `~/Library/Application Support/Ultron/data/`; API keys live separately in macOS Keychain. Back up data before manually moving it.

## 🎙️ Say this

| Try | Result |
|---|---|
| “Ultron, open Google.” | Opens Google in the default browser |
| “Ultron, open Google Chrome.” | Launches the installed Chrome app |
| “奥创，打开微信。” | Launches WeChat |
| “Ultron, what's the weather in London tomorrow?” | Looks up a forecast online |
| “奥创，打开备忘录。” | Opens Notes |
| “Ultron, calculate the square root of 144.” | Uses the safe arithmetic tool |
| “Ultron, set a timer for five minutes.” | Starts a timer |
| “Ultron, I'm in Amsterdam now.” | Offers to update the local place and time zone |
| “Ultron, activate Study Protocol.” | Starts a reversible focus session |

The Wake window accepts follow-up conversation for the configured interval. For actions, say the wake word again unless it's a clear supported app/site launch during the Wake follow-up. In Ambient mode, actions still require the wake word. Typed messages in the dashboard work directly.

## 🖥️ Computer Control

Computer input is **off by default**, separately enabled for the current session, and requires an approval for each exact action plan.

1. Open a harmless scratch document or the target app; place the insertion point where you want it.
2. Click **Computer Control** in Ultron, then **Enable** and approve the macOS prompt.
3. Ask Ultron to prepare a plan, such as “Computer, type hello in Notes.” Read the target and every step. Approve or cancel it yourself.
4. To get screen help, request an area selection, inspect the crop, and explicitly send it to GPT. No continuous screen capture.
5. Use **Emergency Off** to disarm pending computer input. **⌘Q** quits the app.

Input can change the focused document. Mouse clicks currently require explicit screen coordinates; computer vision doesn't guess which button you mean. Input goes only to supported apps, with typing limited to Notes, TextEdit and Pages. The focus check is best-effort and cannot guarantee which document or control is selected. Never use this feature for passwords, payments, private messages, destructive actions or other sensitive work. Sent input cannot be undone by Ultron.

## 🔒 Privacy & safety

- Wake mode starts automatically after speech recognition loads. **Ambient mode is opt-in** and should only be used with everyone nearby informed and consenting.
- Speech-to-text runs locally. Ambient mode may send selected nearby **transcripts**, including people other than you, to OpenAI—even when Ultron stays silent. The audio itself is not sent to GPT.
- GPT receives addressed voice transcripts and typed messages. Context can include recent conversation, current city and time, enabled memories, and requested tool inputs. The app requests `store: false`; provider policies still apply.
- Privacy closes the microphone. It cannot recall requests already sent. Computer Control is separately disabled when switching listening modes. Study Protocol can be paused or shut down with Emergency Off.
- Conversation history stays in RAM and is not written as a transcript file. Timers, configuration and explicitly saved memories are stored locally. Memory is off by default.
- Desktop skills are allow-listed: GPT has no terminal access. Actions may still have real effects; review requests and confirm sensitive operations.
- Web lookups require internet. Weather and location lookup use Open-Meteo. OpenAI and ElevenLabs speech use their own APIs, availability and billing.

## 🗣️ Optional ElevenLabs voice

Open **Voice · ElevenLabs** in the app, set a dedicated ElevenLabs key securely, load your available voices and try the English and Mandarin previews. Pick **Use ElevenLabs** when you're ready; select **Use Mac voices** to switch back.

When enabled, Ultron sends **reply text** to ElevenLabs to generate speech—never raw mic audio. Previewing and speaking use your ElevenLabs account credits and are subject to its retention policy. The Mac voice is the fallback if synthesis fails. Keep provider keys in Keychain; never commit keys, local settings, transcripts or model data to GitHub.

## 🧰 Troubleshooting

| Symptom | Try |
|---|---|
| `Could not find a suitable TLS CA certificate bundle` | Quit old copies, rebuild with the latest `Install Ultron.command`, and check for **Certificate check passed.** Launch Ultron 3.3 from `~/Applications`. |
| OpenAI `401` | Check/revoke the key in your provider account; set a fresh key from Ultron's menu. Never share it in a chat, README or issue. |
| No microphone | System Settings → Privacy & Security → Microphone. Quit and reopen Ultron after changing permission. |
| Computer Control button missing | Confirm the window title is **Ultron 3.3**. Browser version and earlier apps cannot enable native desktop input. |
| Chinese transcription is off | Settings & memory → Speech → `auto`; save and restart. The first multilingual model download needs internet. |
| App is denied by macOS | This project is built locally and isn't Apple-notarized. Verify the source and installer before allowing it. |

## 🧑‍🔬 Development

The app is Python, a native AppKit/WebKit wrapper, an embedded HTML interface, local Whisper, and the OpenAI Responses API. Build the app on the same Mac that will run it:

```bash
python3.12 -m venv .desktop-build
.desktop-build/bin/python -m pip install -r desktop-requirements.txt
.desktop-build/bin/python -m PyInstaller --noconfirm --clean Ultron.spec
```

Run the simulated test suite on a supported Python environment:

```bash
python3 -m unittest discover
```

Tests use mocked macOS services, provider responses and input actions. They do **not** certify compatibility with every Mac, prove a screen action occurred, or test live API credentials. Review changes locally before granting Accessibility or Screen Recording permission.

### Project map

```text
Install Ultron.command    Build and validate the Mac app
Ultron.spec               PyInstaller app bundle recipe
desktop.py                Native app entry point
ultron/app.py             Runtime, wake mode and assistant orchestration
ultron/brain.py           GPT, personality and tool orchestration
ultron/control.py         Reviewed, allow-listed computer input
ultron/voice.py           Local speech recognition and voice playback
ultron/eleven.py          Optional ElevenLabs voice integration
ultron/skills.py          Allow-listed Mac, weather, time and study skills
ultron/study.py           Reversible Study Protocol
ultron/places.py          Location and timezone helpers
ultron/server.py          Local dashboard API
ultron/config.py          Validated settings
ultron/credentials.py     macOS Keychain lookup
ultron/store.py           Local reminders and opt-in memory
ultron/web/index.html     Embedded dashboard
ultron/tls.py             Bundled certificate resolution
```

## License & inspiration

A personal, fan-inspired desktop assistant project; not affiliated with Marvel or OpenAI, and not a reproduction of a film character or actor's voice. Replace third-party provider names, voice models and API services to suit your own setup. **Choose and add an open-source license before making this repository public.**

---

<div align="center">

**Built by the Architect. Occasionally questioned by the Architect.**

</div>

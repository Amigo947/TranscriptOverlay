# Transcript Overlay

A small always-on-top window that records an accurate transcript of whatever lecture is
playing on your PC: YouTube, a course site, a recorded class, anything with sound. It
handles Hindi-English mixed speech and writes everything in Roman letters
("aaj hum Fourier transform samjhenge"). It only transcribes: no AI answers, no
summaries, nothing sent anywhere. Everything runs on your own machine and costs nothing.

- **Works with speakers or any headset.** It records the sound Windows plays, not the
  microphone, so wired or Bluetooth headphones make no difference. If you plug in or
  unplug headphones mid-lecture, it follows the new device within about two seconds.
- **Hidden from screen capture.** The window doesn't appear in screenshots, screen
  recordings or screen sharing (Zoom, Teams, Meet, OBS, Snipping Tool), and it has no
  taskbar or Alt+Tab entry. You still see it on your own screen.
- **Nothing is lost.** Every line is saved as soon as it is transcribed, and the lecture
  audio is saved too, so you can re-transcribe it later.

## Install (on the GPU machine)

Needs Windows 10 (2004) or 11, an NVIDIA GPU with a recent driver, and **Python 3.12**
for the install step (from python.org, with "Add python.exe to PATH" ticked; it can sit
alongside other Python versions). It also runs without a GPU, but much more slowly.

```powershell
git clone https://github.com/Amigo947/TranscriptOverlay.git
cd TranscriptOverlay
.\install.bat
```

`install.bat` does everything in one go, in about 10-20 minutes:

1. Installs the packages and the NVIDIA CUDA libraries (about 1.5 GB).
2. Builds the app into a standalone program, `Transcript Overlay.exe`, with Python and
   everything else bundled inside.
3. Installs it for your Windows user (no admin rights needed) with a **Start menu** entry
   and a **desktop icon**, and adds it to **Settings > Apps** so it can be uninstalled
   like any other program.
4. Downloads the speech model (about 1.5 GB) and checks the GPU. The last lines should
   read `GPU check: OK`.

After that, open **Transcript Overlay** from the Start menu or the desktop like any other
app. The cloned folder isn't needed to run it. Python is needed only to build it, so the
installed app keeps working even if Python is removed later.

**If Windows Smart App Control is on,** it blocks self-built programs like
`Transcript Overlay.exe`. `install.bat` detects this and makes the shortcuts start the
app with the cloned folder's own Python instead, which Windows trusts. Everything works
the same, but keep the cloned folder, because the app runs from it. One difference: if
Windows also blocks the PyAV library, `--transcribe` reads only WAV files (such as a
session's saved audio), not mp3/mp4.

To update after pulling a newer version, close the app and run `install.bat` again. To
uninstall, use **Settings > Apps > Transcript Overlay > Uninstall**. Uninstalling keeps
your transcripts, the downloaded model and your settings.

## Use

Open the app. The window appears at the top right. Opening it again while it's running
brings back the existing window instead of starting a second copy.

1. Wait for **Ready** in the status bar. Loading the model takes a few seconds.
2. Click **Record** (or press **Ctrl+Alt+R**), then play the lecture.
3. Lines appear about a second after each sentence ends.
4. Click **Stop** (or Ctrl+Alt+R again) when the lecture ends. Click **Folder** to open
   the saved session.

| Hotkey | Action |
| --- | --- |
| Ctrl+Alt+R | Record / stop |
| Ctrl+Alt+P | Pause / resume (paused audio isn't transcribed) |
| Ctrl+Alt+T | Click-through: clicks pass through the window to what's underneath |
| Ctrl+Alt+H | Hide / show the window |

Drag the window by its top bar, resize it from the bottom-right corner, and collapse it
to just the bar with **—**. Tick **Microphone** as well if you're recording an
in-person lecture through your mic. Close it with **✕**.

## Where things are

| What | Installed app | Run from source |
| --- | --- | --- |
| Transcripts | `Documents\Lecture Transcripts\` | `sessions\` |
| Settings (`config.json`) | `%LOCALAPPDATA%\TranscriptOverlay\` | the project folder |
| Speech model | `%LOCALAPPDATA%\TranscriptOverlay\models\` | `models\` |
| Logs | `%LOCALAPPDATA%\TranscriptOverlay\logs\` | `logs\` |
| Program | `%LOCALAPPDATA%\Programs\Transcript Overlay\` | the project folder |

The installed app includes a command-line version, `transcript-overlay-cli.exe`, in the
program folder. `transcript-overlay-cli --paths` prints the locations above.

## What gets saved

Each recording gets a folder named by date and time:

| File | Contents |
| --- | --- |
| `transcript.txt` | `[00:12:03] text`, one line per sentence |
| `transcript.md` | The same, formatted for notes apps |
| `transcript.srt` | Subtitles, to play alongside a downloaded lecture video |
| `transcript.jsonl` | The raw lines; the other files are rebuilt from this |
| `audio_system.wav` | The lecture audio (16 kHz mono, about 115 MB per hour) |

If the app is closed unexpectedly, rebuild the exports with
`transcript-overlay-cli --export "<session folder>"`.

## Transcribing a file

For a lecture you've downloaded, or to re-transcribe a session's saved audio:

```powershell
& "$env:LOCALAPPDATA\Programs\Transcript Overlay\transcript-overlay-cli.exe" --transcribe "C:\path\lecture.mp4"
```

Add `--model` to try another model. `--transcribe FILE --help` lists the options.

## Settings

`config.json` is created on the first run (see **Where things are**). Edit it while the
app is closed. The settings you're most likely to change:

| Setting | Default | Meaning |
| --- | --- | --- |
| `vocabulary` | `[]` | Names and terms from your subject, e.g. `["Laplace", "eigenvalue"]`. Improves their spelling. |
| `model` | `Hub84/faster-whisper-hinglish-prime` | The speech model (see below) |
| `language` | `en` | `en` for the Hinglish models (they write Roman text). Use `hi` for plain Whisper models. |
| `output_script` | `roman` | `roman`, or `native` to keep any Devanagari |
| `system_device` | `null` | Part of a speaker or headphone name, to always record that device instead of following the Windows default. List names with `--list-devices`. |
| `sessions_dir` | `null` | Where transcripts go; `null` uses the default above |
| `window.hide_from_capture` | `true` | Set `false` to make the window visible in screenshots |
| `window.opacity` | `0.95` | Window transparency |
| `save_audio` | `true` | Keep the lecture audio |
| `keep_audio_days` | `60` | Delete saved audio older than this; transcripts are always kept. `0` keeps audio forever. |
| `model_revision` | `null` | Exact model version to use; `null` uses the version pinned in the app |

## Models

The default model is Oriserve's
[Whisper-Hindi2Hinglish-Prime](https://huggingface.co/Oriserve/Whisper-Hindi2Hinglish-Prime)
(Whisper large-v3 fine-tuned to transcribe Hindi into Roman Hinglish, Apache-2.0), in the
[CTranslate2 conversion by Hub84](https://huggingface.co/Hub84/faster-whisper-hinglish-prime).
It needs about 2 GB of GPU memory.

### Comparing models on your own lecture

`compare.bat` (in the cloned folder) runs three models on the same recorded lecture, sentence
by sentence:

- the current model;
- Oriserve's newer [Hindi2Hinglish-Apex](https://huggingface.co/Oriserve/Whisper-Hindi2Hinglish-Apex);
- [Indic-Transcribe-Flex](https://huggingface.co/bodhan-ai/indic-transcribe-flex) (Bodhan AI,
  romanized mode).

```
compare.bat                              newest recorded lecture, first 10 minutes
compare.bat "path\audio_system.wav" 20   that recording, first 20 minutes (0 = all)
```

It uses its own environment (`.venv-compare`, pinned packages in
`compare\requirements-compare.txt`), so the app is not changed. The first run downloads about
6 GB: PyTorch, Apex and Indic-Transcribe-Flex. It also converts Apex to the app's format, into
`models\hinglish-apex` in the settings folder.

Indic-Transcribe-Flex is gated. Open its page, sign in and agree to the license, then paste a
free "Read" token from https://huggingface.co/settings/tokens when `compare.bat` asks. Press
Enter instead to skip it. If Smart App Control blocks PyTorch, only the current model runs.

The results go to `compare_results\<lecture>\side_by_side.md`, with every model's text under
each timestamp, plus one `.txt` per model. To switch the app to Apex afterwards, set
`"model": "models/hinglish-apex"` in `config.json`.

### Offline model setup

If the model download fails (some office networks block Hugging Face downloads), download
`config.json`, `model.bin`, `preprocessor_config.json`, `tokenizer.json` and
`vocabulary.json` from the
[model page](https://huggingface.co/Hub84/faster-whisper-hinglish-prime/tree/main) on
another network. Put them in a `models\hinglish-prime` folder inside the settings folder
(see **Where things are**), then set `"model": "models/hinglish-prime"`.

## Leaving it alone for years

Once installed, the app needs nothing from the internet and never updates itself, so it
keeps working the same way:

- **Self-contained program.** The installed app carries its own Python and libraries,
  including the NVIDIA ones, so later changes to Python or packages on the PC don't
  affect it.
- **Pinned packages.** Every package is pinned to the exact version tested, with the
  SHA-256 fingerprint of its file on PyPI, so running `install.bat` again (or on a new
  PC) builds the same app, and a tampered or substituted download is refused. After
  changing a version, regenerate the fingerprints with
  `.venv\Scripts\python.exe packaging\pin_hashes.py`.
- **Pinned, local model.** The model is pinned to one exact version and loaded from the
  local `models` folder after the first download. Changes or removal on Hugging Face
  don't affect it. Back up the `models` folder with your transcripts if you might
  reinstall on another PC.
- **No disk build-up.** Audio older than `keep_audio_days` is deleted automatically,
  transcripts are kept, and logs rotate at about 8 MB.

What can still need attention is outside the app:

- Keep the NVIDIA driver at least as new as it was at install. Newer drivers are fine.
- Windows updates don't affect it. It uses only long-standing Windows features: WASAPI
  loopback audio and window display affinity.

## Troubleshooting

- **`GPU check: NOT using the GPU`:** update the NVIDIA driver, then run
  `transcript-overlay-cli --check-gpu` again.
- **Nothing gets transcribed:** check the lecture is actually playing sound. Run
  `transcript-overlay-cli --list-devices` and look for your speakers or headphones.
- **The window is hidden and a hotkey doesn't work:** open the app again from the Start
  menu; that brings the window back. Another app may own the shortcut: change it under
  `hotkeys` in `config.json`.
- **Install says the app is running:** close it with **✕** (Ctrl+Alt+H shows a hidden
  window), then run `install.bat` again.
- **Logs:** `transcript_overlay.log` in the logs folder (see **Where things are**).

## Running from source

For development: `setup.bat` installs the packages into `.venv` and checks the GPU,
`run.bat` starts the app, and `build.bat` builds `dist\TranscriptOverlay\` without
installing it. From source, everything stays in the project folder.

The screen-capture hiding uses the Windows `WDA_EXCLUDEFROMCAPTURE` setting. It hides
the window from software capture only, not from a camera pointed at the screen.

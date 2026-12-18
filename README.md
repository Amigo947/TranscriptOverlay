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

## Setup (on the GPU machine)

Needs Windows 10 (2004) or 11, **Python 3.12** (from python.org, with "Add to PATH"
ticked; it can sit alongside other Python versions) and an NVIDIA GPU with a recent
driver. It also runs without a GPU, but much more slowly.

```powershell
git clone https://github.com/Amigo947/TranscriptOverlay.git
cd TranscriptOverlay
.\setup.bat
```

`setup.bat` installs the packages and the NVIDIA CUDA libraries (about 1.5 GB). It
then downloads the speech model (about 1.5 GB) and runs a GPU check. The last lines
should read `GPU check: OK` and show the model running much faster than real time.

## Use

Start it with `run.bat`. The window appears at the top right.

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
in-person lecture through your mic.

## What gets saved

Each recording gets a folder under `sessions\`, named by date and time:

| File | Contents |
| --- | --- |
| `transcript.txt` | `[00:12:03] text`, one line per sentence |
| `transcript.md` | The same, formatted for notes apps |
| `transcript.srt` | Subtitles, to play alongside a downloaded lecture video |
| `transcript.jsonl` | The raw lines; the other files are rebuilt from this |
| `audio_system.wav` | The lecture audio (16 kHz mono, about 115 MB per hour) |

If the app is closed unexpectedly, rebuild the exports with
`.venv\Scripts\python.exe -m transcript_overlay --export sessions\<folder>`.

## Transcribing a file

For a lecture you've downloaded, or to re-transcribe a session's saved audio:

```powershell
.venv\Scripts\python.exe -m transcript_overlay.transcribe_file "C:\path\lecture.mp4"
```

## Settings

`config.json` is created on the first run. The settings you're most likely to change:

| Setting | Default | Meaning |
| --- | --- | --- |
| `vocabulary` | `[]` | Names and terms from your subject, e.g. `["Laplace", "eigenvalue"]`. Improves their spelling. |
| `model` | `Hub84/faster-whisper-hinglish-prime` | The speech model (see below) |
| `language` | `en` | `en` for the Hinglish models (they write Roman text). Use `hi` for plain Whisper models. |
| `output_script` | `roman` | `roman`, or `native` to keep any Devanagari |
| `system_device` | `null` | Part of a speaker or headphone name, to always record that device instead of following the Windows default. List names with `--list-devices`. |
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

To try Oriserve's newer
[Hindi2Hinglish-Apex](https://huggingface.co/Oriserve/Whisper-Hindi2Hinglish-Apex), convert it once:

```powershell
.venv\Scripts\python.exe -m pip install transformers torch
.venv\Scripts\ct2-transformers-converter.exe --model Oriserve/Whisper-Hindi2Hinglish-Apex --output_dir models\hinglish-apex --quantization float16 --copy_files tokenizer.json preprocessor_config.json
```

Then set `"model": "models/hinglish-apex"` in `config.json`. Compare the two on the same
lecture with `transcribe_file`, using `--model`.

### Offline model setup

If the model download fails (some office networks block Hugging Face downloads), download
`config.json`, `model.bin`, `preprocessor_config.json`, `tokenizer.json` and
`vocabulary.json` from the
[model page](https://huggingface.co/Hub84/faster-whisper-hinglish-prime/tree/main) on
another network. Put them in `models\hinglish-prime`, then set
`"model": "models/hinglish-prime"`.

## Leaving it alone for years

Once `setup.bat` has finished, the app needs nothing from the internet and never
updates itself, so it keeps working the same way:

- **Pinned packages.** Every Python package, including the NVIDIA libraries, is pinned
  to the exact version tested, so running `setup.bat` again (or on a new PC) installs
  the same set.
- **Pinned, local model.** The model is pinned to one exact version and loaded from
  `models\` after the first download. Changes or removal on Hugging Face don't affect
  it. Back up the `models\` folder with your transcripts if you might reinstall on
  another PC.
- **No disk build-up.** Audio older than `keep_audio_days` is deleted automatically,
  transcripts are kept, and logs rotate at about 8 MB.

What can still need attention is outside the app:

- Don't uninstall Python 3.12. The app's `.venv` uses it.
- Keep the NVIDIA driver at least as new as it was at setup. Newer drivers are fine.
- Windows updates don't affect it. It uses only long-standing Windows features: WASAPI
  loopback audio and window display affinity.

## Troubleshooting

- **"GPU libraries missing" or `GPU check: NOT using the GPU`:** run `setup.bat` again,
  and update the NVIDIA driver.
- **Nothing gets transcribed:** check the lecture is actually playing sound. Run
  `.venv\Scripts\python.exe -m transcript_overlay --list-devices` and look for your
  speakers or headphones.
- **The window is hidden and a hotkey doesn't work:** another app may own that
  shortcut. Change it under `hotkeys` in `config.json`.
- **Logs:** `logs\transcript_overlay.log`. To see them live, run
  `.venv\Scripts\python.exe -m transcript_overlay` from a terminal instead of `run.bat`.

The screen-capture hiding uses the Windows `WDA_EXCLUDEFROMCAPTURE` setting. It hides
the window from software capture only, not from a camera pointed at the screen.

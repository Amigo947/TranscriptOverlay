"""Settings: built-in defaults merged with the user's config.json, plus logging setup.

Run from source, everything lives in the project folder. As an installed app (frozen by
PyInstaller, or started by the installer's shortcut through packaging/launcher.py),
settings, models and logs go to %LOCALAPPDATA%\\TranscriptOverlay and transcripts to
Documents\\Lecture Transcripts.
"""
import copy
import ctypes
import json
import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
# packaging/launcher.py sets this, so the Python-launched install uses the same folders as the exe.
APP_LAYOUT = FROZEN or os.environ.get("TRANSCRIPT_OVERLAY_LAYOUT") == "app"
DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "TranscriptOverlay" if APP_LAYOUT else APP_DIR
ROOT = DATA_DIR  # relative paths in config.json are resolved against this
CONFIG_PATH = DATA_DIR / "config.json"


def _documents_dir():
    try:
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:  # CSIDL_PERSONAL
            return Path(buf.value)
    except Exception:
        pass
    return Path.home() / "Documents"


def default_sessions_dir():
    return _documents_dir() / "Lecture Transcripts" if APP_LAYOUT else APP_DIR / "sessions"

DEFAULTS = {
    # Any faster-whisper model: a size name ("large-v3"), a Hugging Face repo with a
    # CTranslate2 model, or a local folder. This one is Oriserve's Hindi2Hinglish-Prime
    # (Whisper large-v3 fine-tuned to write Hindi in Roman letters), converted to CT2.
    "model": "Hub84/faster-whisper-hinglish-prime",
    "model_revision": None,     # Hugging Face commit to use; None = the version pinned in transcriber.py
    "models_dir": "models",
    "device": "auto",           # auto | cuda | cpu
    "compute_type": "auto",     # auto | float16 | int8_float16 | int8 | float32
    # The Hinglish fine-tunes write Roman Hinglish under the "en" language token.
    # For plain Whisper models use "hi" (Hindi comes out in Devanagari and is
    # converted to Roman when output_script is "roman").
    "language": "en",
    "output_script": "roman",   # roman | native
    "beam_size": 5,
    "use_context": True,        # give the model the previous sentence as context
    "initial_prompt": "Okay, toh aaj hum is topic ko detail mein samjhenge. Chaliye shuru karte hain.",
    "vocabulary": [],           # names and terms the lecture uses, e.g. ["Kubernetes", "Fourier"]
    "sources": {"system": True, "mic": False},
    "system_device": None,      # part of a speaker/headphone name; None = Windows default output
    "mic_device": None,         # part of a microphone name; None = Windows default input
    "labels": {"system": "Lecture", "mic": "Mic"},
    "segmenter": {
        "frame_ms": 30,
        "threshold_db": -50,        # never treat audio quieter than this as speech
        "noise_margin_db": 12,      # speech must be this much louder than the noise floor
        "min_speech_ms": 150,       # sound needed to start an utterance
        "end_silence_ms": 700,      # pause that ends an utterance once it is min_chunk_s long
        "long_silence_ms": 1500,    # pause that always ends an utterance
        "min_chunk_s": 3.0,
        "max_utterance_s": 25.0,    # Whisper sees at most 30 s at once
        "cut_search_s": 3.0,        # when forced to cut, look this far back for the quietest point
        "preroll_ms": 300,
        "trailing_ms": 250,
        "min_voiced_ms": 300,
    },
    "save_audio": True,
    # Saved lecture audio takes ~115 MB per hour. Audio older than this many days is
    # deleted (transcripts are always kept). 0 keeps audio forever.
    "keep_audio_days": 60,
    "sessions_dir": None,       # None = Documents\Lecture Transcripts (installed) or sessions\ (source)
    "logs_dir": "logs",
    "window": {
        "hide_from_capture": True,  # invisible in screenshots, recordings and screen sharing
        "hide_from_taskbar": True,
        "opacity": 0.95,
        "width": 520,
        "height": 300,
        "font_size": 11,
    },
    "hotkeys": {
        "record": "ctrl+alt+r",
        "pause": "ctrl+alt+p",
        "click_through": "ctrl+alt+t",
        "show_hide": "ctrl+alt+h",
    },
}

_PATH_KEYS = ("models_dir", "sessions_dir", "logs_dir")


def _merge(base, override):
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = value
    return base


def load_config(path=None):
    path = Path(path) if path else CONFIG_PATH
    cfg = copy.deepcopy(DEFAULTS)
    if path.exists():
        with open(path, encoding="utf-8") as f:
            _merge(cfg, json.load(f))
    elif path == CONFIG_PATH:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        save_config(cfg, path)
    if not cfg.get("sessions_dir"):
        cfg["sessions_dir"] = str(default_sessions_dir())
    for key in _PATH_KEYS:
        p = Path(os.path.expandvars(str(cfg[key])))
        cfg[key] = str(p if p.is_absolute() else ROOT / p)
    return cfg


def save_config(cfg, path=None):
    path = Path(path) if path else CONFIG_PATH
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
        f.write("\n")


def setup_logging(cfg):
    root = logging.getLogger()
    if root.handlers:
        return
    logs = Path(cfg["logs_dir"])
    logs.mkdir(parents=True, exist_ok=True)
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = RotatingFileHandler(logs / "transcript_overlay.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    if sys.stderr:
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)
    logging.getLogger("faster_whisper").setLevel(logging.WARNING)

    def excepthook(exc_type, exc, tb):
        logging.getLogger("uncaught").error("Uncaught exception", exc_info=(exc_type, exc, tb))

    def thread_excepthook(args):
        name = args.thread.name if args.thread else "?"
        logging.getLogger("uncaught").error(
            "Thread %s crashed", name, exc_info=(args.exc_type, args.exc_value, args.exc_traceback)
        )

    sys.excepthook = excepthook
    threading.excepthook = thread_excepthook

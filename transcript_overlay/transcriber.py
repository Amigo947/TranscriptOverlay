"""Speech-to-text with faster-whisper, tuned for Hindi-English lectures."""
import logging
import re
from pathlib import Path

from . import translit
from .config import APP_DIR, ROOT
from .dll_setup import missing_cuda_dlls

log = logging.getLogger(__name__)

# Exact model versions, so an upstream change can never alter or break transcription.
# A config "model_revision" overrides this.
PINNED_REVISIONS = {
    "Hub84/faster-whisper-hinglish-prime": "da5b871e2b709091d067e7b729515cf49a0d56cf",
}

# Text Whisper is known to invent on silence or music. Dropped only when it is the
# whole utterance.
_PHANTOMS = {
    "thanks for watching", "thank you for watching", "please subscribe",
    "subscribe to my channel", "like and subscribe", "subtitles by the amaraorg community",
    "transcription by castingwords", "music", "applause",
}
_NON_WORD = re.compile(r"[^\w\s]", re.UNICODE)
_SPACES = re.compile(r"\s+")


def _load_faster_whisper():
    """Import faster-whisper's WhisperModel.

    faster-whisper imports PyAV when it loads, but only uses it to decode audio files,
    which this app never asks it to do (it passes raw audio). Windows Smart App Control
    can block PyAV's DLLs, so if PyAV won't load, faster-whisper gets an empty stand-in.
    """
    import sys
    import types

    try:
        import av  # noqa: F401
    except ImportError as e:
        log.warning("PyAV can't be loaded (%s); continuing without it (only needed to read audio files)", e)
        for name in [n for n in sys.modules if n == "av" or n.startswith("av.")]:
            del sys.modules[name]
        sys.modules["av"] = types.ModuleType("av")
    from faster_whisper import WhisperModel
    return WhisperModel


class Transcriber:
    def __init__(self, cfg, progress=None):
        import ctranslate2

        WhisperModel = _load_faster_whisper()

        self.cfg = cfg
        self.warning = None
        progress = progress or (lambda message: None)

        requested = cfg.get("device", "auto")
        device = requested
        if device == "auto":
            device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            if device == "cpu":
                self.warning = "No NVIDIA GPU found; running on the CPU, which is much slower."
        if device == "cuda":
            missing = missing_cuda_dlls()
            if missing:
                self.warning = (
                    "GPU libraries missing (" + ", ".join(missing) + "); running on the CPU, "
                    "which is much slower. Run setup.bat on this machine."
                )
                device = "cpu"

        model_path = self._model_path(progress)

        errors = []
        for dev, compute in self._attempts(device, cfg.get("compute_type", "auto")):
            progress(f"Loading {self.short_name()} on {dev.upper()}…")
            try:
                self.model = WhisperModel(model_path, device=dev, compute_type=compute)
            except Exception as e:
                log.warning("Loading %s on %s/%s failed: %s", cfg["model"], dev, compute, e)
                errors.append(f"{dev}/{compute}: {_short_error(e)}")
                continue
            self.device, self.compute_type = dev, compute
            break
        else:
            raise RuntimeError("Could not load the model. " + " | ".join(errors[-2:]))

        if device == "cuda" and self.device == "cpu":
            self.warning = "The GPU failed to load the model; running on the CPU. " + (errors[0] if errors else "")
        if self.warning:
            log.warning(self.warning)
        log.info("Model %s loaded on %s (%s)", cfg["model"], self.device, self.compute_type)

    def _model_path(self, progress):
        """Folder with the model files. Uses the local copy when there is one (no network);
        otherwise downloads the pinned revision once into models_dir."""
        from faster_whisper.utils import download_model

        cfg = self.cfg
        model_ref = str(cfg["model"])
        if Path(model_ref).is_dir():
            return model_ref
        # A folder given relative to the data folder, or bundled next to the app.
        for base in (ROOT, APP_DIR):
            local = base / model_ref
            if local.is_dir():
                return str(local)
        revision = cfg.get("model_revision") or PINNED_REVISIONS.get(model_ref)
        try:
            return download_model(model_ref, cache_dir=cfg["models_dir"], local_files_only=True, revision=revision)
        except Exception:
            pass
        progress(f"Downloading {self.short_name()} (first run only)…")
        try:
            return download_model(model_ref, cache_dir=cfg["models_dir"], revision=revision)
        except Exception as e:
            log.warning("Downloading %s failed: %s", model_ref, e)
            raise RuntimeError(
                f"Could not download {model_ref} ({_short_error(e)}). The network may block Hugging Face "
                "downloads; see 'Offline model setup' in the README."
            ) from e

    @staticmethod
    def _attempts(device, compute):
        if device == "cuda":
            first = "default" if compute == "auto" else compute
            types = [first] + [t for t in ("int8_float16", "float16", "int8") if t != first]
            return [("cuda", t) for t in types] + [("cpu", "int8")]
        first = "int8" if compute == "auto" else compute
        return [("cpu", t) for t in [first] + [t for t in ("int8", "float32") if t != first]]

    def short_name(self):
        return str(self.cfg["model"]).rstrip("/\\").replace("\\", "/").split("/")[-1]

    def describe(self):
        return f"{self.short_name()} · {self.device.upper()} {self.compute_type}"

    def _prompt(self, context):
        parts = []
        if self.cfg.get("initial_prompt"):
            parts.append(self.cfg["initial_prompt"].strip())
        if self.cfg.get("use_context", True) and context:
            parts.append(context[-300:])
        return " ".join(parts) or None

    def transcribe(self, audio, context=""):
        cfg = self.cfg
        vocabulary = [w for w in cfg.get("vocabulary") or [] if w]
        prompt = self._prompt(context)
        segments, _info = self.model.transcribe(
            audio,
            language=cfg.get("language") or None,
            task="transcribe",
            beam_size=int(cfg.get("beam_size", 5)),
            initial_prompt=prompt,
            hotwords=", ".join(vocabulary) if vocabulary else None,
            condition_on_previous_text=False,
            without_timestamps=True,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500, "speech_pad_ms": 200},
            temperature=[0.0, 0.2, 0.4, 0.6, 0.8],
            compression_ratio_threshold=2.4,
            log_prob_threshold=-1.0,
            no_speech_threshold=0.6,
        )
        text = " ".join(s.text.strip() for s in segments)
        return self._clean(text, prompt)

    def _clean(self, text, prompt):
        text = _SPACES.sub(" ", text).strip()
        if not text:
            return ""
        key = _NON_WORD.sub("", text.lower()).strip()
        if key in _PHANTOMS:
            return ""
        # Whisper sometimes repeats its prompt back on near-silence.
        if prompt and len(text) > 20 and text in prompt:
            return ""
        text = _collapse_repeats(text)
        if self.cfg.get("output_script", "roman") == "roman" and translit.has_devanagari(text):
            text = translit.to_roman(text)
        return text


def _short_error(error, limit=160):
    first = (str(error).strip().splitlines() or [type(error).__name__])[0]
    first = re.sub(r"https?://\S+", "<url>", first)
    return first if len(first) <= limit else first[:limit] + "…"


def _collapse_repeats(text, trigger=6, keep=3):
    """Cut hallucination loops ("haan haan haan ..." x20) down to a few repeats."""
    words = text.split()
    for n in range(1, 5):
        out = []
        i = 0
        while i < len(words):
            gram = words[i:i + n]
            j = i + n
            count = 1
            while len(gram) == n and words[j:j + n] == gram:
                count += 1
                j += n
            if count >= trigger:
                out.extend(gram * keep)
                i = j
            else:
                out.append(words[i])
                i += 1
        words = out
    return " ".join(words)

"""Transcribe a saved audio or video file with the same pipeline as live recording.

    python -m transcript_overlay.transcribe_file lecture.mp4
    python -m transcript_overlay.transcribe_file sessions\\...\\audio_system.wav --model large-v3 --language hi

Useful for downloaded lectures, for re-transcribing a session's saved audio with a
better model, and for comparing models on the same audio.
"""
import argparse
import sys
import time
from pathlib import Path

from .dll_setup import setup_dll_paths


def _load_wav(path, sr):
    """Read a 16-bit WAV (such as a session's saved audio) without PyAV."""
    import wave

    import numpy as np
    import soxr

    with wave.open(str(path), "rb") as w:
        channels, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise RuntimeError(f"{Path(path).name}: only 16-bit WAV files can be read without PyAV")
    audio = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    if rate != sr:
        audio = soxr.resample(audio, rate, sr)
    return np.ascontiguousarray(audio, dtype=np.float32)


def load_audio(path, sr=16000):
    """Decode any audio/video file to 16 kHz mono float32 (faster-whisper's own decoder
    breaks with PyAV 19). Without PyAV (Windows Smart App Control can block it), only
    WAV files can be read."""
    try:
        import av
        av.open  # noqa: B018 - the stand-in transcriber.py may install has no open()
    except (ImportError, AttributeError):
        if Path(path).suffix.lower() == ".wav":
            return _load_wav(path, sr)
        raise RuntimeError(
            f"Can't read {Path(path).name}: Windows blocked PyAV, which decodes mp3/mp4 and other "
            "formats. Convert it to WAV first, or transcribe a session's saved audio_system.wav."
        ) from None
    import numpy as np

    chunks = []
    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="flt", layout="mono", rate=sr)
        for frame in container.decode(stream):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray().reshape(-1))
        for out in resampler.resample(None):
            chunks.append(out.to_ndarray().reshape(-1))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32)


def main(argv=None):
    setup_dll_paths()
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="transcript-overlay-cli --transcribe")
    parser.add_argument("path", help="audio or video file")
    parser.add_argument("--config")
    parser.add_argument("--model")
    parser.add_argument("--device", choices=["auto", "cuda", "cpu"])
    parser.add_argument("--compute-type")
    parser.add_argument("--language")
    parser.add_argument("--label", default="Lecture")
    args = parser.parse_args(argv)

    from .config import load_config, setup_logging
    cfg = load_config(args.config)
    for key, value in (("model", args.model), ("device", args.device), ("compute_type", args.compute_type),
                       ("language", args.language)):
        if value:
            cfg[key] = value
    setup_logging(cfg)

    from .segmenter import Segmenter
    from .session import Session, format_line
    from .transcriber import Transcriber

    path = Path(args.path)
    audio = load_audio(path)
    seconds = len(audio) / 16000
    utterances = []
    segmenter = Segmenter("system", cfg["segmenter"], utterances.append)
    step = 8000
    for i in range(0, len(audio), step):
        segmenter.feed(audio[i:i + step], i / 16000)
    segmenter.flush()
    print(f"{path.name}: {seconds:.0f}s of audio, {len(utterances)} utterances")

    transcriber = Transcriber(cfg, progress=print)
    print(f"Model: {transcriber.describe()}")
    if transcriber.warning:
        print("WARNING: " + transcriber.warning)

    session = Session(cfg["sessions_dir"], ["system"], {"system": args.label}, save_audio=False,
                      meta={"source_file": str(path.resolve()), "model": cfg["model"]})
    context = ""
    t0 = time.time()
    for u in utterances:
        text = transcriber.transcribe(u.audio, context)
        if not text:
            continue
        context = text
        line = {"source": "system", "label": args.label, "start": round(u.start, 2), "end": round(u.end, 2),
                "text": text}
        session.add_line(line)
        print(format_line(line, False))
    out = session.close()
    took = time.time() - t0
    print(f"\nSaved to {out}")
    print(f"Transcribed {seconds:.0f}s of audio in {took:.0f}s ({seconds / max(took, 1e-6):.1f}x real time)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

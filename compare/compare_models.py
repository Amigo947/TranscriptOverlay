"""Side-by-side test of speech models on one of your lectures. Run it with compare.bat.

The lecture is cut into sentences once (with the app's own segmenter); every model then
transcribes exactly the same pieces, so the results line up sentence by sentence.
Each model runs in its own process, so they never share GPU memory or CUDA libraries.

Writes compare_results\\<lecture>\\side_by_side.md (all models under each sentence)
plus one <model>.txt per model, and prints how fast each model was.

    compare.bat                          newest recorded lecture, first 10 minutes
    compare.bat "path\\audio.wav" 20      that file, first 20 minutes (0 = all of it)
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
# Use the installed app's settings (vocabulary etc.) and models folder.
os.environ.setdefault("TRANSCRIPT_OVERLAY_LAYOUT", "app")

from transcript_overlay.config import DATA_DIR, load_config  # noqa: E402

SR = 16000
ENGINES = {
    "prime": "Current model (Hinglish-Prime)",
    "apex": "Hinglish-Apex",
    "indic": "Indic-Transcribe-Flex",
}
APEX_DIR = DATA_DIR / "models" / "hinglish-apex"
APEX_REPO = "Oriserve/Whisper-Hindi2Hinglish-Apex"
APEX_REVISION = "f3214eed20b4e4d4144e739982d911f87b9cb223"
INDIC_REPO = "bodhan-ai/indic-transcribe-flex"
INDIC_URL = "https://huggingface.co/bodhan-ai/indic-transcribe-flex"


def fmt(t):
    t = int(t)
    return f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"


def convert_apex(source=APEX_REPO, output=APEX_DIR):
    """Convert Apex to the app's engine format (first run only). The converter is run
    from here so the Visual C++ runtime from the app's packages is found first."""
    from transcript_overlay.dll_setup import setup_dll_paths
    setup_dll_paths()
    from ctranslate2.converters import transformers as converter

    if (Path(output) / "model.bin").is_file():
        return 0
    print(f"Converting {source} for the app's engine (downloads 1.6 GB, first run only)...", flush=True)
    sys.argv = ["ct2-transformers-converter", "--model", str(source), "--output_dir", str(output),
                "--quantization", "float16", "--copy_files", "tokenizer.json", "preprocessor_config.json"]
    if source == APEX_REPO:
        sys.argv += ["--revision", APEX_REVISION]
    try:
        converter.main()
    except BaseException as e:  # SystemExit from argparse too
        print(f"Apex conversion failed ({type(e).__name__}: {e}); it will be skipped.")
        return 1
    return 0


# ---- one engine, in its own process ------------------------------------------------------

def run_engine(name, pieces_path, out_path):
    import numpy as np

    data = np.load(pieces_path)
    audio, bounds = data["audio"], data["bounds"]
    pieces = [audio[a:b] for a, b in bounds]
    result = {"engine": name, "texts": [], "error": None}
    try:
        if name in ("prime", "apex"):
            transcribe, result["model"] = _whisper_engine(name)
        else:
            transcribe, result["model"] = _indic_engine()
        print(f"{ENGINES[name]}: {result['model']}", flush=True)
        t0 = time.time()
        context = ""
        for i, piece in enumerate(pieces, 1):
            text = transcribe(piece, context) or ""
            context = text or context
            result["texts"].append(text)
            if i % 10 == 0 or i == len(pieces):
                print(f"  {i}/{len(pieces)} sentences", flush=True)
        result["seconds"] = time.time() - t0
    except Exception as e:  # reported in the results instead of stopping the comparison
        result["error"] = f"{type(e).__name__}: {e}"
        print(f"{ENGINES[name]} failed: {result['error']}", flush=True)
    Path(out_path).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return 0


def _whisper_engine(name):
    from transcript_overlay.dll_setup import setup_dll_paths
    setup_dll_paths()
    from transcript_overlay.transcriber import Transcriber

    cfg = load_config()
    if name == "apex":
        if not (APEX_DIR / "model.bin").is_file():
            raise RuntimeError("Apex isn't converted yet (compare.bat converts it first)")
        cfg["model"] = str(APEX_DIR)
    else:
        cfg["model"] = "Hub84/faster-whisper-hinglish-prime"
    tr = Transcriber(cfg, progress=lambda m: print("  " + m, flush=True))
    return tr.transcribe, tr.describe()


def _indic_engine():
    import numpy as np
    import soundfile as sf
    import torch
    from huggingface_hub import snapshot_download

    # The Hugging Face version only (the repo's separate NeMo copy is skipped).
    model_dir = snapshot_download(INDIC_REPO, cache_dir=str(DATA_DIR / "models"),
                                  ignore_patterns=["nemo/*", "*.png"])
    sys.path.insert(0, model_dir)  # the model's own code ships inside the download
    try:
        from indic_transcribe import IndicTranscribe
    except ImportError as e:
        raise RuntimeError(f"the model's code needs a package that isn't installed: {e}") from e

    asr = IndicTranscribe.from_pretrained(model_dir)
    tmp = Path(tempfile.mkdtemp(prefix="indic_"))
    wav = tmp / "piece.wav"

    def transcribe(piece, context=""):
        sf.write(wav, np.asarray(piece, dtype=np.float32), SR, subtype="PCM_16")
        out = asr(str(wav), lang="hi", mode="romanized")
        return (out if isinstance(out, str) else str(out)).strip()

    where = _indic_to_gpu(asr, torch, lambda: transcribe(np.zeros(SR, np.float32)))
    return transcribe, f"Indic-Transcribe-Flex · {where} (torch {torch.__version__})"


def _indic_to_gpu(asr, torch, trial):
    """Put the model on the GPU, in half precision if that works (its 4.9 GB of full-precision
    weights leave little room on a 6 GB card). Returns where it runs."""
    modules = [m for m in vars(asr).values() if isinstance(m, torch.nn.Module)]
    if isinstance(asr, torch.nn.Module):
        modules.insert(0, asr)
    if not torch.cuda.is_available():
        return "CPU (no GPU found by PyTorch)"
    if not modules:
        return "device chosen by the model's own code"
    for dtype, label in ((torch.float16, "CUDA float16"), (torch.float32, "CUDA float32")):
        try:
            for m in modules:
                m.to("cuda", dtype=dtype)
            trial()
            return label
        except Exception as e:
            print(f"  {label} didn't work ({type(e).__name__}: {str(e)[:120]})", flush=True)
            for m in modules:
                m.to("cpu", dtype=torch.float32)
            torch.cuda.empty_cache()
    return "CPU (the GPU attempts failed)"


# ---- the comparison --------------------------------------------------------------------

def newest_lecture():
    root = Path(load_config()["sessions_dir"])
    found = sorted(root.glob("*/audio_system.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
    return found[0] if found else None


def cut_into_sentences(path, minutes):
    import numpy as np

    from transcript_overlay.segmenter import Segmenter
    from transcript_overlay.transcribe_file import load_audio

    audio = load_audio(path)
    if minutes:
        audio = audio[: int(minutes * 60 * SR)]
    utterances = []
    seg = Segmenter("system", load_config()["segmenter"], utterances.append)
    step = SR // 2
    for i in range(0, len(audio), step):
        seg.feed(audio[i:i + step], i / SR)
    seg.flush()
    lengths = np.array([len(u.audio) for u in utterances], dtype=np.int64)
    ends = np.cumsum(lengths)
    bounds = np.stack([ends - lengths, ends], axis=1) if len(lengths) else np.zeros((0, 2), np.int64)
    joined = np.concatenate([u.audio for u in utterances]) if utterances else np.zeros(0, np.float32)
    times = [(u.start, u.end) for u in utterances]
    return joined, bounds, times, len(audio) / SR


def ask_hf_login():
    """Indic-Transcribe-Flex is gated: it needs a free Hugging Face account and token."""
    from huggingface_hub import get_token, login

    if get_token():
        return True
    print()
    print("Indic-Transcribe-Flex needs a free Hugging Face login (one time):")
    print(f"  1. Open {INDIC_URL} , sign in, and click to agree to the license.")
    print("  2. Open https://huggingface.co/settings/tokens and create a 'Read' token.")
    print("  3. Paste the token here and press Enter (or just press Enter to skip this model).")
    token = input("Token: ").strip()
    if not token:
        return False
    login(token=token)
    return True


def write_report(out_dir, lecture, minutes, seconds, times, results):
    span = f"First {minutes:g} minutes" if minutes else "Whole recording"
    lines = [f"# Model comparison: {lecture}", "",
             f"{span} ({fmt(seconds)}), {len(times)} sentences. Every model transcribed the same sentences.", "",
             "| Model | Ran on | Time taken | Speed |", "| --- | --- | --- | --- |"]
    for r in results:
        if r.get("error"):
            lines.append(f"| {ENGINES[r['engine']]} | — | failed | {r['error'][:150]} |")
        else:
            speed = seconds / max(r["seconds"], 1e-6)
            lines.append(f"| {ENGINES[r['engine']]} | {r.get('model', '')} | {r['seconds']:.0f}s | "
                         f"{speed:.1f}x faster than real time |")
    lines += ["", "Check names, numbers (articles, sections, years) and Hindi quotes against what you "
              "hear in the recording; the timestamps point to each sentence.", ""]
    for i, (start, end) in enumerate(times):
        lines.append(f"### [{fmt(start)} – {fmt(end)}]")
        for r in results:
            if r.get("error"):
                continue
            text = r["texts"][i] if i < len(r["texts"]) else ""
            lines.append(f"- **{ENGINES[r['engine']]}:** {text or '*(nothing)*'}")
        lines.append("")
    (out_dir / "side_by_side.md").write_text("\n".join(lines), encoding="utf-8")
    for r in results:
        if not r.get("error"):
            body = "\n".join(f"[{fmt(s)}] {t}" for (s, _), t in zip(times, r["texts"]) if t)
            (out_dir / f"{r['engine']}.txt").write_text(body + "\n", encoding="utf-8")
    return out_dir / "side_by_side.md"


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Compare speech models on one lecture.")
    p.add_argument("audio", nargs="?", help="a lecture's audio_system.wav (default: the newest recording)")
    p.add_argument("minutes", nargs="?", type=float, default=10, help="minutes to compare (0 = all; default 10)")
    p.add_argument("--engines", default="prime,apex,indic")
    p.add_argument("--convert-apex", action="store_true", help="only convert Apex (compare.bat runs this)")
    p.add_argument("--engine", help=argparse.SUPPRESS)
    p.add_argument("--pieces", help=argparse.SUPPRESS)
    p.add_argument("--out", help=argparse.SUPPRESS)
    args = p.parse_args(argv)

    if args.convert_apex:
        return convert_apex()
    if args.engine:  # child process
        return run_engine(args.engine, args.pieces, args.out)

    import numpy as np

    audio_path = Path(args.audio) if args.audio else newest_lecture()
    if not audio_path or not audio_path.is_file():
        print("No lecture found. Record one with the app first, or give the path to an audio_system.wav.")
        return 1
    lecture = audio_path.parent.name if audio_path.name == "audio_system.wav" else audio_path.stem
    out_dir = REPO / "compare_results" / lecture
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Lecture: {audio_path}")
    joined, bounds, times, seconds = cut_into_sentences(audio_path, args.minutes)
    print(f"{fmt(seconds)} of audio, {len(times)} sentences")
    if not times:
        print("No speech found in that part of the recording.")
        return 1
    pieces = out_dir / "pieces.npz"
    np.savez(pieces, audio=joined, bounds=bounds)

    results = []
    for name in [e.strip() for e in args.engines.split(",") if e.strip() in ENGINES]:
        print(f"\n=== {ENGINES[name]} ===", flush=True)
        if name == "indic" and not ask_hf_login():
            results.append({"engine": name, "error": "skipped (no Hugging Face login)"})
            continue
        out = out_dir / f"{name}.json"
        out.unlink(missing_ok=True)
        subprocess.run([sys.executable, str(Path(__file__).resolve()), "--engine", name,
                        "--pieces", str(pieces), "--out", str(out)])
        if out.is_file():
            results.append(json.loads(out.read_text(encoding="utf-8")))
            out.unlink()
        else:
            results.append({"engine": name, "error": "crashed (see the messages above)"})
    pieces.unlink(missing_ok=True)

    report = write_report(out_dir, lecture, args.minutes, seconds, times, results)
    print(f"\nDone. Open this file to compare the models sentence by sentence:\n  {report}")
    for r in results:
        if r.get("error"):
            print(f"  {ENGINES[r['engine']]}: {r['error'][:200]}")
        else:
            print(f"  {ENGINES[r['engine']]}: {seconds / max(r['seconds'], 1e-6):.1f}x faster than real time")
    return 0


if __name__ == "__main__":
    sys.exit(main())

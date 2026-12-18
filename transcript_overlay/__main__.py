"""Entry point.

    python -m transcript_overlay                  start the overlay
    python -m transcript_overlay --list-devices   list speakers/headphones and microphones
    python -m transcript_overlay --check-gpu      load the model and check the GPU works
    python -m transcript_overlay --export DIR     rebuild a session's txt/md/srt
"""
import argparse
import sys
import time

from .dll_setup import setup_dll_paths


def _utf8_console():
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def check_gpu(cfg):
    import ctranslate2
    import numpy as np

    from .dll_setup import missing_cuda_dlls, nvidia_dirs
    from .transcriber import Transcriber

    print(f"ctranslate2 {ctranslate2.__version__}")
    print(f"CUDA devices visible: {ctranslate2.get_cuda_device_count()}")
    missing = missing_cuda_dlls()
    print("CUDA libraries: " + ("all found" if not missing else "missing " + ", ".join(missing)))
    for d in nvidia_dirs():
        print(f"  from {d}")

    t0 = time.time()
    tr = Transcriber(cfg, progress=print)
    print(f"Loaded {tr.describe()} in {time.time() - t0:.1f}s")
    if tr.warning:
        print("WARNING: " + tr.warning)

    # Run the full model on 10 s of quiet noise (no VAD) to exercise the GPU kernels.
    audio = (np.random.default_rng(0).standard_normal(16000 * 10) * 0.02).astype(np.float32)
    t0 = time.time()
    segments, _ = tr.model.transcribe(audio, language=cfg.get("language") or None, beam_size=5,
                                      without_timestamps=True, condition_on_previous_text=False)
    list(segments)
    dt = time.time() - t0
    print(f"Test inference on 10 s of audio took {dt:.2f}s ({10 / max(dt, 1e-6):.1f}x faster than real time)")
    ok = tr.device == "cuda"
    print("GPU check: OK" if ok else "GPU check: NOT using the GPU")
    return 0 if ok else 1


def main(argv=None):
    setup_dll_paths()
    _utf8_console()
    parser = argparse.ArgumentParser(prog="python -m transcript_overlay",
                                     description="Always-on-top lecture transcript recorder.")
    parser.add_argument("--config", help="path to a config.json (default: config.json next to the app)")
    parser.add_argument("--list-devices", action="store_true", help="list speakers/headphones and microphones")
    parser.add_argument("--check-gpu", action="store_true", help="load the model and check the GPU works")
    parser.add_argument("--export", metavar="SESSION_DIR", help="rebuild transcript.txt/.md/.srt from transcript.jsonl")
    args = parser.parse_args(argv)

    if args.list_devices:
        from .audio import list_devices
        list_devices()
        return 0
    if args.export:
        from .session import export_session
        print(f"Exported {export_session(args.export)}")
        return 0

    from .config import load_config, setup_logging
    cfg = load_config(args.config)
    setup_logging(cfg)
    if args.check_gpu:
        return check_gpu(cfg)

    from .overlay import OverlayApp
    OverlayApp(cfg).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())

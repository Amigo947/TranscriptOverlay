"""Entry point (the installed app's "Transcript Overlay.exe" and
"transcript-overlay-cli.exe" take the same options).

    python -m transcript_overlay                  start the overlay
    python -m transcript_overlay --list-devices   list speakers/headphones and microphones
    python -m transcript_overlay --check-gpu      load the model and check the GPU works
    python -m transcript_overlay --export DIR     rebuild a session's txt/md/srt
    python -m transcript_overlay --transcribe FILE [options]   transcribe a recording
    python -m transcript_overlay --paths          show where settings, models and transcripts are
"""
import argparse
import os
import sys
import time

from .dll_setup import setup_dll_paths


def _utf8_console():
    # A windowed app (pythonw, or the installed exe) has no console: give libraries that
    # print progress somewhere harmless to write.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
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


def _run_cli(func, arg):
    """Run a command-line action; a model that can't be loaded is a message, not a traceback."""
    try:
        return func(arg)
    except RuntimeError as e:
        print(f"ERROR: {e}")
        return 1


def main(argv=None):
    setup_dll_paths()
    _utf8_console()
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] == "--transcribe":
        from .transcribe_file import main as transcribe_main
        return _run_cli(transcribe_main, argv[1:])

    from . import __version__
    parser = argparse.ArgumentParser(prog="transcript-overlay-cli",
                                     description="Always-on-top lecture transcript recorder.")
    parser.add_argument("--version", action="version", version=f"Transcript Overlay {__version__}")
    parser.add_argument("--config", help="path to a config.json (default: the app's own config.json)")
    parser.add_argument("--list-devices", action="store_true", help="list speakers/headphones and microphones")
    parser.add_argument("--check-gpu", action="store_true", help="load the model and check the GPU works")
    parser.add_argument("--export", metavar="SESSION_DIR", help="rebuild transcript.txt/.md/.srt from transcript.jsonl")
    parser.add_argument("--paths", action="store_true", help="show where settings, models and transcripts are")
    parser.add_argument("--transcribe", metavar="FILE",
                        help="transcribe an audio/video file (more options: --transcribe FILE --help)")
    args = parser.parse_args(argv)

    if args.list_devices:
        from .audio import list_devices
        list_devices()
        return 0
    if args.export:
        from .session import export_session
        print(f"Exported {export_session(args.export)}")
        return 0

    from .config import CONFIG_PATH, load_config, setup_logging
    cfg = load_config(args.config)
    if args.paths:
        print(f"Settings:    {args.config or CONFIG_PATH}")
        print(f"Models:      {cfg['models_dir']}")
        print(f"Transcripts: {cfg['sessions_dir']}")
        print(f"Logs:        {cfg['logs_dir']}")
        return 0
    setup_logging(cfg)
    if args.check_gpu:
        return _run_cli(check_gpu, cfg)

    from .winutil import SingleInstance
    instance = SingleInstance()
    if not instance.first:
        instance.notify_running()  # the running copy shows its window
        return 0

    from .overlay import OverlayApp
    app = OverlayApp(cfg)
    instance.listen(lambda: app.events.put(("show", None)))
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())

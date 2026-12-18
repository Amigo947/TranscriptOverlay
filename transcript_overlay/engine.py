"""Recording engine: capture -> segmenter -> transcriber -> session, off the UI thread.

Events go to the UI through emit((kind, payload)):
  model_loading/model_ready/model_error/warning, recording, paused, resumed,
  pending (queue size), line (dict), info, error, finishing, stopped (folder).
"""
import logging
import queue
import threading
import time

import numpy as np

from .segmenter import Segmenter
from .session import Session

log = logging.getLogger(__name__)

WATCH_INTERVAL_S = 2.0
MIN_RESTART_GAP_S = 3.0


class Recorder:
    def __init__(self, cfg, emit):
        self.cfg = cfg
        self._emit = emit
        self.transcriber = None
        self.model_error = None
        self._model_ready = threading.Event()
        self._capture_lock = threading.RLock()
        self.recording = False
        self.paused = False
        self.session = None
        self._kinds = []
        self._sources = {}
        self._last_pos = {}
        self._failed = set()
        self._segmenters = {}
        self._pa = None
        self._queue = queue.Queue()
        self._worker = None
        self._watcher = None
        self._watcher_stop = threading.Event()
        self._context = {}
        self._t0 = 0.0

    def emit(self, kind, payload=None):
        try:
            self._emit((kind, payload))
        except Exception:
            log.exception("UI callback failed")

    def clock(self):
        return time.monotonic() - self._t0

    # ---- model -------------------------------------------------------------

    def load_model_async(self):
        threading.Thread(target=self._load_model, name="model-loader", daemon=True).start()

    def _load_model(self):
        from .transcriber import Transcriber

        try:
            transcriber = Transcriber(self.cfg, progress=lambda message: self.emit("model_loading", message))
        except Exception as e:
            log.exception("Model failed to load")
            self.model_error = str(e)
            self.emit("model_error", str(e))
        else:
            self.transcriber = transcriber
            self.emit("model_ready", transcriber.describe())
            if transcriber.warning:
                self.emit("warning", transcriber.warning)
        finally:
            self._model_ready.set()

    # ---- recording ---------------------------------------------------------

    def start(self, kinds):
        """Start recording the given sources ("system", "mic"). Raises if capture fails."""
        from .audio import open_pyaudio

        if self.recording:
            return
        cfg = self.cfg
        self._kinds = list(kinds)
        self._t0 = time.monotonic()
        self.paused = False
        self._context = {}
        # Each source's timeline starts at session time 0, so the time PortAudio takes
        # to open is padded with silence and the saved audio lines up with timestamps.
        self._last_pos = {k: 0.0 for k in self._kinds}
        self._failed = set()
        self._queue = queue.Queue()
        self.session = Session(cfg["sessions_dir"], self._kinds, cfg["labels"], save_audio=cfg["save_audio"],
                               meta={"model": cfg["model"]})
        self._segmenters = {k: Segmenter(k, cfg["segmenter"], self._on_utterance) for k in self._kinds}
        with self._capture_lock:
            self._pa = open_pyaudio()
            try:
                for kind in self._kinds:
                    self._open_source(kind)
            except Exception:
                self._close_sources()
                self.session.discard()
                self.session = None
                raise
        self.recording = True
        self._worker = threading.Thread(target=self._work, name="transcriber", daemon=True)
        self._worker.start()
        self._watcher_stop.clear()
        self._watcher = threading.Thread(target=self._watch, name="device-watch", daemon=True)
        self._watcher.start()
        self.emit("recording", str(self.session.dir))

    def pause(self):
        if not self.recording or self.paused:
            return
        self.paused = True
        for seg in self._segmenters.values():
            seg.flush()
        self.emit("paused")

    def resume(self):
        if not self.recording or not self.paused:
            return
        self.paused = False
        self.emit("resumed")

    def stop(self):
        """Stop capturing, finish transcribing what is queued, then export. Returns at once."""
        if not self.recording:
            return
        self.recording = False
        self._watcher_stop.set()
        threading.Thread(target=self._finish, name="finisher", daemon=True).start()

    def _finish(self):
        try:
            if self._watcher:
                self._watcher.join(timeout=5)
            with self._capture_lock:
                self._close_sources()
            for seg in self._segmenters.values():
                seg.flush()
            self.emit("finishing", self._queue.qsize())
            self._queue.put(None)
            if self._worker:
                self._worker.join()
            path = self.session.close()
            self.emit("stopped", str(path))
        except Exception as e:
            log.exception("Finishing the session failed")
            self.emit("error", f"Saving failed: {e}")
            self.emit("stopped", str(self.session.dir) if self.session else "")

    # ---- capture -----------------------------------------------------------

    def _open_source(self, kind):
        from .audio import AudioSource

        src = AudioSource(self._pa, kind, self.cfg.get(f"{kind}_device"), self._on_chunk, self.clock,
                          resume_at=self._last_pos.get(kind))
        src.start()
        self._sources[kind] = src
        self.emit("info", f"{self.cfg['labels'].get(kind, kind)}: capturing {src.device_name}")

    def _close_sources(self):
        for kind, src in self._sources.items():
            src.stop()
            self._last_pos[kind] = src.position()
        self._sources = {}
        if self._pa is not None:
            try:
                self._pa.terminate()
            except Exception:
                log.exception("PortAudio terminate failed")
            self._pa = None

    def _restart_capture(self, reason):
        from .audio import open_pyaudio

        with self._capture_lock:
            if not self.recording:
                return
            log.info("Restarting capture: %s", reason)
            # PortAudio only sees new devices after a full re-initialisation.
            self._close_sources()
            self._pa = open_pyaudio()
            for kind in self._kinds:
                label = self.cfg["labels"].get(kind, kind)
                try:
                    self._open_source(kind)
                except Exception as e:
                    log.warning("Could not open %s: %s", kind, e)
                    if kind not in self._failed:
                        self._failed.add(kind)
                        self.emit("error", f"{label}: {e}. Retrying every few seconds…")
                else:
                    self._failed.discard(kind)

    def _watch(self):
        """Follow the Windows default playback device and reopen capture that died."""
        from .devicewatch import default_playback_device_id

        follow = "system" in self._kinds and not self.cfg.get("system_device")
        last_id = default_playback_device_id() if follow else None
        last_restart = 0.0
        while not self._watcher_stop.wait(WATCH_INTERVAL_S):
            reason = None
            if follow:
                current = default_playback_device_id()
                if current and current != last_id:
                    reason = "the playback device changed"
                last_id = current or last_id
            with self._capture_lock:
                if not self.recording:
                    break
                broken = [k for k in self._kinds if k not in self._sources or not self._sources[k].is_active()]
            if not reason and broken:
                reason = "capture stopped for " + ", ".join(broken)
            if reason and time.monotonic() - last_restart >= MIN_RESTART_GAP_S:
                last_restart = time.monotonic()
                try:
                    self._restart_capture(reason)
                except Exception:
                    log.exception("Restarting capture failed")

    def _on_chunk(self, kind, samples, t):
        session = self.session
        if session is None:
            return
        if self.paused:
            # Keep the saved audio in step with the timestamps.
            session.write_audio(kind, np.zeros_like(samples))
            return
        session.write_audio(kind, samples)
        seg = self._segmenters.get(kind)
        if seg is not None:
            seg.feed(samples, t)

    # ---- transcription -----------------------------------------------------

    def _on_utterance(self, utt):
        self._queue.put(utt)
        self.emit("pending", self._queue.qsize())

    def _work(self):
        while True:
            utt = self._queue.get()
            if utt is None:
                break
            self._model_ready.wait()
            transcriber = self.transcriber
            text = ""
            if transcriber is not None:
                try:
                    text = transcriber.transcribe(utt.audio, self._context.get(utt.source, ""))
                except Exception as e:
                    log.exception("Transcription failed")
                    self.emit("error", f"Transcription failed: {e}")
            self.emit("pending", self._queue.qsize())
            if not text:
                continue
            self._context[utt.source] = text
            line = {
                "source": utt.source,
                "label": self.cfg["labels"].get(utt.source, utt.source),
                "start": round(utt.start, 2),
                "end": round(utt.end, 2),
                "text": text,
            }
            self.session.add_line(line)
            self.emit("line", line)

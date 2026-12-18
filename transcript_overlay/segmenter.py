"""Cut a continuous audio stream into utterances at natural pauses.

Whisper is most accurate on whole sentences with some context, so short pauses do not
end an utterance until it is at least min_chunk_s long. Long stretches without a pause
are cut at the quietest recent point before reaching max_utterance_s.
"""
import math
import threading
from collections import deque
from dataclasses import dataclass

import numpy as np

SR = 16000


@dataclass
class Utterance:
    source: str
    audio: np.ndarray
    start: float
    end: float


class Segmenter:
    def __init__(self, source, cfg, on_utterance, sr=SR):
        self.source = source
        self.cfg = cfg
        self.on_utterance = on_utterance
        self.sr = sr
        self.frame_ms = int(cfg["frame_ms"])
        self.frame_len = sr * self.frame_ms // 1000
        self._lock = threading.Lock()
        self._pending = np.zeros(0, dtype=np.float32)
        self._pending_t = 0.0
        self._noise_db = -70.0
        # Holds the frames that confirm speech plus preroll_ms of audio before them.
        self._preroll = deque(maxlen=max(1, (int(cfg["preroll_ms"]) + int(cfg["min_speech_ms"])) // self.frame_ms))
        self._frames = []          # (samples, start_time, is_speech)
        self._in_speech = False
        self._run = 0
        self._silence_ms = 0

    def feed(self, chunk, t):
        """Add contiguous audio that starts at session time t."""
        with self._lock:
            if self._pending.size == 0:
                self._pending_t = t
            self._pending = np.concatenate([self._pending, chunk])
            fl = self.frame_len
            n = self._pending.size // fl
            for k in range(n):
                self._process(self._pending[k * fl:(k + 1) * fl], self._pending_t + k * fl / self.sr)
            self._pending_t += n * fl / self.sr
            self._pending = self._pending[n * fl:].copy()

    def flush(self):
        """End the current utterance (if any) and drop partial frames."""
        with self._lock:
            if self._in_speech:
                self._close()
            self._pending = np.zeros(0, dtype=np.float32)
            self._preroll.clear()
            self._run = 0

    def _process(self, frame, t):
        cfg = self.cfg
        rms = math.sqrt(float(np.mean(frame * frame)))
        db = 20.0 * math.log10(rms + 1e-10)
        threshold = max(cfg["threshold_db"], self._noise_db + cfg["noise_margin_db"])
        speech = db > threshold

        # Noise floor: follow quiet frames quickly, louder non-speech slowly.
        if db < self._noise_db:
            self._noise_db += (db - self._noise_db) * 0.2
        elif not speech:
            self._noise_db += (db - self._noise_db) * 0.01
        self._noise_db = max(self._noise_db, -90.0)

        item = (frame, t, speech)
        if not self._in_speech:
            self._preroll.append(item)
            self._run = self._run + 1 if speech else 0
            if self._run * self.frame_ms >= cfg["min_speech_ms"]:
                self._frames = list(self._preroll)
                self._preroll.clear()
                self._in_speech = True
                self._silence_ms = 0
            return

        self._frames.append(item)
        self._silence_ms = 0 if speech else self._silence_ms + self.frame_ms
        duration = len(self._frames) * self.frame_ms / 1000.0
        if self._silence_ms >= cfg["long_silence_ms"] or (
            self._silence_ms >= cfg["end_silence_ms"] and duration >= cfg["min_chunk_s"]
        ):
            self._close()
        elif duration >= cfg["max_utterance_s"]:
            self._force_cut()

    def _close(self):
        frames = self._frames
        keep = int(self.cfg["trailing_ms"]) // self.frame_ms
        drop = max(0, self._silence_ms // self.frame_ms - keep)
        tail = []
        if drop:
            tail = frames[-drop:]
            frames = frames[:-drop]
        self._emit(frames)
        self._frames = []
        self._in_speech = False
        self._run = 0
        self._silence_ms = 0
        self._preroll.clear()
        self._preroll.extend(tail[-self._preroll.maxlen:])

    def _force_cut(self):
        frames = self._frames
        window = int(self.cfg["cut_search_s"] * 1000) // self.frame_ms
        lo = max(1, len(frames) - window)
        energies = [float(np.mean(f[0] * f[0])) for f in frames[lo:]]
        cut = lo + int(np.argmin(energies)) + 1
        head, rest = frames[:cut], frames[cut:]
        self._emit(head)
        self._frames = rest
        silence = 0
        for f in reversed(rest):
            if f[2]:
                break
            silence += self.frame_ms
        self._silence_ms = silence
        if not rest:
            self._in_speech = False
            self._run = 0

    def _emit(self, frames):
        if not frames:
            return
        voiced_ms = sum(self.frame_ms for f in frames if f[2])
        if voiced_ms < self.cfg["min_voiced_ms"]:
            return
        audio = np.concatenate([f[0] for f in frames])
        start = frames[0][1]
        end = frames[-1][1] + self.frame_ms / 1000.0
        self.on_utterance(Utterance(self.source, audio, start, end))

"""Audio capture: system audio (WASAPI loopback) and microphone, delivered as 16 kHz mono.

Each source stamps its chunks on a shared session clock. WASAPI loopback sends nothing
while no app is playing sound, so gaps are filled with silence to keep the stream
continuous and the timestamps in step with the wall clock.
"""
import logging
import queue
import threading

import numpy as np
import pyaudiowpatch as pyaudio
import soxr

log = logging.getLogger(__name__)

TARGET_SR = 16000
GAP_FILL_S = 0.3   # fill with silence once the stream is this far behind the clock
GAP_KEEP_S = 0.1   # ...leaving this much slack for audio still in flight


def open_pyaudio():
    return pyaudio.PyAudio()


class AudioSource:
    def __init__(self, pa, kind, query, on_chunk, clock, resume_at=None):
        self.kind = kind            # "system" or "mic"
        self.query = query          # part of a device name, or None for the default
        self.device_name = None
        self._pa = pa
        self._on_chunk = on_chunk   # on_chunk(kind, samples_float32_16k, start_time)
        self._clock = clock
        # When capture moves to another device, the new source continues the old
        # timeline; the switch-over gap is filled with silence.
        self._resume_at = resume_at
        self._samples = 0
        self._t_start = 0.0
        self._stream = None
        self._thread = None
        self._running = False
        self._q = queue.Queue()

    def _find_device(self):
        pa = self._pa
        query = (self.query or "").lower()
        if self.kind == "system":
            if not query:
                try:
                    return pa.get_default_wasapi_loopback()
                except Exception as e:
                    raise RuntimeError("No default speaker or headphone device found") from e
            for d in pa.get_loopback_device_info_generator():
                if query in d["name"].lower():
                    return d
            raise RuntimeError(f"No system-audio device matches '{self.query}'. Run with --list-devices.")

        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        if not query:
            index = wasapi.get("defaultInputDevice", -1)
            if index is None or index < 0:
                raise RuntimeError("No microphone found")
            return pa.get_device_info_by_index(index)
        for i in range(pa.get_device_count()):
            d = pa.get_device_info_by_index(i)
            if (
                d["hostApi"] == wasapi["index"]
                and d["maxInputChannels"] > 0
                and not d.get("isLoopbackDevice")
                and query in d["name"].lower()
            ):
                return d
        raise RuntimeError(f"No microphone matches '{self.query}'. Run with --list-devices.")

    def start(self):
        info = self._find_device()
        self.device_name = info["name"]
        self._rate = int(info["defaultSampleRate"])
        self._channels = max(1, int(info["maxInputChannels"]))
        self._resampler = (
            soxr.ResampleStream(self._rate, TARGET_SR, 1, dtype="float32", quality="HQ")
            if self._rate != TARGET_SR
            else None
        )
        self._running = True
        self._stream = self._pa.open(
            format=pyaudio.paFloat32,
            channels=self._channels,
            rate=self._rate,
            input=True,
            input_device_index=info["index"],
            frames_per_buffer=max(256, self._rate // 50),
            stream_callback=self._callback,
        )
        self._t_start = self._resume_at if self._resume_at is not None else self._clock()
        self._samples = 0
        self._thread = threading.Thread(target=self._pump, name=f"audio-{self.kind}", daemon=True)
        self._thread.start()
        log.info("Capturing %s from %s (%d Hz, %d ch)", self.kind, self.device_name, self._rate, self._channels)

    def _callback(self, in_data, frame_count, time_info, status):
        self._q.put(in_data)
        return (None, pyaudio.paContinue)

    def _pump(self):
        while self._running:
            try:
                data = self._q.get(timeout=0.05)
            except queue.Empty:
                data = None
            if data:
                x = np.frombuffer(data, dtype=np.float32)
                if self._channels > 1:
                    x = x.reshape(-1, self._channels).mean(axis=1)
                y = self._resampler.resample_chunk(x) if self._resampler else x
                if y.size:
                    self._deliver(np.asarray(y, dtype=np.float32))
            behind = (self._clock() - self._t_start) - self._samples / TARGET_SR
            if behind > GAP_FILL_S:
                self._deliver(np.zeros(int((behind - GAP_KEEP_S) * TARGET_SR), dtype=np.float32))

    def _deliver(self, samples):
        t = self._t_start + self._samples / TARGET_SR
        self._samples += len(samples)
        try:
            self._on_chunk(self.kind, samples, t)
        except Exception:
            log.exception("Audio consumer failed")

    def position(self):
        """Session time up to which this source has delivered audio."""
        return self._t_start + self._samples / TARGET_SR

    def is_active(self):
        try:
            return self._stream is not None and self._stream.is_active()
        except Exception:
            return False

    def stop(self):
        if self._stream is not None:
            try:
                self._stream.stop_stream()
                self._stream.close()
            except Exception:
                log.exception("Closing the %s stream failed", self.kind)
            self._stream = None
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None


def list_devices():
    pa = pyaudio.PyAudio()
    try:
        try:
            default_loopback = pa.get_default_wasapi_loopback()["index"]
        except Exception:
            default_loopback = None
        print("System audio devices (use part of a name as system_device in config.json):")
        for d in pa.get_loopback_device_info_generator():
            mark = "*" if d["index"] == default_loopback else " "
            print(f"  {mark} {d['name']}  ({int(d['defaultSampleRate'])} Hz, {d['maxInputChannels']} ch)")

        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        default_mic = wasapi.get("defaultInputDevice")
        print("\nMicrophones (use part of a name as mic_device in config.json):")
        for i in range(pa.get_device_count()):
            d = pa.get_device_info_by_index(i)
            if d["hostApi"] == wasapi["index"] and d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice"):
                mark = "*" if d["index"] == default_mic else " "
                print(f"  {mark} {d['name']}  ({int(d['defaultSampleRate'])} Hz, {d['maxInputChannels']} ch)")
        print("\n* = Windows default")
    finally:
        pa.terminate()

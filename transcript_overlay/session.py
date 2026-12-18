"""Session folder: live transcript, saved audio, and exports (txt, md, srt).

Everything is written as it happens, so a crash loses at most the line being
transcribed. transcript.jsonl is the source of truth; the other files are rebuilt
from it when the session ends (or with `python -m transcript_overlay --export DIR`).
"""
import json
import shutil
import threading
import time
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

SR = 16000
_FLUSH_SAMPLES = SR // 2


def fmt_time(seconds, srt=False):
    ms = max(0, int(round(seconds * 1000)))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}" if srt else f"{h:02d}:{m:02d}:{s:02d}"


def format_line(line, with_label):
    label = f"{line['label']}: " if with_label else ""
    return f"[{fmt_time(line['start'])}] {label}{line['text']}"


class Session:
    def __init__(self, root, sources, labels, save_audio=True, meta=None):
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        path = root / stamp
        n = 2
        while path.exists():
            path = root / f"{stamp}_{n}"
            n += 1
        path.mkdir()
        self.dir = path
        self.sources = list(sources)
        self.multi = len(self.sources) > 1

        info = {
            "started": datetime.now().isoformat(timespec="seconds"),
            "sources": self.sources,
            "labels": {s: labels.get(s, s) for s in self.sources},
        }
        info.update(meta or {})
        (path / "session.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")

        self._lock = threading.Lock()
        self._jsonl = open(path / "transcript.jsonl", "a", encoding="utf-8")
        self._live = open(path / "transcript.txt", "a", encoding="utf-8")
        self._wavs = {}
        if save_audio:
            for s in self.sources:
                w = wave.open(str(path / f"audio_{s}.wav"), "wb")
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(SR)
                self._wavs[s] = {"file": w, "buf": [], "count": 0, "lock": threading.Lock(), "closed": False}
        self.lines = []
        self._closed = False

    def write_audio(self, source, samples):
        entry = self._wavs.get(source)
        if entry is None:
            return
        pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
        with entry["lock"]:
            if entry["closed"]:
                return
            entry["buf"].append(pcm)
            entry["count"] += len(pcm)
            if entry["count"] >= _FLUSH_SAMPLES:
                self._flush_audio(entry)

    @staticmethod
    def _flush_audio(entry):
        if entry["buf"]:
            # wave patches the header on every write, so the file stays playable.
            entry["file"].writeframes(np.concatenate(entry["buf"]).tobytes())
            entry["buf"].clear()
            entry["count"] = 0

    def add_line(self, line):
        with self._lock:
            if self._closed:
                return
            self._jsonl.write(json.dumps(line, ensure_ascii=False) + "\n")
            self._jsonl.flush()
            self._live.write(format_line(line, self.multi) + "\n")
            self._live.flush()
            self.lines.append(line)

    def close(self):
        with self._lock:
            if self._closed:
                return self.dir
            self._closed = True
            for entry in self._wavs.values():
                with entry["lock"]:
                    self._flush_audio(entry)
                    entry["file"].close()
                    entry["closed"] = True
            self._jsonl.close()
            self._live.close()
        export_session(self.dir)
        return self.dir

    def discard(self):
        self.close()
        shutil.rmtree(self.dir, ignore_errors=True)


def delete_old_audio(sessions_dir, days):
    """Delete saved lecture audio older than `days` days; transcripts are kept.

    Only touches audio_*.wav files inside session folders (ones with a session.json).
    Returns (files deleted, bytes freed).
    """
    root = Path(sessions_dir)
    if not days or days <= 0 or not root.is_dir():
        return 0, 0
    cutoff = time.time() - float(days) * 86400
    count = freed = 0
    for folder in root.iterdir():
        if not (folder.is_dir() and (folder / "session.json").is_file()):
            continue
        for f in folder.glob("audio_*.wav"):
            try:
                st = f.stat()
                if st.st_mtime < cutoff:
                    f.unlink()
                    count += 1
                    freed += st.st_size
            except OSError:
                continue
    return count, freed


def load_lines(session_dir):
    lines = []
    path = Path(session_dir) / "transcript.jsonl"
    if path.exists():
        for raw in path.read_text(encoding="utf-8").splitlines():
            raw = raw.strip()
            if not raw:
                continue
            try:
                lines.append(json.loads(raw))
            except json.JSONDecodeError:
                continue
    lines.sort(key=lambda l: l.get("start", 0.0))
    return lines


def export_session(session_dir):
    d = Path(session_dir)
    lines = load_lines(d)
    info = {}
    if (d / "session.json").exists():
        info = json.loads((d / "session.json").read_text(encoding="utf-8"))
    multi = len(info.get("sources", [])) > 1 or len({l.get("source") for l in lines}) > 1

    (d / "transcript.txt").write_text("".join(format_line(l, multi) + "\n" for l in lines), encoding="utf-8")

    md = [f"# Transcript – {info.get('started', d.name)}", ""]
    if info.get("source_file"):
        md += [f"Source: `{info['source_file']}`", ""]
    for l in lines:
        label = f"**{l['label']}:** " if multi else ""
        md += [f"`{fmt_time(l['start'])}` {label}{l['text']}", ""]
    (d / "transcript.md").write_text("\n".join(md), encoding="utf-8")

    srt = []
    for i, l in enumerate(lines, 1):
        label = f"{l['label']}: " if multi else ""
        srt += [str(i), f"{fmt_time(l['start'], True)} --> {fmt_time(l['end'], True)}", label + l["text"], ""]
    (d / "transcript.srt").write_text("\n".join(srt), encoding="utf-8")
    return d

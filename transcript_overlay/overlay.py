"""The always-on-top overlay window (Tkinter)."""
import logging
import os
import queue
import threading
import time
import tkinter as tk

from . import winutil
from .engine import Recorder
from .session import delete_old_audio, fmt_time, format_line

log = logging.getLogger(__name__)

BG = "#15171c"
BAR = "#1f2229"
BTN = "#2a2e37"
BTN_HOVER = "#3a3f4b"
BORDER = "#30343d"
FG = "#e8e8e8"
DIM = "#8b919c"
DISABLED = "#555b66"
RED = "#ef4444"
RED_DARK = "#7f1d1d"
AMBER = "#f59e0b"
GREEN = "#22c55e"
SOURCE_COLORS = {"system": "#93c5fd", "mic": "#86efac"}
SOURCE_NAMES = {"system": "System audio", "mic": "Microphone"}


class OverlayApp:
    def __init__(self, cfg):
        self.cfg = cfg
        self.events = queue.Queue()
        self.recorder = Recorder(cfg, self.events.put)
        self.state = "idle"            # idle | recording | paused | finishing
        self.model_state = "loading"   # loading | ok | failed
        self.model_text = "Loading model…"
        self.pending = 0
        self.session_dir = None
        self.rec_started = None
        self.rec_elapsed = 0.0
        self.multi_source = False
        self.lines = []
        self.click_through = False
        self.visible = True
        self.collapsed = False
        self.closing = False
        self.destroyed = False
        self.flash = None              # (text, color, until)
        self.hwnd = None
        self._enabled = {}

        winutil.enable_dpi_awareness()
        self.root = tk.Tk()
        self.root.title("Transcript")
        self.root.report_callback_exception = self._tk_error
        self._build()
        self.hotkeys = self._start_hotkeys()

    def run(self):
        self.recorder.load_model_async()
        self._cleanup_async()
        self.root.after(150, self._apply_window_styles)
        self.root.after(100, self._poll)
        self.root.mainloop()

    # ---- layout ------------------------------------------------------------

    def _build(self):
        root = self.root
        win = self.cfg["window"]
        self.scale = root.winfo_fpixels("1i") / 96.0
        w, h = int(win["width"] * self.scale), int(win["height"] * self.scale)
        x = root.winfo_screenwidth() - w - int(24 * self.scale)
        y = int(80 * self.scale)
        root.geometry(f"{w}x{h}+{x}+{y}")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", float(win.get("opacity", 0.95)))
        root.configure(bg=BG, highlightthickness=1, highlightbackground=BORDER)

        size = int(win.get("font_size", 11))
        self.font = ("Segoe UI", size)
        self.font_small = ("Segoe UI", max(8, size - 2))
        self.font_bold = ("Segoe UI", size, "bold")

        bar = self.bar = tk.Frame(root, bg=BAR)
        bar.pack(side="top", fill="x")
        self.dot = tk.Label(bar, text="●", fg=DIM, bg=BAR, font=("Segoe UI", size + 1))
        self.dot.pack(side="left", padx=(8, 2), pady=3)
        self.timer = tk.Label(bar, text="00:00:00", fg=DIM, bg=BAR, font=self.font_small)
        self.timer.pack(side="left", padx=(2, 6))
        # Buttons are packed before the status label so they keep their space.
        self.btn_close = self._button(bar, "✕", self._on_close, BAR)
        self.btn_collapse = self._button(bar, "—", self._toggle_collapse, BAR)
        self.btn_folder = self._button(bar, "Folder", self._open_folder, BAR)
        self.btn_pause = self._button(bar, "Pause", self._toggle_pause, BAR)
        self.btn_rec = self._button(bar, "Record", self._toggle_record, BAR)
        self.status = tk.Label(bar, text="", fg=DIM, bg=BAR, font=self.font_small, anchor="w")
        self.status.pack(side="left", fill="x", expand=True)
        for widget in (bar, self.dot, self.timer, self.status):
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)

        self.body = tk.Frame(root, bg=BG)
        self.body.pack(side="top", fill="both", expand=True)
        opts = tk.Frame(self.body, bg=BG)
        opts.pack(side="top", fill="x", padx=8, pady=(4, 0))
        self.src_vars = {}
        for kind in ("system", "mic"):
            var = tk.BooleanVar(value=bool(self.cfg["sources"].get(kind)))
            cb = tk.Checkbutton(opts, text=SOURCE_NAMES[kind], variable=var, bg=BG, fg=DIM, selectcolor=BTN,
                                activebackground=BG, activeforeground=FG, font=self.font_small, bd=0,
                                highlightthickness=0, cursor="hand2")
            cb.pack(side="left", padx=(0, 10))
            self.src_vars[kind] = (var, cb)
        self.btn_copy = self._button(opts, "Copy all", self._copy_all, BG)

        self.text = tk.Text(self.body, bg=BG, fg=FG, font=self.font, wrap="word", bd=0, highlightthickness=0,
                            padx=10, pady=6, cursor="arrow", spacing1=2, spacing3=4, insertwidth=0)
        self.text.pack(fill="both", expand=True)
        self.text.tag_configure("ts", foreground=DIM, font=self.font_small)
        for kind, color in SOURCE_COLORS.items():
            self.text.tag_configure(f"src_{kind}", foreground=color, font=self.font_bold)
        self.text.tag_configure("info", foreground=DIM, font=self.font_small)
        self.text.tag_configure("warn", foreground=AMBER, font=self.font_small)
        self.text.tag_configure("error", foreground=RED, font=self.font_small)
        self.text.configure(state="disabled")

        self.grip = tk.Label(root, text="◢", fg=DIM, bg=BG, cursor="size_nw_se", font=self.font_small)
        self.grip.place(relx=1.0, rely=1.0, anchor="se")
        self.grip.bind("<ButtonPress-1>", self._resize_start)
        self.grip.bind("<B1-Motion>", self._resize_move)

        hk = self.cfg.get("hotkeys") or {}
        tips = [f"{hk[k].title()} {name}" for k, name in
                (("record", "record/stop"), ("pause", "pause"), ("click_through", "click-through"),
                 ("show_hide", "hide/show")) if hk.get(k)]
        if tips:
            self._info("Hotkeys: " + " · ".join(tips))

    def _button(self, parent, text, command, bg):
        b = tk.Label(parent, text=text, bg=bg, fg=FG, font=self.font_small, padx=8, pady=2, cursor="hand2")
        b.bind("<Button-1>", lambda e: command() if self._enabled.get(b, True) else None)
        b.bind("<Enter>", lambda e: b.configure(bg=BTN_HOVER))
        b.bind("<Leave>", lambda e: b.configure(bg=bg))
        b.pack(side="right", padx=(0, 2), pady=2)
        return b

    def _set_button(self, button, text, enabled):
        self._enabled[button] = enabled
        button.configure(text=text, fg=FG if enabled else DISABLED)

    # ---- window behaviour --------------------------------------------------

    def _apply_window_styles(self):
        self.root.update_idletasks()
        self.hwnd = winutil.toplevel_hwnd(self.root.winfo_id())
        win = self.cfg["window"]
        if win.get("hide_from_taskbar", True):
            winutil.hide_from_taskbar(self.hwnd)
        result = winutil.hide_from_capture(self.hwnd, bool(win.get("hide_from_capture", True)))
        log.info("Screen-capture exclusion: %s", result)
        if result == "blacked-out":
            self._info("This Windows version shows the window as a black box in screen capture instead of "
                       "hiding it. Windows 10 (2004) or later hides it completely.", "warn")
        elif result == "failed":
            self._info("Could not hide the window from screen capture.", "error")

    def _start_hotkeys(self):
        self._hotkey_actions = {
            "record": self._toggle_record,
            "pause": self._toggle_pause,
            "click_through": self._toggle_click_through,
            "show_hide": self._toggle_visible,
        }
        bindings = {}
        for name in self._hotkey_actions:
            combo = (self.cfg.get("hotkeys") or {}).get(name)
            if combo:
                bindings[combo] = (lambda n=name: self.events.put(("hotkey", n)))
        listener = winutil.HotkeyListener(bindings)
        listener.start()
        listener.wait_ready()
        if listener.failed:
            self._info("Hotkeys unavailable (used by another app or invalid): " + ", ".join(listener.failed), "warn")
        return listener

    def _drag_start(self, event):
        self._drag = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _drag_move(self, event):
        self.root.geometry(f"+{event.x_root - self._drag[0]}+{event.y_root - self._drag[1]}")

    def _resize_start(self, event):
        self._resize = (event.x_root, event.y_root, self.root.winfo_width(), self.root.winfo_height())

    def _resize_move(self, event):
        x0, y0, w0, h0 = self._resize
        w = max(int(340 * self.scale), w0 + event.x_root - x0)
        h = max(int(140 * self.scale), h0 + event.y_root - y0)
        self.root.geometry(f"{w}x{h}")

    def _toggle_collapse(self):
        if self.collapsed:
            self.body.pack(side="top", fill="both", expand=True)
            self.grip.place(relx=1.0, rely=1.0, anchor="se")
            self.root.geometry(f"{self._full_size[0]}x{self._full_size[1]}")
        else:
            self._full_size = (self.root.winfo_width(), self.root.winfo_height())
            self.body.pack_forget()
            self.grip.place_forget()
            self.root.update_idletasks()
            self.root.geometry(f"{self._full_size[0]}x{self.bar.winfo_reqheight() + 2}")
        self.collapsed = not self.collapsed

    def _toggle_click_through(self):
        if self.hwnd is None:
            return
        self.click_through = not self.click_through
        winutil.set_click_through(self.hwnd, self.click_through)
        combo = (self.cfg.get("hotkeys") or {}).get("click_through", "")
        if self.click_through:
            self._flash(f"Click-through on · {combo.title()} to undo", AMBER, 4)

    def _toggle_visible(self):
        if self.visible:
            self.root.withdraw()
        else:
            self.root.deiconify()
            self.root.attributes("-topmost", True)
        self.visible = not self.visible

    def _bring_back(self):
        """Another launch of the app: show this window instead of opening a second one."""
        if not self.visible:
            self._toggle_visible()
        if self.click_through:
            self._toggle_click_through()
        self.root.attributes("-topmost", True)
        self._flash("Already running", AMBER, 3)

    # ---- actions -----------------------------------------------------------

    def _toggle_record(self):
        if self.state in ("recording", "paused"):
            self.state = "finishing"
            self.rec_elapsed = time.monotonic() - self.rec_started if self.rec_started else self.rec_elapsed
            self.rec_started = None
            self.recorder.stop()
        elif self.state == "idle":
            kinds = [k for k, (var, _) in self.src_vars.items() if var.get()]
            if not kinds:
                self._flash("Tick System audio or Microphone first", AMBER, 3)
                return
            self._clear_text()
            try:
                self.recorder.start(kinds)
            except Exception as e:
                log.exception("Could not start recording")
                self._info(f"Could not start recording: {e}", "error")
                return
            self.multi_source = len(kinds) > 1
            self.lines = []
            self.pending = 0
            self.state = "recording"
            self.rec_started = time.monotonic()
        self._refresh()

    def _toggle_pause(self):
        if self.state == "recording":
            self.recorder.pause()
            self.state = "paused"
        elif self.state == "paused":
            self.recorder.resume()
            self.state = "recording"
        self._refresh()

    def _copy_all(self):
        lines = sorted(self.lines, key=lambda l: l["start"])
        if not lines:
            self._flash("Nothing to copy yet", DIM, 2)
            return
        self.root.clipboard_clear()
        self.root.clipboard_append("\n".join(format_line(l, self.multi_source) for l in lines))
        self._flash(f"Copied {len(lines)} lines", GREEN, 2)

    def _open_folder(self):
        path = self.session_dir or self.cfg["sessions_dir"]
        os.makedirs(path, exist_ok=True)
        os.startfile(path)

    def _on_close(self):
        if self.state in ("recording", "paused"):
            self.closing = True
            self._toggle_record()
        elif self.state == "finishing":
            self.closing = True
        else:
            self._destroy()

    def _cleanup_async(self):
        """Delete saved audio older than keep_audio_days, off the UI thread."""
        def work():
            try:
                count, freed = delete_old_audio(self.cfg["sessions_dir"], self.cfg.get("keep_audio_days", 0))
            except Exception:
                log.exception("Audio cleanup failed")
                return
            if count:
                days = self.cfg.get("keep_audio_days")
                self.events.put(("info", f"Deleted {count} audio files older than {days} days "
                                         f"({freed / 1e9:.1f} GB); their transcripts are kept."))
        threading.Thread(target=work, name="audio-cleanup", daemon=True).start()

    def _destroy(self):
        if self.destroyed:
            return
        self.destroyed = True
        try:
            self.hotkeys.stop()
        except Exception:
            pass
        self.root.destroy()

    # ---- events --------------------------------------------------------------

    def _poll(self):
        if self.destroyed:
            return
        try:
            while True:
                kind, payload = self.events.get_nowait()
                self._handle(kind, payload)
                if self.destroyed:
                    return
        except queue.Empty:
            pass
        self._refresh()
        self.root.after(100, self._poll)

    def _handle(self, kind, payload):
        if kind == "model_loading":
            self.model_text = payload
        elif kind == "model_ready":
            self.model_state, self.model_text = "ok", payload
            self._info(f"Model ready: {payload}")
        elif kind == "model_error":
            self.model_state, self.model_text = "failed", "Model failed to load"
            self._info(f"Model failed to load: {str(payload).rstrip('.')}. Recording still saves the audio.", "error")
        elif kind == "warning":
            self._info(payload, "warn")
        elif kind == "recording":
            self.session_dir = payload
        elif kind in ("pending", "finishing"):
            self.pending = payload or 0
        elif kind == "line":
            self._append_line(payload)
        elif kind == "info":
            self._info(payload)
        elif kind == "error":
            self._info(payload, "error")
        elif kind == "stopped":
            self.state = "idle"
            self.pending = 0
            if payload:
                self._info(f"Saved to {payload}")
                self._flash("Saved", GREEN, 4)
            self._cleanup_async()
            if self.closing:
                self._destroy()
        elif kind == "hotkey":
            action = self._hotkey_actions.get(payload)
            if action:
                action()
        elif kind == "show":
            self._bring_back()

    def _flash(self, text, color, seconds):
        self.flash = (text, color, time.monotonic() + seconds)
        self._refresh()

    def _refresh(self):
        if self.destroyed:
            return
        now = time.monotonic()
        st = self.state
        elapsed = now - self.rec_started if self.rec_started else self.rec_elapsed
        self.timer.configure(text=fmt_time(elapsed))

        if st == "recording":
            dot = RED if int(now * 1.6) % 2 == 0 else RED_DARK
        elif st in ("paused", "finishing"):
            dot = AMBER
        else:
            dot = DIM
        self.dot.configure(fg=dot)

        self._set_button(self.btn_rec, "Stop" if st in ("recording", "paused") else "Record", st != "finishing")
        self._set_button(self.btn_pause, "Resume" if st == "paused" else "Pause", st in ("recording", "paused"))
        for _var, cb in self.src_vars.values():
            cb.configure(state="normal" if st == "idle" else "disabled")

        if self.flash and now < self.flash[2]:
            text, color = self.flash[0], self.flash[1]
        else:
            self.flash = None
            if st == "idle":
                color = {"loading": DIM, "ok": GREEN, "failed": RED}[self.model_state]
                text = ("Ready · " + self.model_text) if self.model_state == "ok" else self.model_text
            elif st == "recording":
                parts = ["Recording"]
                if self.model_state == "loading":
                    parts.append("model loading")
                if self.pending:
                    parts.append(f"{self.pending} in queue")
                text, color = " · ".join(parts), FG
            elif st == "paused":
                text, color = "Paused", AMBER
            else:
                text = f"Saving… {self.pending} left" if self.pending else "Saving…"
                color = AMBER
            if self.click_through:
                text += " · click-through"
        if self.status.cget("text") != text:
            self.status.configure(text=text)
        self.status.configure(fg=color)

    # ---- transcript view -----------------------------------------------------

    def _at_bottom(self):
        return self.text.yview()[1] >= 0.999

    def _insert(self, chunks):
        follow = self._at_bottom()
        self.text.configure(state="normal")
        for text, tags in chunks:
            self.text.insert("end", text, tags)
        self.text.configure(state="disabled")
        if follow:
            self.text.see("end")

    def _append_line(self, line):
        self.lines.append(line)
        chunks = [(fmt_time(line["start"]) + "  ", ("ts",))]
        if self.multi_source:
            chunks.append((line["label"] + ": ", (f"src_{line['source']}",)))
        chunks.append((line["text"] + "\n", ()))
        self._insert(chunks)

    def _info(self, text, level="info"):
        getattr(log, {"info": "info", "warn": "warning", "error": "error"}[level])("%s", text)
        self._insert([(text + "\n", (level,))])

    def _clear_text(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")

    def _tk_error(self, exc, value, tb):
        log.error("UI error", exc_info=(exc, value, tb))
        try:
            self._info(f"UI error: {value}", "error")
        except Exception:
            pass

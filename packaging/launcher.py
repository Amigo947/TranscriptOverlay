"""Starts the app as an installed app, with its settings, models and transcripts in the
installed-app folders.

PyInstaller freezes this into "Transcript Overlay.exe" and "transcript-overlay-cli.exe".
On PCs where Windows blocks a self-built .exe (Smart App Control), install.bat instead
points the Start menu shortcut at this script, run by the project's own Python.
"""
import os
import sys

os.environ.setdefault("TRANSCRIPT_OVERLAY_LAYOUT", "app")
if not getattr(sys, "frozen", False):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from transcript_overlay.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())

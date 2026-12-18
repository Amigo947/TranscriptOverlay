"""Script PyInstaller freezes into "Transcript Overlay.exe" and "transcript-overlay-cli.exe"."""
import sys

from transcript_overlay.__main__ import main

if __name__ == "__main__":
    sys.exit(main())

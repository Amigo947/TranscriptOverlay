"""Adds SHA-256 hashes from PyPI to the pinned requirements files, so pip refuses any
package file that differs from the one published (tampered download, bad mirror).

Run after changing a version in a requirements file:

    .venv\\Scripts\\python.exe packaging\\pin_hashes.py requirements.txt requirements-gpu.txt requirements-build.txt

Comment lines are kept. The hashes cover the wheels this Python can install (Python 3.12
on 64-bit Windows), which is what setup.bat installs with --only-binary=:all:.
"""
import json
import re
import sys
import urllib.request

from packaging.tags import sys_tags
from packaging.utils import InvalidWheelFilename, parse_wheel_filename

SUPPORTED = set(sys_tags())
PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._\-]*)==([^\s\\;]+)")


def wheel_hashes(name, version):
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    with urllib.request.urlopen(url, timeout=60) as r:
        files = json.load(r)["urls"]
    hashes = set()
    for f in files:
        if f["packagetype"] != "bdist_wheel":
            continue
        try:
            tags = parse_wheel_filename(f["filename"])[3]
        except InvalidWheelFilename:
            continue
        if tags & SUPPORTED:
            hashes.add(f["digests"]["sha256"])
    if not hashes:
        raise SystemExit(f"{name}=={version}: no wheel for this Python/Windows on PyPI")
    return sorted(hashes)


def pin_file(path):
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    out = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("--hash"):
            continue  # old hashes; regenerated below
        m = PIN.match(stripped)
        if not m:
            out.append(line)
            continue
        name, version = m.groups()
        hashes = wheel_hashes(name, version)
        out.append(f"{name}=={version} \\")
        for i, h in enumerate(hashes):
            out.append(f"    --hash=sha256:{h}" + (" \\" if i < len(hashes) - 1 else ""))
        print(f"  {name}=={version}: {len(hashes)} wheel(s)")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    for p in sys.argv[1:] or ["requirements.txt", "requirements-gpu.txt", "requirements-build.txt"]:
        print(p)
        pin_file(p)

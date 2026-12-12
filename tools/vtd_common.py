"""Shared helpers for the Python tools: locating the vtd executable."""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def default_vtd() -> str:
    for candidate in (ROOT / "target" / "release" / "vtd.exe", ROOT / "target" / "release" / "vtd"):
        if candidate.is_file():
            return str(candidate)
    found = shutil.which("vtd")
    if found:
        return found
    raise SystemExit("vtd executable not found; build it with `cargo build --release`")

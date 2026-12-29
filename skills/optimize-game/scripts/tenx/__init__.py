"""10xfps: scan a game, match known fixes, measure honestly, undo anything. Standard library only."""
from __future__ import annotations

import os
from pathlib import Path

__version__ = "0.13.0"
REPO = "NicholasSlattery/10xfps"
SKILL_DIR = Path(__file__).resolve().parents[2]


def home() -> Path:
    """Everything the tool writes lives here, outside the skill folder, so updates never eat it."""
    p = Path(os.environ.get("TENXFPS_HOME") or Path.home() / ".10xfps")
    p.mkdir(parents=True, exist_ok=True)
    return p


class Fail(Exception):
    """An expected failure, shown to the user as one line."""

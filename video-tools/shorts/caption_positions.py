"""Vertical subtitle placement shared by the real renderer and live preview."""
from __future__ import annotations

CAPTION_HEIGHT = 410
DEFAULT_SUBTITLE_POS = "below_middle"
POSITIONS = [
    ("bottom", "Снизу"),
    ("below_middle", "Ниже середины"),
    ("middle", "Посередине"),
]
_CENTERS = {
    "bottom": 1540.0,
    "below_middle": 1190.0,
    "middle": 960.0,
}


def normalize(pos: str | None) -> str:
    return pos if pos in _CENTERS else DEFAULT_SUBTITLE_POS


def geometry(pos: str | None, height: int = CAPTION_HEIGHT) -> dict:
    key = normalize(pos)
    cy = _CENTERS[key]
    return {"center_y": cy, "top": int(round(cy - height / 2)), "height": height}

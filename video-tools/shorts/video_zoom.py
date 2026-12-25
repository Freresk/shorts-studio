"""Центральное приближение исходного видео (100–300 %)."""
from __future__ import annotations

MIN_ZOOM = 1.0
MAX_ZOOM = 3.0
DEFAULT_ZOOM = 1.0


def normalize(value) -> float:
    try:
        z = float(value)
    except (TypeError, ValueError):
        return DEFAULT_ZOOM
    if z != z:  # NaN
        return DEFAULT_ZOOM
    return max(MIN_ZOOM, min(MAX_ZOOM, z))


def percent(value) -> int:
    return int(round(normalize(value) * 100))

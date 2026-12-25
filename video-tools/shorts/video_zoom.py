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


def progress(value) -> float:
    """0.0 при 100 % → 1.0 при 300 % (плавное исчезновение блюра)."""
    return max(0.0, min(1.0, (normalize(value) - MIN_ZOOM) / (MAX_ZOOM - MIN_ZOOM)))


def removes_blur(layout: str, value) -> bool:
    """Блюр полностью убран только на максимуме (300 %) в split/blur."""
    return (layout or "").lower() in ("split", "blur") and progress(value) >= 0.9999


def viewport_height(base_h: int, available_h: int, value, base_zoom: float = 1.0) -> int:
    """Высота окна видео: плавно растёт от 608 до всей доступной области."""
    z = normalize(value)
    if z <= base_zoom + 0.0001:
        return int(base_h)
    t = progress(value)
    h = base_h + (available_h - base_h) * t
    # yuv420p и центрирование любят чётные размеры
    return max(int(base_h), min(int(available_h), int(round(h / 2.0)) * 2))


def zoom_for_viewport(value, height: int, base_h: int) -> float:
    """Доп. зум после заполнения окна, чтобы эффективный кроп был равен --zoom."""
    return max(1.0, normalize(value) * float(base_h) / max(1, int(height)))

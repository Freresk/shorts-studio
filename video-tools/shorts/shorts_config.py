"""Общие пути для Shorts-студии: папка хранения на рабочем столе и т.п."""
from __future__ import annotations

import ctypes
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

def desktop_directory() -> Path:
    """Настоящий путь рабочего стола (учитывает OneDrive-перенос)."""
    try:
        buf = ctypes.create_unicode_buffer(260)
        # CSIDL_DESKTOPDIRECTORY = 0x10
        rc = ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf)
        if rc == 0 and buf.value:
            return Path(buf.value)
    except Exception:
        pass
    od = os.environ.get("OneDrive")
    if od and (Path(od) / "Desktop").exists():
        return Path(od) / "Desktop"
    return Path.home() / "Desktop"


DESKTOP_DIR = desktop_directory()
SHORTS_HOME = DESKTOP_DIR / "Shorts"
OUTPUT_ROOT = SHORTS_HOME / "Готовые"
SOURCES_ROOT = SHORTS_HOME / "Исходники"
STORE_ROOT = ROOT / "shorts-output"
SETTINGS_PATH = Path(__file__).resolve().parent / "gui_settings.json"
AI_SETTINGS_PATH = Path(__file__).resolve().parent / "ai_settings.json"


def ensure_desktop_dirs():
    try:
        STORE_ROOT.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    for d in (SHORTS_HOME, SOURCES_ROOT):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            # при запуске из ограниченной среды папка может уже существовать;
            # окончательную ошибку покажет сам запуск нарезки
            pass
    # «Готовые» на рабочем столе — папка-ссылка (junction) на реальное
    # хранилище внутри проекта. Открывается как обычная папка, но Python
    # может писать в неё даже при ограничениях на OneDrive/Desktop.
    if not OUTPUT_ROOT.exists():
        try:
            cmd = ["cmd.exe", "/c", "mklink", "/J", str(OUTPUT_ROOT), str(STORE_ROOT)]
            subprocess.run(cmd, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
        if not OUTPUT_ROOT.exists():
            try:
                OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
    readme = SOURCES_ROOT / "Куда класть видео.txt"
    if not readme.exists():
        try:
            readme.write_text(
                "Сюда можно класть исходные видеофайлы.\n"
                "Их можно перетащить прямо в окно «Shorts Студия» или выбрать кнопкой «Выбрать файл…».\n"
                "Ссылки на Twitch VOD, YouTube и другие поддерживаемые сайты вставляются в поле «Файл или ссылка» в приложении.\n",
                encoding="utf-8",
            )
        except OSError:
            pass


if __name__ == "__main__":
    ensure_desktop_dirs()
    print("desktop:", DESKTOP_DIR)
    print("output:", OUTPUT_ROOT)
    print("store:", STORE_ROOT)
    print("sources:", SOURCES_ROOT)

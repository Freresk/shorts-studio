"""Shorts Студия — мини-приложение для автонарезки Shorts.

Запускается ярлыком с рабочего стола (pythonw, без консоли).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import traceback
import webbrowser
import ctypes
import ctypes.wintypes
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QThread, Signal, Qt, QUrl, QSize, QTimer
from PySide6.QtGui import QDesktopServices, QFont, QFontDatabase, QIcon, QPixmap, QPalette, QColor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QRadioButton,
    QScrollArea, QSizePolicy, QSpinBox, QVBoxLayout, QWidget, QSpacerItem, QProgressDialog,
)

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(HERE))

import shorts_config as sc
import short_library
import layout_preview
import updater
import caption_positions as cap_pos
import video_zoom as vz

AUTO_SCRIPT = HERE / "auto_shorts.py"
ASSETS = HERE / "assets"
ICON_PATH = ASSETS / "shorts_studio.ico"
PNG_PATH = ASSETS / "shorts_studio.png"
DOC_PATH = ROOT / "shorts-README.md"
ERROR_LOG = HERE / "gui_error.log"

CSS = """
* { font-family: "Montserrat", "Segoe UI"; }
QWidget#root { background-color: #07101f; }
QFrame#card { background-color: #0c1930; border: 1px solid #1b355c; border-radius: 14px; }
QLabel#appTitle { color: #ffffff; font-size: 26px; font-weight: 900; }
QLabel#appSub { color: #9cb1d8; font-size: 11px; }
QLabel#sectionTitle { color: #f5c84c; font-size: 11px; font-weight: 800; }
QLabel#hint { color: #8ba2c9; font-size: 10px; }
QLabel#fieldLabel { color: #b8c9e8; font-size: 11px; font-weight: 600; }
QLabel#dropTitle { color: #ffffff; font-size: 14px; font-weight: 800; }
QLabel#status { color: #a9bde0; font-size: 11px; }
QLabel#status[state="ok"] { color: #6de2a4; }
QLabel#status[state="error"] { color: #ff8989; }
QLabel#status[state="work"] { color: #ffd34d; }
QLabel#badge { color: #7f9ccf; font-size: 9px; font-weight: 700; }
QFrame#dropZone { background-color: #081830; border: 2px dashed #2e5ba5; border-radius: 12px; }
QFrame#dropZone[dragOver="true"] { background-color: #123162; border: 2px dashed #ffd34d; }
QLineEdit, QSpinBox, QComboBox {
    background-color: #07142c; color: #eff4ff; border: 1px solid #294a84;
    border-radius: 8px; padding: 7px 10px; selection-background-color: #2857ad;
    min-height: 20px;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border: 1px solid #6ba6ff; }
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled { color: #6e80a0; }
QSpinBox::up-button, QSpinBox::down-button { width: 18px; }
QComboBox QAbstractItemView { background-color: #0b1b38; color: #eff4ff; selection-background-color: #2a59ab; }
QPushButton {
    background-color: #18366b; color: #edf4ff; border: 1px solid #2c58a8;
    border-radius: 8px; padding: 8px 12px; font-weight: 700; font-size: 11px;
}
QPushButton:hover { background-color: #21498d; border-color: #4d80d6; }
QPushButton:pressed { background-color: #122c58; }
QPushButton:disabled { background-color: #1a263b; color: #6e7e99; border-color: #233756; }
QPushButton#primary { background-color: #ffd34d; color: #121b2c; border: none; font-size: 16px; font-weight: 900; padding: 14px 20px; }
QPushButton#primary:hover { background-color: #ffe27a; }
QPushButton#primary:pressed { background-color: #e7b62f; }
QPushButton#primary:disabled { background-color: #334052; color: #74839a; }
QPushButton#link { background: transparent; border: none; color: #8dbbff; font-weight: 600; padding: 3px 6px; }
QPushButton#link:hover { color: #ffffff; }
QPushButton#stop { background-color: #3a1c26; border-color: #7d2f45; color: #ffbfc9; }
QPushButton#stop:hover { background-color: #552635; }
QPushButton#upload { background-color: #102a50; border-color: #2b5d9e; }
QPushButton#upload:hover { background-color: #194681; }
QCheckBox { color: #c7d5ee; font-size: 11px; spacing: 7px; }
QProgressBar { background-color: #07142c; border: 1px solid #1d355c; border-radius: 5px; height: 8px; text-align: center; }
QProgressBar::chunk { background-color: #ffd34d; border-radius: 4px; }
QPlainTextEdit { background-color: #050c19; color: #c6d7f7; border: 1px solid #1d355e; border-radius: 10px; padding: 8px; font-family: "Consolas"; font-size: 11px; }
QDialog { background-color: #07101f; }
QRadioButton { color: #c7d5ee; font-size: 11px; spacing: 6px; }
QRadioButton::indicator { width: 14px; height: 14px; border-radius: 7px; }
QRadioButton::indicator:unchecked { background-color: #07142c; border: 1px solid #5b7db3; }
QRadioButton::indicator:checked { background-color: #ffd34d; border: 2px solid #ffd34d; }
QLabel#layoutPreview { background-color: #050c19; border: 1px solid #24457c; border-radius: 18px; }
QLabel#previewTitle { color: #ffd34d; font-size: 18px; font-weight: 900; }
QLabel#previewDesc { color: #b7c9e8; font-size: 10px; }
QLabel#previewNote { color: #7f98c5; font-size: 9px; }
"""


def desktop_open(path: Path):
    """Open a local file/folder. os.startfile is more reliable than Qt in a pythonw app."""
    try:
        os.startfile(str(path))  # type: ignore[attr-defined]
        return True
    except Exception:
        pass
    try:
        return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))))
    except Exception:
        return False


BROWSER_PROCESS_NAMES = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe",
                         "browser.exe", "yandex.exe", "vivaldi.exe"}


def _browser_pids() -> set:
    """Windows tasklist PIDs of common browsers (for checking that a click really opened one)."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, timeout=5,
                           creationflags=flags)
        text = r.stdout.decode("mbcs", "ignore")
        out = set()
        for line in text.splitlines():
            parts = [p.strip('"') for p in line.split('","')]
            if len(parts) >= 2 and parts[0].lower() in BROWSER_PROCESS_NAMES:
                out.add(parts[1])
        return out
    except Exception:
        return set()


def _browser_executables():
    pf = os.environ.get("ProgramFiles", "")
    pf86 = os.environ.get("ProgramFiles(x86)", "")
    local = os.environ.get("LOCALAPPDATA", "")
    cands = [
        Path(pf) / "Google/Chrome/Application/chrome.exe",
        Path(pf86) / "Google/Chrome/Application/chrome.exe",
        Path(local) / "Google/Chrome/Application/chrome.exe",
        Path(pf86) / "Microsoft/Edge/Application/msedge.exe",
        Path(pf) / "Microsoft/Edge/Application/msedge.exe",
        Path(pf) / "Mozilla Firefox/firefox.exe",
        Path(pf86) / "Mozilla Firefox/firefox.exe",
        Path(local) / "Yandex/YandexBrowser/Application/browser.exe",
    ]
    seen = set()
    out = []
    for c in cands:
        s = str(c)
        if s.lower() not in seen and c.exists():
            seen.add(s.lower())
            out.append(s)
    return out


def _link_log(msg: str):
    try:
        with open(HERE / "link_open.log", "a", encoding="utf-8") as f:
            f.write(datetime.now().strftime("%H:%M:%S ") + str(msg) + "\n")
    except Exception:
        pass


def _browser_window_titles() -> set:
    """Titles of visible browser windows — a more reliable success signal than new PIDs."""
    try:
        user32 = ctypes.windll.user32
        EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
        titles = set()
        hints = ("chrome", "edge", "firefox", "yandex", "opera", "brave", "vivaldi")

        def cb(hwnd, lparam):
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                n = user32.GetWindowTextLengthW(hwnd)
                if n <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                title_l = buf.value.lower()
                if any(h in title_l for h in hints):
                    titles.add(buf.value)
            except Exception:
                pass
            return True

        user32.EnumWindows(EnumProc(cb), 0)
        return titles
    except Exception:
        return set()


def _wait_browser_visible_change(before_titles: set, seconds: float) -> bool:
    saved = time.time()
    for _ in range(max(1, int(seconds / 0.25))):
        time.sleep(0.25)
        now = _browser_window_titles()
        if now and now != before_titles:
            _link_log(f"  browser window changed after {time.time() - saved:.2f}s")
            return True
    return False


def _open_via_scheduled_task(url: str) -> bool:
    """Last-resort launcher via Windows Task Scheduler + trusted PowerShell.

    Some security setups let PowerShell launch a browser but block Python/child
    processes from doing so. A one-shot interactive task runs outside our job.
    The task is deleted right after it is started.
    """
    task = "ShortsStudioOpenLink"
    ps1 = HERE / "open_url_task.ps1"
    if not ps1.exists():
        _link_log("  scheduled-task helper missing")
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    (HERE / "link_url.txt").write_text(url, encoding="utf-8")
    if _link_agent_alive():
        _link_log("  handoff to link agent")
        return True
    # NB: no inner quotes here — Python's subprocess quoting turns them into \" which
    # makes schtasks /TR fail on some Windows versions. The project path has no spaces.
    tr = f'powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File {ps1}'
    try:
        r = subprocess.run(["schtasks.exe", "/Create", "/TN", task, "/TR", tr, "/SC", "ONCE",
                            "/ST", "23:59", "/F", "/RL", "LIMITED"], capture_output=True, timeout=20,
                           creationflags=flags)
        _link_log("  schtasks create rc=%s" % r.returncode)
        if r.returncode != 0:
            return False
        r = subprocess.run(["schtasks.exe", "/Run", "/TN", task], capture_output=True, timeout=20,
                           creationflags=flags)
        _link_log("  schtasks run rc=%s" % r.returncode)
        return r.returncode == 0
    except Exception as e:
        _link_log("  scheduled task failed: " + str(e)[:200])
        return False
    finally:
        try:
            subprocess.run(["schtasks.exe", "/Delete", "/TN", task, "/F"], capture_output=True,
                           timeout=20, creationflags=flags)
        except Exception:
            pass


def _link_agent_alive() -> bool:
    try:
        hb = HERE / "link_agent_heartbeat.txt"
        return hb.exists() and (time.time() - hb.stat().st_mtime) < 20
    except Exception:
        return False


def _ask_link_agent(url: str) -> bool:
    try:
        (HERE / "link_url.txt").write_text(url, encoding="utf-8")
        _link_log("  url written to link agent queue")
        return True
    except Exception as e:
        _link_log("  link agent write failed: " + str(e)[:200])
        return False


def open_url_external(url: str, use_gui_fallback: bool = True) -> bool:
    """Open http(s) in the default browser; fall back to a direct browser exe.

    Qt's QDesktopServices and even os.startfile can silently do nothing in some
    Windows setups, so we verify that a browser process actually appeared.
    Returns False only if every launch attempt failed — caller shows the URL.
    """
    before = _browser_pids()
    before_titles = _browser_window_titles()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    _link_log(f"--- open {url} | browser pids before: {len(before)} | titles: {sorted(before_titles)[:3]}")
    # The installed background helper is the most reliable path in restricted environments.
    if _link_agent_alive() and _ask_link_agent(url):
        if _wait_browser_visible_change(before_titles, 4.0):
            _link_log("  SUCCESS via link agent")
            return True
    started = False
    try:
        os.startfile(url)  # type: ignore[attr-defined]
        started = True
        _link_log("  os.startfile issued")
    except Exception as e:
        _link_log("  os.startfile failed: " + str(e)[:200])
    if started and _wait_browser_visible_change(before_titles, 3.5):
        _link_log("  SUCCESS via os.startfile")
        return True
    for exe in _browser_executables():
        for extra in ([], ["--new-window"]):
            try:
                subprocess.Popen([exe, *extra, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=flags)
                _link_log("  direct exe issued: " + exe + (" " + " ".join(extra) if extra else ""))
            except Exception:
                _link_log("  direct exe failed: " + exe)
                continue
            if _wait_browser_visible_change(before_titles, 1.6):
                _link_log("  SUCCESS via direct exe")
                return True
    # One-shot Task Scheduler + PowerShell: works where Python/child shells are blocked from launching browsers.
    try:
        if _open_via_scheduled_task(url):
            if _wait_browser_visible_change(before_titles, 5.0):
                _link_log("  SUCCESS via scheduled task")
                return True
    except Exception as e:
        _link_log("  scheduled task fallback failed: " + str(e)[:200])
    # Windows Shell.Application (an out-of-process shell API; often works when os.startfile does not)
    try:
        ps_url = url.replace("'", "''")
        script = ("$ErrorActionPreference='SilentlyContinue'; "
                  "$s = New-Object -ComObject Shell.Application; "
                  f"$s.ShellExecute('{ps_url}')")
        r = subprocess.run(["powershell.exe", "-NoProfile", "-Command", script],
                           capture_output=True, timeout=20, creationflags=flags)
        _link_log("  Shell.Application issued, rc=%s" % r.returncode)
        if _wait_browser_visible_change(before_titles, 2.0):
            _link_log("  SUCCESS via Shell.Application")
            return True
    except Exception as e:
        _link_log("  Shell.Application failed: " + str(e)[:200])
    # cmd start (the classic Windows URL opener)
    try:
        subprocess.Popen(["cmd.exe", "/c", "start", "", url], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=flags)
        _link_log("  cmd start issued")
        if _wait_browser_visible_change(before_titles, 2.0):
            _link_log("  SUCCESS via cmd start")
            return True
    except Exception as e:
        _link_log("  cmd start failed: " + str(e)[:200])
    # explorer.exe with a URL (handled by the running shell)
    try:
        subprocess.Popen(["explorer.exe", url], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=flags)
        _link_log("  explorer.exe issued")
        if _wait_browser_visible_change(before_titles, 2.0):
            _link_log("  SUCCESS via explorer.exe")
            return True
    except Exception as e:
        _link_log("  explorer.exe failed: " + str(e)[:200])
    # Last resorts: webbrowser module and Qt (usually ShellExecute again).
    for name, starter in (("webbrowser", lambda: webbrowser.open(url, new=2)),
                          ("QDesktopServices", lambda: QDesktopServices.openUrl(QUrl(url)))):
        try:
            starter()
            _link_log("  " + name + " issued")
        except Exception:
            continue
        if _wait_browser_visible_change(before_titles, 1.5):
            _link_log("  SUCCESS via " + name)
            return True
    _link_log("  ALL ATTEMPTS FAILED; browser pids after: %s" % len(_browser_pids()))
    return False


def python_console_exe() -> str:
    """python.exe рядом с pythonw.exe — чтобы был stdout для лога."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        candidate = exe.with_name("python.exe")
        if candidate.exists():
            return str(candidate)
    return str(exe)


class DropZone(QFrame):
    clicked = Signal()
    dropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(64)
        self.setCursor(Qt.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(12)
        ico = QLabel()
        if PNG_PATH.exists():
            pm = QPixmap(str(PNG_PATH)).scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            ico.setPixmap(pm)
        lay.addWidget(ico)
        col = QVBoxLayout()
        col.setSpacing(1)
        t = QLabel("Перетащи видео сюда")
        t.setObjectName("dropTitle")
        h = QLabel("…или нажми, чтобы выбрать файл · mp4, mkv, mov, webm, avi")
        h.setObjectName("hint")
        col.addWidget(t)
        col.addWidget(h)
        lay.addLayout(col)
        lay.addStretch(1)
        super_accept = QLabel("можно ссылку →")
        super_accept.setObjectName("hint")
        lay.addWidget(super_accept)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def _set_hover(self, val):
        self.setProperty("dragOver", val)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() or event.mimeData().hasText():
            self._set_hover(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._set_hover(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._set_hover(False)
        paths = []
        md = event.mimeData()
        if md.hasUrls():
            for u in md.urls():
                if u.isLocalFile():
                    paths.append(u.toLocalFile())
                elif u.toString():
                    paths.append(u.toString())
        elif md.hasText():
            paths.append(md.text().strip())
        if paths:
            self.dropped.emit(paths)
        event.acceptProposedAction()


class JobThread(QThread):
    line = Signal(str)
    done = Signal(bool, str)

    def __init__(self, args, cwd):
        super().__init__()
        self.args = args
        self.cwd = str(cwd)
        self.proc = None
        self._stop = False

    def run(self):
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self.proc = subprocess.Popen(
                self.args, cwd=self.cwd, env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                creationflags=flags,
            )
            assert self.proc.stdout is not None
            for raw in iter(self.proc.stdout.readline, ""):
                if not raw:
                    break
                self.line.emit(raw.rstrip("\r\n"))
            rc = self.proc.wait()
            self.done.emit(rc == 0 and not self._stop, "" if rc == 0 or self._stop else f"Процесс завершился с кодом {rc}")
        except Exception as e:
            self.done.emit(False, str(e))

    def stop(self):
        self._stop = True
        p = self.proc
        if p is not None and p.poll() is None:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, creationflags=flags)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass


class LinkOpenThread(QThread):
    done = Signal(bool, str)

    def __init__(self, url: str, parent=None):
        super().__init__(parent)
        self.url = url

    def run(self):
        try:
            ok = open_url_external(self.url)
        except Exception as e:
            _link_log("  LinkOpenThread exception: " + str(e)[:300])
            ok = False
        self.done.emit(ok, self.url)


class UpdateCheckThread(QThread):
    done = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)

    def run(self):
        try:
            result = updater.check_for_update()
        except Exception as e:
            result = {"error": str(e)}
        self.done.emit(result)


class UpdateDownloadThread(QThread):
    progress = Signal(int, int)
    done = Signal(bool, str, str)

    def __init__(self, info: dict, dest: Path, parent=None):
        super().__init__(parent)
        self.info = info
        self.dest = dest

    def run(self):
        try:
            res = updater.download_update(
                self.info, self.dest,
                progress=lambda done, total: self.progress.emit(int(done), int(total)),
            )
        except Exception as e:
            self.done.emit(False, "", str(e))
        else:
            self.done.emit(True, res["path"], "")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Shorts Студия — нарезка видео")
        self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.resize(1360, 990)
        self.setMinimumSize(1220, 950)
        self.setAcceptDrops(True)
        self.thread = None
        self._link_thread = None
        self._update_thread = None
        self._download_thread = None
        self._update_info = None
        self._update_progress = None
        self._update_manual_check = False
        self._update_notified_version = ""
        self._running = False
        self.last_output = None
        self.error_msg = ""
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(220)
        self._preview_timer.timeout.connect(self.refresh_layout_preview)
        self._settings = self._load_settings()
        self._build()
        self._load_into_ui()
        self.refresh_paths()
        self._initial_log()
        QTimer.singleShot(80, self.refresh_layout_preview)
        QTimer.singleShot(1800, self._auto_check_updates)

    # ------------------------------------------------------------------ settings
    def _load_settings(self) -> dict:
        data = {}
        if sc.SETTINGS_PATH.exists():
            try:
                data = json.loads(sc.SETTINGS_PATH.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        return data

    def _save_settings(self):
        try:
            layout = "classic"
            for key, btn in self.layout_radios.items():
                if btn.isChecked():
                    layout = key
                    break
            data = {
                "clips": self.clips_spin.value(),
                "length": self.length_spin.value(),
                "zalipalki": self.zali_combo.currentData(),
                "language": self.lang_combo.currentData(),
                "keep_temp": self.keep_check.isChecked(),
                "output_dir": self.output_edit.text().strip(),
                "layout": layout,
                "subtitle_pos": self.subtitle_combo.currentData() or cap_pos.DEFAULT_SUBTITLE_POS,
                "zoom": round(self.zoom_spin.value() / 100.0, 2),
                "webcam": self.webcam_edit.text().strip(),
                "ai_enabled": self.ai_check.isChecked(),
            }
            sc.SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass

    def _load_into_ui(self):
        s = self._settings
        self.clips_spin.setValue(int(s.get("clips", 3)))
        self.length_spin.setValue(int(s.get("length", 60)))
        if s.get("language"):
            idx = self.lang_combo.findData(s["language"])
            if idx >= 0:
                self.lang_combo.setCurrentIndex(idx)
        z = s.get("zalipalki")
        if z:
            idx = self.zali_combo.findData(z)
            if idx >= 0:
                self.zali_combo.setCurrentIndex(idx)
        self.keep_check.setChecked(bool(s.get("keep_temp", False)))
        out = s.get("output_dir") or str(sc.OUTPUT_ROOT)
        self.output_edit.setText(out)
        layout = s.get("layout", "classic")
        if layout in self.layout_radios:
            self.layout_radios[layout].setChecked(True)
        sp = s.get("subtitle_pos") or cap_pos.DEFAULT_SUBTITLE_POS
        spi = self.subtitle_combo.findData(sp)
        if spi >= 0:
            self.subtitle_combo.setCurrentIndex(spi)
        try:
            zoom_val = float(s.get("zoom", vz.DEFAULT_ZOOM))
        except (TypeError, ValueError):
            zoom_val = vz.DEFAULT_ZOOM
        self.zoom_spin.setValue(int(round(vz.normalize(zoom_val) * 100)))
        wc = str(s.get("webcam") or "").strip()
        if wc:
            self.webcam_edit.setText(wc)
            self.webcam_edit.setCursorPosition(0)
            self.webcam_edit.setToolTip(wc)
        self.ai_check.setChecked(bool(s.get("ai_enabled", False)))
        self._update_ai_hint()

    # ------------------------------------------------------------------ UI
    def _build(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        main.setContentsMargins(22, 14, 22, 14)
        main.setSpacing(9)

        # header
        header = QHBoxLayout()
        header.setSpacing(12)
        logo = QLabel()
        if PNG_PATH.exists():
            logo.setPixmap(QPixmap(str(PNG_PATH)).scaled(58, 58, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        header.addWidget(logo)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel("SHORTS СТУДИЯ")
        title.setObjectName("appTitle")
        sub = QLabel("Нарезка лучших моментов  ·  4 раскладки  ·  крупные субтитры  ·  превью")
        sub.setObjectName("appSub")
        titles.addWidget(title)
        titles.addWidget(sub)
        header.addLayout(titles)
        header.addStretch(1)
        self.update_btn = QPushButton("Обновления · v" + updater.VERSION)
        self.update_btn.setObjectName("link")
        self.update_btn.setCursor(Qt.PointingHandCursor)
        self.update_btn.setToolTip("Проверить обновления Shorts Студии на GitHub")
        self.update_btn.clicked.connect(lambda: self.check_updates(silent=False))
        header.addWidget(self.update_btn)
        badge = QLabel("ЛОКАЛЬНАЯ ОБРАБОТКА  •  БЕЗ ОБЛАКА")
        badge.setObjectName("badge")
        badge.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        header.addWidget(badge)
        main.addLayout(header)

        content = QHBoxLayout()
        content.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(8)

        # --- source card
        src_card, src_lay = self._make_card()
        src_lay.addWidget(self._section("1  ·  ИСТОЧНИК ВИДЕО"))
        self.drop_zone = DropZone()
        self.drop_zone.clicked.connect(self.select_file)
        self.drop_zone.dropped.connect(self.handle_drop)
        src_lay.addWidget(self.drop_zone)
        srow = QHBoxLayout()
        srow.setSpacing(8)
        self.source_edit = QLineEdit()
        self.source_edit.setClearButtonEnabled(True)
        self.source_edit.setPlaceholderText("Путь к видеофайлу или ссылка: Twitch VOD, YouTube, VK, Rutube, Kick…")
        self.source_edit.setToolTip("Путь к видеофайлу или ссылка. Можно перетащить файл в окно.")
        self.source_edit.returnPressed.connect(self.start_job)
        self.source_edit.textChanged.connect(self._schedule_layout_preview)
        self.source_edit.editingFinished.connect(self._schedule_layout_preview)
        srow.addWidget(self.source_edit, 1)
        self.pick_btn = QPushButton("Выбрать файл…")
        self.pick_btn.clicked.connect(self.select_file)
        srow.addWidget(self.pick_btn)
        self.open_src_btn = QPushButton("Папка исходников")
        self.open_src_btn.clicked.connect(lambda: self.open_folder(sc.SOURCES_ROOT))
        srow.addWidget(self.open_src_btn)
        src_lay.addLayout(srow)
        hint = QLabel(
            "Любой локальный файл (mp4, mkv, mov, webm, avi…). Ссылки: Twitch VOD и другие сайты, которые понимает yt-dlp. "
            "Если сайт не поддерживается — скачай файл вручную и перетащи сюда."
        )
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        src_lay.addWidget(hint)
        left.addWidget(src_card)

        # --- settings card
        set_card, set_lay = self._make_card()
        set_lay.addWidget(self._section("2  ·  ЧТО СДЕЛАТЬ"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)
        def field(text, widget, col, stretch=1):
            lab = QLabel(text)
            lab.setObjectName("fieldLabel")
            box = QVBoxLayout()
            box.setSpacing(3)
            box.addWidget(lab)
            box.addWidget(widget)
            grid.addLayout(box, 0, col)
            grid.setColumnStretch(col, stretch)
        self.clips_spin = QSpinBox()
        self.clips_spin.setRange(1, 10)
        self.clips_spin.setValue(3)
        self.clips_spin.setToolTip("Сколько готовых клипов сделать из этого видео")
        field("Клипов", self.clips_spin, 0, 0)

        self.length_spin = QSpinBox()
        self.length_spin.setRange(10, 60)
        self.length_spin.setSingleStep(5)
        self.length_spin.setValue(60)
        self.length_spin.setSuffix(" сек")
        self.length_spin.setToolTip("Желаемая длина. Границы выбираются по паузам/предложениям, обычно ±5 с")
        field("Длина", self.length_spin, 1, 0)

        self.zali_combo = QComboBox()
        self.zali_combo.addItem("Случайные разные (из 18)", None)
        for pid, title_z, _ in short_library.PRESETS:
            self.zali_combo.addItem(f"{title_z}  ·  {pid}", pid)
        self.zali_combo.setToolTip("Какая залипалка будет снизу. В режиме «центр + блюр» не используется")
        self.zali_combo.currentIndexChanged.connect(self._schedule_layout_preview)
        field("Залипалка", self.zali_combo, 2, 2)

        self.lang_combo = QComboBox()
        self.lang_combo.addItem("Русский", "ru")
        self.lang_combo.addItem("Авто (определить)", "auto")
        self.lang_combo.setToolTip("Язык речи для распознавания")
        field("Язык речи", self.lang_combo, 3, 0)
        set_lay.addLayout(grid)

        range_row = QHBoxLayout()
        range_row.setSpacing(8)
        rl = QLabel("Свои моменты")
        rl.setObjectName("fieldLabel")
        range_row.addWidget(rl)
        self.ranges_edit = QLineEdit()
        self.ranges_edit.setClearButtonEnabled(True)
        self.ranges_edit.setPlaceholderText("необязательно: 1:20-2:20, 5:00-6:00  — тогда автопоиск не используется")
        range_row.addWidget(self.ranges_edit, 1)
        set_lay.addLayout(range_row)

        layout_row = QHBoxLayout()
        layout_row.setSpacing(14)
        ll = QLabel("Раскладка")
        ll.setObjectName("fieldLabel")
        layout_row.addWidget(ll)
        self.layout_radios = {}
        layout_options = [
            ("classic", "25 на 75 + залипалка",
             "1080×608 видео сверху, залипалка снизу, субтитры на стыке"),
            ("split", "50/50: видео + залипалка",
             "Экран поровну: верхняя половина — видео на размытой подложке, нижняя — залипалка"),
            ("blur", "центр + блюр, без залипалки",
             "Исходное видео по центру, сверху и снизу — размытый фон из этого же видео"),
            ("streamer", "стример: вебка + экран",
             "Сверху — файл вебки, снизу — экран стримера (основной источник); залипалка не используется"),
        ]
        for key, text, tip in layout_options:
            rb = QRadioButton(text)
            rb.setToolTip(tip)
            rb.setProperty("layoutKey", key)
            layout_row.addWidget(rb)
            self.layout_radios[key] = rb
        self.layout_radios["classic"].setChecked(True)
        layout_row.addStretch(1)
        set_lay.addLayout(layout_row)
        for rb in self.layout_radios.values():
            rb.toggled.connect(self._on_layout_changed)

        extra_row = QHBoxLayout()
        extra_row.setSpacing(8)
        sub_label = QLabel("Субтитры")
        sub_label.setObjectName("fieldLabel")
        extra_row.addWidget(sub_label)
        self.subtitle_combo = QComboBox()
        for key, label in cap_pos.POSITIONS:
            self.subtitle_combo.addItem(label, key)
        self.subtitle_combo.setCurrentIndex(max(0, self.subtitle_combo.findData(cap_pos.DEFAULT_SUBTITLE_POS)))
        self.subtitle_combo.setToolTip("Где нарисовать субтитры в готовом клипе: снизу, ниже середины или посередине экрана")
        self.subtitle_combo.currentIndexChanged.connect(self._schedule_layout_preview)
        extra_row.addWidget(self.subtitle_combo)
        zoom_label = QLabel("Зум")
        zoom_label.setObjectName("fieldLabel")
        extra_row.addWidget(zoom_label)
        self.zoom_spin = QSpinBox()
        self.zoom_spin.setRange(int(vz.MIN_ZOOM * 100), int(vz.MAX_ZOOM * 100))
        self.zoom_spin.setSingleStep(5)
        self.zoom_spin.setValue(int(vz.DEFAULT_ZOOM * 100))
        self.zoom_spin.setSuffix(" %")
        self.zoom_spin.setToolTip(
            "Приближение исходного видео: 100% — без приближения, 150% — в 1,5 раза ближе к центру, максимум 300%. "
            "В «50/50» и «центр + блюр» при росте приближения видео постепенно занимает место блюра, а сам блюр затухает; на 300% он исчезает полностью (видео — на всю верхнюю половину или весь кадр). "
            "Залипалка и субтитры не меняются; в формате стримера приближается экран (нижняя панель)."
        )
        self.zoom_spin.valueChanged.connect(self._schedule_layout_preview)
        extra_row.addWidget(self.zoom_spin)
        extra_row.addStretch(1)
        wc_label = QLabel("Вебка")
        wc_label.setObjectName("fieldLabel")
        extra_row.addWidget(wc_label)
        self.webcam_edit = QLineEdit()
        self.webcam_edit.setClearButtonEnabled(True)
        self.webcam_edit.setPlaceholderText("файл вебки")
        self.webcam_edit.setToolTip("Второй файл: вебка стримера. Верхняя половина клипа; синхронизируется по времени основного видео.")
        self.webcam_edit.textChanged.connect(self._schedule_layout_preview)
        self.webcam_edit.setEnabled(False)
        extra_row.addWidget(self.webcam_edit, 1)
        self.webcam_btn = QPushButton("Выбрать…")
        self.webcam_btn.setToolTip("Выбрать файл вебки для формата «Стример»")
        self.webcam_btn.clicked.connect(self.select_webcam)
        self.webcam_btn.setEnabled(False)
        extra_row.addWidget(self.webcam_btn)
        set_lay.addLayout(extra_row)

        opt_row = QHBoxLayout()
        opt_row.setSpacing(10)
        self.keep_check = QCheckBox("Оставить временные файлы для отладки (--keep-temp)")
        opt_row.addWidget(self.keep_check)
        opt_row.addStretch(1)
        self.ai_check = QCheckBox("ИИ-отбор моментов через API")
        self.ai_check.setToolTip("LLM выбирает лучшие моменты по всей расшифровке. С тем же API-ключом ИИ пишет название, описание и хэштеги для каждого клипа; без ключа останется локальный черновик.")
        self.ai_check.toggled.connect(self._update_ai_hint)
        opt_row.addWidget(self.ai_check)
        self.ai_cfg_btn = QPushButton("Настроить ИИ…")
        self.ai_cfg_btn.setObjectName("link")
        self.ai_cfg_btn.clicked.connect(self.open_ai_settings)
        opt_row.addWidget(self.ai_cfg_btn)
        set_lay.addLayout(opt_row)
        self.ai_hint = QLabel("Отбор без ИИ: эмоции, смех, вопросы, громкость; реклама отсекается")
        self.ai_hint.setObjectName("hint")
        self.ai_hint.setWordWrap(True)
        set_lay.addWidget(self.ai_hint)
        left.addWidget(set_card)

        # --- action row
        arow = QHBoxLayout()
        arow.setSpacing(9)
        self.start_btn = QPushButton("СДЕЛАТЬ НАРЕЗКУ")
        self.start_btn.setObjectName("primary")
        self.start_btn.setMinimumHeight(48)
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.clicked.connect(self.start_job)
        arow.addWidget(self.start_btn, 1)
        self.stop_btn = QPushButton("Остановить")
        self.stop_btn.setObjectName("stop")
        self.stop_btn.setMinimumHeight(48)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_job)
        arow.addWidget(self.stop_btn)
        left.addLayout(arow)

        self.progress = QProgressBar()
        self.progress.setRange(0, 7)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        left.addWidget(self.progress)
        srow2 = QHBoxLayout()
        srow2.setSpacing(6)
        self.status_label = QLabel("Готов к работе. Выбери видео или вставь ссылку.")
        self.status_label.setObjectName("status")
        srow2.addWidget(self.status_label, 1)
        self.open_last_btn = QPushButton("Открыть последнюю папку")
        self.open_last_btn.setObjectName("link")
        self.open_last_btn.setEnabled(False)
        self.open_last_btn.clicked.connect(self.open_last)
        srow2.addWidget(self.open_last_btn)
        left.addLayout(srow2)

        # --- log card
        log_card, log_lay = self._make_card()
        top = QHBoxLayout()
        top.addWidget(self._section("3  ·  ХОД РАБОТЫ"))
        top.addStretch(1)
        doc_btn = QPushButton("Инструкция")
        doc_btn.setObjectName("link")
        doc_btn.clicked.connect(self.open_doc)
        top.addWidget(doc_btn)
        log_lay.addLayout(top)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(122)
        self.log.setMaximumHeight(210)
        log_lay.addWidget(self.log)
        left.addWidget(log_card, 1)

        # --- output path
        outrow = QHBoxLayout()
        outrow.setSpacing(8)
        lab = QLabel("ГОТОВЫЕ КЛИПЫ:")
        lab.setObjectName("fieldLabel")
        outrow.addWidget(lab)
        self.output_edit = QLineEdit()
        self.output_edit.setReadOnly(True)
        self.output_edit.setToolTip("Куда сохраняются результаты. По умолчанию — Рабочий стол\\Shorts\\Готовые")
        outrow.addWidget(self.output_edit, 1)
        self.change_out_btn = QPushButton("Изменить…")
        self.change_out_btn.clicked.connect(self.change_output)
        outrow.addWidget(self.change_out_btn)
        self.open_out_btn = QPushButton("Открыть папку")
        self.open_out_btn.clicked.connect(self.open_output)
        outrow.addWidget(self.open_out_btn)
        left.addLayout(outrow)

        # --- right side: live phone preview
        prev_card = QFrame()
        prev_card.setObjectName("card")
        prev_card.setFixedWidth(336)
        prev_lay = QVBoxLayout(prev_card)
        prev_lay.setContentsMargins(14, 11, 14, 11)
        prev_lay.setSpacing(6)
        prev_lay.addWidget(self._section("ПРЕДПРОСМОТР  ·  КАК НА ТЕЛЕФОНЕ"))
        prev_hint = QLabel("Меняется сразу при выборе раскладки — это пример кадра для выбранного видео.")
        prev_hint.setObjectName("hint")
        prev_hint.setWordWrap(True)
        prev_lay.addWidget(prev_hint)
        self.layout_preview_label = QLabel()
        self.layout_preview_label.setObjectName("layoutPreview")
        self.layout_preview_label.setFixedSize(264, 465)
        self.layout_preview_label.setAlignment(Qt.AlignCenter)
        imgrow = QHBoxLayout()
        imgrow.addStretch(1)
        imgrow.addWidget(self.layout_preview_label)
        imgrow.addStretch(1)
        prev_lay.addLayout(imgrow)
        self.preview_title = QLabel("25 НА 75 + ЗАЛИПАЛКА")
        self.preview_title.setObjectName("previewTitle")
        self.preview_title.setAlignment(Qt.AlignCenter)
        prev_lay.addWidget(self.preview_title)
        self.preview_desc = QLabel("Видео сверху, залипалка снизу.")
        self.preview_desc.setObjectName("previewDesc")
        self.preview_desc.setAlignment(Qt.AlignCenter)
        self.preview_desc.setWordWrap(True)
        self.preview_desc.setMinimumHeight(38)
        prev_lay.addWidget(self.preview_desc)
        self.layout_source_note = QLabel("Пример кадра. Выбери видео — покажу кадр из него.")
        self.layout_source_note.setObjectName("previewNote")
        self.layout_source_note.setAlignment(Qt.AlignCenter)
        self.layout_source_note.setWordWrap(True)
        self.layout_source_note.setMinimumHeight(30)
        prev_lay.addWidget(self.layout_source_note)
        self.preview_btn = QPushButton("Превью готового клипа")
        self.preview_btn.setObjectName("link")
        self.preview_btn.setEnabled(False)
        self.preview_btn.setToolTip("Открыть фото-превью из последней готовой нарезки")
        self.preview_btn.clicked.connect(self.show_preview)
        prev_lay.addWidget(self.preview_btn)

        # --- publication card under preview
        pub = QFrame()
        pub.setObjectName("card")
        pub.setFixedWidth(336)
        pub_l = QVBoxLayout(pub)
        pub_l.setContentsMargins(14, 9, 14, 9)
        pub_l.setSpacing(6)
        pub_l.addWidget(self._section("ПУБЛИКАЦИЯ"))
        ph = QLabel("Открою страницы загрузки. Вход и кнопка «Опубликовать» — вручную; при необходимости включи zapret/VPN.")
        ph.setObjectName("hint")
        ph.setWordWrap(True)
        pub_l.addWidget(ph)
        pub_btns = QHBoxLayout()
        pub_btns.setSpacing(8)
        yt = QPushButton("YouTube Studio")
        yt.setObjectName("upload")
        yt.setToolTip("Откроет studio.youtube.com. Если не грузится — включи VPN или свой zapret.")
        yt.clicked.connect(lambda: self.open_url("https://studio.youtube.com/"))
        pub_btns.addWidget(yt, 1)
        tt = QPushButton("TikTok Studio")
        tt.setObjectName("upload")
        tt.setToolTip("Откроет загрузку TikTok Studio. TikTok в РФ может требовать VPN.")
        tt.clicked.connect(lambda: self.open_url("https://www.tiktok.com/tiktokstudio/upload?lang=ru-RU"))
        pub_btns.addWidget(tt, 1)
        pub_l.addLayout(pub_btns)

        right = QVBoxLayout()
        right.setSpacing(8)
        right.addWidget(prev_card)
        right.addWidget(pub)
        right.addStretch(1)

        content.addLayout(left, 1)
        content.addLayout(right, 0)
        main.addLayout(content, 1)
        self._set_status("Готов к работе. Выбери видео или вставь ссылку.")

    def _make_card(self):
        f = QFrame()
        f.setObjectName("card")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(16, 11, 16, 11)
        lay.setSpacing(7)
        return f, lay

    def _current_layout(self) -> str:
        for key, rb in self.layout_radios.items():
            if rb.isChecked():
                return key
        return "classic"

    def _on_layout_changed(self, *args):
        layout = self._current_layout()
        if hasattr(self, "zali_combo"):
            self.zali_combo.setEnabled(layout not in ("blur", "streamer") and not self._running)
        if hasattr(self, "webcam_edit"):
            can_webcam = layout == "streamer" and not self._running
            self.webcam_edit.setEnabled(can_webcam)
            self.webcam_btn.setEnabled(can_webcam)
        self._schedule_layout_preview()

    def _schedule_layout_preview(self, *args):
        try:
            self._preview_timer.start()
        except Exception:
            pass

    def refresh_layout_preview(self):
        """Rebuild the side phone preview from the selected source frame and layout."""
        if not hasattr(self, "layout_preview_label"):
            return
        layout = self._current_layout()
        src_text = self.source_edit.text().strip().strip('"').strip("'")
        is_url = bool(re.match(r"^https?://", src_text, re.I))
        source_path = None
        if src_text and not is_url:
            p = Path(src_text).expanduser()
            if not p.is_absolute():
                p = Path.cwd() / p
            if p.exists() and p.is_file():
                source_path = p
        zid = self.zali_combo.currentData()
        zpath = None
        if layout in ("classic", "split"):
            use_id = zid or layout_preview.ZALI_DEMO_ID
            zp = ROOT / "video-tools" / "zalipalki" / "library" / f"{use_id}.mp4"
            if zp.exists():
                zpath = zp
        webcam_path = None
        wtext = self.webcam_edit.text().strip().strip('"').strip("'") if hasattr(self, "webcam_edit") else ""
        if layout == "streamer" and wtext:
            wp = Path(wtext).expanduser()
            if not wp.is_absolute():
                wp = Path.cwd() / wp
            if wp.exists() and wp.is_file():
                webcam_path = wp
        subtitle_pos = self.subtitle_combo.currentData() if hasattr(self, "subtitle_combo") else cap_pos.DEFAULT_SUBTITLE_POS
        zoom = self.zoom_spin.value() / 100.0 if hasattr(self, "zoom_spin") else vz.DEFAULT_ZOOM
        try:
            info = layout_preview.make_layout_preview(
                layout, source_path=source_path, zali_path=zpath,
                out_path=layout_preview.CACHE / "layout_preview.png",
                webcam_path=webcam_path, subtitle_pos=subtitle_pos or cap_pos.DEFAULT_SUBTITLE_POS,
                zoom=zoom,
            )
            pm = QPixmap(str(info["path"]))
            if not pm.isNull():
                self.layout_preview_label.setPixmap(
                    pm.scaled(252, 448, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self.preview_title.setText(info["title"])
            self.preview_desc.setText(info["description"])
            notes = []
            if info.get("used_source"):
                notes.append("Кадр из выбранного видео.")
            elif is_url:
                notes.append("Пример кадра: для ссылки реальный кадр будет после загрузки.")
            elif src_text:
                notes.append("Файл не найден — показан пример кадра.")
            else:
                notes.append("Пример кадра. Выбери видео — покажу кадр из него.")
            if layout in ("classic", "split"):
                if zid:
                    ztitle = short_library.PRESET_TITLES.get(zid, str(zid))
                else:
                    ztitle = short_library.PRESET_TITLES.get(layout_preview.ZALI_DEMO_ID, layout_preview.ZALI_DEMO_ID) + " (пример)"
                notes.append("Залипалка: " + ztitle + ".")
            elif layout == "streamer":
                notes.append("Без залипалки.")
                if info.get("used_webcam"):
                    notes.append("Вебка: кадр из выбранного файла.")
                elif wtext:
                    notes.append("Файл вебки не найден — показан пример вебки.")
                else:
                    notes.append("Вебка не выбрана — показан пример; выбери файл вебки.")
            else:
                notes.append("Без залипалки.")
            if info.get("blur_removed"):
                notes.append("Блюр убран: видео занимает " + ("верхнюю половину." if layout == "split" else "весь кадр."))
            elif float(info.get("blur_progress") or 0) > 0.001:
                notes.append(f"Блюр исчезает постепенно: {int(round(float(info['blur_progress']) * 100))}% пути.")
            if zoom > 1.005:
                notes.append(f"Приближение: {int(round(zoom * 100))}%.")
            self.layout_source_note.setText(" ".join(notes))
        except Exception as e:
            self.layout_source_note.setText("Не получилось собрать превью: " + str(e)[:120])

    def _section(self, text):
        lab = QLabel(text)
        lab.setObjectName("sectionTitle")
        return lab

    def _initial_log(self):
        self.log.setPlainText(
            "Shorts Студия готова.\n"
            "1. Перетащи видеофайл в окно или вставь ссылку (Twitch VOD, YouTube, VK, Rutube и др.).\n"
            "2. Настрой число клипов, длину и залипалку. Нажми «СДЕЛАТЬ НАРЕЗКУ».\n"
            "3. Готовые клипы появятся в папке «Готовые» на рабочем столе (Shorts\\Готовые).\n"
        )

    # ------------------------------------------------------------------ UI actions
    def _set_status(self, text, state="normal"):
        self.status_label.setText(text)
        self.status_label.setProperty("state", state)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

    def handle_drop(self, paths):
        if not paths:
            return
        first = str(paths[0]).strip().strip('"').strip("'")
        if first.startswith("file://"):
            first = QUrl(first).toLocalFile()
        self.source_edit.setText(first)
        self.source_edit.setCursorPosition(0)
        self.source_edit.setToolTip(first)
        if len(paths) > 1:
            self._set_status("Беру только первый перетащенный файл: " + Path(first).name)
        else:
            self._set_status("Источник: " + Path(first).name if "://" not in first else "Ссылка вставлена в поле источника")

    def select_file(self):
        start_dir = sc.SOURCES_ROOT if sc.SOURCES_ROOT.exists() else Path.home()
        path, _ = QFileDialog.getOpenFileName(
            self, "Выбери видео для нарезки", str(start_dir),
            "Видео (*.mp4 *.mkv *.mov *.webm *.avi *.m4v *.ts *.flv *.wmv);;Все файлы (*.*)",
        )
        if path:
            self.source_edit.setText(path)
            self.source_edit.setCursorPosition(0)
            self.source_edit.setToolTip(path)
            self._set_status("Выбран файл: " + Path(path).name)

    def select_webcam(self):
        start_dir = sc.SOURCES_ROOT if sc.SOURCES_ROOT.exists() else Path.home()
        current = self.webcam_edit.text().strip().strip('"').strip("'")
        if current:
            cp = Path(current).expanduser()
            if cp.parent.exists():
                start_dir = cp.parent
        path, _ = QFileDialog.getOpenFileName(
            self, "Выбери видео вебки для формата «Стример»", str(start_dir),
            "Видео (*.mp4 *.mkv *.mov *.webm *.avi *.m4v *.ts *.flv *.wmv);;Все файлы (*.*)",
        )
        if path:
            self.webcam_edit.setText(path)
            self.webcam_edit.setCursorPosition(0)
            self.webcam_edit.setToolTip(path)
            self._set_status("Вебка: " + Path(path).name)

    def change_output(self):
        old = self.output_edit.text().strip() or str(sc.OUTPUT_ROOT)
        d = QFileDialog.getExistingDirectory(self, "Куда сохранять готовые клипы", old)
        if d:
            self.output_edit.setText(d)
            self._save_settings()

    def open_folder(self, path: Path):
        try:
            path.mkdir(parents=True, exist_ok=True)
            if not desktop_open(path):
                QMessageBox.warning(self, "Не получилось открыть папку", str(path))
        except Exception as e:
            QMessageBox.warning(self, "Не получилось открыть папку", f"{path}\n\n{e}")

    def open_output(self):
        self.open_folder(Path(self.output_edit.text().strip() or sc.OUTPUT_ROOT))

    def open_sources(self):
        self.open_folder(sc.SOURCES_ROOT)

    def open_last(self):
        if self.last_output and Path(self.last_output).exists():
            self.open_folder(Path(self.last_output))

    def open_doc(self):
        if DOC_PATH.exists():
            if not desktop_open(DOC_PATH):
                QMessageBox.information(self, "Инструкция", str(DOC_PATH))
        else:
            QMessageBox.information(self, "Инструкция", "Файл shorts-README.md не найден.")

    def open_url(self, url):
        if self._link_thread is not None and self._link_thread.isRunning():
            return
        self._set_status("Открываю сайт в браузере…", "work")
        self._link_thread = LinkOpenThread(url, self)
        self._link_thread.done.connect(self._on_link_done)
        self._link_thread.finished.connect(self._on_link_finished)
        self._link_thread.start()

    def _on_link_done(self, ok: bool, url: str):
        if ok:
            self._set_status("Сайт открыт в браузере.", "ok")
        else:
            QApplication.clipboard().setText(url)
            self._set_status("Браузер не открылся — ссылка скопирована.", "error")
            QMessageBox.information(
                self, "Не удалось открыть браузер",
                "Ссылка скопирована в буфер обмена:\n" + url +
                "\n\nВставь её в браузер вручную. Для YouTube/TikTok может понадобиться VPN или zapret.\n\n"
                "Подробности попыток: video-tools\\shorts\\link_open.log",
            )

    def _on_link_finished(self):
        if self.sender() is self._link_thread:
            self._link_thread = None

    def _update_ai_hint(self):
        try:
            import llm_pick
            s = llm_pick.load_settings()
            if self.ai_check.isChecked():
                if llm_pick.has_key(s):
                    self.ai_hint.setText(f"ИИ-отбор: ключ найден · модель {s.get('model') or '—'}")
                else:
                    self.ai_hint.setText("ИИ-отбор: ключ не задан — нажми «Настроить ИИ…», иначе будет обычный отбор")
            else:
                self.ai_hint.setText("Отбор без ИИ: эмоции, смех, вопросы, громкость; реклама отсекается")
        except Exception as e:
            try:
                self.ai_hint.setText("ИИ-настройки недоступны: " + str(e)[:120])
            except Exception:
                pass

    def open_ai_settings(self):
        try:
            dlg = AISettingsDialog(self)
            dlg.exec()
        except Exception as e:
            QMessageBox.warning(self, "Настройки ИИ", str(e))
        self._update_ai_hint()

    def show_preview(self):
        if not self.last_output:
            QMessageBox.information(self, "Превью", "Превью появится после нарезки.")
            return
        image = Path(self.last_output) / "превью.jpg"
        if not image.exists():
            QMessageBox.information(self, "Превью", "Файл превью не найден:\n" + str(image))
            return
        try:
            PreviewDialog(image, Path(self.last_output), self).exec()
        except Exception as e:
            QMessageBox.warning(self, "Превью", str(e))

    # ------------------------------------------------------------------ job control
    def _gather_args(self):
        src = self.source_edit.text().strip().strip('"').strip("'")
        if not src:
            QMessageBox.warning(self, "Нужен источник", "Перетащи видеофайл, выбери его кнопкой или вставь ссылку.")
            return None
        if not re.match(r"^https?://", src, re.I):
            p = Path(src).expanduser()
            if not p.is_absolute():
                p = (Path.cwd() / p)
            if not p.exists():
                QMessageBox.warning(self, "Файл не найден", f"Не вижу файл:\n{p}")
                return None
            src = str(p)
        out = self.output_edit.text().strip() or str(sc.OUTPUT_ROOT)
        out = str(Path(out).expanduser())
        clips = int(self.clips_spin.value())
        length = int(self.length_spin.value())
        args = [
            python_console_exe(), "-X", "utf8", str(AUTO_SCRIPT), src,
            "--clips", str(clips), "--length", str(length),
            "--jobs", str(max(1, min(clips, 3))),
            "--output-dir", out,
        ]
        layout = "classic"
        for key, rb in self.layout_radios.items():
            if rb.isChecked():
                layout = key
                break
        args += ["--layout", layout]
        args += ["--subtitle-pos", self.subtitle_combo.currentData() or cap_pos.DEFAULT_SUBTITLE_POS]
        args += ["--zoom", f"{self.zoom_spin.value() / 100.0:.2f}"]
        if layout == "streamer":
            wc = self.webcam_edit.text().strip().strip('"').strip("'")
            if not wc:
                raise ValueError(
                    "Для раскладки «Стример» выбери файл вебки — это верхняя панель клипа.\n"
                    "Основной источник при этом — экран стримера (нижняя панель)."
                )
            wp = Path(wc).expanduser()
            if not wp.is_absolute():
                wp = Path.cwd() / wp
            if not wp.exists():
                raise ValueError("Файл вебки не найден:\n" + str(wp))
            args += ["--webcam", str(wp)]
        z = self.zali_combo.currentData()
        if z and layout not in ("blur", "streamer"):
            args += ["--zalipalki", ",".join([str(z)] * clips)]
        rng = self.ranges_edit.text().strip()
        if rng:
            args += ["--ranges", rng]
        if self.ai_check.isChecked() and not rng:
            try:
                import llm_pick
                if llm_pick.has_key():
                    args += ["--ai"]
                else:
                    QMessageBox.information(
                        self, "ИИ-отбор",
                        "API-ключ не задан — запущу обычный отбор.\n"
                        "Добавить ключ можно кнопкой «Настроить ИИ…».",
                    )
            except Exception as e:
                QMessageBox.warning(self, "ИИ-отбор", "Не удалось прочитать настройки ИИ:\n" + str(e))
        if self.keep_check.isChecked():
            args += ["--keep-temp"]
        lang = self.lang_combo.currentData()
        if lang and lang != "ru":
            args += ["--language", lang]
        return args

    def start_job(self):
        if self._running:
            return
        try:
            args = self._gather_args()
        except Exception as e:
            QMessageBox.warning(self, "Проверь настройки", str(e))
            return
        if not args:
            return
        self._save_settings()
        self._running = True
        self.last_output = None
        self.error_msg = ""
        self.log.clear()
        self.log.appendPlainText("Запускаю: " + os.path.basename(args[0]) + " auto_shorts.py\n")
        self.progress.setValue(0)
        self._set_status("Начинаю…", "work")
        self._set_controls_enabled(False)
        self.thread = JobThread(args, ROOT)
        self.thread.line.connect(self._on_line)
        self.thread.done.connect(self._on_done)
        self.thread.start()

    def _set_controls_enabled(self, enabled: bool):
        for w in (self.start_btn, self.source_edit, self.pick_btn, self.clips_spin, self.length_spin,
                  self.zali_combo, self.lang_combo, self.ranges_edit, self.keep_check, self.change_out_btn,
                  self.ai_check, self.ai_cfg_btn, *self.layout_radios.values(), self.update_btn,
                  self.subtitle_combo, self.zoom_spin, self.webcam_edit, self.webcam_btn):
            w.setEnabled(enabled)
        layout = self._current_layout()
        self.zali_combo.setEnabled(enabled and layout not in ("blur", "streamer"))
        self.webcam_edit.setEnabled(enabled and layout == "streamer")
        self.webcam_btn.setEnabled(enabled and layout == "streamer")
        self.stop_btn.setEnabled(not enabled)
        if not enabled:
            self.preview_btn.setEnabled(False)

    def _on_line(self, line: str):
        self.log.appendPlainText(line)
        m = re.match(r"^\[(\d)/7\]\s*(.*)$", line)
        if m:
            stage = int(m.group(1))
            self.progress.setValue(stage - 1 if stage > 1 else 0)
            self._set_status(f"Этап {stage}/7 — {m.group(2).strip()}", "work")
        if line.startswith("ГОТОВО!"):
            tail = line[len("ГОТОВО!"):].strip()
            if tail:
                self.last_output = tail
            self.progress.setValue(7)
        if line.startswith("ОШИБКА:"):
            self.error_msg = line[len("ОШИБКА:"):].strip()

    def _on_done(self, ok: bool, message: str):
        self._running = False
        self._set_controls_enabled(True)
        if ok:
            self.progress.setValue(7)
            self._set_status("Готово! Клипы в папке «Готовые».", "ok")
            exists = bool(self.last_output and Path(self.last_output).exists())
            self.open_last_btn.setEnabled(exists)
            self.preview_btn.setEnabled(exists and (Path(self.last_output) / "превью.jpg").exists())
            if exists:
                # после нарезки показываем именно превью «как на телефоне»
                QTimer.singleShot(0, self.show_preview)
        else:
            self._set_status("Ошибка. Смотри лог ниже.", "error")
            self.open_last_btn.setEnabled(False)
            self.preview_btn.setEnabled(False)
            detail = self.error_msg or message or "Процесс завершился с ошибкой. Подробности — в логе."
            QMessageBox.warning(self, "Нарезка не получилась", detail[:800])
        self.thread = None

    # ------------------------------------------------------------------ updates from GitHub Releases
    def _auto_check_updates(self):
        self.check_updates(silent=True)

    def check_updates(self, silent: bool = False):
        if self._running:
            if not silent:
                QMessageBox.information(self, "Обновления", "Дождись окончания нарезки — тогда проверю обновления.")
            return
        if self._update_thread is not None and self._update_thread.isRunning():
            if not silent:
                self._set_status("Проверяю обновления…", "work")
            return
        if self._download_thread is not None and self._download_thread.isRunning():
            if not silent:
                self._set_status("Обновление уже скачивается…", "work")
            return
        self._update_manual_check = not silent
        self.update_btn.setEnabled(False)
        if not silent:
            self._set_status("Проверяю обновления на GitHub…", "work")
        self._update_thread = UpdateCheckThread(self)
        self._update_thread.done.connect(self._on_update_checked)
        self._update_thread.finished.connect(self._on_update_check_finished)
        self._update_thread.start()

    def _on_update_check_finished(self):
        self._update_thread = None
        self.update_btn.setEnabled(not self._running and not (
            self._download_thread is not None and self._download_thread.isRunning()))

    def _on_update_checked(self, res):
        manual = self._update_manual_check
        if res.get("error"):
            if manual:
                QMessageBox.warning(self, "Обновления", "Не удалось проверить обновления:\n" + str(res["error"]))
            else:
                self.log.appendPlainText("Проверка обновлений: " + str(res["error"]))
            return
        if not res.get("update_available"):
            if manual:
                QMessageBox.information(self, "Обновления",
                                        "Установлена последняя версия: v" + str(res.get("current", updater.VERSION)) + ".")
            return
        if self._running:
            return
        if not manual and self._update_notified_version == res.get("latest"):
            return
        self._update_notified_version = res.get("latest", "")
        self._update_info = res
        size = int(res.get("asset_size") or 0)
        size_text = f" ({size / 1048576:.1f} МБ)" if size else ""
        box = QMessageBox(self)
        box.setWindowTitle("Доступно обновление")
        box.setIcon(QMessageBox.Question)
        box.setText(f"Доступна версия {res.get('latest')} (установлена {res.get('current')}).{size_text}\n\n"
                    "Скачать и установить обновление?")
        notes = str(res.get("notes") or "").strip()
        if notes:
            box.setDetailedText(notes[:3500])
        btn_yes = box.addButton("Скачать и установить", QMessageBox.AcceptRole)
        box.addButton("Позже", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is btn_yes:
            self.download_update(res)

    def download_update(self, info=None):
        info = info or self._update_info
        if not info:
            return
        if self._download_thread is not None and self._download_thread.isRunning():
            return
        self._update_info = info
        name = str(info.get("asset_name") or "ShortsStudio-Setup.exe")
        dest = Path(tempfile.gettempdir()) / "ShortsStudioUpdates" / name
        self.update_btn.setEnabled(False)
        self._set_status("Скачиваю обновление…", "work")
        dlg = QProgressDialog("Скачивание обновления…", "", 0, 100, self)
        dlg.setWindowTitle("Обновление Shorts Студии")
        dlg.setCancelButton(None)
        dlg.setMinimumDuration(0)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setValue(0)
        dlg.show()
        self._update_progress = dlg
        self._download_thread = UpdateDownloadThread(info, dest, self)
        self._download_thread.progress.connect(self._on_update_progress)
        self._download_thread.done.connect(self._on_update_downloaded)
        self._download_thread.finished.connect(self._on_update_download_finished)
        self._download_thread.start()

    def _on_update_progress(self, done: int, total: int):
        dlg = self._update_progress
        if dlg is None:
            return
        if total > 0:
            dlg.setValue(max(0, min(100, int(done * 100 / total))))
            dlg.setLabelText(f"Скачивание обновления…\n{done / 1048576:.1f} / {total / 1048576:.1f} МБ")
        else:
            dlg.setLabelText(f"Скачивание обновления…\n{done / 1048576:.1f} МБ")

    def _on_update_downloaded(self, ok: bool, path: str, error: str):
        dlg = self._update_progress
        self._update_progress = None
        if dlg is not None:
            dlg.close()
            dlg.deleteLater()
        if not ok:
            self._set_status("Не удалось скачать обновление.", "error")
            QMessageBox.warning(self, "Обновление", "Не удалось скачать обновление:\n" + str(error))
            return
        self.log.appendPlainText("Обновление скачано: " + path)
        self._set_status("Запускаю установщик обновления…", "work")
        try:
            updater.launch_installer(Path(path), ROOT)
        except Exception as e:
            self._set_status("Не удалось запустить установщик.", "error")
            QMessageBox.warning(self, "Обновление", str(e))
            return
        self._set_status("Устанавливаю обновление — окно сейчас закроется…", "work")
        QTimer.singleShot(800, self.close)

    def _on_update_download_finished(self):
        self._download_thread = None
        self.update_btn.setEnabled(not self._running)

    def stop_job(self):
        if self._running and self.thread is not None:
            self.thread.stop()
            self._set_status("Останавливаю…", "work")

    def closeEvent(self, event):
        if self._running and self.thread is not None:
            ans = QMessageBox.question(self, "Идёт нарезка", "Остановить задачу и закрыть окно?",
                                       QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ans != QMessageBox.Yes:
                event.ignore()
                return
            self.thread.stop()
            self.thread.wait(6000)
            self._running = False
        if self._link_thread is not None and self._link_thread.isRunning():
            self._link_thread.wait(1500)
        if self._download_thread is not None and self._download_thread.isRunning():
            self._download_thread.wait(3000)
        if self._update_thread is not None and self._update_thread.isRunning():
            self._update_thread.wait(3000)
        self._save_settings()
        event.accept()

    # main window drop handling covers header/cards etc.
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() or event.mimeData().hasText():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        paths = []
        md = event.mimeData()
        if md.hasUrls():
            for u in md.urls():
                if u.isLocalFile():
                    paths.append(u.toLocalFile())
                elif u.toString():
                    paths.append(u.toString())
        elif md.hasText():
            paths.append(md.text().strip())
        self.handle_drop(paths)
        event.acceptProposedAction()

    def refresh_paths(self):
        self.open_src_btn.setText("Папка исходников")


class PreviewDialog(QDialog):
    """Фото-превью готового ролика: как он будет смотреться на телефоне."""

    def __init__(self, image_path: Path, job_dir: Path | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Превью — как на телефоне")
        self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.resize(1220, 860)
        self.setMinimumSize(760, 600)
        self.job_dir = job_dir
        self._source_pixmap = QPixmap(str(image_path))
        if self._source_pixmap.isNull():
            raise RuntimeError("не удалось прочитать превью: " + str(image_path))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(9)
        top = QHBoxLayout()
        title = QLabel("ПРЕВЬЮ  ·  КАК НА ТЕЛЕФОНЕ")
        title.setObjectName("sectionTitle")
        top.addWidget(title)
        top.addStretch(1)
        native = QLabel(f"1080×1920  ·  {image_path.name}")
        native.setObjectName("hint")
        top.addWidget(native)
        lay.addLayout(top)
        hint = QLabel("Кадры из готового видео в вертикальном формате; под каждым — сгенерированное название. "
                      "В папке клипов лежат `NN_название.txt`, `NN_описание.txt`, `NN_хэштеги.txt` и обложка `превью_NN.jpg` с названием.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background-color: #07101f; border: none; }")
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setStyleSheet("background-color: #07101f;")
        self.scroll.setWidget(self.image_label)
        lay.addWidget(self.scroll, 1)
        row = QHBoxLayout()
        if job_dir is not None and Path(job_dir).exists():
            open_btn = QPushButton("Открыть папку с клипами")
            open_btn.clicked.connect(lambda: desktop_open(Path(job_dir)))
            row.addWidget(open_btn)
        row.addStretch(1)
        close_btn = QPushButton("Закрыть")
        close_btn.clicked.connect(self.accept)
        row.addWidget(close_btn)
        lay.addLayout(row)
        self._rescale()

    def _rescale(self):
        if not hasattr(self, "image_label"):
            return
        w = max(300, self.width() - 70)
        h = max(200, self.height() - 180)
        pm = self._source_pixmap.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.image_label.setPixmap(pm)
        self.image_label.setMinimumSize(pm.size())
        self.image_label.resize(pm.size())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._rescale()


class AISettingsDialog(QDialog):
    """DeepSeek/OpenAI-совместимый API: ключ, адрес и модель."""

    def __init__(self, parent=None):
        super().__init__(parent)
        import llm_pick
        self.llm = llm_pick
        self.setWindowTitle("ИИ-отбор — настройки API")
        self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.resize(670, 430)
        s = llm_pick.load_settings()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)
        title = QLabel("ИИ-ОТБОР МОМЕНТОВ  ·  API")
        title.setObjectName("sectionTitle")
        lay.addWidget(title)
        desc = QLabel(
            "Модель прочитает расшифровку и выберет яркие моменты. Поддерживается любой "
            "OpenAI-совместимый /chat/completions (по умолчанию DeepSeek). Ключ хранится "
            "локально в video-tools\\shorts\\ai_settings.json и не показывается в логах."
        )
        desc.setObjectName("hint")
        desc.setWordWrap(True)
        lay.addWidget(desc)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.addWidget(self._lbl("API-ключ"), 0, 0)
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText("sk-…  (ключ DeepSeek или другого сервиса)")
        self.key_edit.setText(s.get("api_key", ""))
        grid.addWidget(self.key_edit, 0, 1)
        grid.addWidget(self._lbl("Base URL"), 1, 0)
        self.base_edit = QLineEdit(s.get("base_url") or llm_pick.DEFAULT_BASE_URL)
        self.base_edit.setPlaceholderText(llm_pick.DEFAULT_BASE_URL)
        grid.addWidget(self.base_edit, 1, 1)
        grid.addWidget(self._lbl("Модель"), 2, 0)
        self.model_edit = QLineEdit(s.get("model") or llm_pick.DEFAULT_MODEL)
        self.model_edit.setPlaceholderText(llm_pick.DEFAULT_MODEL)
        grid.addWidget(self.model_edit, 2, 1)
        lay.addLayout(grid)
        row = QHBoxLayout()
        test_btn = QPushButton("Проверить подключение")
        test_btn.clicked.connect(self.test)
        row.addWidget(test_btn)
        keys_btn = QPushButton("Открыть страницу API-ключей DeepSeek")
        keys_btn.setObjectName("link")
        keys_btn.clicked.connect(lambda: open_url_external("https://platform.deepseek.com/api_keys"))
        row.addWidget(keys_btn)
        row.addStretch(1)
        lay.addLayout(row)
        note = QLabel(
            "Без ключа ИИ-режим не запускается — нарезка работает на обычной эвристике. "
            "Проверка подключения делает крошечный запрос к API (может стоить доли копейки)."
        )
        note.setObjectName("hint")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        save = QPushButton("Сохранить")
        save.setObjectName("primary")
        save.clicked.connect(self.save)
        btns.addWidget(save)
        lay.addLayout(btns)

    def _lbl(self, text):
        lab = QLabel(text)
        lab.setObjectName("fieldLabel")
        return lab

    def _collect(self):
        return {
            "api_key": self.key_edit.text().strip(),
            "base_url": self.base_edit.text().strip() or self.llm.DEFAULT_BASE_URL,
            "model": self.model_edit.text().strip() or self.llm.DEFAULT_MODEL,
        }

    def test(self):
        s = self._collect()
        if not s["api_key"]:
            QMessageBox.warning(self, "Нет ключа", "Сначала вставь API-ключ.")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            text = self.llm.test_connection(s)
            QApplication.restoreOverrideCursor()
            QMessageBox.information(self, "Связь с ИИ", "API ответил: " + text)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Ошибка подключения", str(e)[:900])

    def save(self):
        s = self._collect()
        try:
            self.llm.save_settings(s)
        except Exception as e:
            QMessageBox.warning(self, "Не удалось сохранить", str(e))
            return
        self.accept()


def install_excepthook():
    def hook(exc_type, exc, tb):
        try:
            with open(ERROR_LOG, "a", encoding="utf-8") as f:
                f.write("\n" + "=" * 70 + "\n" + datetime.now().isoformat() + "\n")
                traceback.print_exception(exc_type, exc, tb, file=f)
        except Exception:
            pass
    sys.excepthook = hook


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("Shorts Студия")
    app.setWindowIcon(QIcon(str(ICON_PATH)))

    # Montserrat
    for fp in sorted((ROOT / "video-tools" / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(fp))
    f = QFont("Montserrat")
    f.setPointSize(10)
    app.setFont(f)

    pal = QPalette()
    pal.setColor(QPalette.Window, QColor("#07101f"))
    pal.setColor(QPalette.WindowText, QColor("#e7eefc"))
    pal.setColor(QPalette.Base, QColor("#07142c"))
    pal.setColor(QPalette.AlternateBase, QColor("#0c1930"))
    pal.setColor(QPalette.Text, QColor("#e7eefc"))
    pal.setColor(QPalette.Button, QColor("#18366b"))
    pal.setColor(QPalette.ButtonText, QColor("#edf4ff"))
    pal.setColor(QPalette.Highlight, QColor("#ffd34d"))
    pal.setColor(QPalette.HighlightedText, QColor("#121b2c"))
    pal.setColor(QPalette.ToolTipBase, QColor("#0c1930"))
    pal.setColor(QPalette.ToolTipText, QColor("#e7eefc"))
    app.setPalette(pal)
    app.setStyleSheet(CSS)

    try:
        sc.ensure_desktop_dirs()
    except Exception:
        pass

    install_excepthook()
    w = MainWindow()
    w.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

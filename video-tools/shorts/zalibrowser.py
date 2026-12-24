"""Headless Chrome controller for the MIT-licensed zalipalki generator.

Runs the already-built static site from a local HTTP server and talks CDP over a
local websocket. No third-party browser-automation dependency is required.
"""
from __future__ import annotations

import functools
import glob
import http.server
import json
import os
import base64
import socket
import subprocess
import threading
import time
import urllib.request

from websockets.sync.client import connect

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
SITE_DIR = os.path.abspath(os.path.join("video-tools", "external", "zalipalki-site"))


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args, **kwargs):
        pass


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class ZalipalkiBrowser:
    def __init__(self, profile_dir: str, download_dir: str, log_path: str | None = None, headless: bool = True):
        self.profile_dir = os.path.abspath(profile_dir)
        self.download_dir = os.path.abspath(download_dir)
        os.makedirs(self.profile_dir, exist_ok=True)
        os.makedirs(self.download_dir, exist_ok=True)
        self.log_path = os.path.abspath(log_path) if log_path else os.path.join(self.profile_dir, "chrome.log")
        self.headless = headless
        self.server = None
        self.chrome = None
        self.ws = None
        self._msg_id = 0
        self.events: list[dict] = []

    # ---- lifecycle ----
    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.close()

    def start(self):
        handler = functools.partial(QuietHandler, directory=SITE_DIR)
        self.server = _Server(("127.0.0.1", 0), handler)
        self.site_port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

        self.cdp_port = free_port()
        args = [
            CHROME,
            "--headless=new" if self.headless else "--new-window",
            f"--remote-debugging-port={self.cdp_port}",
            "--remote-allow-origins=*",
            f"--user-data-dir={self.profile_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            "--no-sandbox",
            "--disable-crash-reporter",
            "--disable-breakpad",
            "--noerrdialogs",
            "--autoplay-policy=no-user-gesture-required",
            "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
            "--disable-features=CalculateNativeWinOcclusion",
            "--disable-popup-blocking",
            "--window-size=1400,1000",
            "about:blank",
        ]
        logf = open(self.log_path, "w", encoding="utf-8", errors="replace")
        self.chrome = subprocess.Popen(args, stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        self._logf = logf

        deadline = time.time() + 40
        target = None
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.cdp_port}/json/list", timeout=2) as r:
                    targets = json.load(r)
                pages = [t for t in targets if t.get("type") == "page"]
                if pages:
                    target = pages[0]
                    break
            except Exception:
                pass
            time.sleep(0.25)
        if not target:
            self.close()
            raise RuntimeError("Chrome DevTools endpoint did not come up")
        self.ws = connect(target["webSocketDebuggerUrl"], max_size=None, open_timeout=15, close_timeout=3)
        url = f"http://127.0.0.1:{self.site_port}/index.html"
        self.navigate(url)
        self.wait_for("() => window.__stage && document.querySelectorAll('.card').length > 0", timeout=30)
        # wait for fonts (best effort; don't fail if Google Fonts is slow)
        try:
            self.evaluate("document.fonts.ready.then(() => true)")
        except Exception:
            pass
        time.sleep(0.7)

    def close(self):
        try:
            if self.ws is not None:
                try:
                    self.cmd("Browser.close", timeout=4)
                except Exception:
                    pass
                try:
                    self.ws.close()
                except Exception:
                    pass
        finally:
            self.ws = None
            if self.chrome is not None and self.chrome.poll() is None:
                try:
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.chrome.pid)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                except Exception:
                    self.chrome.terminate()
            if self.server is not None:
                self.server.shutdown()
                self.server.server_close()
            try:
                self._logf.close()
            except Exception:
                pass

    # ---- CDP primitives ----
    def _send(self, method: str, params: dict | None = None):
        self._msg_id += 1
        mid = self._msg_id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        return mid

    def _recv_until(self, mid: int, timeout: float):
        deadline = time.time() + timeout
        while True:
            remain = deadline - time.time()
            if remain <= 0:
                raise TimeoutError(f"CDP response timeout for message {mid}")
            raw = self.ws.recv(timeout=remain)
            msg = json.loads(raw)
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"CDP error: {msg['error']}")
                return msg.get("result", {})
            if "method" in msg:
                self.events.append(msg)

    def cmd(self, method: str, params: dict | None = None, timeout: float = 30):
        mid = self._send(method, params)
        return self._recv_until(mid, timeout)

    def evaluate(self, expression: str, await_promise: bool = True, timeout: float = 30):
        res = self.cmd("Runtime.evaluate", {
            "expression": expression, "awaitPromise": await_promise, "returnByValue": True,
            "userGesture": True,
        }, timeout=timeout)
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def navigate(self, url: str):
        self.cmd("Page.enable")
        self.cmd("Page.navigate", {"url": url})

    def wait_for(self, js_predicate: str, timeout: float = 60, poll: float = 0.25):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            try:
                last = self.evaluate(f"Boolean(({js_predicate})())")
                if last:
                    return True
            except Exception as e:
                last = e
            time.sleep(poll)
        raise TimeoutError(f"wait_for timed out: {js_predicate}; last={last!r}")

    # ---- generator helpers ----
    def select_preset(self, preset_id: str, seed: int | None = None, randomize: bool = False):
        title = self.evaluate(
            "(() => { const c = [...document.querySelectorAll('.card')].find(x => x.dataset.id === %s);"
            " if (!c) return null; c.click(); return document.querySelector('#pTitle').textContent; })()" % json.dumps(preset_id)
        )
        if not title:
            raise RuntimeError("preset not found: " + preset_id)
        time.sleep(0.25)
        if randomize:
            seed = int(seed or 1)
            self.evaluate("(() => { const s = document.getElementById('seed'); s.value = %d;"
                          " document.getElementById('btnSeedGen').click(); })()" % seed)
            time.sleep(0.35)
        elif seed is not None:
            self.evaluate("(() => { const s = document.getElementById('seed'); s.value = %d;"
                          " s.dispatchEvent(new Event('change', {bubbles:true})); })()" % int(seed))
            time.sleep(0.25)
        return title

    def screenshot_dataurl(self) -> str:
        return self.evaluate("document.querySelector('#main').toDataURL('image/png')")

    def configure_export(self, seconds: float, fps: int = 30, res: int = 1080, area: str = "full", fmt: str = "mp4"):
        js = """
(() => {
  const fps = document.getElementById('exFps'); fps.value = %d; fps.dispatchEvent(new Event('change', {bubbles:true}));
  const res = document.getElementById('exRes'); res.value = %d; res.dispatchEvent(new Event('change', {bubbles:true}));
  const fmt = document.getElementById('exFmt'); fmt.value = %s; fmt.dispatchEvent(new Event('change', {bubbles:true}));
  const area = document.getElementById('exArea'); area.value = %s; area.dispatchEvent(new Event('change', {bubbles:true}));
  const dur = document.getElementById('exDur');
  // the UI tops out at 60 s, but the recorder itself supports any number
  let o = dur.querySelector('option[value="%s"]');
  if (!o) { o = document.createElement('option'); o.value = '%s'; o.textContent = '%s с'; dur.appendChild(o); }
  dur.value = '%s';
  document.getElementById('exAudio').checked = false;
  document.getElementById('exRestart').checked = true;
  return {dur: dur.value, fps: fps.value, res: res.value, area: area.value, fmt: fmt.value};
})()
""" % (fps, res, json.dumps(fmt), json.dumps(area), str(seconds), str(seconds), str(seconds), str(seconds))
        return self.evaluate(js)

    def record(self, seconds: float, out_path: str, timeout_extra: float = 45) -> dict:
        """Click record and wait for the auto-downloaded file; copy it to out_path."""
        ex = self.configure_export(seconds, fps=30, res=1080, area="full", fmt="mp4")
        before = set(os.path.basename(p) for p in glob.glob(os.path.join(self.download_dir, "*")))
        mime = self.evaluate("MediaRecorder.isTypeSupported('video/mp4;codecs=avc1') ? 'mp4' :"
                             " (MediaRecorder.isTypeSupported('video/webm;codecs=vp9') ? 'webm' : 'none')")
        print("  export config:", ex, "mime preference:", mime, flush=True)
        self.evaluate("window.__lastExport = null; document.getElementById('btnRecord').click(); true")
        t0 = time.time()
        last = None
        export = None
        while time.time() - t0 < seconds + timeout_extra:
            try:
                val = self.evaluate("window.__lastExport ? JSON.parse(JSON.stringify(window.__lastExport)) : null")
            except Exception as e:
                val = None
            if val:
                export = val
                break
            if time.time() - t0 > seconds + 4:
                try:
                    badge = self.evaluate("document.getElementById('recBadge').textContent")
                except Exception:
                    badge = ""
                if not badge and time.time() - t0 > seconds + 8:
                    # perhaps finishing; keep polling briefly
                    pass
            time.sleep(0.5)
        if not export:
            raise TimeoutError(f"recording did not finish within {seconds + timeout_extra:.0f}s")
        name = export["name"]
        print("  recorder export:", export, "elapsed %.1fs" % (time.time() - t0), flush=True)
        # Headless Chrome does not reliably save blob downloads, so pull the finished
        # MediaRecorder blob out of the page over CDP in base64 chunks.
        total = self.evaluate(
            "(async () => { const a = document.querySelector('#recResult a[download]');"
            " if (!a) return -1; window.__exportBuf = new Uint8Array(await (await fetch(a.href)).arrayBuffer());"
            " return window.__exportBuf.length; })()", timeout=120,
        )
        if not total or total < 1000:
            raise RuntimeError("recorded blob is missing in page: %r" % (total,))
        data = bytearray()
        offset = 0
        CHUNK = 2 * 1024 * 1024
        while offset < total:
            end = min(total, offset + CHUNK)
            b64 = self.evaluate(
                "(() => { const b = window.__exportBuf.subarray(%d, %d); let s = '';"
                " for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode.apply(null, b.subarray(i, i + 32768));"
                " return btoa(s); })()" % (offset, end), timeout=120,
            )
            data.extend(base64.b64decode(b64))
            offset = end
        print("  blob pulled: %d bytes (recorder reported %d)" % (len(data), export["size"]), flush=True)
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        if os.path.exists(out_path):
            os.remove(out_path)
        with open(out_path, "wb") as f:
            f.write(data)
        print("  saved", out_path, os.path.getsize(out_path), "bytes", flush=True)
        return {"path": os.path.abspath(out_path), "size": os.path.getsize(out_path), "name": name, **export}


if __name__ == "__main__":
    # simple smoke test: load, screenshot the default preset canvas, select a preset
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    with ZalipalkiBrowser("video-tools/shorts/out/zalibrowser/profile",
                          "video-tools/shorts/out/zalibrowser/downloads") as b:
        print("page title:", b.evaluate("document.title"))
        print("presets:", b.evaluate("[...document.querySelectorAll('.card')].map(c=>c.dataset.id).join(',')"))
        print("mime mp4:", b.evaluate("MediaRecorder.isTypeSupported('video/mp4;codecs=avc1')"))
        print("fps label:", b.evaluate("document.querySelector('#fps').textContent"))

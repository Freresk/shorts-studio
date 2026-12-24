"""Create split 7z payload archives and their SHA-256/size manifest."""
from __future__ import annotations

import hashlib
import json
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAYLOAD = HERE / "payload"
ART = HERE / "artifacts"
ART.mkdir(exist_ok=True)
SEVEN = HERE / "tools" / "7zr.exe"
VERSION = "1.1.0"
PREFIX = f"ShortsStudio-Payload-{VERSION}"

GROUPS = {
    "Core": [".python313", "video-tools/shorts", "video-tools/transcribe_media.py",
             "video-tools/fonts", "video-tools/external"],
    "Model-large": ["video-tools/models/faster-whisper-large-v3-turbo"],
    "Model-small": ["video-tools/models/faster-whisper-small"],
    "CUDA": ["video-tools/cuda"],
    "Media": ["video-tools/zalipalki/library", "video-tools/bin"],
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(8 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def main() -> None:
    manifest = []
    for suffix, paths in GROUPS.items():
        dest = ART / f"{PREFIX}-{suffix}.7z"
        if dest.exists():
            # The build is deterministic enough for local rebuilds; remove stale output.
            dest.unlink()
        t = time.time()
        cmd = [str(SEVEN), "a", "-t7z", "-mx=3", "-mmt=on", "-bso0", "-bsp0", str(dest), *paths]
        print("7z", suffix, "start", flush=True)
        r = subprocess.run(cmd, cwd=str(PAYLOAD), capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            print(r.stdout[-2000:])
            print(r.stderr[-2000:])
            raise SystemExit(f"7zr failed for {suffix}: {r.returncode}")
        size = dest.stat().st_size
        digest = sha256(dest)
        item = {"name": dest.name, "size": size, "sha256": digest, "group": suffix,
                "seconds": round(time.time() - t, 1)}
        manifest.append(item)
        print(f"  {dest.name}: {size / 1048576:.1f} MB, sha256={digest[:16]}..., {item['seconds']}s", flush=True)
    (HERE / "payload_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("MANIFEST written", flush=True)


if __name__ == "__main__":
    main()

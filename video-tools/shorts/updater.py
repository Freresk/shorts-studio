"""GitHub Releases updater for Shorts Studio.

The app only reads public GitHub Releases. It downloads the setup executable
listed in the latest release, verifies its SHA-256 when GitHub supplies it,
then starts Inno Setup silently and exits so the files can be replaced.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path

import requests

from version import GITHUB_OWNER, GITHUB_REPO, VERSION

API_LATEST = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases"
ASSET_PREFIX = "ShortsStudio-Setup-"
CHECKSUM_ASSET = "SHA256SUMS.txt"
USER_AGENT = f"ShortsStudio/{VERSION} (+https://github.com/{GITHUB_OWNER}/{GITHUB_REPO})"


class UpdateError(RuntimeError):
    pass


def _headers() -> dict:
    return {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}


def _version_tuple(value: str) -> tuple:
    # v1.2.3, 1.2.3-beta etc. Numeric components are compared.
    nums = [int(x) for x in re.findall(r"\d+", str(value))[:4]]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def is_newer(latest: str, current: str = VERSION) -> bool:
    return _version_tuple(latest) > _version_tuple(current)


def _pick_setup_asset(assets: list, latest: str) -> dict | None:
    candidates = [
        a for a in assets
        if str(a.get("name", "")).lower().startswith(ASSET_PREFIX.lower())
        and str(a.get("name", "")).lower().endswith(".exe")
    ]
    if not candidates:
        return None
    exact = [a for a in candidates if str(a.get("name", "")).lower().endswith(f"-{latest}.exe".lower())]
    if exact:
        return exact[0]
    candidates.sort(key=lambda a: _version_tuple(a.get("name", "")), reverse=True)
    return candidates[0]


def _sha_from_checksums(text: str, filename: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+)$", line)
        if m and m.group(2).strip().lower() == filename.lower():
            return m.group(1).lower()
    return ""


def check_for_update(current: str = VERSION, timeout: float = 15) -> dict:
    """Return information about the latest public release.

    Raises UpdateError with a user-readable message when GitHub is unavailable.
    """
    try:
        r = requests.get(API_LATEST, headers=_headers(), timeout=timeout)
    except requests.RequestException as e:
        raise UpdateError("Нет связи с GitHub: " + str(e)[:180]) from e
    if r.status_code == 404:
        raise UpdateError("Релиз обновлений пока не опубликован.")
    if r.status_code == 403:
        raise UpdateError("GitHub временно ограничил проверку обновлений (лимит запросов).")
    if r.status_code != 200:
        raise UpdateError(f"GitHub ответил кодом {r.status_code}.")
    try:
        release = r.json()
    except ValueError as e:
        raise UpdateError("GitHub вернул неожиданный ответ.") from e

    tag = str(release.get("tag_name") or "").strip()
    latest = tag.lstrip("vV")
    if not latest:
        raise UpdateError("В релизе GitHub не указана версия.")
    result = {
        "current": current,
        "latest": latest,
        "tag": tag,
        "update_available": is_newer(latest, current),
        "html_url": release.get("html_url") or RELEASES_PAGE,
        "notes": str(release.get("body") or "")[:4000],
        "published_at": release.get("published_at") or "",
    }
    if not result["update_available"]:
        return result

    assets = release.get("assets") or []
    asset = _pick_setup_asset(assets, latest)
    if not asset:
        raise UpdateError("В последнем релизе нет установщика ShortsStudio-Setup-*.exe.")
    name = str(asset.get("name") or "")
    url = str(asset.get("browser_download_url") or "")
    if not url:
        raise UpdateError("У установщика в релизе нет ссылки на скачивание.")
    sha = ""
    digest = str(asset.get("digest") or "")
    if digest.startswith("sha256:") and len(digest) == 71:
        sha = digest[7:].lower()
    if not sha:
        sums = next((a for a in assets if a.get("name") == CHECKSUM_ASSET), None)
        if sums and sums.get("browser_download_url"):
            try:
                sr = requests.get(str(sums["browser_download_url"]), headers=_headers(), timeout=timeout)
                if sr.status_code == 200:
                    sha = _sha_from_checksums(sr.text, name)
            except requests.RequestException:
                pass
    result.update({
        "asset_name": name,
        "asset_url": url,
        "asset_size": int(asset.get("size") or 0),
        "asset_sha256": sha,
        "download_page": str(release.get("html_url") or RELEASES_PAGE),
    })
    return result


def download_update(info: dict, dest: Path | None = None, progress=None, timeout: tuple = (15, 180)) -> dict:
    """Stream the setup EXE into the user's temp folder.

    progress(done_bytes, total_bytes) is called while downloading.
    Returns {path, sha256, bytes}.
    """
    url = str(info.get("asset_url") or "")
    name = str(info.get("asset_name") or "ShortsStudio-Setup.exe")
    if not url.startswith("https://"):
        raise UpdateError("Некорректная ссылка на обновление.")
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", name)
    if not safe_name.lower().endswith(".exe"):
        safe_name += ".exe"
    if dest is None:
        dest = Path(tempfile.gettempdir()) / "ShortsStudioUpdates" / safe_name
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    expected = int(info.get("asset_size") or 0)
    expected_sha = str(info.get("asset_sha256") or "").lower()

    digest = hashlib.sha256()
    done = 0
    total = expected
    try:
        with requests.get(url, headers=_headers(), stream=True, timeout=timeout) as r:
            r.raise_for_status()
            try:
                total = int(r.headers.get("Content-Length") or expected or 0)
            except ValueError:
                total = expected
            with open(part, "wb") as f:
                for chunk in r.iter_content(1024 * 1024):
                    if not chunk:
                        continue
                    f.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    if progress is not None:
                        progress(done, total)
        actual_sha = digest.hexdigest().lower()
        if expected and done != expected:
            raise UpdateError(f"Размер загруженного файла не совпал ({done} из {expected} байт).")
        if expected_sha and actual_sha != expected_sha:
            raise UpdateError("Контрольная сумма обновления не совпала. Файл удалён.")
        os.replace(part, dest)
        return {"path": str(dest), "sha256": actual_sha, "bytes": done}
    except requests.RequestException as e:
        try:
            part.unlink(missing_ok=True)
        except Exception:
            pass
        raise UpdateError("Не удалось скачать обновление: " + str(e)[:200]) from e
    except Exception:
        try:
            part.unlink(missing_ok=True)
        except Exception:
            pass
        raise


def launch_installer(installer: Path, install_dir: Path) -> subprocess.Popen:
    """Start the Inno Setup installer in silent update mode and return the process."""
    installer = Path(installer)
    if not installer.exists():
        raise UpdateError("Скачанный установщик не найден.")
    flags = 0
    flags |= getattr(subprocess, "DETACHED_PROCESS", 0)
    flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    args = [
        str(installer),
        "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
        "/CLOSEAPPLICATIONS", "/FORCECLOSEAPPLICATIONS",
        "/DIR=" + str(install_dir),
    ]
    try:
        return subprocess.Popen(args, cwd=str(installer.parent), creationflags=flags, close_fds=True)
    except OSError as e:
        raise UpdateError("Не удалось запустить установщик: " + str(e)[:200]) from e


if __name__ == "__main__":
    import argparse
    import json

    ap = argparse.ArgumentParser(description="Shorts Studio updater")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--download", metavar="DIR")
    a = ap.parse_args()
    if a.check or a.download:
        try:
            info = check_for_update()
            print(json.dumps(info, ensure_ascii=False, indent=2))
            if a.download and info.get("update_available"):
                out = Path(a.download) if a.download else None
                res = download_update(info, out, progress=lambda d, t: print(f"  {d/1048576:.1f}/{t/1048576:.1f} MB", flush=True))
                print("Downloaded:", res["path"], res["sha256"])
        except UpdateError as e:
            print("Update error:", e)
            raise SystemExit(1)
    else:
        print("Shorts Studio", VERSION)

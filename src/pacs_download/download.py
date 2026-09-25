from __future__ import annotations

import os
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .rededor import PacsError


def safe_filename(value: str) -> str:
    value = "".join(c if c.isalnum() or c in "._-" else "_" for c in value.strip())
    return value.strip("._") or "pacs-study"


def download_file(url: str, destination: Path, progress=None) -> None:
    temp = destination.with_suffix(destination.suffix + ".part")
    req = Request(url, headers={"Accept": "*/*"})
    try:
        with urlopen(req, timeout=60) as response, open(temp, "wb") as out:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        os.replace(temp, destination)
    except (HTTPError, URLError, OSError) as exc:
        try:
            temp.unlink(missing_ok=True)
        finally:
            raise PacsError(f"Archive download failed: {exc}") from exc


def validate_zip(path: Path) -> None:
    if not zipfile.is_zipfile(path):
        raise PacsError("Downloaded file is not a valid ZIP archive.")
    with zipfile.ZipFile(path) as zf:
        bad = zf.testzip()
        if bad:
            raise PacsError(f"ZIP integrity check failed at {bad!r}.")


def extract_zip(path: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    with zipfile.ZipFile(path) as zf:
        for info in zf.infolist():
            target = (destination / info.filename).resolve()
            if root != target and root not in target.parents:
                raise PacsError("Unsafe path found inside ZIP archive.")
        zf.extractall(destination)

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse, urljoin
from urllib.request import Request, urlopen

ALLOWED_HOST = "viewer.pacs.rededor.com.br"


class PacsError(RuntimeError):
    pass


@dataclass(frozen=True)
class ViewerContext:
    origin: str
    token: str
    provider: str
    accession_number: str
    unit_id: str


def _decode_jwt_payload(token: str) -> dict[str, Any]:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("JWT must contain three parts")
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        return json.loads(base64.urlsafe_b64decode(payload.encode()).decode())
    except Exception as exc:
        raise PacsError("The viewer token is not a readable JWT.") from exc


def parse_viewer_url(viewer_url: str) -> ViewerContext:
    viewer_url = viewer_url.strip()
    parsed = urlparse(viewer_url)
    if parsed.scheme != "https" or parsed.hostname != ALLOWED_HOST:
        raise PacsError(f"Expected an HTTPS URL from {ALLOWED_HOST}.")
    q = parse_qs(parsed.query)
    token = q.get("token", [None])[0]
    if not token:
        raise PacsError("The viewer URL does not contain a token parameter.")
    claims = _decode_jwt_payload(token)
    an = claims.get("an")
    unit = claims.get("unit")
    if not an or unit is None:
        raise PacsError("JWT does not contain the expected 'an' and 'unit' claims.")
    provider = q.get("provider", ["portal"])[0]
    return ViewerContext(
        origin=f"{parsed.scheme}://{parsed.netloc}", token=token, provider=provider,
        accession_number=str(an), unit_id=str(unit)
    )


def _json_get(url: str, timeout: int = 30) -> Any:
    req = Request(url, headers={"Accept": "application/json"})
    try:
        with urlopen(req, timeout=timeout) as response:
            return json.load(response)
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise PacsError("Authorization failed. The viewer URL may have expired; open the exam again and copy a fresh URL.") from exc
        raise PacsError(f"PACS returned HTTP {exc.code}.") from exc
    except URLError as exc:
        raise PacsError(f"Could not reach PACS: {exc.reason}") from exc


def get_studies(ctx: ViewerContext) -> list[dict[str, Any]]:
    params = urlencode({"token": ctx.token, "unitId": ctx.unit_id, "AN": ctx.accession_number, "provider": ctx.provider})
    url = f"{ctx.origin}/api/v1/shell/study?{params}"
    data = _json_get(url)
    if not isinstance(data, list) or not data:
        raise PacsError("PACS returned no studies for this viewer URL.")
    return data


def archive_status_url(ctx: ViewerContext, study: dict[str, Any]) -> str:
    value = study.get("downloadUrl")
    if not value:
        raise PacsError("The selected study does not provide a downloadUrl.")
    url = urljoin(ctx.origin + "/", str(value))
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != ALLOWED_HOST:
        raise PacsError("PACS returned an unexpected archive endpoint.")
    return url


def wait_for_archive(url: str, *, timeout: int = 300, interval: float = 2.0, progress=None) -> str:
    deadline = time.monotonic() + timeout
    while True:
        data = _json_get(url)
        if not isinstance(data, dict):
            raise PacsError("Unexpected archive status response.")
        status = data.get("status")
        pct = data.get("archiveCreationProgress")
        if progress:
            progress(status, pct)
        if status == "ReadyForDownload" and data.get("downloadUrl"):
            download_url = str(data["downloadUrl"])
            parsed = urlparse(download_url)
            # The archive is expected to be a pre-signed HTTPS S3 URL. Do not log it.
            if parsed.scheme != "https" or not parsed.hostname:
                raise PacsError("PACS returned an invalid archive download URL.")
            return download_url
        if status in {"Error", "Failed", "Failure"} or data.get("errorMessage"):
            raise PacsError(f"Archive creation failed: {data.get('errorMessage') or status}")
        if time.monotonic() >= deadline:
            raise PacsError("Timed out while waiting for the PACS archive.")
        time.sleep(interval)

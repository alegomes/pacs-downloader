import base64
import json
import pytest
from pacs_download.rededor import PacsError, parse_viewer_url


def jwt(payload):
    enc = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
    return f"{enc(b'{}')}.{enc(json.dumps(payload).encode())}.sig"


def test_parse_viewer_url():
    token = jwt({"an": "12345", "unit": "512"})
    ctx = parse_viewer_url(f"https://viewer.pacs.rededor.com.br/shell?provider=portal&token={token}")
    assert ctx.accession_number == "12345"
    assert ctx.unit_id == "512"
    assert ctx.provider == "portal"


def test_rejects_wrong_host():
    token = jwt({"an": "12345", "unit": "512"})
    with pytest.raises(PacsError):
        parse_viewer_url(f"https://example.com/shell?token={token}")

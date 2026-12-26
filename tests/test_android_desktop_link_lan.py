import json
import sys
from pathlib import Path

import pytest

ANDROID_ROOT = Path(__file__).resolve().parents[1] / "android"
sys.path.insert(0, str(ANDROID_ROOT))

from jarvis_mobile.desktop_link import DesktopLink, DesktopLinkError


def test_desktop_link_accepts_private_lan_http_dashboard():
    link = DesktopLink("http://192.168.1.10:8000")
    assert link.base_url == "http://192.168.1.10:8000"


def test_desktop_link_rejects_public_cleartext_http():
    with pytest.raises(DesktopLinkError, match="HTTP só é permitido"):
        DesktopLink("http://example.com:8000")


def test_desktop_link_pairs_and_sends_encrypted_command_over_local_http():
    calls = []

    class Response:
        def __init__(self, payload):
            self.payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _limit):
            return json.dumps(self.payload).encode("utf-8")

    def opener(request, timeout):
        body = json.loads(request.data.decode("utf-8"))
        calls.append((request.full_url, dict(request.header_items()), body))
        if request.full_url.endswith("/login"):
            return Response({"ok": True, "token": "session-token"})
        return Response({"ok": True})

    class Crypto:
        def encrypt(self, key, message):
            assert key == "ABCDEFGH"
            assert message == "abrir navegador"
            return "encrypted-payload"

    link = DesktopLink(
        "http://192.168.1.10:8000",
        opener=opener,
        crypto=Crypto(),
    )
    link.pair("abcdefgh")
    link.send_command("abrir navegador")

    assert calls[0][0] == "http://192.168.1.10:8000/login"
    assert calls[0][2] == {"pin": "ABCDEFGH"}
    assert calls[1][0] == "http://192.168.1.10:8000/api/command"
    assert calls[1][2] == {"enc": "encrypted-payload"}
    assert calls[1][1]["Authorization"] == "Bearer session-token"

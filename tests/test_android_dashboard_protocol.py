"""Live protocol test: the Android companion against the real LVIII dashboard.

Runs the actual FastAPI app from dashboard/server.py on a local ephemeral port
and reproduces the exact HTTP + RFC 6455 frames produced by MainActivity.java
and PhoneMicClient.java. This catches protocol/pairing regressions that static
checks (and aapt/apksigner) cannot see.
"""
import base64
import json
import os
import socket
import struct
import threading
import time
import unittest
from pathlib import Path

import uvicorn
from fastapi.testclient import TestClient

from dashboard.server import DashboardServer

ROOT = Path(__file__).resolve().parent.parent


class PairingFlowTest(unittest.TestCase):
    """HTTP + WebSocket endpoints used by the WebView side of the APK."""

    @classmethod
    def setUpClass(cls):
        cls.srv = DashboardServer()
        cls.client = TestClient(cls.srv.app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def test_full_pairing_and_command_flow(self):
        key = self.srv.new_key()
        self.assertEqual(len(key), 8)

        # Manual key entry (login.html) -> bearer token.
        r = self.client.post("/login", json={"pin": key})
        self.assertEqual(r.status_code, 200)
        tok = r.json()["token"]
        self.assertTrue(tok)

        # Dashboard page served with its IP/port placeholders substituted.
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("__IP__", page.text)
        self.assertIn("sessionStorage.getItem('jarvis_token')", page.text)

        # A bearer-authenticated command reaches the desktop command queue.
        cmd = self.client.post(
            "/api/command",
            json={"text": "abrir painel"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        self.assertEqual(cmd.status_code, 200)
        self.assertEqual(self.srv._command_queue.get_nowait(), "abrir painel")

        # QR auto-login -> token + key + persistent device token in storage.
        qr_key = self.srv.new_key()
        qr = self.client.get("/auto-login", params={"key": qr_key})
        self.assertEqual(qr.status_code, 200)
        self.assertIn("sessionStorage.setItem('jarvis_token'", qr.text)
        self.assertIn("sessionStorage.setItem('jarvis_key'", qr.text)
        dev_tok = qr.text.split("localStorage.setItem('jarvis_device_token','")[1].split("'")[0]

        # Reconnect on app restart using the remembered device token.
        recon = self.client.post("/api/device-login", json={"device_token": dev_tok})
        self.assertEqual(recon.status_code, 200)
        self.assertIn("token", recon.json())
        self.assertEqual(recon.json()["key"], qr_key)

        # WebSocket used by app.html.
        with self.client.websocket_connect(f"/ws?token={recon.json()['token']}") as ws:
            msg = ws.receive_json()
            self.assertEqual(msg["type"], "sys")

    def test_phone_audio_rejects_invalid_token(self):
        from starlette.websockets import WebSocketDisconnect
        with self.assertRaises(WebSocketDisconnect) as cm:
            with self.client.websocket_connect("/ws/phone-audio?token=invalid"):
                pass
        self.assertEqual(cm.exception.code, 4001)


class NativeMicProtocolTest(unittest.TestCase):
    """Byte-level RFC 6455 check of PhoneMicClient.connect() / send() / drain()."""

    @classmethod
    def setUpClass(cls):
        cls.srv = DashboardServer()
        cls.key = cls.srv.new_key()
        cls.token = cls.client_login()
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        cls.port = sock.getsockname()[1]
        sock.close()
        config = uvicorn.Config(cls.srv.app, host="127.0.0.1", port=cls.port,
                                log_level="error", ws="auto")
        cls.server = uvicorn.Server(config)
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()
        deadline = time.time() + 10
        while not cls.server.started and time.time() < deadline:
            time.sleep(0.05)
        if not cls.server.started:
            raise RuntimeError("uvicorn did not start")

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join(timeout=10)

    @classmethod
    def client_login(cls):
        client = TestClient(cls.srv.app)
        with client:
            r = client.post("/login", json={"pin": cls.key})
            return r.json()["token"]

    def test_masked_pcm16_frame_reaches_gemini_queue(self):
        # Exact handshake emitted by PhoneMicClient.connect().
        ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET /ws/phone-audio?token={self.token} HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {ws_key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            f"Origin: http://127.0.0.1:{self.port}\r\n\r\n"
        )
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as s:
            s.settimeout(5)
            s.sendall(req.encode("utf-8"))
            headers = b""
            while b"\r\n\r\n" not in headers:
                chunk = s.recv(1024)
                self.assertTrue(chunk, "server closed during WebSocket upgrade")
                headers += chunk
            self.assertTrue(headers.startswith(b"HTTP/1.1 101"),
                            headers.decode("utf-8", "replace"))

            # After 101 the endpoint only waits for binary PCM chunks (its
            # "Phone microphone live." broadcast goes to /ws clients).
            # Exact frame built by PhoneMicClient.send(): 3200 bytes of 16 kHz
            # mono PCM16 (100 ms), 16-bit extended length + masking key.
            pcm = struct.pack("<1600h", *([1234] * 1600))
            mask = os.urandom(4)
            frame = bytearray([0x82, 0x80 | 126, len(pcm) >> 8, len(pcm) & 0xFF])
            frame += mask
            frame += bytes(b ^ mask[i & 3] for i, b in enumerate(pcm))
            s.sendall(frame)

            # The dashboard puts the received bytes on _phone_audio_queue for
            # main.py::_relay_phone_audio -> Gemini Live.
            deadline = time.time() + 5
            got = None
            while time.time() < deadline:
                try:
                    got = self.srv._phone_audio_queue.get_nowait()
                    break
                except Exception:
                    time.sleep(0.02)
            self.assertIsNotNone(got, "PCM chunk never reached the phone audio queue")
            self.assertEqual(got["data"], pcm)
            self.assertEqual(got["mime_type"], "audio/pcm")

            s.close()


if __name__ == "__main__":
    unittest.main()

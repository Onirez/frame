import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = tempfile.TemporaryDirectory()
os.environ["FRAME_LIBRARY"] = str(Path(TMP.name) / "library")
os.environ["FRAME_CONFIG_DIR"] = str(Path(TMP.name) / "config")
sys.path.insert(0, str(ROOT / "server"))

import frame_server as fs  # noqa: E402

AUTH = "a" * 40
CT0 = "b" * 64


class SourceTest(unittest.TestCase):
    def test_links(self):
        self.assertEqual(fs.normalize_source("https://x.com/jack")["kind"], "account")
        self.assertEqual(fs.normalize_source("twitter.com/jack/status/1234567890")["kind"], "post")
        self.assertEqual(fs.normalize_source("1234567890")["url"], "https://x.com/i/web/status/1234567890")
        for bad in ("https://evil.example/jack", "https://x.com/home", "", "file:///etc/passwd"):
            with self.assertRaises(ValueError, msg=bad):
                fs.normalize_source(bad)
        with self.assertRaises(ValueError):
            fs.normalize_source("https://x.com/jack", "post")


class PhoneModeTest(unittest.TestCase):
    def test_lan_addresses_are_private_and_sorted(self):
        for ip in fs.lan_addresses():
            a, b = (int(x) for x in ip.split(".")[:2])
            self.assertTrue(a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168), ip)
        ordered = fs.lan_addresses()
        self.assertEqual(ordered, sorted(ordered, key=lambda ip: (not ip.startswith("192.168."), ip)))

    def test_phone_flag_and_port(self):
        host, port = fs.HOST, fs.PORT
        try:
            fs.parse_args(["--phone", "--port", "9100"])
            self.assertEqual((fs.HOST, fs.PORT), ("0.0.0.0", 9100))
            with self.assertRaises(SystemExit):
                fs.parse_args(["--inconnue"])
        finally:
            fs.HOST, fs.PORT = host, port


class ConnectionTest(unittest.TestCase):
    def test_save_and_clear(self):
        fs.clear_connection()
        self.assertFalse(fs.is_connected())
        with self.assertRaises(ValueError):
            fs.save_connection("nope", CT0)
        with self.assertRaises(ValueError):
            fs.save_connection(AUTH, "x")
        fs.save_connection(AUTH, CT0)
        self.assertTrue(fs.is_connected())
        self.assertEqual(fs.load_cookies()["auth_token"], AUTH)
        fs.clear_connection()
        self.assertFalse(fs.is_connected())
        fs.clear_connection()  # sans effet si déjà déconnecté


class LibraryTest(unittest.TestCase):
    def test_exact_duplicates(self):
        folder = fs.DOWNLOAD_ROOT / "demo-media"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "a.jpg").write_bytes(b"same-content" * 500)
        (folder / "b.jpg").write_bytes(b"same-content" * 500)
        (folder / "c.jpg").write_bytes(b"different" * 500)
        files, groups = fs.list_files()
        by_name = {f["name"]: f for f in files}
        self.assertTrue(by_name["a.jpg"]["duplicate"] and by_name["b.jpg"]["duplicate"])
        self.assertNotIn("duplicate", by_name["c.jpg"])
        self.assertEqual(sum(1 for f in files if f.get("duplicate_keep")), 1)
        self.assertEqual(len(groups), 1)


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fs.DOWNLOAD_ROOT.mkdir(parents=True, exist_ok=True)
        (fs.DOWNLOAD_ROOT / "demo-media").mkdir(exist_ok=True)
        (fs.DOWNLOAD_ROOT / "demo-media" / "v.mp4").write_bytes(b"0123456789" * 100)
        handler = lambda *a, **k: fs.FrameHandler(*a, directory=str(fs.DOWNLOAD_ROOT), **k)  # noqa: E731
        cls.server = fs.ReusableThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def call(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        data = json.dumps(body) if body is not None else None
        conn.request(method, path, body=data, headers=headers or {})
        response = conn.getresponse()
        raw = response.read()
        conn.close()
        return response.status, raw

    def test_ui_media_and_isolation(self):
        self.assertEqual(self.call("GET", "/")[0], 200)
        self.assertEqual(self.call("GET", "/app.js")[0], 200)
        self.assertEqual(self.call("GET", "/demo-media/v.mp4")[0], 200)
        status, raw = self.call("GET", "/demo-media/v.mp4", headers={"Range": "bytes=10-19"})
        self.assertEqual((status, raw), (206, b"0123456789"))
        self.assertEqual(self.call("GET", "/demo-media/")[0], 404)           # pas de liste de dossiers
        self.assertEqual(self.call("GET", "/server/frame_server.py")[0], 404)  # le code n'est pas servi
        self.assertIn(self.call("GET", "/../server/frame_server.py")[0], (400, 404))

    def test_connect_flow_and_download_gate(self):
        fs.clear_connection()
        self.assertEqual(json.loads(self.call("GET", "/api/session")[1]), {"connected": False})
        status, _ = self.call("POST", "/api/download", {"url": "https://x.com/jack"})
        self.assertEqual(status, 401)
        self.assertEqual(self.call("POST", "/api/connect", {"auth_token": "bad", "ct0": CT0})[0], 400)
        self.assertEqual(self.call("POST", "/api/connect", {"auth_token": AUTH, "ct0": CT0})[0], 200)
        self.assertEqual(json.loads(self.call("GET", "/api/session")[1]), {"connected": True})
        self.assertEqual(self.call("POST", "/api/disconnect", {})[0], 200)
        self.assertEqual(json.loads(self.call("GET", "/api/session")[1]), {"connected": False})


if __name__ == "__main__":
    unittest.main()

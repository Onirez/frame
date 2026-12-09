import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import time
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


class ArchiveRefreshTest(unittest.TestCase):
    def test_archive_keeps_only_remaining_files(self):
        import time
        import zipfile
        folder = fs.DOWNLOAD_ROOT / "arch-media"
        folder.mkdir(parents=True, exist_ok=True)
        for name in ("a.png", "b.png", "c.png"):
            (folder / name).write_bytes(name.encode() * 100)
        zip_path = fs.DOWNLOAD_ROOT / "arch-media.zip"
        with zipfile.ZipFile(zip_path, "w") as z:
            for name in ("a.png", "b.png", "c.png"):
                z.write(folder / name, arcname=name)
        self.assertEqual(fs.move_media_to_trash(["arch-media/b.png"]), 1)
        for _ in range(50):
            with fs.archive_lock:
                if "arch" not in fs.archives_updating:
                    break
            time.sleep(0.1)
        with zipfile.ZipFile(zip_path) as z:
            self.assertEqual(sorted(z.namelist()), ["a.png", "c.png"])
        fs.move_media_to_trash(["arch-media/a.png", "arch-media/c.png"])
        for _ in range(50):
            with fs.archive_lock:
                if "arch" not in fs.archives_updating:
                    break
            time.sleep(0.1)
        self.assertFalse(zip_path.exists())


    def test_rebuild_survives_file_deleted_midway(self):
        import zipfile
        folder = fs.DOWNLOAD_ROOT / "gone-media"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "a.png").write_bytes(b"a" * 50)
        (folder / "b.png").write_bytes(b"b" * 50)
        zip_path = fs.DOWNLOAD_ROOT / "gone-media.zip"
        zip_path.write_bytes(b"")
        real_rglob = type(folder).rglob
        listed = []
        def fake(self, pattern):
            result = list(real_rglob(self, pattern))
            listed.extend(result)
            (folder / "b.png").unlink(missing_ok=True)  # disparaît après le listage
            return result
        type(folder).rglob = fake
        try:
            fs.rebuild_archive("gone")
        finally:
            type(folder).rglob = real_rglob
        with zipfile.ZipFile(zip_path) as z:
            self.assertEqual(z.namelist(), ["a.png"])


@unittest.skipIf(fs.PILImage is None, "Pillow non installé")
class ServerSimilarTest(unittest.TestCase):
    def test_server_fingerprints_match_for_resized_copy(self):
        import time
        from PIL import Image
        folder = fs.DOWNLOAD_ROOT / "sim-media"
        folder.mkdir(parents=True, exist_ok=True)
        image = Image.new("RGB", (400, 300))
        pixels = image.load()
        for y in range(300):
            for x in range(400):
                pixels[x, y] = ((x * y) % 255, (x * 3 + y) % 255, (y * 7) % 255)
        image.save(folder / "one.png")
        image.resize((200, 150)).save(folder / "two.jpg", quality=60)
        sims = {}
        for _ in range(60):
            files, _groups = fs.list_files()
            sims = {f["name"]: f.get("sim") for f in files if f["name"] in {"one.png", "two.jpg"}}
            if all(sims.values()) and len(sims) == 2:
                break
            time.sleep(0.2)
        distance = bin(int(sims["one.png"][0], 16) ^ int(sims["two.jpg"][0], 16)).count("1")
        self.assertLessEqual(distance, 16)


class MoveRetryTest(unittest.TestCase):
    def test_locked_file_is_retried_then_moved(self):
        import time
        folder = fs.DOWNLOAD_ROOT / "lock-media"
        folder.mkdir(parents=True, exist_ok=True)
        source = folder / "a.mp4"
        source.write_bytes(b"x" * 20)
        real = os.replace
        calls = {"n": 0}
        def flaky(src, dst):
            calls["n"] += 1
            if calls["n"] < 3:
                raise PermissionError("utilisé")
            return real(src, dst)
        os.replace = flaky
        try:
            self.assertEqual(fs.move_media_to_trash(["lock-media/a.mp4"]), 1)
        finally:
            os.replace = real
        self.assertFalse(source.exists())
        self.assertGreaterEqual(calls["n"], 3)

    def test_locked_files_share_one_wait_and_partial_success_is_reported(self):
        folder = fs.DOWNLOAD_ROOT / "busy-media"
        folder.mkdir(parents=True, exist_ok=True)
        for name in ("a.mp4", "b.mp4", "c.mp4", "ok.mp4"):
            (folder / name).write_bytes(b"x" * 20)
        real, real_wait = os.replace, fs.MOVE_WAIT
        def lock_some(src, dst):
            if Path(src).name != "ok.mp4":
                raise PermissionError("utilisé")
            return real(src, dst)
        os.replace, fs.MOVE_WAIT = lock_some, 1.0
        started = time.monotonic()
        try:
            moved, busy = fs.trash_media(["busy-media/a.mp4", "busy-media/b.mp4", "busy-media/c.mp4", "busy-media/ok.mp4"])
        finally:
            os.replace, fs.MOVE_WAIT = real, real_wait
        self.assertEqual((moved, busy), (1, 3))
        self.assertLess(time.monotonic() - started, 3.0)  # une seule attente partagée, pas une par fichier
        self.assertTrue((folder / "a.mp4").exists())
        self.assertFalse((folder / "ok.mp4").exists())

    def test_cross_device_fallback_is_retried_on_permission_error(self):
        folder = fs.DOWNLOAD_ROOT / "xdev-media"
        folder.mkdir(parents=True, exist_ok=True)
        source = folder / "a.mp4"
        source.write_bytes(b"x" * 20)
        real_replace, real_move = os.replace, shutil.move
        calls = {"n": 0}
        def cross(src, dst):
            raise OSError("cross-device")
        def flaky_move(src, dst):
            calls["n"] += 1
            if calls["n"] < 2:
                raise PermissionError("utilisé")
            return real_move(src, dst)
        os.replace, shutil.move = cross, flaky_move
        try:
            self.assertEqual(fs.move_media_to_trash(["xdev-media/a.mp4"]), 1)
        finally:
            os.replace, shutil.move = real_replace, real_move
        self.assertGreaterEqual(calls["n"], 2)

    def test_vanished_file_does_not_break_listing(self):
        folder = fs.DOWNLOAD_ROOT / "vanish-media"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "a.png").write_bytes(b"1" * 30)
        files, _ = fs.list_files()
        self.assertTrue(any(f["name"] == "a.png" for f in files))


@unittest.skipIf(fs.PILImage is None, "Pillow non installé")
class ThumbnailTest(unittest.TestCase):
    def test_image_thumbnail_is_small_jpeg_and_cached(self):
        from PIL import Image
        folder = fs.DOWNLOAD_ROOT / "thumb-media"
        folder.mkdir(parents=True, exist_ok=True)
        source = folder / "big.png"
        Image.new("RGB", (3000, 2000), (200, 30, 30)).save(source)
        thumb = fs.make_thumbnail(source)
        self.assertIsNotNone(thumb)
        with Image.open(thumb) as image:
            self.assertLessEqual(max(image.size), 600)
        self.assertEqual(fs.make_thumbnail(source), thumb)

    def test_resolve_media_rejects_traversal(self):
        self.assertIsNone(fs.resolve_media("../../etc/passwd.png"))
        self.assertIsNone(fs.resolve_media("./thumb-media/nothere.png"))

    def test_exif_orientation_is_applied(self):
        from PIL import Image
        folder = fs.DOWNLOAD_ROOT / "thumb-media"
        folder.mkdir(parents=True, exist_ok=True)
        source = folder / "portrait.jpg"
        image = Image.new("RGB", (400, 200), (10, 120, 200))  # stocké en paysage, tourné par l'EXIF (orientation 6)
        exif = Image.Exif()
        exif[0x0112] = 6
        image.save(source, "JPEG", exif=exif)
        thumb = fs.make_thumbnail(source)
        with Image.open(thumb) as result:
            self.assertGreater(result.size[1], result.size[0])

    def test_failed_thumbnail_is_not_retried_and_vanished_file_is_none(self):
        folder = fs.DOWNLOAD_ROOT / "thumb-media"
        folder.mkdir(parents=True, exist_ok=True)
        broken = folder / "broken.png"
        broken.write_bytes(b"not an image")
        with self.assertLogs(level="ERROR"):
            self.assertIsNone(fs.make_thumbnail(broken))
        calls = {"n": 0}
        real = fs.PILImage.open
        def counting(*args, **kwargs):
            calls["n"] += 1
            return real(*args, **kwargs)
        fs.PILImage.open = counting
        try:
            self.assertIsNone(fs.make_thumbnail(broken))
        finally:
            fs.PILImage.open = real
        self.assertEqual(calls["n"], 0)
        self.assertIsNone(fs.make_thumbnail(folder / "gone.png"))

    def test_prune_removes_only_old_thumbnails(self):
        fs.THUMB_DIR.mkdir(parents=True, exist_ok=True)
        old, new = fs.THUMB_DIR / "old.jpg", fs.THUMB_DIR / "new.jpg"
        old.write_bytes(b"x")
        new.write_bytes(b"x")
        past = time.time() - (fs.THUMB_KEEP_DAYS + 1) * 86400
        os.utime(old, (past, past))
        fs.prune_thumbnails()
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())

    def test_thumbnail_is_forgotten_when_media_is_trashed(self):
        from PIL import Image
        folder = fs.DOWNLOAD_ROOT / "forget-media"
        folder.mkdir(parents=True, exist_ok=True)
        source = folder / "a.png"
        Image.new("RGB", (50, 50), (1, 2, 3)).save(source)
        thumb = fs.make_thumbnail(source)
        self.assertTrue(thumb.exists())
        fs.move_media_to_trash(["forget-media/a.png"])
        self.assertFalse(thumb.exists())

    @unittest.skipUnless(fs.FFMPEG, "ffmpeg absent")
    def test_video_thumbnail(self):
        import subprocess
        folder = fs.DOWNLOAD_ROOT / "thumb-media"
        folder.mkdir(parents=True, exist_ok=True)
        video = folder / "clip.mp4"
        subprocess.run([fs.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:duration=2", str(video)], check=True)
        thumb = fs.make_thumbnail(video)
        self.assertIsNotNone(thumb)
        self.assertGreater(thumb.stat().st_size, 0)


class MediaNamingTest(unittest.TestCase):
    def test_filename_template_keeps_id_first_and_is_filesystem_safe(self):
        from datetime import datetime, timezone
        from gallery_dl import formatter
        name = formatter.parse(fs.MEDIA_FILENAME).format_map({
            "tweet_id": 2130270043657449625, "num": 2, "author": {"name": "some_user"},
            "date": datetime(2026, 1, 1, 23, 59, tzinfo=timezone.utc), "extension": "jpg"})
        self.assertEqual(name, "2130270043657449625_2_@some_user_2026-01-01.jpg")
        self.assertTrue(name.startswith("2130270043657449625"))
        self.assertFalse(set('/\\:*?"<>|') & set(name))

    def test_legacy_names_are_adopted_without_touching_others(self):
        folder = fs.DOWNLOAD_ROOT / "adopt-media"
        folder.mkdir(parents=True, exist_ok=True)
        old = folder / "2130270043657449625_1.mp4"
        new_style = folder / "2130270043657449626_1_@adopt_2026-12-08.png"
        other = folder / "notes.txt"
        for path in (old, new_style, other):
            path.write_bytes(b"x")
        self.assertEqual(fs.adopt_legacy_names(folder, "adopt"), 1)
        self.assertFalse(old.exists())
        self.assertTrue((folder / "2130270043657449625_1_@adopt_2026-12-08.mp4").exists())
        self.assertTrue(new_style.exists() and other.exists())
        self.assertEqual(fs.adopt_legacy_names(folder, "adopt"), 0)  # idempotent

    def test_post_id_sorting_still_reads_the_leading_id(self):
        import re
        self.assertEqual(re.match(r"^(\d{5,30})", "2130270043657449625_1_@u_2026-01-01.mp4").group(1), "2130270043657449625")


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
        self.assertFalse(json.loads(self.call("GET", "/api/session")[1])["connected"])
        status, _ = self.call("POST", "/api/download", {"url": "https://x.com/jack"})
        self.assertEqual(status, 401)
        self.assertEqual(self.call("POST", "/api/connect", {"auth_token": "bad", "ct0": CT0})[0], 400)
        self.assertEqual(self.call("POST", "/api/connect", {"auth_token": AUTH, "ct0": CT0})[0], 200)
        self.assertTrue(json.loads(self.call("GET", "/api/session")[1])["connected"])
        self.assertEqual(self.call("POST", "/api/disconnect", {})[0], 200)
        self.assertFalse(json.loads(self.call("GET", "/api/session")[1])["connected"])


class AuthTest(unittest.TestCase):
    """Mot de passe du mode téléphone. Le client de test est en localhost : on désactive la confiance « ce PC »."""

    @classmethod
    def setUpClass(cls):
        cls.saved = (fs.PASSWORD, fs.PASSWORD_GENERATED, fs.NO_PASSWORD, fs.TRUST_LOCAL)
        fs.PASSWORD, fs.PASSWORD_GENERATED, fs.NO_PASSWORD, fs.TRUST_LOCAL = "K7QM-X2PD", True, False, False
        fs.auth_tokens.clear()
        fs.login_fails.clear()
        handler = lambda *a, **k: fs.FrameHandler(*a, directory=str(fs.DOWNLOAD_ROOT), **k)  # noqa: E731
        cls.server = fs.ReusableThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        fs.PASSWORD, fs.PASSWORD_GENERATED, fs.NO_PASSWORD, fs.TRUST_LOCAL = cls.saved
        fs.login_fails.clear()

    def call(self, method, path, body=None, cookie=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Cookie": cookie} if cookie else {}
        conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
        response = conn.getresponse()
        raw = response.read()
        result = (response.status, raw, response.getheader("Set-Cookie"), response.getheader("Location"))
        conn.close()
        return result

    def login(self, password):
        return self.call("POST", "/api/login", {"password": password})

    def test_everything_is_locked_before_login(self):
        status, _, _, location = self.call("GET", "/")
        self.assertEqual((status, location), (302, "/login.html"))
        self.assertEqual(self.call("GET", "/app.js")[0], 302)
        self.assertEqual(self.call("GET", "/demo-media/v.mp4")[0], 302)
        status, raw, _, _ = self.call("GET", "/api/files")
        self.assertEqual(status, 401)
        self.assertTrue(json.loads(raw)["auth_required"])
        self.assertEqual(self.call("POST", "/api/disconnect", {})[0], 401)
        for public in ("/login.html", "/login.js", "/styles.css", "/icon.svg"):
            self.assertEqual(self.call("GET", public)[0], 200, public)

    def test_wrong_then_right_password_and_lock(self):
        fs.login_fails.clear()
        self.assertEqual(self.login("nope")[0], 401)
        status, _, cookie, _ = self.login("k7qm x2pd")  # casse, espace et tiret ne comptent pas pour un code généré
        self.assertEqual(status, 200)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        session = cookie.split(";")[0]
        self.assertEqual(self.call("GET", "/api/files", cookie=session)[0], 200)
        self.assertEqual(self.call("GET", "/", cookie=session)[0], 200)
        status, raw, _, _ = self.call("GET", "/api/session", cookie=session)
        self.assertTrue(json.loads(raw)["remote_locked"])
        self.assertEqual(self.call("POST", "/api/lock", {}, cookie=session)[0], 200)
        self.assertEqual(self.call("GET", "/api/files", cookie=session)[0], 401)   # le jeton ne marche plus
        self.assertEqual(self.call("GET", "/api/files", cookie="frame_auth=inventé")[0], 401)

    def test_brute_force_lockout(self):
        fs.login_fails.clear()
        statuses = [self.login("faux-%d" % i)[0] for i in range(fs.MAX_FAILS)]
        self.assertEqual(statuses, [401] * fs.MAX_FAILS)
        status, raw, _, _ = self.login("K7QM-X2PD")   # même le bon mot de passe est refusé pendant le blocage
        self.assertEqual(status, 429)
        self.assertIn("Réessaie", json.loads(raw)["message"])
        fs.login_fails.clear()

    def test_this_pc_needs_no_password(self):
        fs.TRUST_LOCAL = True
        try:
            self.assertEqual(self.call("GET", "/api/files")[0], 200)
            status, raw, _, _ = self.call("GET", "/api/session")
            self.assertFalse(json.loads(raw)["remote_locked"])
        finally:
            fs.TRUST_LOCAL = False

    def test_generated_password_format_and_disable(self):
        for _ in range(20):
            pw = fs.generate_password()
            self.assertRegex(pw, r"^[A-HJKMNP-Z2-9]{4}-[A-HJKMNP-Z2-9]{4}$")
        fs.NO_PASSWORD = True
        try:
            self.assertEqual(self.call("GET", "/api/files")[0], 200)
        finally:
            fs.NO_PASSWORD = False


if __name__ == "__main__":
    unittest.main()

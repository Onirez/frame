"""Tests de l'interface dans un vrai navigateur (Playwright). Facultatifs : ignorés si Playwright, Pillow ou un
navigateur (Edge / Chrome / Chromium) manquent. Pour les lancer : pip install -r requirements-dev.txt

Chaque test démarre un vrai serveur Frame sur un port libre, avec une bibliothèque de démonstration générée dans un
dossier temporaire : tes médias et ta session ne sont jamais touchés.
"""
import json
import os
import random
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - dépendance facultative
    sync_playwright = None
try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover
    Image = None


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def make_demo_library(folder: Path, count: int = 24) -> None:
    """Images toutes différentes (formes aléatoires) : le test ne dépend d'aucun vrai média."""
    media = folder / "demo-media"
    media.mkdir(parents=True)
    rng = random.Random(7)
    for index in range(count):
        image = Image.new("RGB", (240, 330), (rng.randint(20, 220), rng.randint(20, 220), rng.randint(20, 220)))
        draw = ImageDraw.Draw(image, "RGBA")
        for _ in range(rng.randint(4, 8)):
            x, y = rng.randint(-20, 200), rng.randint(-20, 300)
            color = (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255), rng.randint(110, 200))
            (draw.ellipse if rng.random() < 0.5 else draw.rectangle)([x, y, x + rng.randint(40, 160), y + rng.randint(40, 160)], fill=color)
        image.save(media / f"{1800000000000100000 - index * 7919331}_1_@demo_2026-11-{30 - index % 28:02d}.png")


@unittest.skipIf(sync_playwright is None or Image is None, "Playwright / Pillow non installés (requirements-dev.txt)")
class UITestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        make_demo_library(tmp / "library")
        port = free_port()
        cls.base = f"http://127.0.0.1:{port}"
        env = {**os.environ, "PYTHONUTF8": "1", "FRAME_PORT": str(port),
               "FRAME_LIBRARY": str(tmp / "library"), "FRAME_CONFIG_DIR": str(tmp / "config")}
        cls.server = subprocess.Popen([sys.executable, str(ROOT / "server" / "frame_server.py")], env=env,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            try:
                urllib.request.urlopen(cls.base + "/api/session", timeout=1).read()
                break
            except OSError:
                time.sleep(0.25)
        else:
            cls.tearDownClass()
            raise RuntimeError("Le serveur de test ne démarre pas.")
        cls.pw = sync_playwright().start()
        cls.browser = None
        for options in ({"channel": "msedge"}, {"channel": "chrome"}, {}):
            try:
                cls.browser = cls.pw.chromium.launch(headless=True, **options)
                break
            except Exception:  # noqa: BLE001 - ce navigateur n'est pas là : on essaie le suivant
                continue
        if cls.browser is None:
            cls.pw.stop()
            cls.tearDownClass()
            raise unittest.SkipTest("Aucun navigateur utilisable (Edge, Chrome ou `playwright install chromium`).")

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "browser", None):
            cls.browser.close()
        if getattr(cls, "pw", None):
            cls.pw.stop()
        if getattr(cls, "server", None):
            cls.server.kill()
            cls.server.wait(timeout=10)
        cls.tmp.cleanup()

    def open_page(self, width=1440, height=1700):
        page = self.browser.new_page(viewport={"width": width, "height": height})
        self.addCleanup(page.close)
        self.errors = []
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        page.goto(self.base + "/")
        page.wait_for_selector(".media-card")
        self.scroll_to_library(page)
        page.wait_for_timeout(1500)  # miniatures
        return page

    @staticmethod
    def scroll_to_library(page):
        page.evaluate("window.scrollTo(0, document.querySelector('#library').offsetTop - 76)")
        page.wait_for_timeout(300)


class DragSelectTest(UITestCase):
    def setUp(self):
        self.page = self.open_page()

    def selected(self):
        return self.page.evaluate("[...document.querySelectorAll('.media-card')].flatMap((c, i) => c.classList.contains('is-selected') ? [i] : [])")

    def center(self, index):
        return self.page.evaluate("(i) => { const r = document.querySelectorAll('.media-card .media-preview')[i].getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }", index)

    def drag(self, start, end, release=True):
        mouse = self.page.mouse
        mouse.move(*self.center(start))
        mouse.down()
        mouse.move(*self.center(end), steps=12)
        if release:
            mouse.up()
            self.page.wait_for_timeout(150)

    def lightbox_open(self):
        return self.page.evaluate("!document.querySelector('#lightbox').hidden")

    def enter_select_mode(self):
        self.page.click("#selectToggle")
        self.page.wait_for_timeout(250)

    def test_drag_selects_the_range_and_does_not_open_the_viewer(self):
        self.enter_select_mode()
        self.drag(1, 4)
        self.assertEqual(self.selected(), [1, 2, 3, 4])
        self.assertTrue(self.page.inner_text("#selectionCount").startswith("4 "))
        self.assertFalse(self.lightbox_open())

    def test_drag_outside_select_mode_selects_nothing(self):
        self.drag(1, 4)
        self.assertEqual(self.selected(), [])

    def test_click_after_a_drag_still_toggles_one_thumbnail(self):
        self.enter_select_mode()
        self.drag(1, 3)
        self.page.mouse.click(*self.center(8))
        self.page.wait_for_timeout(150)
        self.assertEqual(self.selected(), [1, 2, 3, 8])
        self.page.mouse.click(*self.center(8))
        self.page.wait_for_timeout(150)
        self.assertEqual(self.selected(), [1, 2, 3])

    def test_starting_on_a_selected_thumbnail_deselects(self):
        self.enter_select_mode()
        self.drag(1, 4)
        self.drag(2, 4)
        self.assertEqual(self.selected(), [1])

    def test_moving_back_undoes_what_went_beyond(self):
        self.enter_select_mode()
        self.page.mouse.move(*self.center(5))
        self.page.mouse.down()
        self.page.mouse.move(*self.center(10), steps=12)
        self.assertEqual(self.selected(), [5, 6, 7, 8, 9, 10])
        self.page.mouse.move(*self.center(7), steps=12)
        self.page.mouse.up()
        self.page.wait_for_timeout(150)
        self.assertEqual(self.selected(), [5, 6, 7])

    def test_escape_restores_the_selection(self):
        self.enter_select_mode()
        self.drag(5, 6)
        before = self.selected()
        self.page.mouse.move(*self.center(0))
        self.page.mouse.down()
        self.page.mouse.move(*self.center(3), steps=10)
        self.assertNotEqual(self.selected(), before)
        self.page.keyboard.press("Escape")
        self.page.mouse.up()
        self.page.wait_for_timeout(150)
        self.assertEqual(self.selected(), before)
        self.assertTrue(self.page.evaluate("!document.querySelector('#selectionTools').hidden"))

    def test_pressing_the_download_button_does_not_start_a_selection(self):
        self.enter_select_mode()
        button = self.page.evaluate("(() => { const r = document.querySelectorAll('.media-card .download-button')[0].getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()")
        self.page.mouse.move(*button)
        self.page.mouse.down()
        self.page.mouse.move(*self.center(3), steps=10)
        self.page.mouse.up()
        self.page.wait_for_timeout(150)
        self.assertEqual(self.selected(), [])

    def test_auto_scroll_extends_the_selection(self):
        self.enter_select_mode()
        self.page.set_viewport_size({"width": 1440, "height": 900})
        self.scroll_to_library(self.page)
        start = self.page.evaluate("scrollY")
        self.page.mouse.move(*self.center(0))
        self.page.mouse.down()
        x = self.center(0)[0] + 300
        self.page.mouse.move(x, 890, steps=15)
        before = len(self.selected())
        for step in range(25):
            self.page.mouse.move(x + step % 2, 890)
            self.page.wait_for_timeout(60)
        self.assertGreater(self.page.evaluate("scrollY"), start + 50)
        self.assertGreater(len(self.selected()), before)
        self.page.mouse.up()
        self.assertEqual(self.errors, [])


class QueueSpinnerTest(UITestCase):
    """La file est redessinée à chaque actualisation : le loader ne doit pas repartir de zéro."""
    JOB = {"jobs": [{"id": "j1", "state": "running", "source": "Compte @demo", "files": 12, "bytes": 4000000, "elapsed": 7, "message": "Récupération…"}]}
    SAMPLER = """
    () => new Promise((resolve) => {
      const out = []; const t0 = performance.now();
      const angle = () => {
        const el = document.querySelector('.is-running .queue-status');
        if (!el) return null;
        const m = getComputedStyle(el).transform;
        if (!m || m === 'none') return 0;
        const v = m.match(/matrix\\(([^)]+)\\)/)[1].split(',').map(Number);
        return Math.atan2(v[1], v[0]) * 180 / Math.PI;
      };
      [900, 1800, 2700, 3600].forEach((t) => setTimeout(() => renderQueue(), t));
      const frame = () => {
        const now = performance.now() - t0;
        out.push([now, angle()]);
        if (now < 4500) requestAnimationFrame(frame); else resolve(out);
      };
      requestAnimationFrame(frame);
    })
    """

    def count_jumps(self, break_sync=False):
        page = self.browser.new_page(viewport={"width": 1440, "height": 900})
        self.addCleanup(page.close)
        page.route("**/api/queue*", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(self.JOB)))
        page.goto(self.base + "/")
        page.wait_for_selector(".is-running .queue-status")
        page.wait_for_timeout(500)
        # on coupe le sondage automatique : seuls nos re-rendus (même code) sont mesurés
        page.evaluate("window.clearTimeout(queueState.timer); window.refreshQueue = () => {}")
        if break_sync:
            page.evaluate("window.syncSpinners = () => {}")  # témoin : sans la synchro, le saut doit apparaître
        samples = page.evaluate(self.SAMPLER)
        jumps, previous = 0, None
        for now, angle in samples:
            if previous and previous[1] is not None and angle is not None:
                expected = (360 * (now - previous[0]) / 800.0) % 360
                observed = (angle - previous[1]) % 360
                if abs(((observed - expected) + 180) % 360 - 180) > 40:
                    jumps += 1
            previous = (now, angle)
        return jumps

    def test_spinner_keeps_rotating_smoothly_across_re_renders(self):
        self.assertEqual(self.count_jumps(), 0)

    def test_the_measure_does_detect_a_restarting_spinner(self):
        self.assertGreater(self.count_jumps(break_sync=True), 0)


class ThumbnailFallbackTest(UITestCase):
    """Quand la miniature est impossible, la grille retombe sur le fichier original."""

    def test_image_falls_back_to_the_original_file(self):
        page = self.browser.new_page(viewport={"width": 1440, "height": 1700})
        self.addCleanup(page.close)
        page.route("**/api/thumb*", lambda route: route.fulfill(status=404, content_type="application/json", body="{}"))
        page.goto(self.base + "/")
        page.wait_for_selector(".media-card")
        self.scroll_to_library(page)
        page.wait_for_function("(() => { const i = document.querySelector('.media-preview img'); return i && !i.src.includes('api/thumb') && i.complete && i.naturalWidth > 0; })()")

    def test_unreadable_video_gets_a_video_player_instead_of_a_broken_image(self):
        broken = Path(self.tmp.name) / "library" / "demo-media" / "1900000000000000000_1_@demo_2026-12-01.mp4"
        broken.write_bytes(b"pas une video")  # le serveur répond lui-même 404 pour la miniature
        self.addCleanup(broken.unlink)
        page = self.browser.new_page(viewport={"width": 1440, "height": 1700})
        self.addCleanup(page.close)
        page.goto(self.base + "/")
        page.wait_for_selector(".media-card")
        self.scroll_to_library(page)
        card = ".media-card[data-media-url*='1900000000000000000']"
        page.wait_for_selector(card + " video", state="attached")
        self.assertEqual(page.locator(card + " img").count(), 0)


class SmallScreenMenuTest(UITestCase):
    def test_account_menu_fits_in_a_phone_screen_even_after_scrolling(self):
        page = self.browser.new_page(viewport={"width": 390, "height": 844})
        self.addCleanup(page.close)
        page.goto(self.base + "/")
        page.wait_for_selector(".media-card")
        for scroll in (0, 900):
            page.evaluate("(y) => window.scrollTo(0, y)", scroll)
            page.wait_for_timeout(300)
            page.click("#accountButton")
            page.wait_for_timeout(500)  # fin de l'animation d'ouverture
            box = page.locator("#accountPopover").bounding_box()
            self.assertIsNotNone(box)
            self.assertGreaterEqual(box["x"], 0)
            self.assertLessEqual(box["x"] + box["width"], 390)
            self.assertGreaterEqual(box["y"], 40)
            self.assertLessEqual(box["y"] + box["height"], 844)
            self.assertTrue(page.evaluate("(([x, y]) => !!document.elementFromPoint(x, y)?.closest('#accountPopover'))",
                                          [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2]))  # rien ne le recouvre
            page.keyboard.press("Escape")
            page.click("body", position={"x": 5, "y": 800})
            page.wait_for_timeout(200)


if __name__ == "__main__":
    unittest.main()

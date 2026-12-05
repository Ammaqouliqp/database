"""Real Chromium tests against a temporary local FastAPI server."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.request import urlopen

from playwright.sync_api import sync_playwright, expect
from ride_store import RideStore

ROOT = Path(__file__).resolve().parents[1]


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.db = Path(cls.temp.name) / "rides.db"
        cls.store = RideStore(cls.db)
        cls.store.initialize()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        cls.url = f"http://127.0.0.1:{port}"
        cls.server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "api:app_factory", "--factory", "--host", "127.0.0.1", "--port", str(port)],
            cwd=ROOT, env={**os.environ, "RIDE_DB": str(cls.db)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        cls.addClassCleanup(cls.stop_server)
        for _ in range(100):
            try:
                with urlopen(cls.url + "/health", timeout=1) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("Test server failed to start")
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    @classmethod
    def stop_server(cls):
        cls.server.terminate()
        try:
            cls.server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.server.kill()
            cls.server.wait()

    def setUp(self):
        suffix = str(time.time_ns())[-9:]
        self.passenger = self.store.provision("1"+suffix, "Demo passenger", "passenger", 1000000)
        self.driver = self.store.provision("2"+suffix, "Demo driver", "driver", plate="DEMO-"+suffix, model="Demo")
        self.page = self.browser.new_page(viewport={"width":390,"height":844}, device_scale_factor=1, is_mobile=True, has_touch=True)
        self.addCleanup(self.page.close)
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.goto(self.url)

    def login(self, role, token):
        self.page.locator(f'[data-role="{role}"]').click()
        self.page.locator("#token").fill(token)
        self.page.locator("#login-form button").click()
        expect(self.page.locator("#app")).to_be_visible()
        expect(self.page.locator("#quick-balance")).not_to_have_text("—")

    def request_ride(self):
        p = self.page
        expect(p.locator("#request-panel")).to_be_visible()
        p.locator("#pickup").fill("میدان نمونه")
        p.locator("#destination").fill("ایستگاه نمونه")
        p.locator("#distance").fill("8")
        p.locator("#quote-button").click()
        expect(p.locator("#quote-box")).to_be_visible()
        p.locator("#request-button").click()
        p.locator("#confirm-yes").click()
        expect(p.locator("#active-panel")).to_be_visible()
        return self.store.history(self.passenger["id"])[0]["id"]

    def test_passenger_driver_complete_and_wallet(self):
        p = self.page
        self.login("passenger", self.passenger["token"])
        self.assertTrue(p.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
        if os.environ.get("UI_SCREENSHOTS"):
            directory = Path(os.environ["UI_SCREENSHOTS"])
            directory.mkdir(parents=True, exist_ok=True)
            p.screenshot(path=str(directory / "passenger-home.png"), full_page=True)
        ride_id = self.request_ride()
        self.login("driver", self.driver["token"])
        p.locator("#offers .offer").filter(has_text="سفر #").locator("button").first.click()
        expect(p.locator("#active-panel")).to_be_visible()
        p.locator("#active-content").get_by_role("button", name="شروع سفر").click()
        p.locator("#active-content").get_by_role("button", name="پایان سفر و تسویه").click()
        p.locator("#confirm-yes").click()
        expect(p.locator("#active-panel")).to_be_hidden()
        p.locator('#nav [data-page="wallet"]').click()
        expect(p.locator("#wallet-list")).to_contain_text("درآمد سفر")
        p.locator('[data-role="passenger"]').click()
        expect(p.locator("#request-panel")).to_be_visible()
        p.locator('#nav [data-page="trips"]').click()
        expect(p.locator("#trips-list")).to_contain_text("پایان‌یافته")
        p.locator("#trips-list").get_by_role("button", name="جزئیات وضعیت").click()
        expect(p.locator(".events")).to_contain_text("پایان‌یافته")
        self.assertEqual(self.store.get(self.passenger["id"], ride_id)["status"], "completed")
        self.assertEqual(self.store.wallet(self.driver["id"])["balance"],38000)
        self.assertEqual(self.store.wallet(self.passenger["id"])["balance"],962000)
        self.assertEqual(self.errors, [])

    def test_cancel_refund_and_role_validation(self):
        p = self.page
        p.locator("#token").fill(self.driver["token"])
        p.locator("#login-form button").click()
        expect(p.locator("#notice")).to_contain_text("راننده")
        self.login("passenger", self.passenger["token"])
        ride_id = self.request_ride()
        p.locator("#active-content").get_by_role("button", name="لغو سفر").click()
        p.locator("#confirm-yes").click()
        expect(p.locator("#active-panel")).to_be_hidden()
        self.assertEqual(self.store.get(self.passenger["id"], ride_id)["status"],"cancelled")
        self.assertEqual(self.store.wallet(self.passenger["id"])["balance"],1000000)
        p.locator("#logout").click()
        expect(p.locator("#login")).to_be_visible()
        self.assertEqual(self.errors, [])

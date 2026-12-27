"""Update-Dialog (static/js/update.js) im echten Browser: „Update laden“ zeigt den Fortschritt, danach
„Jetzt neu starten“; die Seite wartet auf das neue Programm und lädt neu. Der Updater ist nachgestellt,
es wird nichts geholt oder gestartet. Braucht Playwright mit Chromium, sonst übersprungen."""

from __future__ import annotations

import socket
import threading
import time

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_design import DESKTOP, browser, open_menu, open_page  # noqa: E402,F401

from lichtsteuerung import version  # noqa: E402
from lichtsteuerung.app import create_app  # noqa: E402
from lichtsteuerung.core import Core  # noqa: E402


class FakeUpdater:
    window = True      # Windows: eigenes Fenster mit dem Fortschritt

    def __init__(self):
        self.state = {"state": "idle"}
        self.restarts = []

    def check(self, force=False):
        return {"available": True, "behind": 2, "commits": ["Effekte: neue Ebene", "Playlists: Knopf"],
                "error": None, "can_run": True, "hint": None, "window": self.window, "current": "abc1234 2026-12-16", "checked": time.time()}

    def prepared(self):
        return dict(self.state)

    def prepare(self):
        self.state = {"state": "loading", "step": "Frage GitHub nach dem neuesten Stand …"}
        threading.Timer(1.2, lambda: setattr(self, "state", {
            "state": "ready", "behind": 2, "commits": [], "pip_after_stop": False, "installed": ["neupaket"]})).start()
        return dict(self.state)

    def restart(self, port):
        self.restarts.append(port)
        self.state = {**self.state, "state": "restarting"}
        return {"pip": False}


@pytest.fixture
def server(tmp_path):
    from werkzeug.serving import make_server

    core = Core(tmp_path / "daten", use_git=False)
    app, hub = create_app(core)
    fake = FakeUpdater()
    stopped = []
    app.config.update(UPDATER=fake, SHUTDOWN=lambda: stopped.append(1))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = make_server("127.0.0.1", port, app, threaded=True)
    core.start()
    hub.start()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{port}", fake, stopped
    srv.shutdown()
    hub.stop()
    core.stop()


def test_load_then_restart(server, browser, monkeypatch):   # noqa: F811
    url, fake, stopped = server
    page = open_page(browser, url + "/editor", DESKTOP)
    try:
        open_menu(page)
        page.click("#updateBtn")
        body = page.locator("#updateBody")
        go = page.locator("#updateGo")
        body.get_by_text("2 Änderungen auf GitHub").wait_for()
        assert go.is_visible() and go.inner_text() == "Update laden"
        assert "Licht läuft dabei weiter" in body.inner_text()
        go.click()
        body.get_by_text("Update wird geladen").wait_for()
        assert not go.is_visible()                       # während des Ladens nichts doppelt starten
        body.get_by_text("bereit zum Neustart").wait_for(timeout=8000)
        assert go.inner_text() == "Jetzt neu starten" and "neupaket" in body.inner_text()
        assert "5 bis 10 Sekunden" in body.inner_text() and "Fenster mit dem Fortschritt" in body.inner_text()
        go.click()
        page.locator("#updateOverlay").get_by_text("Neustart").first.wait_for()
        assert fake.restarts and not page.locator("#updateDialog").is_visible()
        page.wait_for_timeout(600)
        assert stopped == [1]
        # Das „neue“ Programm meldet einen anderen Startzeitpunkt: die Seite lädt neu
        with page.expect_navigation(timeout=8000):
            monkeypatch.setattr(version, "STARTED", version.STARTED + 100)
        page.wait_for_load_state("domcontentloaded")
        assert page.locator("#updateOverlay").count() == 0
        assert not page.errors, page.errors
    finally:
        page.close()


def test_without_window_a_failed_update_shows_up_in_the_page(server, browser, monkeypatch):   # noqa: F811
    """Linux/macOS: kein Fenster auf dem Rechner. Klappt das Update nicht, sagt die Seite selbst, warum."""
    url, fake, _ = server
    fake.window = False
    page = open_page(browser, url + "/editor", DESKTOP)
    try:
        open_menu(page)
        page.click("#updateBtn")
        body, go = page.locator("#updateBody"), page.locator("#updateGo")
        body.get_by_text("2 Änderungen auf GitHub").wait_for()
        go.click()
        body.get_by_text("bereit zum Neustart").wait_for(timeout=8000)
        assert "Fenster mit dem Fortschritt" not in body.inner_text()
        go.click()
        overlay = page.locator("#updateOverlay")
        overlay.get_by_text("Neustart").first.wait_for()
        assert "Lichtsteuerung aktualisieren" not in overlay.inner_text()
        fake.state = {"state": "error", "error": "Es läuft weiter die alte Version.", "log": ["CONFLICT <b>x</b>"]}
        monkeypatch.setattr(version, "STARTED", version.STARTED + 100)
        overlay.get_by_text("Update nicht eingesetzt").wait_for(timeout=8000)
        assert "alte Version" in overlay.inner_text()
        overlay.locator("summary").click()
        assert "CONFLICT <b>x</b>" in overlay.inner_text()
        with page.expect_navigation(timeout=8000):
            overlay.get_by_text("Seite neu laden").click()
        page.wait_for_load_state("networkidle")
        page.keyboard.press("Escape")                    # Neuigkeiten-Fenster
        open_menu(page)
        page.click("#updateBtn")                         # auch nach dem Neuladen steht der Grund noch im Dialog
        body.get_by_text("alte Version").wait_for()
        assert go.is_visible() and go.inner_text() == "Update laden"
        assert not page.errors, page.errors
    finally:
        page.close()

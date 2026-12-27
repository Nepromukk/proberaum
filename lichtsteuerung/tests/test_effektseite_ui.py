"""Effektseite und Kopfzeile im echten Browser: Leiste scrollt mit weg, „Speichern“ bleibt erreichbar, Ordner sind beim
Öffnen zu, die Adresse im Netz steht unter der Version bzw. am Handy ganz unten. Braucht Playwright, sonst übersprungen."""

from __future__ import annotations

import json
import urllib.request

import pytest

pytest.importorskip("playwright.sync_api")

from lichtsteuerung import handy                                          # noqa: E402
from test_ui_design import DESKTOP, PHONE, browser, open_page, server      # noqa: E402,F401

LAYER = {"generator": "wave", "color": "#5000ff", "blend": "add", "opacity": 0.6, "waves": 2, "speed": 0.5}


def _send(method: str, url: str, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req) as r:   # noqa: S310 - lokaler Testserver
        return json.loads(r.read())


@pytest.fixture(scope="module")
def filed(server):   # noqa: F811
    """Zwei Effekte in einem Ordner im Ordner."""
    ids = [_send("POST", server + "/api/effects", {"effect": {"name": n, "description": "", "brightness": 1, "speed": 1,
                                                              "mods": [], "layers": [LAYER] * 8}})["id"] for n in ("Innen A", "Innen B")]
    with urllib.request.urlopen(server + "/api/effects") as r:   # noqa: S310
        rest = [it for it in json.loads(r.read())["folders"]["items"] if it not in ids]
    _send("PUT", server + "/api/effect-folders", {"items": [*rest, {"id": "aussen01", "name": "KI · Test", "items": [
        {"id": "innen001", "name": "Innen", "items": ids}]}]})
    return ids


def test_folders_start_closed_and_search_opens(server, browser, filed):   # noqa: F811
    page = open_page(browser, server + "/editor", DESKTOP, "effekte")
    try:
        item = f'#fxList [data-fx="{filed[0]}"]'
        assert page.locator("#fxList .fx-folder.open").count() == 0 and page.locator(item).count() == 0
        page.click('[data-toggle="aussen01"]')
        page.click('[data-toggle="innen001"]')
        assert page.is_visible(item)
        page.click('[data-audio="calm"]')                      # gemerkter Filter ändert nichts am Auf und Zu
        assert page.is_visible(item)
        page.click('[data-toggle="aussen01"]')
        assert page.locator(item).count() == 0
        page.fill("#fxSearch", "Innen A")                      # Suche öffnet Ordner mit Treffern
        assert page.is_visible(item)
        page.fill("#fxSearch", "")
        assert page.locator(item).count() == 0
        # Neu gespeicherte Effekte sind zu sehen: ihr Ordner klappt auf
        page.fill("#fxSearch", "Innen A")
        page.click(item)
        page.wait_for_function("document.querySelector('#fxTitle').textContent === 'Innen A'")
        page.fill("#fxSearch", "")
        page.click("#fxMenu summary")
        page.click("#fxDuplicate")
        page.click("#fxSave")
        page.wait_for_selector("#fxList .fx-item.active")
        assert "Innen A (Kopie)" in page.inner_text("#fxList .fx-item.active")
        assert page.errors == []
    finally:
        page.close()


def test_live_folders_start_closed(server, browser, filed):   # noqa: F811
    # Gerät ohne echte Hardware: ohne Gerät gibt es kein Ziel und nichts läuft
    _send("POST", server + "/api/devices", {"id": "probe-live", "host": "127.0.0.1", "pixel_count": 30, "type": "roehre",
                                            "ddp_port": 47011, "http_port": 47011})
    page = open_page(browser, server + "/live", PHONE)
    try:
        page.click('[data-tab-btn="fx"]')
        head = page.locator(".live-fx-head", has_text="Innen")
        tile = page.locator(f'[data-fx-tile="{filed[0]}"]')
        assert head.get_attribute("aria-expanded") == "false" and not tile.is_visible()
        assert head.bounding_box()["height"] >= 44
        head.click()
        assert head.get_attribute("aria-expanded") == "true" and tile.is_visible()
        # Läuft ein Effekt im Ordner, steht das auch in der zugeklappten Zeile
        tile.locator(".live-fx-main").click()
        head.locator(".run").wait_for(state="visible")
        head.click()
        assert not tile.is_visible() and head.locator(".run").is_visible()
        head.click()
        tile.locator(".live-fx-main").click()                  # wieder aus
        head.locator(".run").wait_for(state="hidden")
        head.click()
        # Suche klappt auf, danach gilt wieder der alte Stand
        page.fill("#fxFilter", "Innen A")
        assert tile.is_visible()
        page.fill("#fxFilter", "")
        assert not tile.is_visible()
        assert page.errors == []
    finally:
        page.close()


def test_bar_scrolls_away_and_save_stays_reachable(server, browser, filed):   # noqa: F811
    page = open_page(browser, server + "/editor", DESKTOP, "effekte")
    try:
        page.fill("#fxSearch", "Innen B")
        page.click(f'#fxList [data-fx="{filed[1]}"]')
        page.wait_for_function("document.querySelector('#fxTitle').textContent === 'Innen B'")
        page.evaluate("window.scrollTo(0, 700)")
        page.wait_for_function("document.querySelector('#fxBar').classList.contains('is-away')")
        top = page.locator(".topbar").bounding_box()["height"]
        bar = page.locator("#fxBar").bounding_box()
        assert bar["y"] + bar["height"] < top                   # Leiste ganz aus dem Bild
        save = lambda: page.locator("#fxSave").bounding_box()   # noqa: E731
        assert save()["y"] < 0                                  # nichts geändert: kein schwebender Knopf
        num = page.locator('.layer-split input[type="number"]').first
        num.fill("0.3")
        num.press("Tab")
        page.wait_for_function("document.querySelector('#fxBar').classList.contains('is-dirty')")
        box, main = save(), page.locator(".fx-main").bounding_box()
        assert top < box["y"] and box["y"] + box["height"] <= DESKTOP["height"]
        assert main["x"] < box["x"] and box["x"] + box["width"] <= main["x"] + main["width"]
        page.click("#fxSave")
        page.wait_for_function("!document.querySelector('#fxBar').classList.contains('is-dirty')")
        assert page.errors == []
    finally:
        page.close()


def test_network_address_in_header_and_at_the_bottom_on_phones(server, browser, monkeypatch):   # noqa: F811
    monkeypatch.setattr(handy, "local_ip", lambda: "192.168.1.103")
    addr = "192.168.1.103:" + server.rsplit(":", 1)[1]
    for path in ("/editor", "/live"):
        page = open_page(browser, server + path, DESKTOP)
        head = "#topStatus > summary .app-addr" if path == "/editor" else ".brand .app-addr"
        assert page.inner_text(head) == addr and not page.is_visible(".net-foot")
        page.close()
        page = open_page(browser, server + path, PHONE)
        assert page.inner_text(".net-foot").endswith("Im Netz: " + addr) and not page.is_visible(head)
        page.close()
    monkeypatch.setattr(handy, "local_ip", lambda: None)
    page = open_page(browser, server + "/editor", DESKTOP)
    assert page.inner_text("#topStatus > summary .app-addr") == "kein Netz"
    page.close()

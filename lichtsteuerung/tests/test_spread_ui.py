"""„Mehrere Geräte“ im Effekt-Editor: Wahl, Versatz, Reihenfolge der Geräte. Braucht Playwright, sonst übersprungen."""

from __future__ import annotations

import json
import urllib.request

import pytest

pytest.importorskip("playwright.sync_api")

from test_effektseite_ui import LAYER, _send                               # noqa: E402
from test_ui_design import DESKTOP, PHONE, browser, open_page, server      # noqa: E402,F401


def _state(server) -> dict:   # noqa: F811
    with urllib.request.urlopen(server + "/api/state") as r:   # noqa: S310 - lokaler Testserver
        return json.loads(r.read())


@pytest.fixture(scope="module")
def effect(server):   # noqa: F811
    for i in range(3):
        _send("POST", server + "/api/devices", {"id": f"kette-{i}", "name": f"Kette {i}", "host": "127.0.0.1", "pixel_count": 30,
                                                "type": "roehre", "ddp_port": 47020 + i, "http_port": 47020 + i})
    return _send("POST", server + "/api/effects", {"effect": {"name": "Viele Röhren", "layers": [LAYER]}})["id"]


def _open(page, effect):
    page.fill("#fxSearch", "Viele Röhren")
    page.click(f'#fxList [data-fx="{effect}"]')
    page.wait_for_function("document.querySelector('#fxTitle').textContent === 'Viele Röhren'")


def test_choose_mode_and_save(server, browser, effect):   # noqa: F811
    page = open_page(browser, server + "/editor", DESKTOP, "effekte")
    try:
        _open(page, effect)
        assert page.get_attribute('[data-spread="normal"]', "aria-pressed") == "true"
        assert page.locator("[data-order], .fx-offset").count() == 0
        page.click('[data-spread="offset"]')
        num = page.locator('.fx-offset input[type="number"]')
        num.fill("0.2")
        num.press("Tab")
        # Die Anzeigen daneben laufen mit versetzten Geräten weiter (Werte vom Server statt „NaN“)
        page.wait_for_function("document.querySelector('.sig[data-sig=\"beat\"] .sig-val').textContent !== ''")
        assert "NaN" not in page.inner_text(".fx-main")
        page.click("#fxSave")
        page.wait_for_function("!document.querySelector('#fxBar').classList.contains('is-dirty')")
        with urllib.request.urlopen(f"{server}/api/effects/{effect}") as r:   # noqa: S310
            full = json.loads(r.read())
        full = full.get("effect", full)
        assert full["spread"] == "offset" and full["offset"] == 0.2
        page.click('[data-spread="long"]')
        assert page.locator(".fx-offset").count() == 0 and page.is_visible("[data-order]")
        page.keyboard.press("Control+z")                       # ein Schritt zurück: wieder versetzt
        page.wait_for_selector('[data-spread="offset"][aria-pressed="true"]')
        page.click("#fxMode button:first-child")
        assert not page.is_visible("#fxSpread")                # „Einfach“ bleibt einfach
        page.click("#fxMode button:last-child")
        assert page.errors == []
    finally:
        page.close()


def test_order_dialog(server, browser, effect):   # noqa: F811
    page = open_page(browser, server + "/editor", PHONE, "effekte")
    page.set_default_timeout(5000)
    try:                                                       # ein Effekt ist beim Öffnen schon offen
        page.click('[data-spread="long"]')
        page.click("[data-order]")
        names = lambda: page.locator("#orderList b").all_inner_texts()   # noqa: E731
        first = names()
        assert len(first) >= 3 and page.is_disabled("#orderAuto")
        for b in page.locator("#orderList button").all():
            box = b.bounding_box()
            assert box["x"] >= 0 and box["x"] + box["width"] <= PHONE["width"]
        page.click('#orderList [data-i="0"] [data-move="1"]')
        assert names() == [first[1], first[0], *first[2:]]
        way = page.inner_text('#orderList [data-i="1"] .order-name .muted')
        page.click('#orderList [data-i="1"] [data-turn]')
        assert page.inner_text('#orderList [data-i="1"] .order-name .muted') != way
        page.click("#orderOk")
        page.wait_for_function("!document.querySelector('#orderDialog').open")
        by_id = {d["id"]: d["name"] or d["id"] for d in _state(server)["devices"]}
        assert [by_id[c["id"]] for c in _state(server)["settings"]["chain"]] == [first[1], first[0], *first[2:]]
        page.click("[data-order]")
        assert names()[0] == first[1]
        page.click("#orderAuto")
        page.wait_for_function("document.querySelector('#orderAuto').disabled")
        assert names() == first and _state(server)["settings"]["chain"] == []
        page.click('#orderDialog [value="cancel"]')
        assert page.errors == []
    finally:
        page.close()

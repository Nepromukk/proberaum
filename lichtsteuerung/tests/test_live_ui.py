"""Live-Ansicht im echten Browser: startet mit den Effekten, Pads zeigen die Bibliothek, Fader folgen dem laufenden
Effekt. Alte Merker im Browser von vor v0.54 (Reiter und Pads „Szenen“) stören nicht. Braucht Playwright."""

from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")

from test_effektseite_ui import _send                                     # noqa: E402
from test_ui_design import DESKTOP, PHONE, browser, open_page, server     # noqa: E402,F401


def test_live_starts_with_effects_and_faders_follow(server, browser):   # noqa: F811
    _send("POST", server + "/api/devices", {"id": "probe-fader", "host": "127.0.0.1", "pixel_count": 30, "type": "roehre",
                                            "ddp_port": 47012, "http_port": 47012})
    key = _send("POST", server + "/api/effects", {"effect": {"name": "Aaa Fader", "layers": [
        {"generator": "gradient", "colors": ["#ff0000"], "mods": [{"param": "opacity", "source": "fader3"}]}]}})["id"]
    page = open_page(browser, server + "/live", PHONE)
    try:
        assert page.locator("#liveTabs [role=tab]:visible").all_inner_texts() == ["Effekte", "Pads", "Mehr"]
        assert page.is_visible("#fxFilter")
        page.fill("#fxFilter", "Aaa Fader")
        page.click(f'#liveFx [data-fx="{key}"]')
        page.wait_for_selector(f'#liveFx [data-fx-tile="{key}"].on')
        page.click('[data-tab-btn="mo"]')
        page.wait_for_selector('[data-fader="3"]')
        assert page.locator("[data-fader]").count() == 1
        page.click('[data-tab-btn="pd"]')
        pad = page.locator(f'#padFx [data-fx="{key}"]')
        assert "on" in pad.get_attribute("class")
        # Bibliothek passt nicht auf den Bildschirm: Blackout bis Stopp bleiben trotzdem zu sehen
        view, stop = page.locator("#padView").bounding_box(), page.locator("#padStop").bounding_box()
        assert "scrolls" in page.get_attribute("#padView", "class")
        assert stop["y"] + stop["height"] <= view["y"] + view["height"]
        pad.click()                                            # leuchtendes Pad nochmal = aus, Fader geht mit
        page.wait_for_selector(f'#padFx [data-fx="{key}"]:not(.on)')
        page.click('[data-tab-btn="mo"]')
        page.wait_for_selector("#faderBox", state="hidden")
        page.keyboard.press("1")                               # früher „Szene 1“
        assert page.errors == []
    finally:
        page.close()


def test_remembered_scenes_tab_and_pads_fall_back(server, browser):   # noqa: F811
    page = browser.new_page(viewport=PHONE)
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script("localStorage.setItem('licht.liveTab', 'sc'); localStorage.setItem('licht.padBank', 'scenes')")
    try:
        page.goto(server + "/live")
        page.wait_for_selector("#fxFilter", state="visible")
        page.click('[data-tab-btn="pd"]')
        page.wait_for_selector("#padFx [data-fx]")
        assert page.get_attribute('[data-bank="effects"]', "aria-pressed") == "true"
        assert errors == []
    finally:
        page.close()


def test_old_bookmark_of_scenes_tab_opens_effects(server, browser):   # noqa: F811
    page = open_page(browser, server + "/editor#szenen", DESKTOP)
    try:
        assert page.is_visible("#tab-effekte") and page.locator('[data-tab="szenen"]').count() == 0
        assert page.errors == []
    finally:
        page.close()


def test_midi_tab_binds_effects_one_after_another(server, browser):   # noqa: F811
    _send("PUT", server + "/api/midi", {})
    page = open_page(browser, server + "/editor", DESKTOP)
    try:
        page.click('[data-tab="midi"]')
        page.wait_for_function("document.querySelectorAll('#midiAddFn option').length > 20")
        assert any(x.startswith("Effekte") for x in page.eval_on_selector_all("#midiAddFn optgroup", "l => l.map((g) => g.label)"))
        for name in ("nebel", "glut"):
            page.select_option("#midiAddFn", page.locator(f'#midiAddFn option[data-fn*=\'"{name}"\']').first.get_attribute("value"))
            page.click("#midiAdd")
            page.wait_for_selector(f"#midiBindings .midi-fn:has-text('Effekt „{name.capitalize()}“')")
        page.evaluate("document.querySelector('#midiRefresh').click()")   # lädt die Liste neu
        page.wait_for_timeout(400)
        assert page.eval_on_selector("#midiAddFn", "s => s.selectedOptions[0].dataset.fn").count('"glut"') == 1
        assert _send("GET", server + "/api/midi", None)["config"]["bindings"][0]["params"] == {"effect": "nebel"}
        assert page.errors == []
    finally:
        page.close()
        _send("PUT", server + "/api/midi", {})

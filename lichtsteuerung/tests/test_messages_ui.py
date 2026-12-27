"""Tab „Meldungen“ im Browser: Zähler, Liste, Knopf in der kurzen Meldung, Hinweise nach dem Übernehmen.
Braucht Playwright mit Chromium, sonst übersprungen."""

from __future__ import annotations

import json
import urllib.request

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_design import DESKTOP, PHONE, browser, open_page, server  # noqa: E402,F401

FX = {"name": "Meldungs-Probe", "blub": 1, "layers": [{"generator": "gradient", "colors": ["#400080"], "opacity": 3}]}


@pytest.fixture(autouse=True)
def empty(server):   # noqa: F811
    urllib.request.urlopen(urllib.request.Request(server + "/api/messages", method="DELETE")).close()


def test_corrections_stay_and_are_in_the_list(server, browser):   # noqa: F811
    page = open_page(browser, server + "/editor", DESKTOP, "effekte")
    try:
        page.click('[data-fxpane="ai"]')
        page.fill("#fxAnswer", json.dumps(FX))
        page.click("#fxImport")
        page.wait_for_selector("#fxWarnings .fx-notes-head")
        page.wait_for_timeout(1000)      # die Vorschau meldet kurz danach „alles gut“, das darf nichts wegwischen
        warnings = page.inner_text("#fxWarnings")
        assert "opacity" in warnings and "blub" in warnings
        assert page.inner_text("#toast").startswith("Übernommen mit 2 Korrekturen")
        page.wait_for_selector("#msgCount:not([hidden])")
        assert page.inner_text("#msgCount") == "1" and "warn" in page.get_attribute("#msgCount", "class")

        page.click(".toast-link")
        page.wait_for_selector(".msg")
        body = page.inner_text("#msgList")
        assert "Meldungs-Probe" in body and "blub: unbekanntes Feld entfernt" in body and "neu" in body
        page.wait_for_selector("#msgCount", state="hidden")

        page.click('button[data-tab="effekte"]')     # anderer Effekt: Hinweise gehören nicht mehr dazu
        page.on("dialog", lambda d: d.accept())
        page.click("#fxNew")
        page.wait_for_function("!document.querySelector('#fxWarnings .fx-notes-head')")
        assert not page.errors
    finally:
        page.close()


def test_errors_are_logged_once_with_place_and_filter(server, browser):   # noqa: F811
    page = open_page(browser, server + "/editor", DESKTOP, "audio")
    try:
        page.evaluate("""async () => {
          const c = await import("/static/js/core.js");
          try { await c.api("DELETE", "/api/effects/gibts-nicht"); } catch (e) { c.toast(`Probe: ${e.message}`, true); }
          c.api("DELETE", "/api/effects/gibts-auch-nicht").catch(() => {});       // ohne Meldung auf dem Bildschirm
          c.api("POST", "/api/draft", { target: "*", effect: {} }).catch(() => {});  // halb getippt: nicht ins Protokoll
        }""")
        page.wait_for_function("document.querySelector('#msgCount').textContent === '2'")
        assert "bad" in page.get_attribute("#msgCount", "class")
        page.click('button[data-tab="meldungen"]')
        page.wait_for_selector(".msg")
        texts = page.locator(".msg-text").all_inner_texts()
        assert len(texts) == 2 and any(t.startswith("Probe: ") for t in texts), texts
        assert "Editor › Audio" in page.inner_text("#msgList")
        page.click('[data-msg-level="warn"]')
        assert page.locator(".msg").count() == 0
        page.click('[data-msg-level="error"]')
        assert page.locator(".msg").count() == 2
        page.on("dialog", lambda d: d.accept())
        page.click("#msgClear")
        page.wait_for_function("!document.querySelector('.msg')")
        assert not page.errors
    finally:
        page.close()


def test_collected_without_connection(server, browser):   # noqa: F811
    page = open_page(browser, server + "/editor", PHONE, "meldungen")
    try:
        page.route("**/api/messages/report", lambda r: r.abort())
        page.evaluate("import('/static/js/core.js').then((c) => c.toast('ohne Netz', true))")
        page.wait_for_timeout(400)
        assert page.locator(".msg").count() == 0
        page.unroute("**/api/messages/report")
        page.evaluate("import('/static/js/core.js').then((c) => c.emit('connection', true))")
        page.wait_for_selector(".msg")
        assert "ohne Netz" in page.inner_text(".msg")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        page.close()


def test_live_view_reports_too(server, browser):   # noqa: F811
    page = open_page(browser, server + "/live", PHONE)
    try:
        page.evaluate("import('/static/js/core.js').then((c) => c.toast('Pult-Fehler', true))")
        page.wait_for_timeout(300)
        assert page.locator(".toast-link").count() == 0      # den Tab gibt es hier nicht
        got = json.load(urllib.request.urlopen(server + "/api/messages"))["items"]
        assert [(m["text"], m["source"]) for m in got] == [("Pult-Fehler", "Live-Ansicht")]
    finally:
        page.close()

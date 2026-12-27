"""Effekte exportieren im Editor: einzelner Effekt über das ⋯-Menü, mehrere als ZIP über die Bibliothek.
Braucht Playwright mit Chromium, sonst übersprungen."""

from __future__ import annotations

import io
import json
import re
import zipfile

import pytest

pytest.importorskip("playwright.sync_api")

from test_fxshape_ui import _post  # noqa: E402
from test_ui_design import DESKTOP, PHONE, browser, open_page, server  # noqa: E402,F401


def _fx(name):
    return {"name": name, "layers": [{"generator": "gradient", "colors": ["#400080", "#000000"]}]}


def test_export_open_effect_from_menu_on_phone(server, browser):   # noqa: F811
    key = _post(server + "/api/effects", {"effect": _fx("Export Handy")})["id"]
    page = open_page(browser, server + "/editor", PHONE, "effekte")
    try:
        if page.is_visible("#fxToggle") and page.inner_text("#fxToggle") != "Liste ausblenden":
            page.click("#fxToggle")
        page.click(f'#fxList [data-fx="{key}"]')
        page.wait_for_function(f"document.querySelector('#fxTitle').textContent === 'Export Handy'", timeout=5000)
        page.click("#fxMenu summary")
        with page.expect_download(timeout=5000) as dl:
            page.click("#fxExport")
        d = dl.value
        assert d.suggested_filename == f"{key}.json"
        data = json.loads(open(d.path(), encoding="utf-8").read())
        assert data["name"] == "Export Handy"
        assert "heruntergeladen" in page.inner_text("#toast")
        assert not page.errors
    finally:
        page.close()


def test_export_dialog_downloads_zip_of_search_hits(server, browser):   # noqa: F811
    a = _post(server + "/api/effects", {"effect": _fx("Export Zip Eins")})["id"]
    b = _post(server + "/api/effects", {"effect": _fx("Export Zip Zwei")})["id"]
    page = open_page(browser, server + "/editor", DESKTOP, "effekte")
    try:
        page.fill("#fxSearch", "Export Zip")
        page.click("#fxExportMany")
        page.wait_for_selector("#dialog[open]", timeout=5000)
        assert page.input_value('#dialogBody select[name="what"]') == "@shown"
        assert "(2 Effekte)" in page.inner_text('#dialogBody select[name="what"]')
        with page.expect_download(timeout=5000) as dl:
            page.click("#dialogOk")
        d = dl.value
        assert d.suggested_filename.startswith("effekte-auswahl-") and d.suggested_filename.endswith(".zip")
        names = zipfile.ZipFile(io.BytesIO(open(d.path(), "rb").read())).namelist()
        assert sorted(n.rsplit("/", 1)[-1] for n in names) == sorted([f"{a}.json", f"{b}.json"])
        page.wait_for_selector("#dialog:not([open])", state="attached", timeout=5000)
        assert not page.errors
    finally:
        page.close()


def test_pack_for_party(server, browser):   # noqa: F811
    page = open_page(browser, server + "/editor", DESKTOP, "system")
    try:
        with page.expect_download(timeout=10000) as dl:
            page.click("#partyPack")
        d = dl.value
        assert re.fullmatch(r"party-[0-9-]{10}\.json", d.suggested_filename)
        data = json.loads(open(d.path(), encoding="utf-8").read())
        assert data["format"] == 1 and data["effects"]
        text = page.inner_text("#partyResult")
        assert d.suggested_filename in text and f"{len(data['effects'])} Effekten" in text
        assert data["units"] or "Kein Gerät ist eingeschaltet" in text   # was fehlt, steht direkt darunter
        assert not page.errors
    finally:
        page.close()

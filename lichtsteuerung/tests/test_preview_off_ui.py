"""3D-Vorschau aus: Die Vorschau-Fenster in Effekte und Szenen verschwinden, ein Knopf schaltet sie wieder ein."""

from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_design import DESKTOP, browser, open_page, server  # noqa: E402,F401


def test_preview_off_hides_preview_windows(server, browser):   # noqa: F811
    page = open_page(browser, server + "/editor", DESKTOP, "effekte")
    try:
        assert page.is_visible("#fxRoom") and not page.is_visible(".fx-side .preview-off")
        page.uncheck("#previewToggle")
        assert not page.is_visible("#fxRoom") and not page.is_visible("[data-fxbig]")
        assert page.is_visible(".fx-side .preview-off")
        assert page.evaluate("localStorage.getItem('licht.preview')") == "off"

        page.click('button[data-tab="szenen"]')
        assert not page.is_visible("#scnRoom") and page.is_visible("#tab-szenen .preview-off")

        page.click("#tab-szenen [data-preview-on]")
        assert page.is_checked("#previewToggle") and page.is_visible("#scnRoom")
        assert not page.is_visible("#tab-szenen .preview-off")
        assert page.errors == []
    finally:
        page.close()

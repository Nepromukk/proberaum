"""3D-Vorschau aus: Das Vorschau-Fenster in Effekte verschwindet, ein Knopf schaltet es wieder ein."""

from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_design import DESKTOP, browser, open_menu, open_page, server  # noqa: E402,F401


def test_preview_off_hides_preview_windows(server, browser):   # noqa: F811
    page = open_page(browser, server + "/editor", DESKTOP, "effekte")
    try:
        assert page.is_visible("#fxRoom") and not page.is_visible(".fx-side .preview-off")
        open_menu(page)
        page.uncheck("#previewToggle")
        assert not page.is_visible("#fxRoom") and not page.is_visible("[data-fxbig]")
        assert page.is_visible(".fx-side .preview-off")
        assert page.evaluate("localStorage.getItem('licht.preview')") == "off"

        page.keyboard.press("Escape")        # Menü ⋯ zu
        page.click(".fx-side [data-preview-on]")
        assert page.is_checked("#previewToggle") and page.is_visible("#fxRoom")
        assert not page.is_visible(".fx-side .preview-off")
        assert page.errors == []
    finally:
        page.close()

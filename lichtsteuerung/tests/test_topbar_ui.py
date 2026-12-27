"""Kopfzeile im Editor: eine Zeile auf jeder Breite, nichts abgeschnitten, jede Funktion erreichbar. Braucht Playwright."""

from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_design import DESKTOP, PHONE, browser, go_tab, open_menu, open_page, server  # noqa: E402,F401

TABLET = {"width": 768, "height": 1024}
WIDTHS = [320, 360, 390, 430, 600, 767, 768, 860, 861, 1024, 1100, 1101, 1272, 1273, 1365, 1366, 1460, 1920]
# Was sichtbar ist, darf weder überstehen noch sich überdecken
MEASURE = """() => {
  const bar = document.querySelector("#topbar"), r = bar.getBoundingClientRect();
  const parts = [...bar.children].flatMap((c) => c.matches(".top-nav, .top-mid") ? [...c.children] : [c])
    .filter((c) => !c.matches(".sr-only")).map((c) => [c.id || c.className, c.getBoundingClientRect()]).filter(([, b]) => b.width);
  const bad = [];
  parts.forEach(([n, b], i) => {
    if (b.left < 0 || b.right > innerWidth + .5) bad.push(`${n} steht über: ${b.left}–${b.right}`);
    if (b.top < r.top || b.bottom > r.bottom) bad.push(`${n} zu hoch`);
    const next = parts[i + 1];
    if (next && next[1].left < b.right - .5) bad.push(`${n} überdeckt ${next[0]}`);
  });
  return { height: r.height, bad, master: document.querySelector("#master").getBoundingClientRect().width };
}"""


@pytest.mark.parametrize("pointer", ["fine", "coarse"])
def test_one_line_on_every_width(server, browser, pointer):   # noqa: F811
    page = open_page(browser, server + "/editor", DESKTOP, "raum")
    try:
        page.context.new_cdp_session(page).send("Emulation.setEmulatedMedia", {"features": [{"name": "pointer", "value": pointer}]})
        # breitester Zustand: alle Zähler da, Tempo und Bildrate dreistellig
        page.evaluate("""() => { for (const id of ["msgCount", "msgCountPick", "moreCount"]) {
          const c = document.getElementById(id); c.hidden = false; c.textContent = "12"; } }""")
        for w in WIDTHS:
            page.set_viewport_size({"width": w, "height": 800})
            page.wait_for_timeout(60)
            m = page.evaluate(MEASURE)
            assert not m["bad"], (w, m["bad"])
            assert m["height"] <= 58, (w, m["height"])
            assert m["master"] >= (30 if w < 360 else 60), (w, m["master"])
        assert not page.errors, page.errors
    finally:
        page.close()


@pytest.mark.parametrize("size", [DESKTOP, TABLET, PHONE], ids=["rechner", "tablet", "handy"])
def test_everything_is_reachable(server, browser, size):   # noqa: F811
    """Jede Funktion der Kopfzeile ist auf jeder Größe da: in der Zeile, in der Liste oder unter ⋯."""
    page = open_page(browser, server + "/editor", size, "effekte")
    try:
        for sel in ("#roomBtn", "#master", "#blackout", "#topMore > summary"):
            assert page.is_visible(sel), sel
        assert page.is_visible("#tapBtn") != (size is PHONE)
        assert page.is_visible("#outputBtn") == (size is DESKTOP)
        if size is not DESKTOP:
            assert page.inner_text("#tabPickLabel") == "Effekte"
            page.click("#tabPick")
        for tab in ("raum", "playlists", "effekte", "audio", "midi", "geraete", "system", "meldungen"):
            assert page.is_visible(f'#tabNav [data-tab="{tab}"]'), tab
        assert page.is_visible("#tabNav .live-link")
        open_menu(page)
        assert size is DESKTOP or not page.is_visible("#tabNav")          # immer nur eins offen
        for sel in ("#previewToggle", "#helpBtn", "#handyBtn", "#wishBtn", "#newsBtn", "#updateBtn", "#restartBtn", "#quitBtn"):
            assert page.is_visible(sel), sel
        assert page.is_visible("#outputMenu") == (size is not DESKTOP)
        assert page.is_visible("#tapMenu") == (size is PHONE)
        box = page.locator("#topMore > .menu-pop").bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= size["width"] and box["y"] + box["height"] <= size["height"]
        assert not page.errors, page.errors
    finally:
        page.close()


def test_menus_open_and_close(server, browser):   # noqa: F811
    page = open_page(browser, server + "/editor", TABLET, "raum")
    try:
        page.click("#tabPick")
        assert page.get_attribute("#tabPick", "aria-expanded") == "true"
        page.keyboard.press("Escape")
        assert not page.is_visible("#tabNav") and page.evaluate("document.activeElement.id") == "tabPick"
        go_tab(page, "audio")
        assert page.is_visible("#tab-audio") and not page.is_visible("#tabNav") and page.inner_text("#tabPickLabel") == "Audio"
        page.click("#topStatus > summary")
        assert page.is_visible("#fps") and page.is_visible("#cpuLoad")
        open_menu(page)
        assert not page.is_visible("#fps")
        page.mouse.click(300, 900)                                        # daneben
        assert not page.is_visible("#newsBtn")
        open_menu(page)
        page.click("#newsBtn")                                            # Fenster auf, Menü zu
        assert page.locator("dialog[open]").count() == 1 and not page.is_visible("#updateBtn")
        assert not page.errors, page.errors
    finally:
        page.close()


def test_output_is_the_same_in_bar_and_menu(server, browser):   # noqa: F811
    page = open_page(browser, server + "/editor", TABLET, "raum")
    off = "document.querySelector('#topbar').classList.contains('no-output')"
    try:
        page.wait_for_function("document.querySelector('#output').checked")
        open_menu(page)
        page.uncheck("#outputMenu")
        assert page.is_visible("#outputMenu") and page.evaluate(off)      # Haken lassen das Menü offen, ⋯ warnt
        page.set_viewport_size(DESKTOP)
        page.wait_for_timeout(1200)                                       # Stand kommt vom Programm zurück
        assert not page.is_checked("#output") and page.evaluate(off)
        page.click("#outputBtn")
        page.wait_for_timeout(1200)
        assert page.is_checked("#output") and page.is_checked("#outputMenu") and not page.evaluate(off)
        assert not page.errors, page.errors
    finally:
        page.close()


def test_status_says_when_the_computer_is_too_slow(server, browser):   # noqa: F811
    page = open_page(browser, server + "/editor", DESKTOP, "raum")
    slow = """async () => { const c = await import("/static/js/core.js");
      c.emit("live", { engine: { fps: 21, fps_target: 60, tick_ms: 40, tick_cpu_ms: 40, late_ms: 9, runtime: {} } }); }"""
    try:
        assert page.is_visible("#appVersion") and not page.is_visible("#statusWarn")
        page.evaluate("() => { const n = performance.now.bind(performance); window.__skip = 0; performance.now = () => n() + window.__skip; }")
        page.evaluate(slow)
        page.evaluate("window.__skip = 4000")
        seen = page.evaluate("""async (src) => { await eval("(" + src + ")")();
          const q = (s) => document.querySelector(s);
          return [q("#statusWarn").textContent, q("#appVersion").hidden, q("#statusHint").textContent, q("#topbar").className]; }""", slow)
        assert seen[0] == "21 / 60 fps" and seen[1] and "rechnet zu viel" in seen[2] and "strained" in seen[3]
        page.evaluate("import('/static/js/core.js').then((c) => c.emit('connection', false))")
        assert "offline" in page.get_attribute("#topbar", "class") and page.is_visible("#appVersion")
    finally:
        page.close()

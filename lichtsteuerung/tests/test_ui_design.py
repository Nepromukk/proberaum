"""Design absichern: Screenshot-Vergleich und Barrierefreiheit (Kontrast, Namen, Tastatur).

Braucht Playwright mit Chromium und läuft sonst nicht (wird übersprungen). Auf dem Proberaum-Rechner
ist das nicht installiert, gedacht für Entwicklungsrechner und Claude-Sitzungen.

Screenshots: Jede Seite wird mit einem frischen Datenordner (keine Geräte, nur eingebaute Effekte)
aufgenommen und mit `tests/visual/baseline/<name>.png` verglichen. Zappelige Teile (3D-Vorschau,
Spektrum, Uhrzeit, Version) werden abgedeckt, Animationen ausgeschaltet. Weicht mehr als
MAX_DIFF der Pixel deutlich ab, schlägt der Test fehl und legt Ist-Bild und Unterschied (rot) nach
`tests/visual/_out/`. Gewollte Änderung: `LICHT_VISUAL_UPDATE=1 python -m pytest tests/test_ui_design.py`
schreibt neue Vergleichsbilder. Die Bilder hängen an Schriftdarstellung und Browser: Passt
`baseline/meta.json` nicht zum aktuellen System, wird nur verglichen, wenn LICHT_VISUAL_UPDATE gesetzt ist.

Barrierefreiheit (ohne Vergleichsbilder, auf jedem System mit Playwright): WCAG-Kontrast aller
sichtbaren Texte (4,5:1, große Schrift 3:1), jedes Bedienelement hat einen Namen, kein positiver
tabindex, Fokus ist sichtbar, Dialoge schließen mit Esc.
"""

from __future__ import annotations

import base64
import json
import os
import platform
import socket
import threading
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from lichtsteuerung.app import create_app   # noqa: E402
from lichtsteuerung.core import Core        # noqa: E402

HERE = Path(__file__).parent / "visual"
BASE = HERE / "baseline"
OUT = HERE / "_out"
UPDATE = bool(os.environ.get("LICHT_VISUAL_UPDATE"))
MAX_DIFF = 0.004          # Anteil der Pixel, die abweichen dürfen (Kantenglättung)
PIXEL_TOL = 40            # so viel darf ein Farbkanal abweichen, ohne zu zählen

DESKTOP = {"width": 1400, "height": 900}
PHONE = {"width": 390, "height": 844}
TABS = ["effekte", "playlists", "raum", "geraete", "audio", "midi", "system", "meldungen"]
# Teile, deren Inhalt sich von selbst ändert
MASK = ["canvas", ".sig-val", ".sig-bar", ".fx-play-state", "#appVersion", "summary [data-net-addr]", ".brand [data-net-addr]",
        ".net-foot [data-net-addr]", "[data-app-version]", ".version", "#bpmHead", "#beatDot", ".toast", "#clock", "#lvl-db", "#dbVal"]
STILL_CSS = """*, *::before, *::after { animation: none !important; transition: none !important;
  caret-color: transparent !important; scroll-behavior: auto !important; }"""


def _launch(p):
    exe = os.environ.get("LICHT_CHROME")
    for kw in ({"executable_path": exe} if exe else {}, {"executable_path": "/usr/bin/google-chrome"},
               {"executable_path": "/opt/pw-browsers/chromium"}):
        if kw.get("executable_path") and not Path(kw["executable_path"]).exists():
            continue
        try:
            return p.chromium.launch(**kw)
        except Exception:   # noqa: BLE001 - nächsten Weg probieren
            continue
    pytest.skip("Kein Chromium für Playwright gefunden")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    from werkzeug.serving import make_server

    core = Core(tmp_path_factory.mktemp("ui") / "daten", use_git=False)
    app, hub = create_app(core)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = make_server("127.0.0.1", port, app, threaded=True)
    core.start()
    hub.start()
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{port}"
    srv.shutdown()
    hub.stop()
    core.stop()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        b = _launch(p)
        yield b
        b.close()


def open_page(browser, url: str, viewport: dict, tab: str | None = None):
    page = browser.new_page(viewport=viewport, device_scale_factor=1, reduced_motion="reduce",
                            color_scheme="dark", locale="de-DE", timezone_id="Europe/Berlin")
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script("localStorage.clear()")
    page.goto(url)
    page.wait_for_load_state("networkidle")
    page.add_style_tag(content=STILL_CSS)
    page.evaluate("document.fonts.ready")
    page.keyboard.press("Escape")       # Neuigkeiten-Fenster nach dem Start
    if tab:
        go_tab(page, tab)
    page.wait_for_timeout(500)
    page.evaluate("window.scrollTo(0, 0)")
    page.errors = errors
    return page


def go_tab(page, tab: str) -> None:
    """Reiter wählen: am Rechner direkt, auf Tablet und Handy erst die Liste aufklappen."""
    if page.locator("#tabPick").is_visible():
        page.click("#tabPick")
    page.click(f'button[data-tab="{tab}"]')


def open_menu(page) -> None:
    """Menü ⋯ in der Kopfzeile öffnen (Update, Neuigkeiten, Neu starten …)."""
    if not page.locator("#topMore[open]").count():
        page.click("#topMore > summary")


# ---------- Screenshots ----------

def _meta() -> dict:
    return {"platform": platform.system(), "browser": None}


COMPARE_JS = """async ([a, b, tol]) => {
  const load = (src) => new Promise((ok, bad) => { const i = new Image(); i.onload = () => ok(i); i.onerror = bad; i.src = src; });
  const [ia, ib] = await Promise.all([load(a), load(b)]);
  if (ia.width !== ib.width || ia.height !== ib.height) return { size: [ia.width, ia.height, ib.width, ib.height] };
  const c = document.createElement("canvas"); c.width = ia.width; c.height = ia.height;
  const g = c.getContext("2d");
  g.drawImage(ia, 0, 0); const da = g.getImageData(0, 0, c.width, c.height);
  g.drawImage(ib, 0, 0); const db = g.getImageData(0, 0, c.width, c.height);
  const out = g.createImageData(c.width, c.height);
  let bad = 0;
  for (let i = 0; i < da.data.length; i += 4) {
    const d = Math.max(Math.abs(da.data[i] - db.data[i]), Math.abs(da.data[i + 1] - db.data[i + 1]), Math.abs(da.data[i + 2] - db.data[i + 2]));
    const hit = d > tol;
    if (hit) bad++;
    out.data[i] = hit ? 255 : db.data[i] * 0.3; out.data[i + 1] = hit ? 0 : db.data[i + 1] * 0.3;
    out.data[i + 2] = hit ? 0 : db.data[i + 2] * 0.3; out.data[i + 3] = 255;
  }
  g.putImageData(out, 0, 0);
  return { ratio: bad / (c.width * c.height), diff: c.toDataURL("image/png") };
}"""


def _data_url(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode()


def check_screenshot(page, name: str, browser_version: str) -> None:
    shot = page.screenshot(mask=[page.locator(s) for s in MASK], mask_color="#ff00ff", animations="disabled")
    BASE.mkdir(parents=True, exist_ok=True)
    meta_path = BASE / "meta.json"
    meta = {"platform": platform.system(), "browser": browser_version.split(".")[0]}
    base_path = BASE / f"{name}.png"
    if UPDATE or not base_path.exists():
        base_path.write_bytes(shot)
        meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        if not UPDATE:
            pytest.skip(f"Vergleichsbild {base_path.name} neu angelegt")
        return
    stored = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    if stored != meta:
        pytest.skip(f"Vergleichsbilder stammen von {stored}, hier {meta}: Schrift sieht anders aus, kein Vergleich")
    res = page.evaluate(COMPARE_JS, [_data_url(base_path.read_bytes()), _data_url(shot), PIXEL_TOL])
    if "size" in res or res["ratio"] > MAX_DIFF:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / f"{name}.png").write_bytes(shot)
        if "diff" in res:
            (OUT / f"{name}.diff.png").write_bytes(base64.b64decode(res["diff"].split(",", 1)[1]))
        detail = f"Größe {res['size']}" if "size" in res else f"{res['ratio'] * 100:.2f} % der Pixel"
        pytest.fail(f"{name}: Aussehen hat sich geändert ({detail}). Bilder in tests/visual/_out/. "
                    "Gewollt? LICHT_VISUAL_UPDATE=1 setzen und neu laufen lassen.")


SHOTS = [(f"editor-{t}", "/editor", DESKTOP, t) for t in TABS] + [
    ("editor-effekte-handy", "/editor", PHONE, "effekte"),
    ("editor-audio-handy", "/editor", PHONE, "audio"),
    ("live", "/live", DESKTOP, None),
    ("live-handy", "/live", PHONE, None),
]


@pytest.mark.parametrize("name,path,viewport,tab", SHOTS, ids=[s[0] for s in SHOTS])
def test_screenshot(server, browser, name, path, viewport, tab):
    page = open_page(browser, server + path, viewport, tab)
    try:
        check_screenshot(page, name, browser.version)
        assert not page.errors, page.errors
    finally:
        page.close()


# ---------- Barrierefreiheit ----------

CONTRAST_JS = """() => {
  const parse = (c) => {
    const m = c.match(/[\\d.]+/g); if (!m) return null;
    const v = m.map(Number);
    return c.startsWith("color(") ? [v[0] * 255, v[1] * 255, v[2] * 255, v[3] ?? 1] : [v[0], v[1], v[2], v[3] ?? 1];
  };
  const blend = (fg, bg) => [0, 1, 2].map((i) => fg[i] * fg[3] + bg[i] * (1 - fg[3]));
  const lum = (rgb) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2]); };
  const bgOf = (el) => {
    const stack = [];
    for (let e = el; e; e = e.parentElement) {
      const c = parse(getComputedStyle(e).backgroundColor);
      if (c && c[3] > 0) { stack.push(c); if (c[3] >= 1) break; }
    }
    let bg = parse(getComputedStyle(document.body).backgroundColor) || [10, 11, 13, 1];
    for (let i = stack.length - 1; i >= 0; i--) bg = blend(stack[i], bg);
    return bg;
  };
  const bad = [], seen = new Set();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const el = walker.currentNode.parentElement;
    if (!walker.currentNode.textContent.trim() || seen.has(el)) continue;
    seen.add(el);
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    if (!r.width || !r.height || cs.visibility === "hidden") continue;
    // Ausgegraut (deaktiviert) und rein dekorativ ist nach WCAG ausgenommen
    if (el.closest("[hidden], :disabled, [aria-disabled=true], [aria-hidden=true], .off, option, script, style")) continue;
    let op = 1; for (let e = el; e; e = e.parentElement) op *= +getComputedStyle(e).opacity;
    if (op < 0.05) continue;
    const bg = bgOf(el), c = parse(cs.color);
    const fg = blend([c[0], c[1], c[2], c[3] * op], bg);
    const l1 = lum(fg), l2 = lum(bg);
    const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    const size = parseFloat(cs.fontSize), boldish = +cs.fontWeight >= 700;
    const need = size >= 24 || (boldish && size >= 18.66) ? 3 : 4.5;
    if (ratio < need - 0.01) bad.push(`${el.tagName}.${el.className} „${walker.currentNode.textContent.trim().slice(0, 30)}“ ${ratio.toFixed(2)} < ${need}`);
  }
  return bad;
}"""

NAMES_JS = """() => {
  const vis = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden" && !el.closest("[hidden]"); };
  const name = (el) => (el.getAttribute("aria-label") || el.getAttribute("aria-labelledby") || el.getAttribute("title")
    || (el.labels && [...el.labels].map((l) => l.textContent).join(" ")) || el.textContent || el.getAttribute("placeholder")
    || el.getAttribute("alt") || "").trim();
  const ctl = [...document.querySelectorAll("button, a[href], input:not([type=hidden]), select, textarea, [tabindex], [role=button]")].filter(vis);
  return {
    nameless: ctl.filter((el) => !name(el)).map((el) => el.outerHTML.slice(0, 120)),
    positive_tabindex: ctl.filter((el) => +el.getAttribute("tabindex") > 0).map((el) => el.outerHTML.slice(0, 120)),
  };
}"""

FOCUS_JS = """() => {
  const e = document.activeElement;
  if (!e || e === document.body) return null;
  const cs = getComputedStyle(e);
  const ring = (cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) > 0) || (cs.boxShadow && cs.boxShadow !== "none");
  return { tag: e.tagName, text: (e.getAttribute("aria-label") || e.textContent || e.id || "").trim().slice(0, 30), ring };
}"""

PAGES = [("/editor", t) for t in TABS] + [("/live", None)]


@pytest.mark.parametrize("path,tab", PAGES, ids=[t or "live" for _, t in PAGES])
@pytest.mark.parametrize("viewport", [DESKTOP, PHONE], ids=["desktop", "handy"])
def test_contrast_and_names(server, browser, path, tab, viewport):
    page = open_page(browser, server + path, viewport, tab)
    try:
        bad = page.evaluate(CONTRAST_JS)
        assert not bad, "Zu wenig Kontrast:\n" + "\n".join(bad[:20])
        names = page.evaluate(NAMES_JS)
        assert not names["nameless"], "Bedienelemente ohne Namen (aria-label, title oder Text):\n" + "\n".join(names["nameless"][:20])
        assert not names["positive_tabindex"], names["positive_tabindex"]
        assert not page.errors, page.errors
    finally:
        page.close()


@pytest.mark.parametrize("path,tab", [("/editor", "effekte"), ("/editor", "audio"), ("/live", None)],
                         ids=["effekte", "audio", "live"])
def test_keyboard_focus_is_visible(server, browser, path, tab):
    page = open_page(browser, server + path, DESKTOP, tab)
    try:
        page.evaluate("document.activeElement && document.activeElement.blur()")
        seen = []
        for _ in range(25):
            page.keyboard.press("Tab")
            f = page.evaluate(FOCUS_JS)
            if f is None and len(seen) > 10:
                break  # Ende der Seite erreicht (Live zeigt nur den gewählten Reiter)
            assert f is not None, f"Tab bleibt hängen nach {seen[-3:]}"
            assert f["ring"], f"Kein sichtbarer Fokus an {f['tag']} „{f['text']}“"
            seen.append(f["text"])
        assert len(set(seen)) > 10, "Tab springt nicht durch die Bedienelemente"
    finally:
        page.close()


# Meldungen mitschreiben, bevor die Seite ihre Module startet (readyState „interactive“ kommt vorher)
TOAST_SPY = """window.__toasts = [];
document.addEventListener("readystatechange", () => {
  const t = document.getElementById("toast");
  if (!t || t.__spy) return;
  t.__spy = true;
  new MutationObserver(() => window.__toasts.push(t.textContent)).observe(t, { childList: true, characterData: true, subtree: true });
});"""


def test_editor_starts_without_load_errors(server, browser):
    """Beim Start ist der Zustand noch nicht da: kein Teil darf daran scheitern (z. B. Effektliste leer)."""
    page = browser.new_page(viewport=DESKTOP)
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script(TOAST_SPY)
    try:
        page.goto(server + "/editor#effekte")
        page.wait_for_load_state("networkidle")
        page.wait_for_function("document.querySelectorAll('#fxList [data-fx]').length > 0", timeout=5000)
        toasts = page.evaluate("window.__toasts")
        assert not [t for t in toasts if "nicht geladen" in t], toasts
        assert not errors, errors
    finally:
        page.close()


def test_audio_tab_waits_for_state_before_device_list(server, browser):
    """Tab Audio beim Laden offen: Die Geräteliste kann vor dem Zustand kommen. Früher kam dann
    „can't access property settings …“ als Fehlermeldung."""
    page = browser.new_page(viewport=DESKTOP)
    page.add_init_script(TOAST_SPY)

    def slow_state(route):
        import time
        time.sleep(1.0)
        route.continue_()

    page.route("**/api/state", slow_state)
    try:
        page.goto(server + "/editor#audio")
        page.wait_for_load_state("networkidle")
        page.wait_for_function("document.querySelectorAll('#inDevice option').length > 0", timeout=5000)
        assert not [t for t in page.evaluate("window.__toasts") if "settings" in t or "null" in t]
        # ↻ neben der Auswahl liest neu ein
        page.keyboard.press("Escape")       # Neuigkeiten-Fenster nach dem Start
        page.click("#inRefresh")
        page.wait_for_function("window.__toasts.some((t) => t.startsWith('Geräte neu eingelesen'))", timeout=5000)
        assert page.is_visible("#outRefresh")
        open_menu(page)
        assert page.is_visible("#restartBtn") and page.is_visible("#quitBtn")
    finally:
        page.close()


def test_dialog_closes_with_escape(server, browser):
    page = open_page(browser, server + "/editor", DESKTOP, "effekte")
    try:
        open_menu(page)
        page.click("#newsBtn")
        page.wait_for_timeout(300)
        dialog = page.locator("dialog[open]")
        assert dialog.count() == 1
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        assert page.locator("dialog[open]").count() == 0
    finally:
        page.close()


# ---------- Früherer Tab „Einstellungen“ ----------

# Jedes Feld des früheren Tabs hat einen neuen Platz: im Tab Geräte oder im Tab System
FORMER_SETTINGS = [
    "#outputFields [data-k=fps]", "#outputFields [data-k=gamma]", "#outputFields [data-k=status_interval_s]",
    "#powerBase [data-k=ma_per_channel]", "#powerBase [data-k=idle_ma_per_led]", "#powerBase [data-k=default_current_limit_a]",
    "#powerBase [data-k=psu_budget_factor]", "#powerBase [data-k=warn_ratio]",
    "#namingFields [data-naming=enabled]", "#namingFields [data-naming=prefix]", "#typesJson",
    "#setupSoll [data-k=realtime_timeout_s]", "#setupSoll [data-fx=off]", "#setupSoll [data-k=fallback_preset]",
    "#roomW", "#roomD", "#roomH", "#wall0", "#wall1", "#wall2", "#wall3",
    "#strobeEffect",
    "#previewFps", "#gitAutoCommit", "#gitPush", "#pinNew", "#pinClear", "#pinLogout", "#dataInfo",
]


def test_former_settings_all_have_a_place(server, browser):
    page = open_page(browser, server + "/editor", DESKTOP, "geraete")
    try:
        assert page.locator('[data-tab="einstellungen"]').count() == 0
        missing = [sel for sel in FORMER_SETTINGS if page.locator(sel).count() == 0]
        assert not missing, f"Ohne Platz: {missing}"
        assert not page.errors, page.errors
    finally:
        page.close()


def test_system_tab_links_jump_to_the_place(server, browser):
    """Wegweiser im Tab System öffnen den Tab, wählen Werkzeug bzw. Audio-Schritt und lassen die Stelle aufleuchten."""
    page = open_page(browser, server + "/editor", DESKTOP, "system")
    try:
        page.click('[data-sys-jump="outputCard"]')
        page.wait_for_timeout(500)
        assert page.evaluate("location.hash") == "#geraete"
        assert page.locator("#gxt-typen").is_visible() and page.locator("#outputCard").is_visible()
        assert page.locator("#outputCard.gx-flash").count() == 1
        page.click('button[data-tab="system"]')
        page.click('[data-sys-jump="ap-eingang"]')
        page.wait_for_timeout(500)
        assert page.evaluate("location.hash") == "#audio" and page.locator("#ap-eingang").is_visible()
        page.click('button[data-tab="system"]')
        page.click('[data-sys-sec="sysPin"]')
        page.wait_for_timeout(800)
        assert page.locator('[data-sys-sec="sysPin"][aria-current="true"]').count() == 1
        assert not page.errors, page.errors
    finally:
        page.close()


@pytest.mark.parametrize("query,hit,tab,visible", [
    ("gamma", "Gamma", "geraete", "#gxt-typen"),          # Feld, das devtools.js erst baut
    ("Soundkarte", "Eingang", "audio", "#ap-eingang"),    # nur im Tooltip
    ("empfindlich", "Empfindlichkeit", "audio", "#ap-treffer"),  # anderer Audio-Schritt
    ("pin", "Neue PIN", "system", "#sysPin"),
    ("ausfall", None, "geraete", "#gxt-wled"),
])
def test_system_search_finds_and_jumps(server, browser, query, hit, tab, visible):
    page = open_page(browser, server + "/editor", DESKTOP, "system")
    try:
        page.fill("#sysSearch", query)
        page.wait_for_timeout(150)
        first = page.locator("#sysResults .sys-hit").first
        assert first.count(), f"Kein Treffer für {query}"
        if hit:
            assert first.locator("b").inner_text() == hit
        if hit and query.lower() in hit.lower():
            assert first.locator("mark").count() == 1
        page.keyboard.press("Enter")
        page.wait_for_timeout(600)
        assert page.evaluate("location.hash") == "#" + tab
        if visible:
            assert page.locator(visible).is_visible()
        assert page.locator(".gx-flash").count() >= 1
        assert not page.errors, page.errors
    finally:
        page.close()


def test_system_search_without_hits_says_so(server, browser):
    page = open_page(browser, server + "/editor", DESKTOP, "system")
    try:
        page.fill("#sysSearch", "gibtsnichtxyz")
        page.wait_for_timeout(150)
        assert page.locator("#sysResults").is_hidden()
        assert "Nichts gefunden" in page.inner_text("#sysSearchInfo")
        page.keyboard.press("Escape")
        assert page.input_value("#sysSearch") == ""
    finally:
        page.close()


def test_old_settings_link_opens_system_tab(server, browser):
    page = open_page(browser, server + "/editor", DESKTOP)
    try:
        page.evaluate("location.hash = '#einstellungen'")
        page.wait_for_timeout(500)
        assert page.locator("#tab-system").is_visible()
        assert page.evaluate("location.hash") == "#system"
    finally:
        page.close()

"""Die Handy-Seite im echten Browser, die Röhren sind nachgestellt (gleiche Adressen und Antworten wie WLED)."""

import gzip
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import pytest

FIRMWARE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FIRMWARE / "tools"))
import generate  # noqa: E402

pw = pytest.importorskip("playwright.sync_api")
CHROMIUM = "/opt/pw-browsers/chromium"
INFO = json.loads(re.search(r'R"json\((.*)\)json"', generate.effects_header()).group(1))
KEYS = [x["key"] for x in INFO]


def page_html() -> bytes:
    data = re.search(r"PAGE_GZ\[\] PROGMEM = \{(.*?)\}", generate.page_header(), re.S).group(1)
    return gzip.decompress(bytes(int(x) for x in data.split(",")))


class Tube:
    """Verhält sich wie WLED mit unserem Modul (module=False: normales WLED)."""

    def __init__(self, ip, first_id=190, module=True):
        self.ip, self.module, self.online, self.got = ip, module, True, []
        self.ids = [first_id + i for i in range(len(INFO))]
        self.live, self.lip, self.nodes = False, "", []
        self.state = {"on": True, "bri": 128, "mainseg": 0,
                      "seg": [{"id": 0, "fx": 0, "sx": 128, "c1": 0, "o1": False, "col": [[255, 160, 0]]}]}

    def answer(self, route):
        path, req = urlparse(route.request.url).path, route.request
        cors = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*"}
        if not self.online:
            return route.abort()
        if req.method == "OPTIONS":
            return route.fulfill(status=200, headers=cors)
        info = {"ip": self.ip, "live": self.live, "lip": self.lip}
        if path == "/licht" and self.module:
            return route.fulfill(body=page_html(), content_type="text/html")
        if path == "/licht/info" and self.module:
            body = {"version": "test", "ids": self.ids, "effects": INFO}
        elif path == "/json/info":
            body = info
        elif path == "/json/si":
            body = {"state": self.state, "info": info}
        elif path == "/json/nodes":
            body = {"nodes": [{"name": n.ip, "ip": n.ip} for n in self.nodes]}
        elif path == "/json/state" and req.method == "POST":
            m = req.post_data_json
            self.got.append(m)
            self.state.update({k: m[k] for k in ("on", "bri") if k in m})
            self.state["seg"][0].update(m.get("seg", {}))
            body = {"success": True}
        else:
            return route.fulfill(status=404, headers=cors)
        return route.fulfill(json=body, headers=cors)

    @property
    def effect(self):
        return KEYS[self.ids.index(self.state["seg"][0]["fx"])]


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as p:
        b = p.chromium.launch(**({"executable_path": CHROMIUM} if os.path.exists(CHROMIUM) else {}))
        yield b
        b.close()


@pytest.fixture
def room(browser):
    """Drei Lampen im Netz: zwei mit Modul (verschiedene Effekt-Nummern), eine mit normalem WLED."""
    tubes = [Tube("192.168.1.11"), Tube("192.168.1.12", first_id=200), Tube("192.168.1.13", module=False)]
    tubes[0].nodes = tubes[1:]
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, device_scale_factor=2)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda r: r.abort())
    for t in tubes:
        page.route(f"http://{t.ip}/**", t.answer)
    page.goto("http://192.168.1.11/licht")
    page.wait_for_selector(".tile")
    page.wait_for_function("document.getElementById('stateText').textContent==='2 Lampen'")
    yield page, tubes
    assert not errors
    ctx.close()


def until(check, page, seconds=6):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return
        page.wait_for_timeout(50)
    raise AssertionError("nicht rechtzeitig passiert")


def test_tile_starts_effect_on_all_tubes(room):
    page, (a, b, plain) = room
    page.click('[data-key="nebel"]')
    until(lambda: a.effect == "nebel" if a.got else False, page)
    until(lambda: b.effect == "nebel" if b.got else False, page)
    assert a.state["seg"][0]["fx"] != b.state["seg"][0]["fx"]      # jede Röhre bekommt ihre eigene Nummer
    assert a.got[0]["udpn"] == {"nn": True} and not plain.got
    assert page.get_attribute('[data-key="nebel"]', "aria-pressed") == "true"


def test_everything_fits_on_one_screen(room):
    page, _ = room
    page.click('[data-key="raumlicht"]')
    assert page.evaluate("document.documentElement.scrollHeight") <= 844
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    out = os.environ.get("LICHT_SCREENSHOTS")
    if out:
        page.screenshot(path=f"{out}/licht-seite-ruhig.png")
        page.click('[data-key="waechterauge"]')
        page.screenshot(path=f"{out}/licht-seite-schnell.png")


def test_off_brightness_color(room):
    page, (a, b, _) = room
    page.click('[data-key="fackelfeuer"]')
    page.click('[aria-label="Violett"]')
    until(lambda: a.state["seg"][0]["o1"] is True and a.state["seg"][0]["col"] == [[0x7A, 0x20, 0xFF]], page)
    page.click("text=Original")
    until(lambda: a.state["seg"][0]["o1"] is False, page)
    page.locator("#bri").fill("200")
    until(lambda: a.state["bri"] == b.state["bri"] == 200, page)
    page.click("#off")
    until(lambda: a.state["on"] is False and b.state["on"] is False, page)
    assert page.get_attribute('[data-key="fackelfeuer"]', "aria-pressed") == "false"


def test_tap_sets_tempo(room):
    page, (a, _, _) = room
    assert page.locator("#tap").is_hidden()
    page.click('[data-key="lauflicht-rot"]')
    for _ in range(5):
        page.dispatch_event("#tap", "pointerdown")
        page.wait_for_timeout(400)
    until(lambda: a.state["seg"][0]["c1"] > 0, page)
    assert 120 <= a.state["seg"][0]["c1"] <= 155                    # 400 ms = 150 BPM, Testrechner sind etwas träge
    assert any(m.get("tb") == 0 for m in a.got)                     # letzter Tipp = die Eins


def test_sees_what_others_do(room):
    """Ein anderes Handy wechselt den Effekt: Diese Seite zeigt es nach ein paar Sekunden an."""
    page, (a, _, _) = room
    a.state["seg"][0].update(fx=a.ids[KEYS.index("dungeon-atmen")])
    until(lambda: page.get_attribute('[data-key="dungeon-atmen"]', "aria-pressed") == "true", page, 10)


def test_tube_gone(room):
    page, (_, b, _) = room
    b.online = False
    page.click('[data-key="nebel"]')
    until(lambda: page.inner_text("#stateText") == "1 von 2 Lampen", page, 10)


def test_laptop_running_and_off(room):
    page, (a, _, _) = room
    page.click("#more")
    until(lambda: "Laptop ist aus" in page.inner_text("#msg"), page)
    a.live, a.lip = True, "192.168.1.5"
    until(lambda: "Laptop steuert" in page.inner_text("#msg"), page, 10)
    page.route("http://192.168.1.5:8080/live", lambda r: r.fulfill(body="Live", content_type="text/html"))
    page.click("#more")
    page.wait_for_url("http://192.168.1.5:8080/live")

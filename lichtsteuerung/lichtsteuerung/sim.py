"""WLED-Simulator: verhält sich für die Lichtsteuerung wie echte WLED-Geräte.

Empfängt DDP, beantwortet /json/info und zeigt die Pixel farbig im Terminal.
Kommt länger als 2,5 s nichts an, zeigt er wie WLED nach dem Realtime-Timeout
das eigene Programm (hier: dunkles Blau als Platzhalter fürs Ausfall-Preset).

Beispiele:
  python -m lichtsteuerung.sim --count 5 --register http://localhost:8080
  python -m lichtsteuerung.sim --count 8 --type 2 --pixels 30 --mdns
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .ddp import parse_header

FALLBACK_RGB = (0, 0, 40)


def _merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


class SimDevice:
    def __init__(self, name: str, pixels: int, ddp_port: int, http_port: int,
                 bind: str = "0.0.0.0", timeout_s: float = 2.5, index: int = 0,
                 wled_name: str | None = None, maxpwr_ma: int = 0):
        self.name = name
        self.pixels = pixels
        self.ddp_port = ddp_port
        self.http_port = http_port
        self.bind = bind
        self.timeout_s = timeout_s
        self.index = index
        self.wled_name = wled_name or name
        self.maxpwr_ma = maxpwr_ma
        # Auszug einer echten WLED-Konfiguration (Schlüssel wie in cfg.json)
        self.cfg = {
            "id": {"mdns": name, "name": self.wled_name},
            "wifi": {"sleep": True},
            "hw": {"led": {"total": pixels, "maxpwr": maxpwr_ma, "ledma": 55,
                           "ins": [{"start": 0, "len": pixels, "pin": [2], "order": 0, "type": 22}]}},
            "light": {"scale-bri": 100, "gc": {"bri": 1.0, "col": 2.8}, "tr": {"dur": 7}},
            "nw": {"ins": [{"ssid": "Licht", "ip": [0, 0, 0, 0]}]},
            "def": {"ps": 0, "on": True, "bri": 128},
            "if": {"live": {"en": True, "mso": False, "port": 5568, "mc": False, "timeout": 25,
                            "maxbri": False, "no-gc": True, "offset": 0}},
        }
        self.state = {"on": True, "bri": 128, "seg": [{"id": 0, "fx": 0, "col": [[255, 160, 0], [0, 0, 0], [0, 0, 0]]}]}
        self.presets: dict[str, dict] = {"0": {}}
        self.lor = 0                               # live override: Realtime-Daten ignorieren
        self._to_save: tuple[str, str] | None = None   # Preset, das noch geschrieben werden muss
        self.frame = bytes(pixels * 3)
        self._buf = bytearray(pixels * 3)
        self.frames = 0
        self.packets = 0
        self.reboots = 0
        self.wifi_signal = 90
        self.fps = 0.0
        self.last_frame = 0.0
        self.last_ip = ""
        self._was_live = False
        self.started = time.monotonic()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._udp: socket.socket | None = None
        self._http: ThreadingHTTPServer | None = None

    # ---------- Zustand ----------

    @property
    def live(self) -> bool:
        return self.last_frame > 0 and time.monotonic() - self.last_frame < self.timeout_s

    def shown(self) -> bytes:
        """Was die LEDs gerade zeigen würden."""
        if self.live and not self.lor:
            with self._lock:
                return self.frame
        return bytes(FALLBACK_RGB) * self.pixels

    def _loop(self) -> None:
        """Hauptschleife wie in WLED: Presets schreibt sie nur, wenn gerade keine Realtime-Daten gelten."""
        live = self.live
        if self._was_live and not live and self.lor == 1:
            self.lor = 0
        self._was_live = live
        if self._to_save and (not live or self.lor):
            (pid, name), self._to_save = self._to_save, None
            self.presets[pid] = {**self.state, "n": name}

    def estimate_ma(self) -> float:
        data = self.shown()
        return sum(data) / 255.0 * 20.0 + self.pixels * 1.0

    def info(self) -> dict:
        live = self.live
        info = {
            "ver": "0.15.0-sim", "vid": 0, "name": self.wled_name, "brand": "WLED", "product": "Simulator",
            "leds": {"count": self.pixels, "fps": round(self.fps), "pwr": round(self.estimate_ma()),
                     "maxpwr": self.maxpwr_ma},
            "live": live, "lm": "DDP" if live else "", "lip": self.last_ip if live else "",
            "udpport": 21324, "arch": "esp8266", "freeheap": 20000,
            "uptime": int(time.monotonic() - self.started),
            "wifi": {"bssid": "00:00:00:00:00:00", "rssi": -100 + self.wifi_signal // 2,
                     "signal": self.wifi_signal, "channel": 6},
            "mac": f"5100000000{self.index:02x}", "x_simulator": True,
        }
        if self.ddp_port != 4048:
            info["x_ddp_port"] = self.ddp_port  # nur der Simulator, echte Geräte nutzen 4048
        return info

    # ---------- Netzwerk ----------

    def start(self) -> None:
        self._udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._udp.bind((self.bind, self.ddp_port))
        self._udp.settimeout(0.2)
        threading.Thread(target=self._udp_loop, daemon=True, name=f"sim-udp-{self.name}").start()

        dev = self

        class Handler(BaseHTTPRequestHandler):
            def _send(self, code, data):
                body = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                routes = {
                    "/json/info": dev.info,
                    "/json/state": lambda: {**dev.state, "live": dev.live, "lor": dev.lor},
                    "/json/cfg": lambda: dev.cfg,
                    "/presets.json": lambda: dev.presets,
                    "/json": lambda: {"state": dev.state, "info": dev.info()},
                }
                fn = routes.get(self.path.rstrip("/") or "/")
                self._send(200 if fn else 404, fn() if fn else {"error": 404})

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                try:
                    data = json.loads(self.rfile.read(length) or b"{}")
                except ValueError:
                    return self._send(400, {"error": 9})
                path = self.path.rstrip("/")
                if path == "/json/cfg":
                    dev.cfg = _merge(dev.cfg, data)
                    return self._send(200, {"success": True})
                if path in ("/json/state", "/json"):
                    if data.get("rb") and "psave" not in data:
                        dev.reboots += 1   # echter Neustart wäre ein paar Sekunden weg, das sparen wir uns
                    dev.lor = data.get("lor", dev.lor)
                    if "psave" in data:
                        dev._to_save = (str(data["psave"]), data.get("n", ""))
                    else:
                        dev.state = _merge(dev.state, {k: v for k, v in data.items()
                                                       if k not in ("v", "rb", "lor", "tt")})
                    return self._send(200, {"success": True})
                self._send(404, {"error": 404})

            def log_message(self, *args):
                pass

        self._http = ThreadingHTTPServer((self.bind, self.http_port), Handler)
        threading.Thread(target=self._http.serve_forever, daemon=True, name=f"sim-http-{self.name}").start()

    def stop(self) -> None:
        self._stop.set()
        if self._http:
            self._http.shutdown()
            self._http.server_close()
        if self._udp:
            self._udp.close()

    def _udp_loop(self) -> None:
        while not self._stop.is_set():
            self._loop()
            try:
                pkt, (ip, _) = self._udp.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                return
            if len(pkt) < 10 or not self.cfg["if"]["live"]["en"]:
                continue  # wie WLED: ohne „Receive UDP realtime“ keine DDP-Daten
            h = parse_header(pkt)
            self.packets += 1
            start = h["offset"]
            data = h["data"][: max(0, len(self._buf) - start)]
            self._buf[start:start + len(data)] = data
            if h["push"]:
                now = time.monotonic()
                if self.last_frame:
                    dt = now - self.last_frame
                    if dt > 0:
                        self.fps = self.fps * 0.9 + (1.0 / dt) * 0.1 if self.fps else 1.0 / dt
                with self._lock:
                    self.frame = bytes(self._buf)
                self.last_frame = now
                self.last_ip = ip
                self.frames += 1


# ---------- Terminal-Anzeige ----------

def render_terminal(devices: list[SimDevice], width: int) -> str:
    lines = []
    for d in devices:
        data = d.shown()
        n = d.pixels
        cells = []
        w = min(width, n)
        for c in range(w):
            a, b = c * n // w, max(c * n // w + 1, (c + 1) * n // w)
            seg = data[a * 3:b * 3]
            k = len(seg) // 3
            r = sum(seg[0::3]) // k
            g = sum(seg[1::3]) // k
            bl = sum(seg[2::3]) // k
            cells.append(f"\x1b[38;2;{r};{g};{bl}m█")
        state = "\x1b[32mlive\x1b[0m    " if d.live else "\x1b[33mfallback\x1b[0m"
        lines.append(f"{d.name:<12} {state} {d.fps:5.1f} fps {d.estimate_ma() / 1000:5.2f} A  "
                     + "".join(cells) + "\x1b[0m")
    return "\n".join(lines)


def register(devices: list[SimDevice], url: str, host: str) -> None:
    import requests

    s = requests.Session()
    s.trust_env = False
    for d in devices:
        body = {"id": d.name, "host": host, "pixel_count": d.pixels,
                "ddp_port": d.ddp_port, "http_port": d.http_port}
        try:
            r = s.post(url.rstrip("/") + "/api/devices", json=body, timeout=3)
            msg = "angelegt" if r.status_code == 201 else r.json().get("error", r.status_code)
        except Exception as e:  # Server läuft nicht o. ä.
            msg = f"Fehler: {e}"
        print(f"  {d.name}: {msg}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="WLED-Simulator für die Lichtsteuerung")
    p.add_argument("--count", type=int, default=5, help="Anzahl simulierter Geräte")
    p.add_argument("--pixels", type=int, default=144)
    p.add_argument("--prefix", default="adegan")
    p.add_argument("--type", type=int, default=1, help="Ziffer im Namen (1 = Röhre im Standard-Schema)")
    p.add_argument("--start-nr", type=int, default=1, help="erste laufende Nummer")
    p.add_argument("--ddp-port", type=int, default=4048, help="DDP-Port des ersten Geräts, weitere +1")
    p.add_argument("--http-port", type=int, default=8081, help="HTTP-Port des ersten Geräts, weitere +1")
    p.add_argument("--wled-name", help="WLED-Name (Server description), z. B. für ein Leihgerät 'Bar links'")
    p.add_argument("--maxpwr", type=int, default=0, help="in WLED eingestellte Stromgrenze in mA (0 = aus)")
    p.add_argument("--bind", default="0.0.0.0")
    p.add_argument("--mdns", action="store_true", help="per mDNS ankündigen (für 'Suchen' in der Oberfläche)")
    p.add_argument("--register", metavar="URL", help="Geräte beim laufenden Server anlegen, z. B. http://localhost:8080")
    p.add_argument("--width", type=int, default=72, help="Breite der Terminal-Anzeige")
    p.add_argument("--quiet", action="store_true", help="keine Terminal-Anzeige")
    args = p.parse_args(argv)
    if os.name == "nt":
        os.system("")  # schaltet ANSI-Farben in der Windows-Konsole ein

    devices = [
        SimDevice(f"{args.prefix}-{args.type}{args.start_nr + i:02d}", args.pixels,
                  args.ddp_port + i, args.http_port + i, args.bind, index=i,
                  wled_name=f"{args.wled_name} {i + 1}" if args.wled_name and args.count > 1 else args.wled_name,
                  maxpwr_ma=args.maxpwr)
        for i in range(args.count)
    ]
    for d in devices:
        d.start()
    print(f"{len(devices)} simulierte Geräte: DDP-Ports {devices[0].ddp_port}–{devices[-1].ddp_port}, "
          f"HTTP-Ports {devices[0].http_port}–{devices[-1].http_port}")

    if args.register:
        print(f"Lege Geräte an bei {args.register}:")
        register(devices, args.register, "127.0.0.1")

    zc = None
    if args.mdns:
        print("Kündige per mDNS an (ca. 1 s pro Gerät) …")
        from zeroconf import ServiceInfo, Zeroconf

        from .discovery import local_ip
        ip = local_ip() or "127.0.0.1"
        zc = Zeroconf()
        for d in devices:
            zc.register_service(ServiceInfo(
                "_wled._tcp.local.", f"{d.name}._wled._tcp.local.",
                addresses=[socket.inet_aton(ip)], port=d.http_port, server=f"{d.name}.local.",
                properties={"mac": d.info()["mac"]},
            ))
        print(f"per mDNS angekündigt unter {ip}")

    try:
        if args.quiet:
            while True:
                time.sleep(1)
        print("\n" * len(devices), end="")
        while True:
            sys.stdout.write(f"\x1b[{len(devices)}A\r" + render_terminal(devices, args.width) + "\n")
            sys.stdout.flush()
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        if zc:
            zc.unregister_all_services()
            zc.close()
        for d in devices:
            d.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

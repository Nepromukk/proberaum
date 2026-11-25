"""Start: python -m lichtsteuerung [serve|discover] …"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import signal
import sys
import threading
from pathlib import Path

from . import __version__

# Standard: Ordner "daten" neben dem Code, also im proberaum-Repo.
# So kommen Geräte, Effekte und Sets mit git pull/push zwischen Zuhause und Raum mit.
DEFAULT_DATA = Path(__file__).resolve().parent.parent / "daten"


def _data_dir(arg: str | None) -> Path:
    return Path(arg or os.environ.get("LICHT_DATA") or DEFAULT_DATA)


def _windows_timer_resolution() -> None:
    """Windows-Timer auf 1 ms stellen (Standard 15,6 ms): Render-Schleife und Wartezeiten werden genau."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.winmm.timeBeginPeriod(1)
    except Exception as e:  # pragma: no cover - nur Windows
        logging.warning("Timer-Auflösung nicht gesetzt: %s", e)


def cmd_serve(args) -> int:
    from werkzeug.serving import make_server

    _windows_timer_resolution()

    from .app import create_app
    from .core import Core
    from .datastore import DataError
    from .discovery import local_ip

    try:
        core = Core(_data_dir(args.data), use_git=not args.no_git)
    except DataError as e:
        logging.error("%s", e)
        return 2
    host = args.host or core.settings.web.host
    port = args.port or core.settings.web.port
    app, hub = create_app(core)
    server = make_server(host, port, app, threaded=True)
    app.config["SHUTDOWN"] = lambda: threading.Thread(target=server.shutdown, daemon=True).start()

    core.start()
    hub.start()
    logging.info("Datenordner: %s", core.store.path)
    logging.info("Oberfläche: http://localhost:%d/editor", port)
    if host == "0.0.0.0" and (ip := local_ip()):
        logging.info("Im Netz:    http://%s:%d/editor", ip, port)

    def shutdown(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, shutdown)
    try:
        server.serve_forever()
        logging.info("Beende …")
    except KeyboardInterrupt:
        logging.info("Beende …")
    finally:
        hub.stop()
        core.stop()
        server.server_close()
    return 0


def cmd_discover(args) -> int:
    from .discovery import discover_mdns, scan_subnet
    from .models import Settings

    settings = Settings()
    try:
        found = scan_subnet(args.scan, settings=settings) if args.scan else discover_mdns(args.timeout, settings)
    except ValueError as e:
        logging.error("%s", e)
        return 2
    if not found:
        print("Keine WLED-Geräte gefunden.")
        return 1
    for f in found:
        d = f.to_device(settings)
        typ = settings.device_types[d.type].name if d.type in settings.device_types else "–"
        print(f"{d.id:<16} {f.host:<15} {d.pixel_count:>5} px  Typ: {typ:<14} "
              f"WLED {(f.info or {}).get('ver', '?')}  Namen: {', '.join(n for n in f.names if n)}")
    return 0


def schema_doc_text() -> str:
    from .effects.docs import schema_document
    from .effects.library import builtin_effects
    from .effects.model import compact

    b = builtin_effects()
    return schema_document([(b[k].name, compact(b[k])) for k in ("glut-drop-blitz", "kristallfunkeln", "beat-lauflicht")])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="lichtsteuerung", description="Zentrale Lichtsteuerung für WLED")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("-v", "--verbose", action="store_true", help="ausführliche Ausgabe")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("serve", help="Server starten (Standard)")
    s.add_argument("--data", help=f"Datenordner (Standard: {DEFAULT_DATA}, oder Umgebungsvariable LICHT_DATA)")
    s.add_argument("--host", help="Adresse für die Oberfläche (Standard aus settings.json: 0.0.0.0)")
    s.add_argument("--port", type=int, help="Port für die Oberfläche (Standard aus settings.json: 8080)")
    s.add_argument("--no-git", action="store_true", help="Datenordner nicht mit Git versionieren")
    s.add_argument("--log-file", help="zusätzlich in diese Datei loggen (wird rotiert)")

    sv = sub.add_parser("service", help="Start mit dem Rechner einrichten (Windows-Autostart bzw. systemd)")
    sv.add_argument("action", choices=["install", "uninstall", "status"])
    sv.add_argument("--data", help=f"Datenordner (Standard: {DEFAULT_DATA})")
    sv.add_argument("--port", type=int, help="Port der Oberfläche (Standard 8080)")
    sv.add_argument("--no-start", action="store_true", help="nur einrichten, nicht gleich starten")

    d = sub.add_parser("discover", help="WLED-Geräte im Netz suchen")
    d.add_argument("--scan", metavar="NETZ", help="Subnetz scannen statt mDNS, z. B. 192.168.50.0/24")
    d.add_argument("--timeout", type=float, default=3.0, help="Wartezeit für mDNS in Sekunden")

    sub.add_parser("schema-doc", help="Doku des Effekt-Formats ausgeben (für docs/effekt-schema.md)")

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S")
    if not args.verbose:
        logging.getLogger("werkzeug").setLevel(logging.WARNING)
    if getattr(args, "log_file", None):
        Path(args.log_file).parent.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(args.log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
        logging.getLogger().addHandler(fh)

    if args.cmd == "service":
        from . import service
        data = _data_dir(args.data)
        if args.action == "install":
            print(service.install(data, args.port, start_now=not args.no_start))
        elif args.action == "uninstall":
            print(service.uninstall(data, args.port))
        else:
            print(service.status(args.port))
        return 0

    if args.cmd == "discover":
        return cmd_discover(args)
    if args.cmd == "schema-doc":
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdout.write(schema_doc_text())
        return 0
    if args.cmd is None:  # ohne Unterbefehl: Server mit Standardwerten
        args = s.parse_args([])
    return cmd_serve(args)


if __name__ == "__main__":
    sys.exit(main())

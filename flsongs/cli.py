"""Command line entry point.

  python -m flsongs serve [--https] [--host 0.0.0.0] [--port 8443]
  python -m flsongs recognize path/to/clip.mp3 [--place car]
  python -m flsongs add "Title" "Artist" [--place car] [--mood chill]
  python -m flsongs list
"""
from __future__ import annotations

import argparse
import logging
import socket
import sys
from pathlib import Path

from .config import PROJECT_ROOT, Settings
from .recognizers import RecognitionError
from .service import SongService

CERT_DIR = PROJECT_ROOT / "certs"


def lan_ip() -> str:
    """Best-effort LAN address (no packets are sent; UDP connect just picks a route)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def ensure_self_signed(ip: str) -> tuple[Path, Path]:
    """Create a self-signed cert for this laptop's LAN IP so Android Chrome allows the mic."""
    import datetime
    import ipaddress

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    CERT_DIR.mkdir(exist_ok=True)
    cert_p, key_p = CERT_DIR / f"cert-{ip}.pem", CERT_DIR / f"key-{ip}.pem"
    if cert_p.exists() and key_p.exists():
        return cert_p, key_p

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "FL Songs (local)")])
    now = datetime.datetime.now(datetime.timezone.utc)
    sans = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    if ip != "127.0.0.1":
        sans.append(x509.IPAddress(ipaddress.ip_address(ip)))
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=365))
            .add_extension(x509.SubjectAlternativeName(sans), critical=False)
            .sign(key, hashes.SHA256()))
    key_p.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                        serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()))
    cert_p.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_p, key_p


def cmd_serve(a: argparse.Namespace) -> int:
    import uvicorn

    from .web.app import create_app

    settings = Settings.from_env()
    app = create_app(settings)
    ip = lan_ip()
    port = a.port or (8443 if a.https else 8000)
    ssl = {}
    if a.https:
        cert, key = ensure_self_signed(ip)
        ssl = {"ssl_certfile": str(cert), "ssl_keyfile": str(key)}
    scheme = "https" if a.https else "http"
    where = (f"github:{settings.github_repo}/{settings.github_path}" if settings.storage == "github"
             else str(settings.songs_file))
    print(f"\n  FL Songs  · recognizer={settings.recognizer} · list={where}")
    print(f"  Laptop : {scheme}://localhost:{port}")
    if a.host == "0.0.0.0":
        print(f"  Phone  : {scheme}://{ip}:{port}   (same Wi-Fi/hotspot{'; accept the certificate warning' if a.https else ''})")
    print()
    uvicorn.run(app, host=a.host, port=port, log_level="info", **ssl)
    return 0


def cmd_recognize(a: argparse.Namespace) -> int:
    svc = SongService.from_settings(Settings.from_env())
    p = Path(a.file)
    try:
        res = svc.identify(p.read_bytes(), p.name, "application/octet-stream", a.place, a.mood)
    except RecognitionError as e:
        print(f"recognition failed: {e}", file=sys.stderr)
        return 2
    if res.status == "no_match":
        print("no match")
        return 1
    print(f"{res.status}: {res.song.artist} — {res.song.title}")
    return 0


def cmd_add(a: argparse.Namespace) -> int:
    svc = SongService.from_settings(Settings.from_env())
    res = svc.add_manual(a.title, a.artist or "", a.place, a.mood)
    print(f"{res.status}: {res.song.artist} — {res.song.title}")
    return 0


def cmd_list(a: argparse.Namespace) -> int:
    svc = SongService.from_settings(Settings.from_env())
    for i, s in enumerate(svc.store.all()):
        print(f"{i:>3}. {s.heard_at:%Y-%m-%d %H:%M}  {s.artist} — {s.title}"
              f"{'  [' + s.mood + ']' if s.mood else ''}")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="flsongs", description="Log songs you hear around you.")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="run the web app")
    s.add_argument("--host", default="127.0.0.1",
                   help="0.0.0.0 to allow your phone on the same network (default: laptop only)")
    s.add_argument("--port", type=int, default=0)
    s.add_argument("--https", action="store_true", help="self-signed HTTPS (needed for phone mic)")
    s.set_defaults(fn=cmd_serve)

    r = sub.add_parser("recognize", help="identify an audio file and log it")
    r.add_argument("file"); r.add_argument("--place"); r.add_argument("--mood")
    r.set_defaults(fn=cmd_recognize)

    ad = sub.add_parser("add", help="add a song by hand")
    ad.add_argument("title"); ad.add_argument("artist", nargs="?")
    ad.add_argument("--place"); ad.add_argument("--mood")
    ad.set_defaults(fn=cmd_add)

    sub.add_parser("list", help="print the list").set_defaults(fn=cmd_list)

    a = p.parse_args(argv)
    return a.fn(a)

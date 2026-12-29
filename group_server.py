"""Single-project relay, intended for deployment behind a TLS reverse proxy."""
import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from collab import canonical
from group_sync import MAX_PACKET
from projects import database, identifier, load_timeline, store


def process(db, project, owner, request):
    signature = bytes.fromhex(request.pop("signature"))
    device = request["device"]
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(device)).verify(signature, canonical(request))
    now = int(time.time())
    if request["project"] != project or abs(now - request["timestamp"]) > 120:
        raise ValueError("Unexpected project or expired request")
    db.execute("CREATE TABLE IF NOT EXISTS receipts(nonce TEXT PRIMARY KEY, expires INTEGER)")
    db.execute("DELETE FROM receipts WHERE expires < ?", (now,))
    db.execute("INSERT INTO receipts VALUES (?,?)", (request["nonce"], now + 240))
    timeline = load_timeline(db, project)
    role = timeline.members.get(device, {}).get("role")
    if device != owner and role not in ("reader", "researcher", "reviewer"):
        raise ValueError("Inactive device")
    cursor = request["cursor"]
    if request["events"]:
        if role == "reader" or cursor != len(timeline.events):
            raise ValueError("Read only or stale version")
        added = timeline.receive(request["events"])
        if next(iter(timeline.events.values()))["author"] != owner:
            raise ValueError("Owner mismatch")
        store(db, added)
    if not 0 <= cursor <= len(timeline.events):
        cursor = 0
    result = {"cursor": len(timeline.events), "ids": list(timeline.events),
              "events": list(timeline.events.values())[cursor:]}
    # A new device must always be able to pull the complete history.
    if len(canonical({**result, "events": list(timeline.events.values())})) > MAX_PACKET:
        raise ValueError("Project too large")
    return canonical(result)


class Relay(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, *args):
        pass

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.path != "/exchange" or not 0 < size <= MAX_PACKET:
                raise ValueError("Invalid packet")
            request = json.loads(self.rfile.read(size))
            with closing(database(self.server.directory)) as db, db:
                body = process(db, self.server.project, self.server.owner, request)
        except (InvalidSignature, ValueError, TypeError, KeyError, AttributeError, IndexError,
                RecursionError, OverflowError, sqlite3.Error, OSError):
            self.send_error(403)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def server(directory, port, project, owner):
    if not re.fullmatch("[a-f0-9]{64}", owner):
        raise ValueError("Invalid owner public key")
    relay = ThreadingHTTPServer(("127.0.0.1", port), Relay)
    relay.project, relay.owner = identifier(project), owner
    relay.directory = directory
    return relay


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    with server(args.directory, args.port, args.project, args.owner) as service:
        service.serve_forever()

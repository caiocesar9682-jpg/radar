"""
VortexMU: Servidor Relay HTTP/JSON para compartilhar o Radar Consolidado entre amigos.

Zero dependencias externas (usa apenas biblioteca padrao do Python).
Pode rodar localmente (para testar), em uma VPS, Render, Railway ou Fly.io.

Uso:
  python radar_relay.py --host 0.0.0.0 --port 8765
"""
from __future__ import annotations

import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
import time

PEER_TTL = 3.5          # segundos sem atualizar antes de remover o peer
MAX_BODY = 256 * 1024   # 256 KB max por request

_LOCK = threading.Lock()
# {(room, key_hash): {peer_id: {"ts": float, "map_id": int|None, "clients": [...]}}}
_ROOMS: dict[tuple[str, str], dict[str, dict]] = {}


def _key_hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def _prune(room_map: dict[str, dict], now: float) -> None:
    dead = [pid for pid, info in room_map.items() if now - info["ts"] > PEER_TTL]
    for pid in dead:
        del room_map[pid]


class RelayHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        return  # silencioso para baixa latencia

    def _send_json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj, separators=(",", ":")).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.split("?")[0] in ("/", "/health"):
            self._send_json(200, {"ok": True})
        else:
            self._send_json(404, {"ok": False, "error": "not_found"})

    def do_POST(self) -> None:
        if self.path.split("?")[0] != "/sync":
            self._send_json(404, {"ok": False, "error": "not_found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY:
                self._send_json(400, {"ok": False, "error": "invalid_length"})
                return
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self._send_json(400, {"ok": False, "error": "bad_json"})
            return

        room = str(data.get("room", "")).strip()[:40]
        key = str(data.get("key", "")).strip()[:64]
        peer_id = str(data.get("peer_id", "")).strip()[:40]
        map_id = data.get("map_id")
        clients = data.get("clients", [])
        if not room or not peer_id or not isinstance(clients, list):
            self._send_json(400, {"ok": False, "error": "missing_fields"})
            return

        rk = (room, _key_hash(key))
        now = time.monotonic()

        with _LOCK:
            rmap = _ROOMS.setdefault(rk, {})
            _prune(rmap, now)
            rmap[peer_id] = {
                "ts": now,
                "map_id": map_id,
                "clients": clients[:12],
            }
            peers_out = []
            for pid, info in rmap.items():
                if pid == peer_id:
                    continue
                if map_id is not None and info["map_id"] != map_id:
                    continue
                peers_out.extend(info["clients"])

        self._send_json(200, {"ok": True, "clients": peers_out})


def main() -> None:
    ap = argparse.ArgumentParser(description="Relay do Radar Consolidado VortexMU")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")))
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), RelayHandler)
    print(f"Radar Relay rodando em http://{args.host}:{args.port} (POST /sync, GET /health)")
    srv.serve_forever()


if __name__ == "__main__":
    main()

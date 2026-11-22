#!/usr/bin/env python3
"""Minimal Factorio RCON client (Source RCON protocol, stdlib only).

    scripts/rcon.py '/sc rcon.print(helpers.table_to_json(remote.call("agent", "list_agents")))'
    scripts/rcon.py --agent-list

Reads RCON_PASSWORD / RCON_PORT from the environment, falling back to the
project's .env. Connects to 127.0.0.1 only. Use /sc (silent command) so the
command is not echoed to in-game chat; print results with rcon.print.
"""

import argparse
import os
import socket
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUTH, EXEC, AUTH_RESPONSE = 3, 2, 2


def load_env() -> dict:
    env = {}
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    env.update({k: v for k, v in os.environ.items() if k.startswith("RCON_")})
    return env


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("RCON connection closed")
        buf += chunk
    return buf


def _send(sock: socket.socket, req_id: int, kind: int, body: str) -> None:
    payload = struct.pack("<ii", req_id, kind) + body.encode() + b"\x00\x00"
    sock.sendall(struct.pack("<i", len(payload)) + payload)


def _recv(sock: socket.socket) -> tuple[int, int, str]:
    (size,) = struct.unpack("<i", _recv_exact(sock, 4))
    data = _recv_exact(sock, size)
    req_id, kind = struct.unpack("<ii", data[:8])
    return req_id, kind, data[8:-2].decode(errors="replace")


class Rcon:
    def __init__(self, port: int, password: str, timeout: float = 10.0):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        _send(self.sock, 1, AUTH, password)
        while True:
            req_id, kind, _ = _recv(self.sock)
            if kind == AUTH_RESPONSE:
                if req_id == -1:
                    raise PermissionError("RCON authentication failed")
                break
        self.next_id = 2

    def command(self, cmd: str) -> str:
        req_id = self.next_id
        self.next_id += 1
        _send(self.sock, req_id, EXEC, cmd)
        while True:
            rid, _, body = _recv(self.sock)
            if rid == req_id:
                return body

    def close(self) -> None:
        self.sock.close()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", help="console command, e.g. '/sc rcon.print(game.tick)'")
    ap.add_argument("--agent-list", action="store_true", help="print the agent list as JSON")
    args = ap.parse_args()

    env = load_env()
    password = env.get("RCON_PASSWORD")
    if not password:
        print("RCON_PASSWORD not set (environment or .env)", file=sys.stderr)
        return 2
    if args.agent_list:
        cmd = '/sc rcon.print(helpers.table_to_json(remote.call("agent", "list_agents")))'
    elif args.command:
        cmd = args.command
    else:
        ap.error("give a command or --agent-list")

    try:
        rcon = Rcon(int(env.get("RCON_PORT", "27015")), password)
    except (OSError, PermissionError) as err:
        print(f"rcon: {err}", file=sys.stderr)
        return 1
    try:
        print(rcon.command(cmd).rstrip("\n"))
    finally:
        rcon.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

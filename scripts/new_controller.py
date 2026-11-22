#!/usr/bin/env python3
"""Create (or rotate) a controller token for the gateway.

  python3 scripts/new_controller.py lead-a [--rotate]

Writes FAC_GATEWAY_TOKEN to ~/.config/factorio-agents/<controller>.env (mode 600), the file the
gateway and the spindle plugin both read. Mirrors gothmud's per-bot env files.
"""

import argparse
import os
import re
import secrets
from pathlib import Path

DIR = Path(os.environ.get("FAC_CONTROLLERS_DIR", Path.home() / ".config" / "factorio-agents"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("controller")
    ap.add_argument("--rotate", action="store_true")
    a = ap.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}", a.controller):
        raise SystemExit("controller name: lowercase letters, digits, dashes")
    DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(DIR, 0o700)
    f = DIR / f"{a.controller}.env"
    if f.exists() and not a.rotate:
        print(f"{f} exists (use --rotate to replace the token)")
        return
    f.write_text(f"FAC_CONTROLLER={a.controller}\nFAC_GATEWAY_TOKEN={secrets.token_urlsafe(24)}\n")
    os.chmod(f, 0o600)
    print(f"wrote {f}")


if __name__ == "__main__":
    main()

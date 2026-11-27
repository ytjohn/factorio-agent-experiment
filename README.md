# Factorio Agents server

LLM agents directing embodied characters in a shared Factorio world, building Nilaus's city-block base.
For the project's state, how to run a session, and where the code is, start with
[DEVELOPMENT-HANDOFF.md](DEVELOPMENT-HANDOFF.md). This README covers the game server and the viewer.

The user service is installed at
`~/.config/systemd/user/factorio-agent-headless.service` for manual starts only.
It does not start automatically on reboot or login. No `sudo` is needed:

```bash
systemctl --user start factorio-agent-headless.service
systemctl --user status factorio-agent-headless.service
systemctl --user stop factorio-agent-headless.service
```

Follow the server logs:

```bash
journalctl --user -u factorio-agent-headless.service -f
```

Stopping the service sends SIGINT so Factorio saves progress, with up to two
minutes allowed for shutdown. Stop any manually launched server before starting
the service; both use the same port and save. The unit intentionally has no
`[Install]` section and does not need `systemctl enable`.

To reinstall the unit after editing it:

```bash
mkdir -p ~/.config/systemd/user
cp factorio-agent-headless.service ~/.config/systemd/user/
systemctl --user daemon-reload
```

Alternatively, run the server directly from this folder with the service stopped:

```bash
./start-server.sh
```

The launcher uses `~/Downloads/factorio/factorio-headless` (2.1.24), listens on
`0.0.0.0:34197` (UDP), and loads the play world named in `data/current-save`
(written by `scripts/new_world.py`; currently `data/saves/sa-2.zip`) with
FV Embodied Agent 1.0.0 and the Space Age mods. Runtime files, logs, and autosaves stay in `data/`.

In the Factorio 2.1.24 client, choose **Multiplayer → Connect to address**:

- On this computer: `127.0.0.1:34197`
- On another computer: `<server-LAN-IP>:34197`

Enable the same mods in the client: Space Age, and `fv_embodied_agent_1.0.0.zip` copied from
`data/mods/` into the client's mods folder (it is not on the mod portal). The server is advertised on LAN, not on the public server list. Connections
require a valid Factorio account. If connecting from another machine, UDP 34197
must be reachable through the host firewall.

When running directly, press Ctrl+C to stop cleanly and save progress to the loaded save.
It keeps running with no players connected (`auto_pause: false`). Each launch loads the named save.

To start from a known point, restore a baseline while the server is stopped. `save` and
`restore` work on the current world's save (`data/current-save`), so restoring another world's
baseline (e.g. `sa-1-after-s38`) overwrites the current world: point `data/current-save` at a
new save name first, or pass `SAVE=...`.

```bash
scripts/baseline.sh list
scripts/baseline.sh save sa-2-after-s4 "sa-2 after session 4"
scripts/baseline.sh restore NAME
systemctl --user start factorio-agent-headless.service
```

Local RCON (127.0.0.1:27015) is enabled when `.env` sets `RCON_PASSWORD`
(see `.env.example`); query with `scripts/rcon.py --agent-list`.

To recover from an autosave after an unclean shutdown, select it:

```bash
SAVE="$PWD/data/saves/_autosave1.zip" ./start-server.sh
```

Check autosave timestamps to choose the newest one. You can also save explicitly
in the server console using `/server-save session` and later use
`SAVE="$PWD/data/saves/session.zip" ./start-server.sh`.

Optional overrides:

```bash
PORT=34198 ./start-server.sh
FACTORIO_HOME=/path/to/factorio-headless ./start-server.sh
```

Additional arguments are passed to Factorio. Server settings are in
`server-settings.json`; the launcher regenerates `data/config.ini` on each run.

## Web viewer

The viewer (`scripts/viewer.py`, docs/viewer.md) runs as a user unit on plain
HTTP, LAN only, port 27200. Like the server unit, it has no `[Install]` section:

```bash
cp factorio-agent-viewer.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user start factorio-agent-viewer    # stop / restart / status
journalctl --user -u factorio-agent-viewer -f
```

It only reads the gateway's replay logs, so restart it whenever you like, including mid-session.
Restart it after changing `scripts/viewer.py` or `viewer/`.

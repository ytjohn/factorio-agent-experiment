#!/usr/bin/env python3
"""Put a connected player's camera on an agent (remote view, follows it).

    scripts/watch.py agent_2            follow agent_2 (first connected player)
    scripts/watch.py agent_2 --zoom 0.6
    scripts/watch.py off                back to your own character
    scripts/watch.py agent_1 --player NAME

Your character stays where it is and is never destroyed. Leave remote view in
game with Escape / the map key as usual.
"""

import argparse
import json
import sys

from driver import Driver


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("target", help="agent interface name (agent_1) or 'off'")
    ap.add_argument("--player", help="player name (default: first connected player)")
    ap.add_argument("--zoom", type=float, help="zoom level (1 = normal, <1 = further out)")
    args = ap.parse_args()

    d = Driver("watch")
    pick = f"game.get_player({json.dumps(args.player)})" if args.player else "game.connected_players[1]"
    if args.target == "off":
        lua = (
            f"local p={pick} if not (p and p.connected) then rcon.print('{{\"error\":\"no such connected player\"}}') return end "
            f"p.exit_remote_view() rcon.print(helpers.table_to_json({{player=p.name, controller=p.controller_type}}))"
        )
    else:
        zoom = f"p.zoom={args.zoom} " if args.zoom else ""
        lua = (
            f"local p={pick} if not (p and p.connected) then rcon.print('{{\"error\":\"no such connected player\"}}') return end "
            f"local a=nil for _,x in pairs(remote.call('agent','list_agents')) do if x.interface_name=={json.dumps(args.target)} then a=x end end "
            f"if not a then rcon.print('{{\"error\":\"no such agent\"}}') return end "
            f"local c=nil for _,e in pairs(game.surfaces[1].find_entities_filtered{{name='character',position=a.position,radius=0.5}}) do if not e.player then c=e end end "
            f"if not c then rcon.print('{{\"error\":\"agent character not found\"}}') return end "
            f"p.centered_on=c {zoom}"
            f"rcon.print(helpers.table_to_json({{player=p.name, following=a.agent_tag, controller=p.controller_type, physical=p.physical_controller_type}}))"
        )
    res = d.lua(lua)
    d.log("watch", target=args.target, response=res)
    d.close()
    print(json.dumps(res))
    return 1 if isinstance(res, dict) and "error" in res else 0


if __name__ == "__main__":
    sys.exit(main())

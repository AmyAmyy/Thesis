import ast  # add to the imports at the top
from asyncio import run, sleep
from dataclasses import dataclass
import importlib
import sys
import types
from hello import HelloWorld
from asyncio import get_running_loop, run
from pathlib import Path

from ipv8.configuration import ConfigBuilder, Strategy, WalkerDefinition, default_bootstrap_defs
from ipv8.lazy_community import lazy_wrapper
from ipv8.messaging.payload_dataclass import DataClassPayload

from ipv8.util import run_forever
from ipv8_service import IPv8
from community import MyCommunity

from torrent_store import TorrentStore

TORRENT_BASE_PORT = 6881  # peer N seeds on this port + N
DEFAULT_CLASS = "hello:HelloWorld"
HELP = "commands:  propose <file> [target]   |   status   |   help"


def guess_target(path: str) -> str:
    """The file defines one function; its name decides which method of HelloWorld to patch."""
    tree = ast.parse(Path(path).read_text())
    funcs = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    if len(funcs) != 1:
        raise ValueError(f"{path} must define exactly one function (found {len(funcs)}); or give the target")
    return f"{DEFAULT_CLASS}.{funcs[0]}"


async def start_communities(peer_id: int) -> None:
    builder = ConfigBuilder().clear_keys().clear_overlays()
    builder.add_key("my peer", "medium", f"ec{peer_id}.pem")
    builder.add_overlay("MyCommunity", "my peer",
                        [WalkerDefinition(Strategy.RandomWalk,
                                            10, {"timeout": 3.0})],
                        default_bootstrap_defs, {}, [("started",)])
    ipv8 = IPv8(builder.finalize(),
                        extra_communities={"MyCommunity": MyCommunity})
    await ipv8.start()
    community = ipv8.get_overlay(MyCommunity)
    community.store = TorrentStore(f"store/{peer_id}", TORRENT_BASE_PORT + peer_id)
    loop = get_running_loop()

    print(HELP)
    while True:
        line = await loop.run_in_executor(None, input)
        parts = [p.strip('"') for p in line.split()]   # strip quotes in case you paste a Windows path
        if not parts:
            continue                                     # a bare Enter does nothing now
        cmd, args = parts[0], parts[1:]
        try:
            if cmd == "propose" and args:
                path = args[0]
                target = args[1] if len(args) > 1 else guess_target(path)
                print(f"=== peer {peer_id} proposes {target} from {path} ({len(community.get_peers())} peers known) ===")
                community.propose(target, path)
            elif cmd == "status":
                print(f"version {community.version}, {len(community.get_peers())} peers, patches: {list(community.patches)}")
            else:
                print(HELP)
        except Exception as e:
            print(f"error: {e!r}")

if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        sys.exit("usage: python peer.py <number>  (picks the key file ec<number>.pem)")
    run(start_communities(int(sys.argv[1])))
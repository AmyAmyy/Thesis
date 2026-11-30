# COMMUNITY_ID = bytes.fromhex("aa" * 20)
import importlib
from pathlib import Path

from ipv8.community import Community, CommunitySettings, lazy_wrapper
from ipv8.messaging.payload_dataclass import VariablePayload
from hello import HelloWorld
from ipv8.peer import Peer

COMMUNITY_ID_HEX = Path(__file__).with_name("community_id.txt").read_text(encoding="ascii").strip()
COMMUNITY_ID = bytes.fromhex(COMMUNITY_ID_HEX)

class PatchMessage(VariablePayload):
    msg_id = 1
    format_list = ["varlenHutf8", "I", "20s", "H"]
    names = ["target", "version", "infohash", "port"] # port = where the sender seeds the file

def apply_patch(target: str, hash: str) -> None:
    mod_name, _, attr_path = target.partition(":")
    module = importlib.import_module(mod_name)
    *owners, name = attr_path.split(".")
    owner = module
    for o in owners:
        owner = getattr(owner, o)
    ns = {}
    exec(compile(hash, f"<patch {target}>", "exec"), module.__dict__, ns)
    if name not in ns:
        raise ValueError(f"patch does not define {name}")
    setattr(owner, name, ns[name])

class MyCommunity(Community):
    community_id = COMMUNITY_ID

    def __init__(self, settings: CommunitySettings) -> None:
        super().__init__(settings)
        self.network.add_peer_observer(self)
        self.hello_world = HelloWorld(self)
        self.version = 1
        self.patches = {}
        self.downloading = set()  # infohashes we are currently downloading
        self.store = None
        self.add_message_handler(PatchMessage, self.on_patch_message)

    @property
    def label(self) -> str:
        return str(self.endpoint.get_address()[1])

    def started(self) -> None:
        # the lambda looks up self.tick at every call, so a patched tick is picked up
        self.register_task("tick", lambda: self.tick(), interval=2.0, delay=1.0)

    def tick(self) -> None:
        print(f"[{self.label}] tick ({len(self.get_peers())} peers known)")
        self.hello_world.greet()

    def on_peer_added(self, peer: Peer) -> None:
        if self.store is None:
            return
        for target, version, infohash in sorted(self.patches.values(), key=lambda p: p[1]):
            self.ez_send(peer, PatchMessage(target, version, infohash, self.store.port))  # tell the new peer about all patches we have

    def on_peer_removed(self, peer: Peer) -> None:
        pass

    def propose(self, target: str, path: str) -> None:
        """Called on ONE peer: load the new code from a file and start spreading it."""
        infohash = self.store.seed(path)
        self.adopt(target, self.version + 1, infohash, Path(path).read_text())

    def adopt(self, target: str, version: int, infohash: bytes, source:str, came_from: Peer | None = None) -> None:
        if version <= self.version:
            return
        apply_patch(target, source)
        self.hello_world.running_version = version
        self.version = version
        self.patches[target] = (target, version, infohash)
        origin = "proposed it" if came_from is None else f"got it from {came_from.address[1]}"
        print(f"[{self.label}] adopted version {version} ({origin})")
        for p in self.get_peers():           # pass it on to everyone except the sender
            if p != came_from:
                self.ez_send(p, PatchMessage(target, version, infohash, self.store.port))

    @lazy_wrapper(PatchMessage)
    def on_patch_message(self, peer: Peer, payload: PatchMessage) -> None:
        if payload.version <= self.version or payload.infohash in self.downloading:
            return
        self.downloading.add(payload.infohash)
        self.register_anonymous_task("fetch", self.fetch, peer, payload)

    async def fetch(self, peer: Peer, payload: PatchMessage) -> None:
        try:
            print(f"[{self.label}] downloading {payload.infohash.hex()[:8]} from {peer.address[0]}:{payload.port}")
            path = await self.store.download(payload.infohash, peer.address[0], payload.port)
            self.adopt(payload.target, payload.version, payload.infohash, path.read_text(), came_from=peer)
        except Exception as e:
            print(f"[{self.label}] patch rejected: {e!r}")
        finally:
            self.downloading.discard(payload.infohash)
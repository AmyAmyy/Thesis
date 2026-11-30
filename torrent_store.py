import asyncio
import hashlib
import shutil
from pathlib import Path

import libtorrent as lt


class TorrentStore:
    """Seeds files and downloads files by infohash, using one libtorrent session."""

    def __init__(self, folder: str, port: int) -> None:
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.port = port
        self.session = lt.session({
            "listen_interfaces": f"0.0.0.0:{port}",
            "enable_dht": False,   # we tell peers where to connect ourselves
            "enable_lsd": False,
        })

    def seed(self, source_file: str) -> bytes:
        """Copy a file into the store under a name based on its content, seed it, return the 20-byte infohash."""
        data = Path(source_file).read_bytes()
        name = hashlib.sha1(data).hexdigest() + ".py"   # same content -> same name -> same infohash
        path = self.folder / name
        path.write_bytes(data)
        fs = lt.file_storage()
        lt.add_files(fs, str(path))
        ct = lt.create_torrent(fs)
        lt.set_piece_hashes(ct, str(self.folder))
        info = lt.torrent_info(lt.bencode(ct.generate()))
        self.session.add_torrent({"ti": info, "save_path": str(self.folder),
                                  "flags": lt.torrent_flags.seed_mode})  # we know the file is complete: skip hash check
        return info.info_hashes().v1.to_bytes()

    async def download(self, infohash: bytes, host: str, port: int, timeout: float = 30.0) -> Path:
        """Download the file with this infohash from one known peer, return its path."""
        params = lt.parse_magnet_uri(f"magnet:?xt=urn:btih:{infohash.hex()}")
        params.save_path = str(self.folder)
        handle = self.session.add_torrent(params)
        handle.connect_peer((host, port))
        waited = 0.0
        while not handle.status().is_seeding:      # "seeding" = we have all pieces
            if waited > timeout:
                raise TimeoutError(f"download of {infohash.hex()} timed out")
            await asyncio.sleep(0.5)
            waited += 0.5
            if int(waited) % 5 == 0 and waited == int(waited):
                handle.connect_peer((host, port))  # retry every 5 s in case the first attempt failed
        status = handle.status()
        return self.folder / status.name
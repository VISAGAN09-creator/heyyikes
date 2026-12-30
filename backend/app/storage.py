import os
import re
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Protocol


class PrivateFiles(Protocol):
    def put(self, owner: str, key: str, data: bytes) -> None: ...
    def read(self, owner: str, key: str, checksum: str) -> bytes: ...


class LocalFiles:
    def path(self, owner: str, key: str) -> Path:
        if not re.fullmatch(r"fixture-(fern|iris)", owner) or not re.fullmatch(r"[0-9a-f]{32}", key):
            raise ValueError("Invalid private object identifier")
        root = Path(os.environ["LOCAL_DB_PATH"]).parent / "originals"
        path = root / owner / key
        if any(p.is_symlink() for p in (root, path.parent, path)):
            raise OSError("Invalid private object path")
        return path

    def put(self, owner: str, key: str, data: bytes) -> None:
        path = self.path(owner, key)
        path.parent.mkdir(mode=0o700, exist_ok=True)
        if path.exists():
            self.read(owner, key, sha256(data).hexdigest())
            return
        with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            try:
                temp.write(data)
                temp.flush()
                os.fsync(temp.fileno())
                temp.close()
                os.replace(temp.name, path)
            finally:
                Path(temp.name).unlink(missing_ok=True)

    def read(self, owner: str, key: str, checksum: str) -> bytes:
        data = self.path(owner, key).read_bytes()
        if sha256(data).hexdigest() != checksum:
            raise OSError("Private object checksum mismatch")
        return data

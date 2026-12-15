"""Document storage for audit trails and reports.
on-prem: a directory on the file server.  azure: Blob Storage, via the real Azure SDK (pointed at Azurite in the lab)."""
import pathlib

from lab import config


class LocalDirStore:
    kind = "file-share"

    def __init__(self):
        self.root = config.RUN / "fileshare"

    async def start(self):
        self.root.mkdir(parents=True, exist_ok=True)

    async def put(self, container: str, name: str, data: bytes):
        p = self.root / container / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    async def get(self, container: str, name: str) -> bytes:
        return (self.root / container / name).read_bytes()

    async def list(self, container: str, prefix: str = "") -> list[str]:
        base = self.root / container
        if not base.exists():
            return []
        return sorted(str(p.relative_to(base)) for p in base.rglob("*") if p.is_file() and str(p.relative_to(base)).startswith(prefix))

    async def close(self):
        pass


class AzureBlobStore:
    kind = "azure-blob"

    def __init__(self, conn_str: str):
        from azure.storage.blob.aio import BlobServiceClient
        self.svc = BlobServiceClient.from_connection_string(conn_str)
        self._made = set()

    async def start(self):
        pass

    async def _container(self, container):
        c = self.svc.get_container_client(container)
        if container not in self._made:
            try:
                await c.create_container()  # private: no anonymous access
            except Exception:
                pass
            self._made.add(container)
        return c

    async def put(self, container, name, data):
        await (await self._container(container)).upload_blob(name, data, overwrite=True)

    async def get(self, container, name):
        return await (await (await self._container(container)).download_blob(name)).readall()

    async def list(self, container, prefix=""):
        c = await self._container(container)
        return sorted([b.name async for b in c.list_blobs(name_starts_with=prefix)])

    async def close(self):
        await self.svc.close()


async def make(secrets):
    s = LocalDirStore() if config.PLATFORM == "onprem" else AzureBlobStore(await secrets.get("storage-connection-string"))
    await s.start()
    return s

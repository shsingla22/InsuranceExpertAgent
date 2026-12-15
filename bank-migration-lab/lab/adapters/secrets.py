"""Where the application gets its secrets.
on-prem: a properties file on the server (the legacy practice the discovery step flags).
azure:   Key Vault, reached with the workload's managed identity. No secret is ever on disk or in env."""
import aiohttp

from lab import config


class FileSecrets:
    def __init__(self):
        self._kv = {}
        for line in (config.RUN / "conf" / "secrets.properties").read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1); self._kv[k.strip()] = v.strip()

    async def get(self, name: str) -> str | None:
        return self._kv.get(name)


class KeyVaultSecrets:
    def __init__(self, identity: str):
        self.identity = identity

    async def get(self, name: str) -> str | None:
        async with aiohttp.ClientSession() as s:
            async with s.get(f"{config.url('idp')}/metadata/identity/oauth2/token",
                             params={"resource": "https://vault.azure.net", "client_id": self.identity,
                                     "api-version": "2018-02-01"}, headers={"Metadata": "true"}) as r:
                token = (await r.json())["access_token"]
            async with s.get(f"{config.url('keyvault')}/secrets/{name}", params={"api-version": "7.4"},
                             headers={"Authorization": f"Bearer {token}"}) as r:
                if r.status != 200:
                    return None
                return (await r.json())["value"]


def make(identity: str):
    return FileSecrets() if config.PLATFORM == "onprem" else KeyVaultSecrets(identity)

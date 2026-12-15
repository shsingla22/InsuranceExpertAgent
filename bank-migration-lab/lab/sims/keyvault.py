"""Azure Key Vault stand-in (there is no official emulator). Same REST shape for reading secrets,
validates the caller's Entra token, and applies per-identity access so least privilege can be tested.
Secrets are loaded from the environment at start (standing in for out-of-band provisioning)."""
import json
import os

from aiohttp import web

from lab import config
from lab.common.auth import TokenVerifier
from lab.common.telemetry import get_logger

SECRETS = json.loads(os.environ["LAB_KV_SEED"])
# Role assignments: which managed identity may read which secret.
ACCESS = {
    "mi-gateway": {"internal-hmac"},
    "mi-oms": {"internal-hmac", "db-password", "redis-password", "pii-data-key", "storage-connection-string"},
}
log = get_logger("keyvault")
verifier = TokenVerifier(f"{config.url('idp')}/entra/{config.TENANT}/v2.0", "https://vault.azure.net")


async def get_secret(request):
    auth = request.headers.get("Authorization", "")
    try:
        claims = await verifier.verify(auth.removeprefix("Bearer "))
    except Exception:
        log.info("secret=%s caller=? result=401", request.match_info["name"])
        return web.json_response({"error": {"code": "Unauthorized"}}, status=401)
    name, who = request.match_info["name"], claims["sub"]
    if name not in ACCESS.get(who, ()):
        log.info("secret=%s caller=%s result=403", name, who)
        return web.json_response({"error": {"code": "Forbidden"}}, status=403)
    log.info("secret=%s caller=%s result=200", name, who)   # the value itself is never logged
    return web.json_response({"value": SECRETS[name], "id": f"{config.url('keyvault')}/secrets/{name}"})


def main():
    app = web.Application()
    app.add_routes([web.get("/secrets/{name}", get_secret), web.get("/healthz", lambda r: web.Response(text="ok"))])
    web.run_app(app, host=config.HOST, port=config.PORTS["keyvault"], print=None, access_log=None)


if __name__ == "__main__":
    main()

"""Identity provider stand-in. Plays two roles on one port:
  /onprem/...              the bank's on-prem identity provider
  /entra/<tenant>/v2.0/... Microsoft Entra ID
  /metadata/identity/...   the Azure instance metadata endpoint that hands out managed-identity tokens
Tokens are minted only for callers holding the test-harness key, so tests can act as any user."""
import json
import os
import time

import jwt
from aiohttp import web
from cryptography.hazmat.primitives.asymmetric import rsa

from lab import config

TEST_KEY = os.environ["LAB_TEST_KEY"]
REALMS = {"onprem": f"{config.url('idp')}/onprem", "entra": f"{config.url('idp')}/entra/{config.TENANT}/v2.0"}
KEYS = {r: rsa.generate_private_key(public_exponent=65537, key_size=2048) for r in REALMS}


def _jwk(realm):
    d = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEYS[realm].public_key()))
    d.update(kid=f"{realm}-1", use="sig", alg="RS256")
    return d


def _mint(realm, claims, ttl):
    now = int(time.time())
    body = {"iss": REALMS[realm], "iat": now, "nbf": now - 5, "exp": now + ttl, **claims}
    return jwt.encode(body, KEYS[realm], algorithm="RS256", headers={"kid": f"{realm}-1"})


def _realm(request):
    return "entra" if request.path.startswith("/entra/") else "onprem"


async def jwks(request):
    return web.json_response({"keys": [_jwk(_realm(request))]})


async def token(request):
    b = await request.json()
    if b.get("test_key") != TEST_KEY:
        return web.json_response({"error": "invalid_client"}, status=401)
    claims = {"sub": b["sub"], "aud": b.get("aud", config.AUDIENCE), "roles": b.get("roles", [])}
    if b.get("client_id"):
        claims["client_id"] = b["client_id"]
    return web.json_response({"access_token": _mint(_realm(request), claims, int(b.get("ttl", 3600))), "token_type": "Bearer"})


async def imds(request):
    if request.headers.get("Metadata") != "true":
        return web.json_response({"error": "bad_request"}, status=400)
    ident = request.query.get("client_id", "")
    tok = _mint("entra", {"sub": ident, "aud": request.query.get("resource", ""), "idtyp": "app"}, 3600)
    return web.json_response({"access_token": tok, "token_type": "Bearer", "expires_in": "3600"})


def main():
    app = web.Application()
    app.add_routes([web.get("/onprem/jwks", jwks), web.post("/onprem/token", token),
                    web.get(f"/entra/{config.TENANT}/v2.0/jwks", jwks), web.post(f"/entra/{config.TENANT}/v2.0/token", token),
                    web.get("/metadata/identity/oauth2/token", imds), web.get("/healthz", lambda r: web.Response(text="ok"))])
    web.run_app(app, host=config.HOST, port=config.PORTS["idp"], print=None, access_log=None)


if __name__ == "__main__":
    main()

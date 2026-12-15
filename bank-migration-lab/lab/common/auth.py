"""Token checks used by the web tier and by the Key Vault stand-in: RS256 only, pinned issuer and audience."""
import hashlib
import hmac
import time

import aiohttp
import jwt


class TokenVerifier:
    def __init__(self, issuer: str, audience: str):
        self.issuer, self.audience = issuer, audience
        self._keys = {}
        self._cache = {}

    async def _load(self):
        async with aiohttp.ClientSession() as s, s.get(self.issuer + "/jwks") as r:
            for k in (await r.json())["keys"]:
                self._keys[k["kid"]] = jwt.algorithms.RSAAlgorithm.from_jwk(k)

    async def verify(self, token: str) -> dict:
        hit = self._cache.get(token)
        now = time.time()
        if hit and hit["exp"] > now:
            return hit
        hdr = jwt.get_unverified_header(token)
        if hdr.get("alg") != "RS256":
            raise jwt.InvalidTokenError("algorithm not allowed")
        if hdr.get("kid") not in self._keys:
            await self._load()
        key = self._keys.get(hdr.get("kid"))
        if key is None:
            raise jwt.InvalidTokenError("unknown signing key")
        claims = jwt.decode(token, key, algorithms=["RS256"], issuer=self.issuer, audience=self.audience,
                            options={"require": ["exp", "iss", "aud", "sub"]})
        if len(self._cache) > 50000:
            self._cache.clear()
        self._cache[token] = claims
        return claims


def sign_internal(secret: bytes, method: str, path: str, sub: str, client_id: str, roles: str, ts: str) -> str:
    """Web tier -> app tier call signature. The app tier trusts identity headers only when this matches."""
    msg = "\n".join([method, path, sub, client_id, roles, ts]).encode()
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()

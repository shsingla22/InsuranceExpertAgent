"""Web tier: the only entry point for clients. Authenticates every request, enforces per-client rate
limits and request-size limits, allows only known routes, signs the call to the application tier,
and writes an access log that contains no request content."""
import re
import time

import aiohttp
import jwt
import uvloop
from aiohttp import web

from lab import config
from lab.adapters import secrets as secrets_mod
from lab.common.auth import TokenVerifier, sign_internal
from lab.common.telemetry import Telemetry, get_logger

log = get_logger("gateway")
tel = Telemetry("gateway")
S = {}
SEC_HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store", "Content-Security-Policy": "default-src 'none'",
               "Strict-Transport-Security": "max-age=31536000; includeSubDomains", "X-Frame-Options": "DENY"}
UUID = r"[0-9a-fA-F\-]{36}"
CID = r"[A-Z0-9\-]{1,16}"
ROUTES = [  # (method, pattern, use-case name). Anything not listed here does not exist.
    ("POST", r"/orders", "place_order"), ("GET", r"/orders", "blotter"), ("GET", rf"/orders/{UUID}", "order_status"),
    ("POST", rf"/orders/{UUID}/cancel", "cancel_order"), ("GET", r"/positions", "positions"),
    ("POST", r"/clients", "client_onboard"), ("GET", rf"/clients/{CID}", "client_read"),
    ("DELETE", rf"/clients/{CID}/pii", "client_erase"), ("GET", rf"/clients/{CID}/pii-access", "pii_access_log"),
    ("POST", r"/admin/settlement/run", "settlement"), ("GET", r"/admin/audit/stats", "audit_stats"),
    ("POST", r"/compliance/trade-report", "trade_report"), ("GET", r"/compliance/reports", "report_download"),
    ("GET", r"/compliance/audit", "audit_search")]
ROUTES = [(m, re.compile("^" + p + "$"), n) for m, p, n in ROUTES]


class Bucket:
    __slots__ = ("rate", "tokens", "t")

    def __init__(self, rate):
        self.rate, self.tokens, self.t = rate, float(rate), time.monotonic()

    def take(self):
        now = time.monotonic()
        self.tokens = min(self.rate, self.tokens + (now - self.t) * self.rate); self.t = now
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


def reply(status, msg):
    return web.json_response({"error": msg}, status=status, headers=SEC_HEADERS)


async def handle(request):
    t0 = time.perf_counter()
    path = request.path[len("/api/v1"):] if request.path.startswith("/api/v1/") else None
    name = next((n for m, p, n in ROUTES if path and m == request.method and p.match(path)), None)
    sub = client = "-"
    try:
        if name is None:
            resp = reply(404, "not found"); name = "unknown"
            return resp
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            resp = reply(401, "missing bearer token")
            return resp
        try:
            claims = await S["verifier"].verify(auth[7:])
        except (jwt.PyJWTError, ValueError, KeyError):
            resp = reply(401, "invalid token")
            return resp
        sub, client = str(claims["sub"]), str(claims.get("client_id", ""))
        roles = ",".join(r for r in claims.get("roles", []) if isinstance(r, str))
        key = client or sub
        b = S["buckets"].get(key)
        if b is None:
            b = S["buckets"][key] = Bucket(config.RATE_LIMIT_OVERRIDES.get(key, config.DEFAULT_RATE_LIMIT_RPS))
        if not b.take():
            resp = reply(429, "rate limit exceeded"); resp.headers["Retry-After"] = "1"
            return resp
        body = None
        if request.method in ("POST", "PUT"):
            if (request.content_length or 0) > config.MAX_BODY_BYTES:
                resp = reply(413, "request too large")
                return resp
            body = await request.read()
            if body and request.content_type != "application/json":
                resp = reply(415, "content type must be application/json")
                return resp
            if len(body) > config.MAX_BODY_BYTES:
                resp = reply(413, "request too large")
                return resp
        ts = str(time.time())
        hdrs = {"X-Sub": sub, "X-Client": client, "X-Roles": roles, "X-Ts": ts, "Content-Type": "application/json",
                "X-Sig": sign_internal(S["hmac"], request.method, path, sub, client, roles, ts)}
        try:
            async with tel.dep("app-tier"):
                async with S["http"].request(request.method, config.url("oms") + path, params=request.query, data=body, headers=hdrs) as r:
                    payload = await r.read()
                    resp = web.Response(body=payload, status=r.status, content_type=r.content_type, headers=SEC_HEADERS)
        except aiohttp.ClientError:
            resp = reply(502, "upstream unavailable")
        return resp
    finally:
        ms = (time.perf_counter() - t0) * 1000
        st = resp.status if "resp" in locals() else 500
        tel.route(name or "unknown", ms, st < 500)
        if st >= 400 or name not in ("place_order", "order_status", "blotter", "positions", "cancel_order"):
            # identity, route name, outcome. Never the URL query, headers or body.
            log.info("sub=%s client=%s uc=%s status=%s ms=%.1f", sub, client, name, st, ms)


async def lifecycle(app):
    sec = secrets_mod.make("mi-gateway")
    S["hmac"] = (await sec.get("internal-hmac")).encode()
    S["verifier"] = TokenVerifier(config.ISSUER, config.AUDIENCE)
    S["buckets"] = {}
    S["http"] = aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=400))
    tel.start()
    log.info("started platform=%s issuer=%s", config.PLATFORM, config.ISSUER)
    yield
    tel.flush()
    await S["http"].close()


def main():
    uvloop.install()
    app = web.Application(client_max_size=config.MAX_BODY_BYTES * 2)
    app.cleanup_ctx.append(lifecycle)
    app.router.add_get("/healthz", lambda r: web.Response(text="ok"))
    app.router.add_route("*", "/{tail:.*}", handle)
    web.run_app(app, host=config.HOST, port=config.PORTS["gateway"], print=None, access_log=None)


if __name__ == "__main__":
    main()

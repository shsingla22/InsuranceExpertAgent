"""Security controls, attacked from the outside the way a hostile client or insider would."""
import base64
import hashlib
import hmac
import json
import os
import time

import asyncpg
import asyncio
import httpx
import jwt
import pytest
import redis
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from .conftest import API, IDP, KV, OMS, PLATFORM, REALM, RUN, TODAY, case, order

S = "security"
ISS = f"{IDP}/{REALM[PLATFORM]}"
OTHER_REALM = REALM["azure" if PLATFORM == "onprem" else "onprem"]


def get(token):
    h = {"Authorization": f"Bearer {token}"} if token is not None else {}
    return httpx.get(f"{API}/positions", headers=h).status_code


@case("SEC-01", "Requests without a valid token are refused", S, "REQ-SEC-01")
def test_no_or_garbage_token():
    assert get(None) == 401 and get("not-a-token") == 401 and get("a.b.c") == 401


@case("SEC-02", "Expired tokens are refused", S, "REQ-SEC-01")
def test_expired(mint):
    assert get(mint("u", ["trader"], "C-ALPHA", ttl=-60)) == 401


@case("SEC-03", "Tokens for another audience or from another identity provider are refused", S, "REQ-SEC-01")
def test_wrong_audience_or_issuer(mint):
    assert get(mint("u", ["trader"], "C-ALPHA", aud="api://something-else")) == 401
    assert get(mint("u", ["trader"], "C-ALPHA", realm=OTHER_REALM)) == 401


@case("SEC-04", "Forged tokens are refused (attacker key, unsigned, algorithm confusion)", S, "REQ-SEC-01")
def test_forged_tokens():
    claims = {"iss": ISS, "aud": "api://halvard-oms", "sub": "attacker", "client_id": "C-ALPHA", "roles": ["trader", "ops", "compliance"],
              "exp": int(time.time()) + 600}
    kid = "onprem-1" if PLATFORM == "onprem" else "entra-1"
    rogue = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert get(jwt.encode(claims, rogue, algorithm="RS256", headers={"kid": kid})) == 401
    b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    assert get(f"{b64({'alg': 'none', 'typ': 'JWT', 'kid': kid})}.{b64(claims)}.") == 401
    # algorithm confusion: sign with HMAC using the provider's PUBLIC key as the shared secret
    pub = jwt.algorithms.RSAAlgorithm.from_jwk(httpx.get(f"{ISS}/jwks").json()["keys"][0])
    pem = pub.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    signing_input = f"{b64({'alg': 'HS256', 'typ': 'JWT', 'kid': kid})}.{b64(claims)}"
    sig = base64.urlsafe_b64encode(hmac.new(pem, signing_input.encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
    assert get(f"{signing_input}.{sig}") == 401


@case("SEC-05", "One client cannot see or cancel another client's orders", S, "REQ-SEC-02")
def test_tenant_isolation(new_client):
    _, a, _ = new_client(); _, b, _ = new_client()
    oid = order(a, "TSTP", price=50.0).json()["order_id"]
    assert b.get(f"/orders/{oid}").status_code == 404
    assert b.post(f"/orders/{oid}/cancel").status_code == 404
    assert b.get("/orders").json()["orders"] == [] and b.get("/positions").json()["positions"] == []
    assert a.get(f"/orders/{oid}").json()["status"] == "PARTIAL"      # untouched by the attempts


@case("SEC-06", "A client cannot trade as someone else by naming them in the request", S, "REQ-SEC-02")
def test_client_spoofing(new_client):
    victim, v, _ = new_client(); attacker, a, _ = new_client()
    r = order(a, client_id=victim)
    assert r.json()["client_id"] == attacker and v.get("/positions").json()["positions"] == []
    forged = httpx.post(f"{API}/orders", headers={**a.headers, "X-Client": victim, "X-Roles": "ops"},
                        json={"symbol": "TSTF", "side": "BUY", "qty": 1, "limit_price": 100.0, "idempotency_key": "spoof"})
    assert forged.json()["client_id"] == attacker


@case("SEC-07", "Staff functions require the right role", S, "REQ-SEC-03")
def test_role_separation(new_client, ops, compliance):
    cid, t, _ = new_client()
    assert t.post("/admin/settlement/run", json={"trade_date": TODAY}).status_code == 403
    assert t.post("/compliance/trade-report", json={"trade_date": TODAY}).status_code == 403
    assert t.post("/clients", json={"client_id": "X-1"}).status_code == 403
    assert t.delete(f"/clients/{cid}/pii").status_code == 403
    assert order(ops).status_code == 403 and order(compliance).status_code == 403
    assert ops.post("/compliance/trade-report", json={"trade_date": TODAY}).status_code == 403
    assert ops.delete(f"/clients/{cid}/pii").status_code == 403


@case("SEC-08", "SQL injection attempts are rejected and do no damage", S, "REQ-SEC-04")
def test_sql_injection(new_client):
    _, s, _ = new_client()
    oid = order(s).json()["order_id"]
    evil = "x'; DROP TABLE orders; --"
    assert order(s, symbol=evil).status_code == 400
    assert order(s, key=evil).status_code == 400
    assert s.get("/orders", params={"status": "FILLED' OR '1'='1"}).status_code == 400
    assert s.get("/orders", params={"symbol": "A' OR 1=1--"}).status_code == 400
    assert s.get("/orders", params={"limit": "1; SELECT pg_sleep(5)"}).status_code == 400
    assert s.get(f"/orders/{oid}' OR '1'='1").status_code == 404
    assert s.get(f"/orders/{oid}").status_code == 200       # table intact, data intact


@case("SEC-09", "Malformed, oversized and out-of-range input is refused", S, "REQ-SEC-04")
def test_input_validation(new_client):
    _, s, _ = new_client()
    for bad in ({"qty": -5}, {"qty": 10 ** 9}, {"qty": 1.5}, {"qty": True}, {"qty": "100"}, {"side": "HOLD"}, {"price": -1.0}, {"price": "NaN"}):
        assert order(s, **bad).status_code == 400, bad
    h = {**s.headers, "Content-Type": "application/json"}
    assert httpx.post(f"{API}/orders", headers=h, content=b"{not json").status_code == 400
    assert httpx.post(f"{API}/orders", headers=h, content=b"[1,2,3]").status_code == 400
    assert httpx.post(f"{API}/orders", headers=h, content=b'{"symbol":"' + b"A" * 200000 + b'"}').status_code == 413
    assert httpx.post(f"{API}/orders", headers={**s.headers, "Content-Type": "text/xml"}, content=b"<order/>").status_code == 415


@case("SEC-10", "Per-client rate limiting throttles a flood", S, "REQ-SEC-05")
def test_rate_limit(api):
    s = api(("trader",), "C-RATELIM")
    codes = [s.get("/positions").status_code for _ in range(40)]
    assert 429 in codes and codes.count(200) <= 15
    time.sleep(1.2)
    assert s.get("/positions").status_code == 200      # and recovers


@case("SEC-11", "The application tier cannot be called directly, bypassing the web tier", S, "REQ-SEC-06")
def test_app_tier_not_directly_callable():
    assert httpx.get(f"{OMS}/positions").status_code == 401
    forged = {"X-Sub": "attacker", "X-Client": "C-ALPHA", "X-Roles": "trader,ops,compliance", "X-Ts": str(time.time()), "X-Sig": "0" * 64}
    assert httpx.get(f"{OMS}/positions", headers=forged).status_code == 401
    assert httpx.post(f"{OMS}/admin/settlement/run", headers=forged, json={"trade_date": TODAY}).status_code == 401


@case("SEC-12", "Only published routes exist; path tricks are refused", S, "REQ-SEC-04")
def test_route_allow_list(api, compliance):
    s = api(("trader",), "C-ALPHA")
    for p in ("/admin", "/orders/../admin/audit/stats", "/internal/debug", "/healthz"):
        assert s.get(p).status_code in (403, 404), p
    assert s.put("/orders", json={}).status_code == 404
    assert compliance.get("/compliance/reports", params={"name": "../../conf/secrets.properties"}).status_code == 400
    assert compliance.get("/compliance/reports", params={"name": "trade-report-2000-01-01-1.csv"}).status_code == 404


@case("SEC-13", "Responses carry security headers and errors reveal no internals", S, "REQ-SEC-07")
def test_headers_and_error_hygiene(api):
    s = api(("trader",), "C-ALPHA")
    r = s.get("/positions")
    for h in ("strict-transport-security", "x-content-type-options", "content-security-policy", "cache-control"):
        assert h in r.headers, h
    for bad in (s.get("/orders/zzz"), s.post("/orders", content=b"{", headers={"Content-Type": "application/json"}), s.get("/nope")):
        text = bad.text.lower()
        assert not any(w in text for w in ("traceback", "asyncpg", "select ", "file \"", "postgres", "exception")), bad.text


@case("SEC-14", "Database refuses wrong credentials; the application account is not an administrator", S, "REQ-SEC-08")
def test_database_access(harness):
    db = harness["db"]

    async def go():
        with pytest.raises(asyncpg.InvalidPasswordError):
            await asyncpg.connect(host="127.0.0.1", port=55432, database=db["name"], user=db["user"], password="wrong-password")
        c = await asyncpg.connect(host="127.0.0.1", port=55432, database=db["name"], user=db["user"], password=db["password"])
        row = await c.fetchrow("SELECT rolsuper, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname = current_user")
        await c.close()
        return tuple(row)
    assert asyncio.run(go()) == (False, False, False)


@case("SEC-15", "No credential is stored in configuration files, process environment or logs", S, "REQ-SEC-09", target_control=True)
def test_no_secrets_at_rest(harness):
    secrets_ = [harness["db"]["password"]] + [harness[k] for k in ("redis_password",) if k in harness]
    if "storage_connection_string" in harness:
        secrets_.append(harness["storage_connection_string"].split("AccountKey=")[1].split(";")[0])
    found = []
    for base in (RUN / "conf", RUN / "logs", RUN / "telemetry"):
        for p in base.rglob("*"):
            if p.is_file() and any(s in p.read_text(errors="ignore") for s in secrets_):
                found.append(str(p.relative_to(RUN)))
    for name in ("oms", "gateway"):
        for pid in harness["pids"][name]:
            env = open(f"/proc/{pid}/environ", "rb").read().decode(errors="ignore")
            if any(s in env for s in secrets_):
                found.append(f"environment of {name}")
    assert not found, f"credentials found in: {sorted(set(found))}"


@case("SEC-16", "The cache refuses unauthenticated connections", S, "REQ-SEC-08", target_control=True)
def test_cache_requires_auth():
    port = 56379 if PLATFORM == "onprem" else 56380
    with pytest.raises(redis.exceptions.AuthenticationError):
        redis.Redis(host="127.0.0.1", port=port).ping()


@case("SEC-17", "Key Vault: each workload identity can read only its own secrets", S, "REQ-SEC-09", azure_only=True)
def test_key_vault_least_privilege():
    def tok(identity, resource="https://vault.azure.net"):
        return httpx.get(f"{IDP}/metadata/identity/oauth2/token", params={"resource": resource, "client_id": identity},
                         headers={"Metadata": "true"}).json()["access_token"]
    def read(name, token):
        return httpx.get(f"{KV}/secrets/{name}", headers={"Authorization": f"Bearer {token}"} if token else {}).status_code
    assert read("db-password", None) == 401
    assert read("internal-hmac", tok("mi-gateway")) == 200
    assert read("db-password", tok("mi-gateway")) == 403 and read("pii-data-key", tok("mi-gateway")) == 403
    assert read("db-password", tok("mi-unknown")) == 403
    assert read("db-password", tok("mi-oms", resource="https://storage.azure.com")) == 401     # token for another service
    log = (RUN / "logs" / "keyvault.log").read_text()
    assert "caller=mi-gateway result=403" in log        # denied attempts are on record


@case("SEC-18", "Storage refuses anonymous access and wrong keys", S, "REQ-SEC-08", azure_only=True)
def test_storage_access(harness, new_client, ops, compliance):
    from azure.core.exceptions import ClientAuthenticationError, HttpResponseError
    from azure.storage.blob import BlobServiceClient
    compliance.post("/compliance/trade-report", json={"trade_date": TODAY})
    cs = harness["storage_connection_string"]
    good = BlobServiceClient.from_connection_string(cs)
    name = next(good.get_container_client("reports").list_blobs()).name
    url = f"http://127.0.0.1:10000/halvardlab/reports/{name}"
    assert httpx.get(url).status_code in (401, 403, 404, 409)            # no anonymous read
    assert httpx.get("http://127.0.0.1:10000/halvardlab/reports?restype=container&comp=list").status_code in (401, 403, 404, 409)
    key = cs.split("AccountKey=")[1].split(";")[0]
    bad = BlobServiceClient.from_connection_string(cs.replace(key, base64.b64encode(os.urandom(48)).decode()))
    with pytest.raises((ClientAuthenticationError, HttpResponseError)):
        list(bad.get_container_client("reports").list_blobs())

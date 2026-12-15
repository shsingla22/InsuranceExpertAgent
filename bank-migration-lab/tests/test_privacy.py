"""Privacy controls: where personal data can and cannot appear, who can see it, and how it is erased."""
import asyncio
import subprocess

import asyncpg
import httpx
import redis

from .conftest import EXT, PII_MARKER, PLATFORM, RUN, TODAY, case, drain_audit, order

P = "privacy"


def db_fetch(harness, sql, *args):
    async def go():
        db = harness["db"]
        c = await asyncpg.connect(host="127.0.0.1", port=55432, database=db["name"], user=db["user"], password=db["password"])
        try:
            return await c.fetch(sql, *args)
        finally:
            await c.close()
    return asyncio.run(go())


@case("PRIV-01", "Traders see masked personal data; authorised staff see it in full", P, "REQ-PRIV-01")
def test_masking(new_client, ops, compliance, api):
    cid, t, pii = new_client()
    masked = t.get(f"/clients/{cid}").json()
    assert all(pii[f] != masked[f] and "***" in masked[f] and PII_MARKER not in masked[f] for f in ("legal_name", "tax_id", "contact_email", "address"))
    assert ops.get(f"/clients/{cid}").json()["tax_id"] == pii["tax_id"]
    assert compliance.get(f"/clients/{cid}").json()["legal_name"] == pii["legal_name"]
    other = api(("trader",), "C-BETA")
    assert other.get(f"/clients/{cid}").status_code == 404        # another client learns nothing, not even existence


@case("PRIV-02", "Every clear-text read of personal data is recorded with who did it", P, "REQ-PRIV-02")
def test_pii_access_logged(new_client, ops, compliance):
    cid, t, _ = new_client()
    ops.get(f"/clients/{cid}"); t.get(f"/clients/{cid}"); compliance.get(f"/clients/{cid}")
    log = compliance.get(f"/clients/{cid}/pii-access").json()["entries"]
    assert [(e["actor"], e["action"]) for e in log] == [("ops.user", "CREATE"), ("ops.user", "READ"), ("compliance.officer", "READ")]


@case("PRIV-03", "Personal data never appears in application logs or telemetry", P, "REQ-PRIV-03")
def test_no_pii_in_logs(new_client, ops):
    cid, t, pii = new_client()
    ops.get(f"/clients/{cid}"); order(t)
    ops.post("/clients", json={"client_id": cid, **pii})                      # a failing call (duplicate) must not log its body
    ops.post("/clients", json={"client_id": "bad id!", **pii})
    leaks = [str(p.relative_to(RUN)) for base in (RUN / "logs", RUN / "telemetry") for p in base.rglob("*")
             if p.is_file() and PII_MARKER.lower() in p.read_text(errors="ignore").lower()]
    assert not leaks, f"personal data found in: {leaks}"


@case("PRIV-04", "Personal data is encrypted in the database, field by field", P, "REQ-PRIV-04", target_control=True)
def test_pii_encrypted_at_rest(new_client, harness):
    cid, _, pii = new_client()
    row = db_fetch(harness, "SELECT legal_name, tax_id, contact_email, address FROM clients WHERE client_id=$1", cid)[0]
    assert all(v.startswith("enc:v1:") and PII_MARKER not in v for v in row), "personal data is readable in the database"
    clear = db_fetch(harness, "SELECT count(*) FROM clients WHERE legal_name ILIKE $1 OR tax_id ILIKE $1 OR contact_email ILIKE $1 OR address ILIKE $1",
                     f"%{PII_MARKER}%")[0][0]
    assert clear == 0
    db = harness["db"]
    dump = subprocess.run(["pg_dump", "-h", "127.0.0.1", "-p", "55432", "-U", db["user"], "-t", "clients", "--data-only", db["name"]],
                          env={"PGPASSWORD": db["password"], "PATH": "/usr/lib/postgresql/16/bin:/usr/bin:/bin"}, capture_output=True, text=True).stdout
    assert dump and PII_MARKER not in dump, "a database export would expose personal data"


@case("PRIV-05", "Audit trail, reports, cache and message queue hold no personal data", P, "REQ-PRIV-03")
def test_no_pii_downstream(new_client, ops, compliance, harness):
    cid, t, _ = new_client()
    order(t); order(t, "TSTP", price=50.0)
    drain_audit(ops)
    events = compliance.get("/compliance/audit", params={"client_id": cid}).text
    rep = compliance.post("/compliance/trade-report", json={"trade_date": TODAY}).json()
    report = compliance.get("/compliance/reports", params={"name": rep["report"]}).text
    settle = ops.post("/admin/settlement/run", json={"trade_date": TODAY}).text
    assert PII_MARKER not in events and PII_MARKER not in report and PII_MARKER not in settle and cid in events
    r = redis.Redis(host="127.0.0.1", port=56379 if PLATFORM == "onprem" else 56380, password=harness.get("redis_password"))
    for k in r.scan_iter(count=1000):
        v = r.get(k) if r.type(k) == b"string" else b"".join(r.lrange(k, 0, -1))
        assert PII_MARKER.encode() not in k + (v or b""), f"personal data in cache key {k!r}"


@case("PRIV-06", "Third parties receive only the minimum personal data they need", P, "REQ-PRIV-05")
def test_data_minimisation(new_client):
    _, t, _ = new_client()
    order(t)
    seen = httpx.get(f"{EXT}/_stats").json()["sanctions_fields_seen"]
    assert seen == ["client_ref", "country", "legal_name"]       # no tax id, email or address leaves the bank


@case("PRIV-07", "Right to erasure: personal data is removed, trading stops, trade records are kept", P, "REQ-PRIV-06")
def test_erasure(new_client, ops, compliance, harness):
    cid, t, _ = new_client()
    order(t)
    assert compliance.delete(f"/clients/{cid}/pii").json()["pii_erased"] is True
    row = db_fetch(harness, "SELECT legal_name, tax_id, contact_email, address, pii_erased, status FROM clients WHERE client_id=$1", cid)[0]
    assert tuple(row) == (None, None, None, None, True, "CLOSED")
    after = ops.get(f"/clients/{cid}").json()
    assert after["pii_erased"] and after["legal_name"] is None
    assert order(t).status_code == 403
    assert db_fetch(harness, "SELECT count(*) FROM trades WHERE client_id=$1", cid)[0][0] == 1     # record-keeping duty still met
    assert ("compliance.officer", "ERASE") in [(e["actor"], e["action"]) for e in compliance.get(f"/clients/{cid}/pii-access").json()["entries"]]


@case("PRIV-08", "Only synthetic data is present in the test estate", P, "REQ-PRIV-07")
def test_synthetic_only(ops):
    for cid in ("C00000", "C00117", "C-ALPHA", "C-BETA"):
        c = ops.get(f"/clients/{cid}").json()
        assert all(PII_MARKER.lower() in c[f].lower() for f in ("legal_name", "tax_id", "contact_email", "address")), cid

"""Shared fixtures. The same tests run unchanged against whichever estate is up (LAB_PLATFORM)."""
import datetime
import json
import os
import pathlib
import secrets
import time

import httpx
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PLATFORM = os.environ.get("LAB_PLATFORM", "onprem")
RUN = ROOT / ".run" / PLATFORM
TENANT = "9f2c1d7e-0000-4000-8000-halvardlab000"
REALM = {"onprem": "onprem", "azure": f"entra/{TENANT}/v2.0"}
IDP, EXT, OMS, KV = "http://127.0.0.1:7001", "http://127.0.0.1:7002", "http://127.0.0.1:7010", "http://127.0.0.1:7003"
API = "http://127.0.0.1:7000/api/v1"
TODAY = str(datetime.date.today())
PII_MARKER = "ZZPII"
RESULTS = []


def case(cid, title, category, requirement=None, azure_only=False, target_control=False):
    """Label a test. target_control=True marks a control the Azure target must have and the on-prem
    estate is known not to have; on-prem a failure is then reported as a baseline gap, not a defect."""
    def deco(fn):
        fn = pytest.mark.case.with_args(cid=cid, title=title, category=category, requirement=requirement,
                                        target_control=target_control)(fn)
        if azure_only:
            fn = pytest.mark.skipif(PLATFORM != "azure", reason="applies to the Azure target only")(fn)
        if target_control and PLATFORM == "onprem":
            fn = pytest.mark.xfail(reason="known gap in the on-prem baseline", strict=False)(fn)
        return fn
    return deco


def pytest_configure(config):
    config.addinivalue_line("markers", "case: lab test-case metadata")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    rep = (yield).get_result()
    m = item.get_closest_marker("case")
    if not m or (rep.when != "call" and not (rep.when == "setup" and rep.outcome != "passed")):
        return
    if rep.outcome == "skipped" and hasattr(rep, "wasxfail"):
        outcome = "baseline-gap"
    elif rep.outcome == "passed" and hasattr(rep, "wasxfail"):
        outcome = "passed"
    elif rep.outcome == "skipped":
        outcome = "not-applicable"
    else:
        outcome = rep.outcome
    detail = "" if outcome in ("passed", "not-applicable") else str(rep.longrepr).strip().splitlines()[-1][:300]
    RESULTS.append({**m.kwargs, "test": item.name, "outcome": outcome, "detail": detail, "seconds": round(rep.duration, 3)})


def pytest_sessionfinish(session):
    (RUN / "results-tests.json").write_text(json.dumps(RESULTS, indent=1))


@pytest.fixture(scope="session")
def harness():
    return json.loads((RUN / "harness.json").read_text())


@pytest.fixture(scope="session")
def mint(harness):
    def _mint(sub, roles, client=None, realm=None, **extra):
        r = httpx.post(f"{IDP}/{realm or REALM[PLATFORM]}/token",
                       json={"test_key": harness["test_key"], "sub": sub, "roles": roles, "client_id": client, **extra})
        return r.json()["access_token"]
    return _mint


@pytest.fixture(scope="session")
def api(mint):
    def _api(roles=("trader",), client=None, sub=None, token=None):
        tok = token if token is not None else mint(sub or f"user-{'-'.join(roles)}-{client or 'staff'}", list(roles), client)
        return httpx.Client(base_url=API, headers={"Authorization": f"Bearer {tok}"} if tok else {}, timeout=15)
    return _api


@pytest.fixture(scope="session")
def ops(api):
    return api(("ops",), sub="ops.user")


@pytest.fixture(scope="session")
def compliance(api):
    return api(("compliance",), sub="compliance.officer")


@pytest.fixture
def new_client(ops, api):
    """Onboard a fresh synthetic client and return (client_id, trader session, the personal data used)."""
    def _new(**limits):
        cid = "T-" + secrets.token_hex(5).upper()
        pii = {"legal_name": f"{PII_MARKER} Test Fund {cid}", "tax_id": f"{PII_MARKER}-TAX-{cid}",
               "contact_email": f"{cid.lower()}@{PII_MARKER.lower()}.example", "address": f"1 {PII_MARKER} Row, Leeds", "country": "GB"}
        r = ops.post("/clients", json={"client_id": cid, **pii, **limits})
        assert r.status_code == 201, r.text
        return cid, api(("trader",), cid), pii
    return _new


def order(sess, symbol="TSTF", side="BUY", qty=100, price=100.0, key=None, **extra):
    body = {"symbol": symbol, "side": side, "qty": qty, "idempotency_key": key or secrets.token_hex(8), **extra}
    if price is not None:
        body["limit_price"] = price
    return sess.post("/orders", json=body)


def drain_audit(ops, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        s = ops.get("/admin/audit/stats").json()
        if s["outbox_pending"] == 0 and s["queue_depth"] == 0 and s["written"] >= s["produced"]:
            return s
        time.sleep(0.3)
    return s

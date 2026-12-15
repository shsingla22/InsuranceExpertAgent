"""Synthetic data only. No real client, account or trade data is used anywhere in the lab.
Every personal-data value carries a recognisable marker so the privacy tests can hunt for leaks."""
import random

N_LOAD_CLIENTS = 200
N_INSTRUMENTS = 400
SANCTIONED = {"C-SANCTION"}
PII_MARKER = "ZZPII"          # appears in every synthetic personal-data value


def instruments():
    rnd = random.Random(7)
    out = [{"symbol": "TSTF", "name": "Test Full Fill plc", "currency": "GBP", "lot_size": 1, "ref_price": 100.0},
           {"symbol": "TSTP", "name": "Test Partial Fill plc", "currency": "GBP", "lot_size": 1, "ref_price": 50.0}]
    for i in range(N_INSTRUMENTS):
        out.append({"symbol": f"HV{i:04d}", "name": f"Synthetic Equity {i}", "currency": "GBP", "lot_size": 1,
                    "ref_price": round(rnd.uniform(5, 900), 2)})
    return out


def client_pii(client_id: str) -> dict:
    n = abs(hash_stable(client_id)) % 10 ** 8
    return {"legal_name": f"{PII_MARKER} Holdings {client_id} Ltd", "tax_id": f"{PII_MARKER}-TAX-{n:08d}",
            "contact_email": f"desk.{client_id.lower()}@{PII_MARKER.lower()}.example",
            "address": f"{n % 200} {PII_MARKER} Street, London", "country": "GB"}


def hash_stable(s: str) -> int:
    h = 0
    for ch in s:
        h = (h * 131 + ord(ch)) % (2 ** 61 - 1)
    return h


def clients():
    out = [{"client_id": f"C{i:05d}", "credit_limit": 1e13, "per_order_limit": 5e7} for i in range(N_LOAD_CLIENTS)]
    out += [
        {"client_id": "C-ALPHA", "credit_limit": 1e9, "per_order_limit": 1e7},     # functional-test client
        {"client_id": "C-BETA", "credit_limit": 1e9, "per_order_limit": 1e7},      # the "other tenant"
        {"client_id": "C-LOWLIMIT", "credit_limit": 50000, "per_order_limit": 20000},
        {"client_id": "C-SANCTION", "credit_limit": 1e9, "per_order_limit": 1e7},
        {"client_id": "C-RATELIM", "credit_limit": 1e9, "per_order_limit": 1e7},
        {"client_id": "C-ERASE", "credit_limit": 1e9, "per_order_limit": 1e7},
    ]
    for c in out:
        c.update(client_pii(c["client_id"]))
    return out

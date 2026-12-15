# Bank migration lab: testing an on-prem trading platform against Azure before paying for Azure

This lab builds a three-tier investment-banking application, runs it "on-prem", measures it, derives Azure
requirements from the measurements, and then runs the **same** customer use cases, load, security and privacy
tests against an emulated Azure estate.

The bank, "Halvard", is fictional. Its systems, volumes and targets are illustrative and are not those of any real bank.

## Run it

```bash
./setup.sh
```

```bash
.venv/bin/python run_all.py
```

About five minutes on a 4-core machine. Add `--quick` for a two-minute pass. Results land in `reports/`:

| File | What it is |
|---|---|
| `reports/REPORT.md` | The test report: use cases, scale, security, privacy, template checks, limits, cost |
| `reports/AZURE_REQUIREMENTS.md` | Requirements and sizing derived from the measured on-prem estate |
| `reports/discovery-profile.json` | The measured profile of the on-prem estate |
| `reports/results.json` | Every raw figure |

Needs Python 3.11+, Node.js, PostgreSQL 16 server binaries and `redis-server` on the machine. No Docker and no Azure subscription.

## What is in here

| Path | Purpose |
|---|---|
| `bank/production_profile.json` | The bank's production volumes and targets (the "same scale, security, privacy" to test against) |
| `lab/app/` | The application: web tier (`gateway.py`), application tier (`oms.py`), database schema |
| `lab/sims/externals.py` | Stand-ins for non-Azure systems: exchange gateway, market data, sanctions vendor, SWIFT, mainframe |
| `lab/sims/idp.py`, `keyvault.py` | Stand-ins for the identity provider / Entra ID and Key Vault |
| `lab/adapters/` | The only code that differs between estates: secrets, document storage, messaging |
| `lab/stack.py` | Starts and stops either estate |
| `tests/` | Customer use cases, security and privacy tests; one code base, both estates |
| `load/loadgen.py` | Open-loop load generator; works against any URL, including a real Azure deployment |
| `discovery/` | Builds the measured profile; derives sizing, requirements and cost |
| `azure/main.bicep` | The Azure landing zone, sized from the measurements |
| `azure/policy_check.py` | Checks the compiled template against the requirements, with a self-test |
| `run_all.py`, `report.py` | Runs everything in order and writes the reports |

## The two estates

| | On-prem | Emulated Azure |
|---|---|---|
| Identity | On-prem identity provider | Entra ID stand-in (different issuer and signing key) |
| Secrets | Properties file on the server | Key Vault stand-in via managed identity; nothing on disk |
| Database | PostgreSQL | PostgreSQL (stands in for Azure Database for PostgreSQL), personal data encrypted field by field |
| Cache | Redis, no password | Redis with authentication (stands in for Azure Managed Redis) |
| Documents | Directory on a file server | Blob Storage on Azurite, through the real Azure SDK |
| Messaging | Redis list (stands in for the broker) | Storage Queue on Azurite, through the real Azure SDK |
| Systems that stay on-prem | Local call | Local call plus a 1.5 ms private-circuit delay each way |

## What this does and does not prove

It proves the application behaves correctly, securely and privately on Azure-shaped services, shows how its
performance compares on identical hardware, and produces a sized, policy-checked template.

It does not prove full production scale, real network isolation, TLS, failover times or Azure's own throttling.
Those need a short-lived deployment to a real subscription; `reports/REPORT.md` section 7 lists each one and prices the run.
`azure/main.bicep` compiles cleanly but has not been deployed.

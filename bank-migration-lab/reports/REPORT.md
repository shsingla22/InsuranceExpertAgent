# Migration test report: Halvard equities trading platform, on-prem to Azure

Generated 2026-12-15T13:01:45 by `run_all.py`; the run took 4.6 minutes.

Halvard is a fictional tier-1 investment bank. Its systems, volumes and targets are illustrative and are not those of any real bank. The Azure estate here is emulated on one machine, so this report says what the lab proved and, separately, what still needs real Azure.

**Lab verdict: 1 check(s) failed on the Azure target. See the report.**

| Area | Azure target | On-prem baseline |
|---|---|---|
| Functional tests | 17 of 17 pass | 17 pass, 0 known gap(s), 0 fail |
| Security tests | 18 of 18 pass | 14 pass, 2 known gap(s), 0 fail |
| Privacy tests | 8 of 8 pass | 7 pass, 1 known gap(s), 0 fail |
| Scale criteria (lab scale) | 9 of 10 pass | baseline |
| Azure template checks | 28 of 28 pass | n/a |
| Checker self-test | 10 of 10 deliberate weakenings caught | n/a |

## 1. The on-prem estate and everything it talks to

Built and run as real processes: a web tier, an application tier and a database, plus stand-ins for each system they depend on. The "observed" column is from telemetry during the run.

| System | Type | On-prem today | In the move | Azure target | Observed |
|---|---|---|---|---|---|
| API gateway (web tier) | bank application | Reverse-proxy servers in the DMZ | migrate | AKS web node pool behind Application Gateway WAF v2 | entry point for all client traffic |
| Order management service (application tier) | bank application | Application servers | migrate | AKS application node pool | 15,925 calls observed, median 11.1 ms |
| Trading database (data tier) | bank platform | PostgreSQL on dedicated servers | migrate | Azure Database for PostgreSQL Flexible Server, zone-redundant | 29,434 calls observed, median 1.86 ms |
| Exposure and screening cache | bank platform | In-memory cache cluster | migrate | Azure Managed Redis | 13,314 calls observed, median 0.39 ms |
| Audit event broker | bank platform | Message broker | migrate | Service Bus Premium | 801 calls observed, median 0.61 ms |
| Audit, report and settlement file store | bank platform | File server (NAS) | migrate | Blob Storage with write-once retention | 113 calls observed, median 0.61 ms |
| Identity provider | bank platform | On-prem identity provider | migrate | Microsoft Entra ID | token issuer seen on every request |
| Credential storage | bank platform | Properties files on servers | replace | Key Vault (HSM-backed) with managed identities | credentials file found on the servers |
| Exchange order gateway | external (market) | FIX sessions from co-location | stays on-prem | Reached over ExpressRoute | 12,714 calls observed, median 5.68 ms |
| Market-data feed | external (vendor) | Vendor feed handlers | stays external | Vendor cloud delivery or ExpressRoute | 420 calls observed, median 3.64 ms |
| Sanctions screening service | external (vendor) | Vendor API | stays external | Vendor API via firewall allow-list | 200 calls observed, median 11.1 ms |
| SWIFT gateway | external (network) | SWIFT Alliance gateway | stays on-prem | Reached over ExpressRoute | configured |
| Reference-data mainframe | bank legacy | Mainframe | stays on-prem | Reached over ExpressRoute | instrument master loaded from it at start of day |

## 2. Customer use cases

The same test code ran against both estates.

| Use case | Test | On-prem | Azure |
|---|---|---|---|
| UC1 | Client signs in and is recognised | Pass | Pass |
| UC2 | Limit order is risk-checked, routed and fully filled | Pass | Pass |
| UC2 | Market order fills at the live market price | Pass | Pass |
| UC2 | A retried order is not executed twice | Pass | Pass |
| UC2 | Order priced far from the market is rejected | Pass | Pass |
| UC2 | Per-order and credit limits are enforced | Pass | Pass |
| UC2 | Sanctioned client cannot trade | Pass | Pass |
| UC2 | Unknown instrument is refused | Pass | Pass |
| UC3 | Working order can be cancelled; a filled one cannot | Pass | Pass |
| UC4 | Order status and blotter with filters | Pass | Pass |
| UC5 | Positions and profit-and-loss are correct after buys and sells | Pass | Pass |
| UC7 | End-of-day settlement nets trades, instructs SWIFT once and files a report | Pass | Pass |
| UC8 | Compliance trade report is produced and its checksum verifies | Pass | Pass |
| UC9 | Operations onboards a client who can then trade | Pass | Pass |
| UC10 | Exchange outage: orders fail safely and trading resumes afterwards | Pass | Pass |
| UC10 | Flaky exchange: retries never create duplicate trades | Pass | Pass |
| UC11 | Every order outcome reaches the audit trail | Pass | Pass |

## 3. Scale

Production target: **22,000 orders a second** at the market open, 4,500 steady, 99% of orders acknowledged within 40 ms.

The lab runs on 4 shared CPU cores, so it tests the same traffic shape at **1/31 scale** (same request mix, same burst ratio, open-loop arrivals). Full scale needs real Azure; section 7 prices that run.

### Capacity (stepped load until response times break)

| Target req/s | On-prem orders/s | On-prem order p99 | Azure orders/s | Azure order p99 |
|---|---|---|---|---|
| 300 | 212.0 | 27.38 ms | 211.6 | 38.98 ms |
| 500 | 354.1 | 21.89 ms | 351.8 | 41.3 ms |
| 700 | 484.9 | 50.46 ms | 488.9 | 52.0 ms |
| 850 | 597.2 | 37.52 ms | 594.3 | 68.21 ms |
| 1000 | 701.8 | 48.84 ms | 696.5 | 99.09 ms |
| 1150 | 788.6 | 107.55 ms (over limit) | 808.6 | 3105.01 ms (over limit) |

Capacity on this machine: on-prem **701.8 orders/s**, Azure **696.5 orders/s** (highest stepped rate with order p99 <= 100 ms, errors <= 0.1% and no shortfall). Both estates share one machine with the load generator, so these are comparative figures, not absolute ones.

### Market-open scenario (identical load on both estates)

| Phase | Req/s | Estate | Orders/s | Order p50 | Order p99 | Read p99 | Errors |
|---|---|---|---|---|---|---|---|
| steady | 164 | On-prem | 118.3 | 10.21 ms | 17.02 ms | 6.52 ms | 0 |
| steady | 164 | Azure | 118.5 | 13.56 ms | 23.31 ms | 8.04 ms | 0 |
| market-open burst | 800 | On-prem | 561.4 | 15.33 ms | 73.48 ms | 74.39 ms | 0 |
| market-open burst | 800 | Azure | 568.5 | 22.71 ms | 65.77 ms | 44.01 ms | 0 |
| recovery | 164 | On-prem | 115.6 | 10.01 ms | 16.41 ms | 7.74 ms | 0 |
| recovery | 164 | Azure | 113.8 | 13.8 ms | 21.73 ms | 7.91 ms | 0 |

### Scale criteria for the Azure target

| Requirement | Criterion | Measured | Result |
|---|---|---|---|
| REQ-SCALE-01 | Steady load: no errors | 0 errors in 15,975 requests | Pass |
| REQ-SCALE-01 | Steady load: order p99 within 40 ms (the production target) | 23.31 ms on Azure, 17.02 ms on-prem | Pass |
| REQ-SCALE-01 | No regression against on-prem (within 25% plus the private-circuit round trip) | 23.31 ms against a budget of 24.3 ms | Pass |
| REQ-SCALE-01 | Reads: p99 within 150 ms | 8.04 ms | Pass |
| REQ-SCALE-01 | Capacity at least 90% of on-prem | 696.5 against 701.8 orders/s | Pass |
| REQ-SCALE-01 | Market-open burst: order p99 within 40 ms (the production target) | 65.77 ms on Azure, 73.48 ms on-prem | **FAIL** |
| REQ-SCALE-02 | Market-open burst absorbed in full | 804.4 of 800 req/s served, 0 errors, order p99 65.77 ms | Pass |
| REQ-SCALE-02 | Response times return to normal after the burst | recovery p99 21.73 ms against steady 23.31 ms | Pass |
| REQ-SCALE-04 | Books reconcile after load (orders, trades, positions, audit) | 11,268 orders, 12,750 of 12,750 audit events stored | Pass |
| REQ-SCALE-03 | End-of-day settlement completes and every instruction is acknowledged | 11,262 trades in 0.459 s | Pass |

### What the comparison shows

- CPU used per request, all processes on the machine: on-prem 3.32 ms, Azure 3.88 ms (+17%). The application tier alone changed by +16% (Azure SDK calls and field encryption); the storage emulator adds 0.25 ms that real Azure would run on its own hardware.
- Capacity on identical hardware: Azure 696.5 orders/s against on-prem 701.8. The stepped search stops at the first slow step, and on a shared machine one step can be slow by chance; across runs of this lab the figure has moved by 20 to 25% for each estate. It does not rank the two.
- Order p99 in the burst: on-prem 73.48 ms, Azure 65.77 ms, against a 40 ms target. The two estates are within noise of each other. The on-prem baseline misses the target at this load too, so this is the lab's burst intensity on four shared cores, not a migration regression; only a run at real scale settles it.
- Median order time rose from 10.21 ms to 13.56 ms at steady load. Most of that is the assumed 3 ms round trip to the exchange gateway that stays on-prem.
- Consequence for the design: like-for-like hardware is not enough. The final sizing below uses the higher of the two measured CPU costs per tier.

### Reconciliation after load

| Check | On-prem | Azure |
|---|---|---|
| Orders taken | 11,199 | 11,268 |
| Trades booked | 11,195 | 11,262 |
| Orders left unfinished | 0 | 0 |
| Executed orders without exactly one trade | 0 | 0 |
| Positions that disagree with trades | 0 | 0 |
| Audit events produced | 12,714 | 12,750 |
| Audit events stored | 12,714 | 12,750 |

End-of-day settlement: on-prem 11,195 trades in 0.367 s; Azure 11,262 trades in 0.459 s, 10,501 SWIFT instructions acknowledged.

## 4. Security

Each test attacks the running estate from outside, as a hostile client or insider would.

| ID | Test | Requirement | On-prem | Azure |
|---|---|---|---|---|
| SEC-01 | Requests without a valid token are refused | REQ-SEC-01 | Pass | Pass |
| SEC-02 | Expired tokens are refused | REQ-SEC-01 | Pass | Pass |
| SEC-03 | Tokens for another audience or from another identity provider are refused | REQ-SEC-01 | Pass | Pass |
| SEC-04 | Forged tokens are refused (attacker key, unsigned, algorithm confusion) | REQ-SEC-01 | Pass | Pass |
| SEC-05 | One client cannot see or cancel another client's orders | REQ-SEC-02 | Pass | Pass |
| SEC-06 | A client cannot trade as someone else by naming them in the request | REQ-SEC-02 | Pass | Pass |
| SEC-07 | Staff functions require the right role | REQ-SEC-03 | Pass | Pass |
| SEC-08 | SQL injection attempts are rejected and do no damage | REQ-SEC-04 | Pass | Pass |
| SEC-09 | Malformed, oversized and out-of-range input is refused | REQ-SEC-04 | Pass | Pass |
| SEC-10 | Per-client rate limiting throttles a flood | REQ-SEC-05 | Pass | Pass |
| SEC-11 | The application tier cannot be called directly, bypassing the web tier | REQ-SEC-06 | Pass | Pass |
| SEC-12 | Only published routes exist; path tricks are refused | REQ-SEC-04 | Pass | Pass |
| SEC-13 | Responses carry security headers and errors reveal no internals | REQ-SEC-07 | Pass | Pass |
| SEC-14 | Database refuses wrong credentials; the application account is not an administrator | REQ-SEC-08 | Pass | Pass |
| SEC-15 | No credential is stored in configuration files, process environment or logs | REQ-SEC-09 | Gap (known) | Pass |
| SEC-16 | The cache refuses unauthenticated connections | REQ-SEC-08 | Gap (known) | Pass |
| SEC-17 | Key Vault: each workload identity can read only its own secrets | REQ-SEC-09 | n/a | Pass |
| SEC-18 | Storage refuses anonymous access and wrong keys | REQ-SEC-08 | n/a | Pass |

## 5. Privacy

All data is synthetic and every personal-data value carries a marker, so the tests can search every store for leaks.

| ID | Test | Requirement | On-prem | Azure |
|---|---|---|---|---|
| PRIV-01 | Traders see masked personal data; authorised staff see it in full | REQ-PRIV-01 | Pass | Pass |
| PRIV-02 | Every clear-text read of personal data is recorded with who did it | REQ-PRIV-02 | Pass | Pass |
| PRIV-03 | Personal data never appears in application logs or telemetry | REQ-PRIV-03 | Pass | Pass |
| PRIV-04 | Personal data is encrypted in the database, field by field | REQ-PRIV-04 | Gap (known) | Pass |
| PRIV-05 | Audit trail, reports, cache and message queue hold no personal data | REQ-PRIV-03 | Pass | Pass |
| PRIV-06 | Third parties receive only the minimum personal data they need | REQ-PRIV-05 | Pass | Pass |
| PRIV-07 | Right to erasure: personal data is removed, trading stops, trade records are kept | REQ-PRIV-06 | Pass | Pass |
| PRIV-08 | Only synthetic data is present in the test estate | REQ-PRIV-07 | Pass | Pass |

Known gaps in the on-prem baseline, found by these tests and closed in the Azure design:

- PRIV-04: on-prem fails "Personal data is encrypted in the database, field by field" (REQ-PRIV-04).
- SEC-15: on-prem fails "No credential is stored in configuration files, process environment or logs" (REQ-SEC-09).
- SEC-16: on-prem fails "The cache refuses unauthenticated connections" (REQ-SEC-08).

## 6. Azure template checks

`azure/main.bicep` compiles to 57 resources with 0 compiler warnings. It has **not** been deployed. These checks read the compiled template, so they prove what would be requested, not what Azure would do.

| Requirement | Check | Result |
|---|---|---|
| REQ-SEC-06 | Storage has no public network access | Pass |
| REQ-SEC-06 | Key Vault has no public network access | Pass |
| REQ-SEC-06 | Service Bus has no public network access | Pass |
| REQ-SEC-06 | Database is reachable only on the private network | Pass |
| REQ-SEC-06 | Kubernetes API server is private | Pass |
| REQ-SEC-06 | Private endpoints exist for Key Vault, Storage, Service Bus and Redis | Pass |
| REQ-SEC-06 | Application and data subnets are behind deny-by-default network rules | Pass |
| REQ-SEC-06 | Outbound traffic is forced through the firewall | Pass |
| REQ-SEC-05 | Web application firewall is in blocking mode | Pass |
| REQ-SEC-07 | TLS 1.2 or later everywhere | Pass |
| REQ-PRIV-04 | Storage is encrypted with the bank's own key, twice | Pass |
| REQ-PRIV-04 | Database is encrypted with the bank's own key | Pass |
| REQ-PRIV-04 | Keys are HSM-backed, rotate, and cannot be purged | Pass |
| REQ-PRIV-04 | Virtual machine disks are encrypted at the host | Pass |
| REQ-SEC-07 | Cache accepts encrypted connections only | Pass |
| REQ-SEC-09 | Storage rejects shared keys (Entra identities only) | Pass |
| REQ-SEC-09 | Service Bus rejects shared keys | Pass |
| REQ-SEC-09 | Cache rejects access keys | Pass |
| REQ-SEC-09 | Database rejects passwords (Entra identities only) | Pass |
| REQ-SEC-09 | Kubernetes has no local accounts and uses workload identity | Pass |
| REQ-SEC-09 | Key Vault access is by role, per workload identity | Pass |
| REQ-PRIV-08 | Every resource is in an approved UK region | Pass |
| REQ-PRIV-08 | A policy blocks creation outside the UK | Pass |
| REQ-PRIV-09 | Audit trail is write-once for at least 2555 days | Pass |
| REQ-RES-01 | Database fails over across zones with geo-redundant backups | Pass |
| REQ-RES-01 | Compute is spread across three zones | Pass |
| REQ-RES-01 | Messaging, cache and storage survive a zone loss | Pass |
| REQ-SEC-10 | Audit logs from every data service go to central monitoring | Pass |

To show the checks are not vacuous, the checker weakens the template on purpose and confirms each weakening is caught:

- storage opened to the internet: caught
- storage shared keys allowed: caught
- database password logins allowed: caught
- database high availability removed: caught
- Key Vault purge protection off: caught
- Kubernetes API made public: caught
- WAF switched to detect-only: caught
- resource moved to a US region: caught
- audit retention cut to 30 days: caught
- Service Bus shared keys allowed: caught

## 7. What the lab cannot prove, and what it costs to prove it

| Requirement | What proves it on real Azure |
|---|---|
| REQ-SCALE-01 | Full-scale burst on the sized environment (a few hours, then delete). |
| REQ-SCALE-03 | Settlement run at full day volume on the sized database. |
| REQ-SEC-05 | Attack traffic through the real web application firewall. |
| REQ-SEC-06 | Reachability probes from inside and outside the deployed network. |
| REQ-SEC-07 | TLS handshake checks against the deployed endpoints (the lab runs plain HTTP on one machine). |
| REQ-SEC-10 | Confirm log arrival in the deployed workspace. |
| REQ-PRIV-08 | Attempt an out-of-region deployment and confirm the policy blocks it. |
| REQ-PRIV-09 | Attempt to alter or delete a locked audit blob. |
| REQ-RES-01 | Zone-failure drill with Azure Chaos Studio, timing recovery against the target. |

Other limits of this run:

- Azure Database for PostgreSQL and Azure Managed Redis are represented by local PostgreSQL and Redis. Same engines, but not Azure's storage, failover or throttling.
- Blob Storage and queues use Microsoft's Azurite emulator through the real Azure SDK. The design specifies Service Bus; the lab uses Storage Queues because the Service Bus emulator needs a container runtime this machine lacks.
- Key Vault and Entra ID are small stand-ins written for this lab, with the same token and access-control behaviour but none of the real services' internals.
- The 1.5 ms private-circuit delay to systems that stay on-prem is an assumption. Measure the real ExpressRoute latency and re-run.
- Exchange, SWIFT, market data, sanctions and the mainframe are stand-ins with invented response times, not recordings of real traffic.

### Cost of the full-scale run

Sized from measurement: 3 web nodes and 9 application nodes (16 vCPU each), database 64 vCores with a zone-redundant standby.

| | USD |
|---|---|
| Running it always-on, per month | 22,028 |
| One 4-hour full-scale burst, then delete (load generators on spot) | 123 |

A burst costs about 0.6% of an always-on month. Prices are pay-as-you-go list prices for UK South from Azure's public price API, fetched 2026-12-15. Compute nodes and database compute only. Excludes storage, networking, firewall, ExpressRoute, Redis, Service Bus, licences and support. The node counts come from this lab's application code and will differ for the bank's real code.

## 8. How to reproduce

```bash
./setup.sh
```

```bash
.venv/bin/python run_all.py
```

Raw figures are in `reports/results.json`; the measured on-prem profile is in `reports/discovery-profile.json`; the derived requirements are in `reports/AZURE_REQUIREMENTS.md`.

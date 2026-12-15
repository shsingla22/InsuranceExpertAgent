# Azure requirements for the Halvard equities trading platform

Derived from the measured on-prem profile (`discovery-profile.json`) and the bank's production targets (`bank/production_profile.json`). Halvard is fictional.

## Workload observed on-prem

| Use case | Share of requests | Median | p99 |
|---|---|---|---|
| place order | 70.3% | 13.88 ms | 52.94 ms |
| order status | 12.0% | 2.33 ms | 33.88 ms |
| cancel order | 9.5% | 11.1 ms | 52.94 ms |
| positions | 8.1% | 2.91 ms | 42.35 ms |

Peak observed in the lab: 859 requests in one second. Measured capacity: 701.8 orders/s on the lab machine.

CPU cost per request, by tier (the basis for sizing):

| Tier | CPU milliseconds per request |
|---|---|
| gateway | 0.618 |
| oms | 1.456 |
| postgres | 0.876 |
| redis | 0.053 |

Storage: 651 bytes of database and 278 bytes of audit trail per order.

## Sizing

Method: CPU cost per request measured on the running estate x production peak rate / target utilisation.

- Peak of 22,000 orders/s is 31,429 requests/s at the production request mix.
- Tiers run at 50% CPU at peak so one of three zones can fail without overload.
- CPU cost per request scales linearly with load. This holds until a shared resource saturates, which only a full-scale run can show.
- CPU costs were measured on this lab's application code. The bank's real code will have different costs; the method is what transfers.

| Component | Need at peak | Azure specification |
|---|---|---|
| Web tier | 40.1 vCPU | 3 x Standard_D16ds_v5 across 3 zones, autoscale to 6 |
| Application tier | 106.5 vCPU | 9 x Standard_D16ds_v5 across 3 zones, autoscale to 18 |
| Database | 58.5 vCPU | Standard_E64ds_v5, zone-redundant standby |
| Database growth | 9,023 GB a year | Storage auto-grow on; archive closed trading days |
| Audit store | 26,972 GB at 7 years | Blob Storage RA-GZRS, write-once |
| Cache | 3.3 vCPU | Azure Managed Redis, zone-redundant |
| End-of-day settlement | 5,556 trades/s | Lab ran 30,504 trades/s on a small data set: indicative only; confirm at full volume |

Sizing from on-prem measurements alone gave 91.5 vCPU for the application tier and 55.1 for the database. After measuring the same load on the Azure estate the figures are 106.5 and 58.5; the table uses the higher cost per tier.

## Requirements and how each is verified

| ID | Requirement | Lab evidence (Azure estate) | Template checks | Still needs real Azure |
|---|---|---|---|---|
| REQ-SCALE-01 | Sustain 22,000 orders a second for 10 minutes with 99% of orders acknowledged within 40 ms. | 5/6 scale criteria pass | none | Full-scale burst on the sized environment (a few hours, then delete). |
| REQ-SCALE-02 | Absorb the market-open burst (4.9x the steady rate) without errors and return to normal response times afterwards. | 2/2 scale criteria pass | none | No |
| REQ-SCALE-03 | Settle 30,000,000 trades at end of day inside a 90-minute window. | 1/1 scale criteria pass | none | Settlement run at full day volume on the sized database. |
| REQ-SCALE-04 | Lose or duplicate nothing under load: orders, trades, positions and the audit trail must reconcile exactly. | 1/1 scale criteria pass | none | No |
| REQ-SEC-01 | Authenticate every request with a signed, unexpired token from the bank's identity provider (Entra ID on Azure). | 4/4 tests pass (SEC-01, SEC-02, SEC-03, SEC-04) | none | No |
| REQ-SEC-02 | Keep each client's orders and positions invisible and untouchable to every other client. | 2/2 tests pass (SEC-05, SEC-06) | none | No |
| REQ-SEC-03 | Restrict settlement, onboarding, compliance and erasure functions to the staff role that owns them. | 1/1 tests pass (SEC-07) | none | No |
| REQ-SEC-04 | Reject malformed, oversized and hostile input; never build database commands from user input. | 3/3 tests pass (SEC-08, SEC-09, SEC-12) | none | No |
| REQ-SEC-05 | Throttle abusive clients and block known attack patterns at the edge. | 1/1 tests pass (SEC-10) | 1/1 pass | Attack traffic through the real web application firewall. |
| REQ-SEC-06 | Expose nothing to the internet except the web application firewall; segment web, application and data tiers. | 1/1 tests pass (SEC-11) | 8/8 pass | Reachability probes from inside and outside the deployed network. |
| REQ-SEC-07 | Encrypt all traffic with TLS 1.2 or later and send browser-hardening headers. | 1/1 tests pass (SEC-13) | 2/2 pass | TLS handshake checks against the deployed endpoints (the lab runs plain HTTP on one machine). |
| REQ-SEC-08 | Require authenticated, least-privilege access to every data service. | 3/3 tests pass (SEC-14, SEC-16, SEC-18) | none | No |
| REQ-SEC-09 | Store no credentials in files, environment or code: workloads use managed identities and Key Vault. | 2/2 tests pass (SEC-15, SEC-17) | 6/6 pass | No |
| REQ-SEC-10 | Send audit logs from every service to central monitoring. | none | 1/1 pass | Confirm log arrival in the deployed workspace. |
| REQ-PRIV-01 | Show personal data in full only to authorised staff; mask it for everyone else. | 1/1 tests pass (PRIV-01) | none | No |
| REQ-PRIV-02 | Record who read or changed personal data, and when. | 1/1 tests pass (PRIV-02) | none | No |
| REQ-PRIV-03 | Keep personal data out of logs, telemetry, the audit trail, caches and message queues. | 2/2 tests pass (PRIV-03, PRIV-05) | none | No |
| REQ-PRIV-04 | Encrypt personal data field by field, and all stored data with keys the bank controls in an HSM. | 1/1 tests pass (PRIV-04) | 4/4 pass | No |
| REQ-PRIV-05 | Send third parties only the minimum personal data they need. | 1/1 tests pass (PRIV-06) | none | No |
| REQ-PRIV-06 | Erase a client's personal data on request while keeping the trade records the law requires. | 1/1 tests pass (PRIV-07) | none | No |
| REQ-PRIV-07 | Use only synthetic data in test environments. | 1/1 tests pass (PRIV-08) | none | No |
| REQ-PRIV-08 | Keep all data in the United Kingdom (uksouth and ukwest). | none | 2/2 pass | Attempt an out-of-region deployment and confirm the policy blocks it. |
| REQ-PRIV-09 | Keep the audit trail unalterable for 7 years. | none | 1/1 pass | Attempt to alter or delete a locked audit blob. |
| REQ-RES-01 | Survive the loss of a data-centre zone with no data loss and recovery within 15 minutes. | none | 3/3 pass | Zone-failure drill with Azure Chaos Studio, timing recovery against the target. |

## Systems that stay outside Azure

- **Exchange order gateway** (stays on-prem): Reached over ExpressRoute.
- **Market-data feed** (stays external): Vendor cloud delivery or ExpressRoute.
- **Sanctions screening service** (stays external): Vendor API via firewall allow-list.
- **SWIFT gateway** (stays on-prem): Reached over ExpressRoute.
- **Reference-data mainframe** (stays on-prem): Reached over ExpressRoute.

These need two ExpressRoute circuits on separate paths, sized for the exchange and SWIFT message rates, and their latency must be measured before the scale result is trusted.

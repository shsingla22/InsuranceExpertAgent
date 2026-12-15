"""Checks the compiled Azure template against the bank's security, privacy and resilience requirements
without deploying anything. Each rule names the requirement it enforces.

  python azure/policy_check.py             evaluate the template
  python azure/policy_check.py --self-test also prove the rules are not vacuous: weaken the template
                                           in known ways and confirm each weakening is caught
"""
import copy
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
ALLOWED_REGIONS = set(json.loads((ROOT / "bank" / "production_profile.json").read_text())["privacy"]["data_residency_regions"])
RETENTION_DAYS = json.loads((ROOT / "bank" / "production_profile.json").read_text())["privacy"]["audit_retention_years"] * 365


def compile_template():
    out = HERE / "build" / "main.json"
    out.parent.mkdir(exist_ok=True)
    r = subprocess.run([str(ROOT / ".tools" / "bin" / "bicep"), "build", str(HERE / "main.bicep"), "--outfile", str(out)], capture_output=True, text=True)
    warnings = [l for l in (r.stdout + r.stderr).splitlines() if "Warning" in l or "Error" in l]
    if r.returncode:
        raise SystemExit("template does not compile:\n" + r.stderr)
    return json.loads(out.read_text()), warnings


class Template:
    def __init__(self, doc, params=None):
        self.doc = doc
        self.params = {k: v.get("defaultValue") for k, v in doc.get("parameters", {}).items()}
        self.params.update(params or {})
        self.res = list(doc["resources"].values()) if isinstance(doc["resources"], dict) else doc["resources"]

    def val(self, v):
        if isinstance(v, str):
            m = re.fullmatch(r"\[parameters\('(\w+)'\)\]", v)
            if m:
                return self.params.get(m.group(1))
        return v

    def of(self, rtype):
        return [r for r in self.res if r["type"].lower() == rtype.lower()]

    def one(self, rtype):
        r = self.of(rtype)
        return r[0] if r else {}

    def get(self, res, path, default=None):
        cur = res
        for p in path.split("."):
            if isinstance(cur, list):
                cur = cur[int(p)] if p.isdigit() and int(p) < len(cur) else None
            elif isinstance(cur, dict):
                cur = cur.get(p)
            else:
                cur = None
            if cur is None:
                return default
        return self.val(cur)


ST, KV, SB, PG = "Microsoft.Storage/storageAccounts", "Microsoft.KeyVault/vaults", "Microsoft.ServiceBus/namespaces", "Microsoft.DBforPostgreSQL/flexibleServers"
AKS, AGW, REDIS = "Microsoft.ContainerService/managedClusters", "Microsoft.Network/applicationGateways", "Microsoft.Cache/redisEnterprise"


def rules(t: Template):
    g, one = t.get, t.one
    pools = g(one(AKS), "properties.agentPoolProfiles", [])
    pg_cfg = {r["name"].split("'")[-2] if "'" in r["name"] else r["name"]: g(r, "properties.value") for r in t.of(PG + "/configurations")}
    diag_scopes = " ".join(r.get("scope", "") for r in t.of("Microsoft.Insights/diagnosticSettings"))
    pe_text = json.dumps(t.doc.get("variables", {})) + json.dumps(t.of("Microsoft.Network/privateEndpoints"))
    locations = {t.val(r.get("location")) for r in t.res if r.get("location")} - {"global", None}
    nsgs = t.of("Microsoft.Network/networkSecurityGroups")
    subnets = g(one("Microsoft.Network/virtualNetworks"), "properties.subnets", [])
    waf = one("Microsoft.Network/ApplicationGatewayWebApplicationFirewallPolicies")
    return [
        # --- network isolation ---
        ("REQ-SEC-06", "Storage has no public network access", g(one(ST), "properties.publicNetworkAccess") == "Disabled" and g(one(ST), "properties.networkAcls.defaultAction") == "Deny"),
        ("REQ-SEC-06", "Key Vault has no public network access", g(one(KV), "properties.publicNetworkAccess") == "Disabled"),
        ("REQ-SEC-06", "Service Bus has no public network access", g(one(SB), "properties.publicNetworkAccess") == "Disabled"),
        ("REQ-SEC-06", "Database is reachable only on the private network", g(one(PG), "properties.network.publicNetworkAccess") == "Disabled" and bool(g(one(PG), "properties.network.delegatedSubnetResourceId"))),
        ("REQ-SEC-06", "Kubernetes API server is private", g(one(AKS), "properties.apiServerAccessProfile.enablePrivateCluster") is True),
        ("REQ-SEC-06", "Private endpoints exist for Key Vault, Storage, Service Bus and Redis", all(f'"{k}"' in pe_text for k in ("vault", "blob", "namespace", "redisEnterprise"))),
        ("REQ-SEC-06", "Application and data subnets are behind deny-by-default network rules",
         len(nsgs) >= 2 and all(any(g(r, "properties.access") == "Deny" and g(r, "properties.priority") == 4096 for r in g(n, "properties.securityRules", [])) for n in nsgs)
         and all("networkSecurityGroup" in s["properties"] for s in subnets if s["name"].startswith("snet-") and s["name"] != "snet-waf")),
        ("REQ-SEC-06", "Outbound traffic is forced through the firewall", g(one(AKS), "properties.networkProfile.outboundType") == "userDefinedRouting" and g(one("Microsoft.Network/firewallPolicies"), "properties.threatIntelMode") == "Deny"),
        ("REQ-SEC-05", "Web application firewall is in blocking mode", g(waf, "properties.policySettings.mode") == "Prevention" and g(waf, "properties.policySettings.state") == "Enabled"),
        # --- encryption ---
        ("REQ-SEC-07", "TLS 1.2 or later everywhere", g(one(ST), "properties.minimumTlsVersion") == "TLS1_2" and g(one(SB), "properties.minimumTlsVersion") == "1.2"
         and g(one(REDIS), "properties.minimumTlsVersion") == "1.2" and pg_cfg.get("ssl_min_protocol_version") == "TLSv1.2" and pg_cfg.get("require_secure_transport") == "on"
         and g(one(AGW), "properties.sslPolicy.policyName") == "AppGwSslPolicy20220101S" and g(one(ST), "properties.supportsHttpsTrafficOnly") is True),
        ("REQ-PRIV-04", "Storage is encrypted with the bank's own key, twice", g(one(ST), "properties.encryption.keySource") == "Microsoft.Keyvault" and g(one(ST), "properties.encryption.requireInfrastructureEncryption") is True),
        ("REQ-PRIV-04", "Database is encrypted with the bank's own key", g(one(PG), "properties.dataEncryption.type") == "AzureKeyVault"),
        ("REQ-PRIV-04", "Keys are HSM-backed, rotate, and cannot be purged", g(one(KV), "properties.sku.name") == "premium" and g(one(KV), "properties.enablePurgeProtection") is True
         and all(g(k, "properties.kty") == "RSA-HSM" for k in t.of(KV + "/keys")) and len(t.of(KV + "/keys")) >= 2),
        ("REQ-PRIV-04", "Virtual machine disks are encrypted at the host", bool(pools) and all(p.get("enableEncryptionAtHost") is True for p in pools)),
        ("REQ-SEC-07", "Cache accepts encrypted connections only", g(one(REDIS + "/databases"), "properties.clientProtocol") == "Encrypted"),
        # --- identity ---
        ("REQ-SEC-09", "Storage rejects shared keys (Entra identities only)", g(one(ST), "properties.allowSharedKeyAccess") is False and g(one(ST), "properties.allowBlobPublicAccess") is False),
        ("REQ-SEC-09", "Service Bus rejects shared keys", g(one(SB), "properties.disableLocalAuth") is True),
        ("REQ-SEC-09", "Cache rejects access keys", g(one(REDIS + "/databases"), "properties.accessKeysAuthentication") == "Disabled"),
        ("REQ-SEC-09", "Database rejects passwords (Entra identities only)", g(one(PG), "properties.authConfig.passwordAuth") == "Disabled" and g(one(PG), "properties.authConfig.activeDirectoryAuth") == "Enabled"),
        ("REQ-SEC-09", "Kubernetes has no local accounts and uses workload identity", g(one(AKS), "properties.disableLocalAccounts") is True and g(one(AKS), "properties.aadProfile.enableAzureRBAC") is True
         and g(one(AKS), "properties.securityProfile.workloadIdentity.enabled") is True),
        ("REQ-SEC-09", "Key Vault access is by role, per workload identity", g(one(KV), "properties.enableRbacAuthorization") is True and len(t.of("Microsoft.ManagedIdentity/userAssignedIdentities")) >= 3
         and len(t.of("Microsoft.Authorization/roleAssignments")) >= 5),
        # --- residency, retention, resilience ---
        ("REQ-PRIV-08", "Every resource is in an approved UK region", bool(locations) and locations <= ALLOWED_REGIONS),
        ("REQ-PRIV-08", "A policy blocks creation outside the UK", any("e56962a6-4747-49cd-b67b-bf8b01975c4c" in json.dumps(r) for r in t.of("Microsoft.Authorization/policyAssignments"))
         and {t.val(x) for x in g(one("Microsoft.Authorization/policyAssignments"), "properties.parameters.listOfAllowedLocations.value", [])} - {"global"} <= ALLOWED_REGIONS),
        ("REQ-PRIV-09", f"Audit trail is write-once for at least {RETENTION_DAYS} days", (g(one(ST + "/blobServices/containers/immutabilityPolicies"), "properties.immutabilityPeriodSinceCreationInDays") or 0) >= RETENTION_DAYS
         and g(one(ST + "/blobServices"), "properties.isVersioningEnabled") is True),
        ("REQ-RES-01", "Database fails over across zones with geo-redundant backups", g(one(PG), "properties.highAvailability.mode") == "ZoneRedundant" and g(one(PG), "properties.backup.geoRedundantBackup") == "Enabled"
         and (g(one(PG), "properties.backup.backupRetentionDays") or 0) >= 35),
        ("REQ-RES-01", "Compute is spread across three zones", bool(pools) and all(len(p.get("availabilityZones", [])) == 3 for p in pools) and len(one(AGW).get("zones", [])) == 3),
        ("REQ-RES-01", "Messaging, cache and storage survive a zone loss", g(one(SB), "properties.zoneRedundant") is True and g(one(REDIS), "properties.highAvailability") == "Enabled" and "ZRS" in str(g(one(ST), "sku.name"))),
        ("REQ-SEC-10", "Audit logs from every data service go to central monitoring", all(k in diag_scopes for k in ("KeyVault", "Storage", "ServiceBus", "DBforPostgreSQL", "ContainerService", "applicationGateways"))),
    ]


MUTATIONS = [  # (description, resource type, path, weakened value)
    ("storage opened to the internet", ST, "properties.publicNetworkAccess", "Enabled"),
    ("storage shared keys allowed", ST, "properties.allowSharedKeyAccess", True),
    ("database password logins allowed", PG, "properties.authConfig.passwordAuth", "Enabled"),
    ("database high availability removed", PG, "properties.highAvailability.mode", "Disabled"),
    ("Key Vault purge protection off", KV, "properties.enablePurgeProtection", False),
    ("Kubernetes API made public", AKS, "properties.apiServerAccessProfile.enablePrivateCluster", False),
    ("WAF switched to detect-only", "Microsoft.Network/ApplicationGatewayWebApplicationFirewallPolicies", "properties.policySettings.mode", "Detection"),
    ("resource moved to a US region", "Microsoft.OperationalInsights/workspaces", "location", "eastus"),
    ("audit retention cut to 30 days", ST + "/blobServices/containers/immutabilityPolicies", "properties.immutabilityPeriodSinceCreationInDays", 30),
    ("Service Bus shared keys allowed", SB, "properties.disableLocalAuth", False),
]


def evaluate(doc, params=None):
    return [{"requirement": r, "check": c, "passed": bool(ok)} for r, c, ok in rules(Template(doc, params))]


def self_test(doc, params=None):
    out = []
    for desc, rtype, path, value in MUTATIONS:
        d = copy.deepcopy(doc)
        res = next(r for r in (d["resources"].values() if isinstance(d["resources"], dict) else d["resources"]) if r["type"].lower() == rtype.lower())
        cur = res; parts = path.split(".")
        for p in parts[:-1]:
            cur = cur[p]
        cur[parts[-1]] = value
        caught = [x["check"] for x in evaluate(d, params) if not x["passed"]]
        out.append({"weakening": desc, "caught": bool(caught), "by": caught[:1]})
    return out


def main():
    doc, warnings = compile_template()
    pf = HERE / "params.generated.json"
    params = {k: v["value"] for k, v in json.loads(pf.read_text())["parameters"].items()} if pf.exists() else {}
    res = evaluate(doc, params)
    for r in res:
        print(("PASS " if r["passed"] else "FAIL ") + r["requirement"].ljust(12) + r["check"])
    print(f"{sum(r['passed'] for r in res)}/{len(res)} checks passed; {len(warnings)} compiler warnings; {len(doc['resources'])} resources")
    result = {"checks": res, "compiler_warnings": warnings, "resources": len(doc["resources"])}
    if "--self-test" in sys.argv:
        st = self_test(doc, params)
        for s in st:
            print(("CAUGHT " if s["caught"] else "MISSED ") + s["weakening"])
        result["self_test"] = st
    (HERE / "build" / "policy-results.json").write_text(json.dumps(result, indent=1))
    return 0 if all(r["passed"] for r in res) else 1


if __name__ == "__main__":
    sys.exit(main())

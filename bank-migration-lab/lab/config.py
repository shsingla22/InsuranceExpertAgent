"""Shared configuration. LAB_PLATFORM selects which estate the same application code runs on:
'onprem' = the bank's existing data-centre deployment, 'azure' = the emulated Azure target."""
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
PLATFORM = os.environ.get("LAB_PLATFORM", "onprem")
assert PLATFORM in ("onprem", "azure"), PLATFORM
RUN = ROOT / ".run" / PLATFORM
LOGS = RUN / "logs"
TELEMETRY = RUN / "telemetry"
HOST = "127.0.0.1"

PORTS = {"gateway": 7000, "idp": 7001, "externals": 7002, "keyvault": 7003, "oms": 7010,
         "postgres": 55432, "redis_onprem": 56379, "redis_azure": 56380,
         "azurite_blob": 10000, "azurite_queue": 10001}


def url(name: str) -> str:
    return f"http://{HOST}:{PORTS[name]}"


TENANT = "9f2c1d7e-0000-4000-8000-halvardlab000"
ISSUER = {"onprem": f"{url('idp')}/onprem", "azure": f"{url('idp')}/entra/{TENANT}/v2.0"}[PLATFORM]
AUDIENCE = "api://halvard-oms"
DB_NAME = f"halvard_{PLATFORM}"
DB_USER = f"oms_{PLATFORM}"
REDIS_PORT = PORTS[f"redis_{PLATFORM}"]

# Systems that stay in the data centre after migration are reached from Azure over a private
# circuit (ExpressRoute). The lab adds this one-way delay to every such call in 'azure' mode.
HYBRID_LATENCY_MS = float(os.environ.get("LAB_HYBRID_LATENCY_MS", "1.5")) if PLATFORM == "azure" else 0.0

OMS_WORKERS = int(os.environ.get("LAB_OMS_WORKERS", "2"))
DEFAULT_RATE_LIMIT_RPS = 5000          # per client, enforced at the web tier
RATE_LIMIT_OVERRIDES = {"C-RATELIM": 5}  # a deliberately throttled client used by the security tests
MAX_BODY_BYTES = 16 * 1024

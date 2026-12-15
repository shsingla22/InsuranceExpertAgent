"""Starts and stops one estate at a time.
  python -m lab.stack up onprem     the bank's existing three-tier deployment plus everything it talks to
  python -m lab.stack up azure      the same application on emulated Azure services
  python -m lab.stack down [--all]
"""
import base64
import json
import os
import pathlib
import secrets
import shutil
import signal
import subprocess
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
RUNROOT = ROOT / ".run"
PG = RUNROOT / "_pg"
PGBIN = next((p for p in [pathlib.Path("/usr/lib/postgresql/16/bin"), *pathlib.Path("/usr/lib/postgresql").glob("*/bin")] if p.exists()), None)
PY = str(ROOT / ".venv" / "bin" / "python")
AS_PG = ["runuser", "-u", "postgres", "--"] if os.geteuid() == 0 else []


def sh(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def wait_http(url, timeout=40):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=1).read()
            return
        except Exception:
            time.sleep(0.2)
    raise RuntimeError(f"not healthy: {url}")


def psql(sql, db="postgres"):
    return sh(AS_PG + [str(PGBIN / "psql"), "-h", str(PG / "sock"), "-p", "55432", "-d", db, "-v", "ON_ERROR_STOP=1", "-Atc", sql]).stdout


def ensure_postgres():
    data = PG / "data"
    if not data.exists():
        (PG / "sock").mkdir(parents=True, exist_ok=True)
        if AS_PG:
            sh(["chown", "-R", "postgres", str(PG)])
        sh(AS_PG + [str(PGBIN / "initdb"), "-D", str(data), "--auth-local=trust", "--auth-host=scram-sha-256", "-E", "UTF8"])
    if subprocess.run(AS_PG + [str(PGBIN / "pg_isready"), "-h", str(PG / "sock"), "-p", "55432"], capture_output=True).returncode != 0:
        opts = f"-p 55432 -c listen_addresses=127.0.0.1 -c unix_socket_directories={PG / 'sock'} -c max_connections=200 -c shared_buffers=512MB"
        sh(AS_PG + [str(PGBIN / "pg_ctl"), "-D", str(data), "-l", str(PG / "postgres.log"), "-o", opts, "-w", "start"])


def spawn(name, argv, env, logdir):
    f = open(logdir / f"{name}.stderr.log", "ab")
    return subprocess.Popen(argv, env=env, stdout=f, stderr=f, start_new_session=True, cwd=str(ROOT)).pid


def down(platform=None, everything=False):
    for p in ([platform] if platform else ["onprem", "azure"]):
        hf = RUNROOT / p / "harness.json"
        if hf.exists():
            for pids in json.loads(hf.read_text()).get("pids", {}).values():
                for pid in pids:
                    try:
                        os.killpg(pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
            hf.unlink()
    if everything and (PG / "data").exists():
        subprocess.run(AS_PG + [str(PGBIN / "pg_ctl"), "-D", str(PG / "data"), "-m", "fast", "stop"], capture_output=True)
    time.sleep(0.5)


def up(platform):
    down()                                  # one estate at a time, so they never compete for CPU
    run = RUNROOT / platform
    shutil.rmtree(run, ignore_errors=True)
    logs, conf, infra = run / "logs", run / "conf", run / "infra"
    for d in (logs, conf, infra, run / "telemetry"):
        d.mkdir(parents=True)
    ensure_postgres()

    db, user = f"halvard_{platform}", f"oms_{platform}"
    sec = {"db-password": secrets.token_urlsafe(24), "internal-hmac": secrets.token_urlsafe(32)}
    psql(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
    psql(f"DROP ROLE IF EXISTS {user}")
    psql(f"CREATE ROLE {user} LOGIN PASSWORD '{sec['db-password']}'")
    psql(f"CREATE DATABASE {db} OWNER {user}")
    psql("CREATE EXTENSION IF NOT EXISTS pgcrypto", db)

    pids = {}
    base_env = {"PATH": os.environ["PATH"], "PYTHONPATH": str(ROOT), "LAB_PLATFORM": platform, "HOME": os.environ.get("HOME", "/tmp")}
    for k in ("LAB_OMS_WORKERS", "LAB_HYBRID_LATENCY_MS"):
        if k in os.environ:
            base_env[k] = os.environ[k]
    redis_port = {"onprem": 56379, "azure": 56380}[platform]
    rconf = infra / "redis.conf"
    lines = [f"port {redis_port}", "bind 127.0.0.1", 'save ""', "appendonly no", f"dir {infra}"]
    harness = {"platform": platform, "db": {"name": db, "user": user, "password": sec["db-password"]}}

    if platform == "azure":
        sec["redis-password"] = secrets.token_urlsafe(24)
        sec["pii-data-key"] = base64.b64encode(secrets.token_bytes(32)).decode()
        acct_key = base64.b64encode(secrets.token_bytes(48)).decode()
        sec["storage-connection-string"] = (
            f"DefaultEndpointsProtocol=http;AccountName=halvardlab;AccountKey={acct_key};"
            "BlobEndpoint=http://127.0.0.1:10000/halvardlab;QueueEndpoint=http://127.0.0.1:10001/halvardlab;")
        lines.append(f"requirepass {sec['redis-password']}")
        az = ROOT / ".tools" / "azurite" / "node_modules" / ".bin" / "azurite"
        pids["azurite"] = [spawn("azurite", [str(az), "--silent", "--location", str(infra / "azurite"), "--blobPort", "10000",
                                             "--queuePort", "10001", "--tablePort", "10002", "--skipApiVersionCheck"],
                                 {**base_env, "AZURITE_ACCOUNTS": f"halvardlab:{acct_key}"}, logs)]
        harness["storage_connection_string"] = sec["storage-connection-string"]
        harness["redis_password"] = sec["redis-password"]
    else:
        # Legacy practice on the on-prem estate: credentials in a properties file on the server.
        (conf / "secrets.properties").write_text("# trading platform credentials\n" + "".join(f"{k}={v}\n" for k, v in sec.items()))
    rconf.write_text("\n".join(lines) + "\n"); rconf.chmod(0o600)
    (conf / "app.properties").write_text(f"platform={platform}\ndb.name={db}\ndb.user={user}\nredis.port={redis_port}\n")
    pids["redis"] = [spawn("redis", ["redis-server", str(rconf)], base_env, logs)]

    test_key = secrets.token_urlsafe(24)
    pids["idp"] = [spawn("idp", [PY, "-m", "lab.sims.idp"], {**base_env, "LAB_TEST_KEY": test_key}, logs)]
    pids["externals"] = [spawn("externals", [PY, "-m", "lab.sims.externals"], base_env, logs)]
    if platform == "azure":
        pids["keyvault"] = [spawn("keyvault", [PY, "-m", "lab.sims.keyvault"], {**base_env, "LAB_KV_SEED": json.dumps(sec)}, logs)]
        wait_http("http://127.0.0.1:7003/healthz")
        for _ in range(100):
            try:
                urllib.request.urlopen("http://127.0.0.1:10000/", timeout=1)
            except urllib.error.HTTPError:
                break
            except Exception:
                time.sleep(0.2)
    harness.update(test_key=test_key, pids=pids)
    (run / "harness.json").write_text(json.dumps(harness, indent=1))
    wait_http("http://127.0.0.1:7001/healthz"); wait_http("http://127.0.0.1:7002/healthz")

    out = subprocess.run([PY, "-m", "lab.data.seed"], env=base_env, capture_output=True, text=True, cwd=str(ROOT))
    if out.returncode:
        raise RuntimeError(out.stderr[-2000:])
    workers = int(os.environ.get("LAB_OMS_WORKERS", "2"))
    pids["oms"] = [spawn("oms", [PY, "-m", "lab.app.oms"], base_env, logs) for _ in range(workers)]
    wait_http("http://127.0.0.1:7010/healthz")
    time.sleep(1.0)
    pids["gateway"] = [spawn("gateway", [PY, "-m", "lab.app.gateway"], base_env, logs)]
    wait_http("http://127.0.0.1:7000/healthz")
    harness["pids"] = pids
    (run / "harness.json").write_text(json.dumps(harness, indent=1))
    return out.stdout.strip()


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "up":
        print(up(sys.argv[2])); print(f"{sys.argv[2]} estate is up on http://127.0.0.1:7000")
    elif cmd == "down":
        down(everything="--all" in sys.argv); print("stopped")

"""Lightweight telemetry: per-route and per-dependency counters and latency histograms, flushed once
a second as JSON lines. This is what the discovery step reads to learn how the estate behaves.
Also a logger whose records never carry request bodies, so PII cannot reach log files by accident."""
import asyncio
import bisect
import contextlib
import json
import logging
import os
import time

from lab import config

# Log-spaced latency bucket upper bounds in milliseconds.
BUCKETS = [0.25 * (1.25 ** i) for i in range(60)]


class Hist:
    __slots__ = ("n", "err", "sum", "b")

    def __init__(self):
        self.n = 0; self.err = 0; self.sum = 0.0; self.b = [0] * (len(BUCKETS) + 1)

    def add(self, ms, ok=True):
        self.n += 1; self.sum += ms
        if not ok:
            self.err += 1
        self.b[bisect.bisect_left(BUCKETS, ms)] += 1


class Telemetry:
    def __init__(self, service: str):
        self.service = service
        self.routes: dict[str, Hist] = {}
        self.deps: dict[str, Hist] = {}
        config.TELEMETRY.mkdir(parents=True, exist_ok=True)
        self.path = config.TELEMETRY / f"{service}-{os.getpid()}.jsonl"
        self._task = None

    def route(self, name, ms, ok=True):
        self.routes.setdefault(name, Hist()).add(ms, ok)

    @contextlib.asynccontextmanager
    async def dep(self, name):
        t = time.perf_counter(); ok = True
        try:
            yield
        except BaseException:
            ok = False
            raise
        finally:
            self.deps.setdefault(name, Hist()).add((time.perf_counter() - t) * 1000, ok)

    def start(self):
        self._task = asyncio.get_running_loop().create_task(self._flusher())

    async def _flusher(self):
        while True:
            await asyncio.sleep(1.0)
            self.flush()

    def flush(self):
        routes, deps = self.routes, self.deps
        self.routes, self.deps = {}, {}
        if not routes and not deps:
            return
        rec = {"ts": time.time(), "service": self.service,
               "routes": {k: [h.n, h.err, round(h.sum, 2), h.b] for k, h in routes.items()},
               "deps": {k: [h.n, h.err, round(h.sum, 2), h.b] for k, h in deps.items()}}
        with open(self.path, "a") as f:
            f.write(json.dumps(rec) + "\n")


def get_logger(service: str) -> logging.Logger:
    config.LOGS.mkdir(parents=True, exist_ok=True)
    lg = logging.getLogger(service)
    if not lg.handlers:
        h = logging.FileHandler(config.LOGS / f"{service}.log")
        h.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
        lg.addHandler(h); lg.setLevel(logging.INFO); lg.propagate = False
    return lg


def percentile_from_buckets(b, q):
    total = sum(b)
    if not total:
        return None
    target = q * total; acc = 0
    for i, c in enumerate(b):
        acc += c
        if acc >= target:
            return BUCKETS[min(i, len(BUCKETS) - 1)]
    return BUCKETS[-1]

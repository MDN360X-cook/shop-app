"""Demo shop app with four induced failure scenarios, for Proof Sentinel to
detect and heal: a memory leak, a traffic flood (real concurrency, not a
faked number — see shop-app/load_generator.py), a slow DB dependency (see
shop-db/), and a bad update (this same codebase, built with BUGGY=1 as the
shop-app:v2-buggy tag — see Dockerfile and final_sentinal.md §4). The
bad-update "break" isn't a POST here at all — the brain deploys the
v2-buggy container directly in place of Blue; see brain.py's break_scenario.

Endpoints:
  GET  /              - storefront (renders templates/storefront.html from the product catalog in models.py)
  GET  /health         - liveness check
  GET  /metrics         - latency/memory/cpu/error metrics for the watcher
  GET  /logs           - recent log lines for the watcher
  GET  /load           - cheap simulated "customer action"; fails BUGGY_ERROR_RATE
                         of the time when BUGGY, simulating the broken query
  POST /break/memory-leak - start leaking memory in a background thread
  POST /break/slow-db    - forwards to shop-db to start its slow-query mode
"""
import logging
import os
import random
import threading
import time
from collections import deque

import psutil
import requests
from flask import Flask, jsonify, render_template
from flask_caching import Cache
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

from models import SEED_CUSTOMERS, SEED_PRODUCTS, Customer, Product, db

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
db.init_app(app)
cache = Cache(app, config={"CACHE_TYPE": "SimpleCache", "CACHE_DEFAULT_TIMEOUT": 30})
limiter = Limiter(get_remote_address, app=app, default_limits=["200 per minute"])
process = psutil.Process(os.getpid())

with app.app_context():
    db.create_all()
    if not Product.query.first():
        db.session.bulk_insert_mappings(Product, SEED_PRODUCTS)
        db.session.commit()
    if not Customer.query.first():
        db.session.bulk_insert_mappings(Customer, SEED_CUSTOMERS)
        db.session.commit()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("shop-app")

log_buffer = deque(maxlen=200)


class _BufferHandler(logging.Handler):
    def emit(self, record):
        log_buffer.append(self.format(record))


logger.addHandler(_BufferHandler())

error_count = 0
leak_active = False
_leak_store = []  # ponytail: global leak buffer, fine for a single-process demo app
LEAK_CHUNK_BYTES = 5 * 1024 * 1024  # 5MB per tick
LEAK_INTERVAL_SECONDS = 6  # tuned per final_sentinal.md §2a #11: hits a 150MB mem_limit in ~2-3 min
# (measured live: 2s was reaching the cap in ~80s, too fast relative to detect+diagnose time; 6s lands ~140s)

_concurrency_lock = threading.Lock()
_active_requests = 0
LOAD_LATENCY_PENALTY_MS = 8  # added per in-flight request, simulates finite per-instance capacity
SIMULATED_WORK_SECONDS = 0.4  # fake "processing time" for a /load hit - also keeps each flood worker's
# connection open longer per request, which matters on Windows: Flask's dev server doesn't support
# keep-alive, so a fast request cycle opens new ephemeral ports faster than Windows recycles them
# out of TIME_WAIT. Slower per-request time = same concurrent in-flight load, far fewer new connections/sec.

BUGGY = os.environ.get("BUGGY", "0") == "1"  # baked into the shop-app:v2-buggy tag — see Dockerfile, §4
REGRESSION_LATENCY_MS = 300  # the "intentional regression" the brief's rollback example calls for
BUGGY_ERROR_RATE = 0.3

DB_URL = os.environ.get("DB_URL", "http://host.docker.internal:5003")
DB_POLL_INTERVAL_SECONDS = 1
_db_lock = threading.Lock()
_last_db_latency_ms = 0.0


def _db_poll_loop():
    global _last_db_latency_ms
    while True:
        try:
            t0 = time.time()
            requests.get(f"{DB_URL}/query", timeout=10)
            latency_ms = (time.time() - t0) * 1000
            with _db_lock:
                _last_db_latency_ms = latency_ms
        except requests.RequestException:
            pass
        time.sleep(DB_POLL_INTERVAL_SECONDS)


threading.Thread(target=_db_poll_loop, daemon=True).start()


def _buggy_error_loop():
    """Ambient background traffic hitting the regression, so evidence of
    it (the error log line) exists even if nothing external calls /load —
    without this, a bad deploy looked identical to slow-DB to the AI: both
    just showed "latency up, memory/CPU normal"."""
    global error_count
    while True:
        time.sleep(3)
        if BUGGY and random.random() < BUGGY_ERROR_RATE:
            error_count += 1
            logger.error("product query failed (regression in this build)")


if BUGGY:
    threading.Thread(target=_buggy_error_loop, daemon=True).start()


def _leak_loop():
    logger.info("memory leak started")
    while leak_active:
        _leak_store.append(bytearray(LEAK_CHUNK_BYTES))
        time.sleep(LEAK_INTERVAL_SECONDS)


@app.before_request
def _track_request_start():
    global _active_requests
    with _concurrency_lock:
        _active_requests += 1


@app.teardown_request
def _track_request_end(exc=None):
    global _active_requests
    with _concurrency_lock:
        _active_requests -= 1


@app.route("/")
@cache.cached()
def storefront():
    return render_template("storefront.html", shop="Proof Sentinel Demo Store", products=Product.query.all())


@app.route("/customers")
@cache.cached()
def customers():
    return jsonify([{"name": c.name, "email": c.email} for c in Customer.query.all()])


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/metrics")
def metrics():
    mem_mb = process.memory_info().rss / (1024 * 1024)
    with _concurrency_lock:
        in_flight = _active_requests
    with _db_lock:
        db_latency_ms = _last_db_latency_ms
    latency = 5 + (mem_mb / 20) + (in_flight * LOAD_LATENCY_PENALTY_MS) + db_latency_ms
    if BUGGY:
        latency += REGRESSION_LATENCY_MS
    return jsonify(
        {
            "latency": round(latency, 2),
            "memory": round(mem_mb, 2),
            "cpu": process.cpu_percent(interval=0.1),
            "errors": error_count,
            "in_flight": in_flight,
            "timestamp": time.time(),
        }
    )


@app.route("/logs")
def logs():
    return jsonify({"lines": list(log_buffer)})


@app.route("/load")
@limiter.limit("60 per minute")
def load():
    global error_count
    time.sleep(SIMULATED_WORK_SECONDS)  # fake "processing", so real concurrency causes real queuing
    if BUGGY and random.random() < BUGGY_ERROR_RATE:
        error_count += 1
        logger.error("product query failed (regression in this build)")
        return jsonify({"status": "error"}), 500
    return jsonify({"status": "ok"})


@app.route("/break/memory-leak", methods=["POST"])
def break_memory_leak():
    global leak_active
    if leak_active:
        return jsonify({"status": "already leaking"}), 409
    leak_active = True
    threading.Thread(target=_leak_loop, daemon=True).start()
    return jsonify({"status": "leak started"})


@app.route("/break/slow-db", methods=["POST"])
def break_slow_db():
    try:
        requests.post(f"{DB_URL}/break/slow-query", timeout=5)
    except requests.RequestException as exc:
        return jsonify({"error": str(exc)}), 502
    return jsonify({"status": "slow-db triggered"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, threaded=True)

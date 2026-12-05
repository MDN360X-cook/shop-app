"""Traffic-flood break switch: fires sustained concurrent requests at a
target URL (point it at the router, not a single shop-app instance, so
scaling the pool actually helps — see final_sentinal.md §2a #8).

Usage: python load_generator.py <target_url> <concurrency> <duration_seconds>
"""
import sys
import threading
import time

import requests


def _worker(target_url: str, stop_at: float):
    # one Session per worker, reused across the whole loop - a fresh
    # requests.get() each iteration opens a new connection every time, and
    # at real sustained concurrency that exhausts Windows' ephemeral port
    # pool (WinError 10048) well before the flood duration is up.
    with requests.Session() as session:
        while time.time() < stop_at:
            try:
                session.get(f"{target_url}/load", timeout=5)
            except requests.RequestException:
                pass


def run_flood(target_url: str, concurrency: int, duration_seconds: float):
    stop_at = time.time() + duration_seconds
    threads = [
        threading.Thread(target=_worker, args=(target_url, stop_at), daemon=True)
        for _ in range(concurrency)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080"
    conc = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    dur = float(sys.argv[3]) if len(sys.argv) > 3 else 30
    print(f"flooding {url} with {conc} concurrent workers for {dur}s")
    run_flood(url, conc, dur)
    print("flood finished")

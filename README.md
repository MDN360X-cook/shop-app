# Shop App — Proof Sentinel demo target

A small Flask storefront used as the live target for [Proof Sentinel](https://github.com/Barath0303/SENTINEL-AI):
an autonomous ops agent that detects, diagnoses, sandbox-tests, and heals incidents in this app.

- `GET /` — storefront
- `GET /health` — liveness
- `GET /metrics` — latency/memory/cpu/error metrics Sentinel polls
- `POST /break/memory-leak`, `POST /break/slow-db` — induced failure scenarios for the demo

Run it: `docker build -t shop-app . && docker run -p 5000:5000 shop-app`

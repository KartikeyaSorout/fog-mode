# Fog Mode — Winter Rail & Bus Connection Rescue

Serverless, event-driven connection rescue platform for winter rail and overnight bus travelers across India, built on **Amazon EventBridge (Custom Bus + Scheduled Poller + one-shot `at()` Scheduler)**, **AWS Lambda (Python 3.13 ARM64)**, **Amazon DynamoDB (Streams + GSI1/GSI2 + TTL)**, **Amazon SNS (Session-filtered Email + Guarded 2G Transactional SMS)**, **SQS Dead-Letter Queue**, **API Gateway HTTP API (HTTPS SPA + Throttled API)**, and **React + Vite + Tailwind CSS**.

## Key Capabilities

1. **Patchy-Feed Dead-Reckoning + Corridor Probe Radar** ([`engine.py`](backend/src/fog_core/engine.py), [`decision.py`](backend/src/handlers/decision.py))
   - Computes minimum implied delay from wall-clock station overdue + mid-section fog creep when live rail feeds freeze.
   - Closed-loop probe radar shares anonymized delay spikes across trains on the same `CORRIDOR#<segment>` via DynamoDB Streams and EventBridge (`FogModeEventBus`).
2. **Universal Indian Railways Catalog + Aliases + Modern Trains** ([`catalog.py`](backend/src/fog_core/catalog.py), [`starter_catalog.py`](backend/src/fog_core/starter_catalog.py))
   - Supports `8,990` stations, `5,208` DataMeet trains (`126,765` real commercial halts filtered cleanly from passing waypoints), modern IRCTC station code aliases (`PRYJ↔ALD`, `DDU↔MGS`, `MMCT↔BCT`, `RKMP↔HBJ`, `CSMT↔CSTM`, `AYC↔FD`, `VGLJ↔JHS`), Vande Bharat / Amrit Bharat overlay, cyclic time-aware connections, and arbitrary train coordinate fallback.
3. **Causal Expected-Regret & Variable Platform Transfer Engine** ([`engine.py`](backend/src/fog_core/engine.py))
   - Infers platform/FOB complexity across Indian stations, models unknown-platform right-skew, Day Metro vs. Night Fog Cab regimes, and per-hub backup transfer feasibility.
   - Explicitly weighs `EV(Wait)` vs `EV(Act Now)` with Indian Railways T-4h charting cliffs, Linked-PNR TDR protection, sunk-cost holds, hysteresis, and dynamic next-check scheduling.
4. **Multi-Provider Live Sync & Session-Isolated Serverless Alerts** ([`live_sync.py`](backend/src/fog_core/live_sync.py), [`template.yaml`](infrastructure/template.yaml))
   - Normalizes RapidAPI IRCTC / RailRadar / ConfirmTkt / custom JSON payloads with SSRF validation.
   - Isolates trips and SNS email subscriptions per browser session (`GSI2` + SNS `FilterPolicy`), protects SMS budgets, and serves the React SPA over HTTPS directly on API Gateway.

## Local Setup & Tests

```powershell
# 1. Run backend unit & handler tests (zero external deps required)
python -m unittest discover -s "backend\tests" -v

# 2. Run local API (real Lambda handlers + in-memory AWS simulation on port 8787)
python scripts/local_api.py

# 3. Run frontend locally (auto-connects to http://127.0.0.1:8787 on localhost)
cd frontend
npm install
npm run dev
```

*(Optional)* Build the full 8,990-station / 5,208-train SQLite catalog from DataMeet JSONs in `data/rail_raw/`:
```powershell
python scripts/build_rail_catalog.py
```

## Deploy to AWS (`ap-south-1`)

```powershell
aws s3 mb s3://<your-artifact-bucket> --region ap-south-1
aws s3 cp data/rail_compiled/rail_catalog.db.gz s3://<your-artifact-bucket>/catalog/rail_catalog.db.gz
aws cloudformation package --template-file infrastructure/template.yaml --s3-bucket <your-artifact-bucket> --output-template-file infrastructure/packaged.yaml
aws cloudformation deploy --template-file infrastructure/packaged.yaml --stack-name fog-mode-stack --capabilities CAPABILITY_IAM --parameter-overrides CatalogBucket=<your-artifact-bucket>
```

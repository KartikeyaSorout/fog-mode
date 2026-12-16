# Fog Mode — Winter Rail & Bus Connection Rescue

Serverless, event-driven connection rescue app for winter rail and overnight bus travelers across India, built on **Amazon EventBridge**, **AWS Lambda (Python 3.13 ARM64)**, **Amazon DynamoDB (Streams + GSI1 + TTL)**, **Amazon SNS**, **API Gateway HTTP API**, and **React + Vite + Tailwind CSS** (S3 static hosting).

## Key Capabilities

1. **Wall-Clock Dead-Reckoning + Corridor Probe Radar** ([`engine.py`](backend/src/fog_core/engine.py))
   - Computes minimum implied delay from wall-clock time (`max(reported_delay, now - next_station_sched)`) when train feeds freeze in rural fog belts.
   - Layers upstream probe-train delays (`CORRIDOR#<segment>`) into an asymmetric `[P10, P50, P90]` arrival window.
2. **Full Indian Railways Catalog (`8,990` Stations • `5,208` Trains • `417,080` Stops)** ([`catalog.py`](backend/src/fog_core/catalog.py), [`build_rail_catalog.py`](scripts/build_rail_catalog.py))
   - Search any Indian train by number or name, inspect its ordered stops, find real connecting trains, and calculate dynamic day/night cab & Metro transfer windows across stations and major ISBTs/bus hubs.
3. **Pluggable Real-Time Sync** ([`live_sync.py`](backend/src/fog_core/live_sync.py))
   - Runs in schedule-anchored clock mode out of the box and supports connecting an external live NTES/RapidAPI/RailRadar feed via `GET/POST /live-sync/config`.
4. **Cutoff-Aware Expected-Regret Decision Engine**
   - Separates physical feasibility (`SAFE`, `TIGHT`, `AT_RISK_UNCERTAIN`, `BROKEN`) from financial action (`WAIT`, `WATCH_CLOSELY`, `ACT_BEFORE_CUTOFF`, `ACT_SCARCITY`, `RECOVER_NOW`, `PREBOARD_TDR_RESCUE`).
   - Accounts for two-sided Leg 2 fog delays, IRCTC Linked PNR protection, `>3h` pre-boarding TDR, sunk-cost holds, hysteresis, and aggregate post-P90 backup seat burn rates.
5. **Offline-Resilient Alerts & Serverless AWS Architecture** ([`template.yaml`](infrastructure/template.yaml))
   - Canonical `TRAIN#` deduplication (`GSI1` fan-out via filtered DynamoDB Streams), one-shot `EventBridge Scheduler` `at()` cutoff reminders, and `<320`-char 2G-resilient SMS + Email alerts via Amazon SNS.

## Local Setup & Tests

```powershell
# Run backend unit tests
python -m unittest discover -s "backend\tests" -v

# Build Indian Railways SQLite catalog from DataMeet JSONs (optional)
# Download stations.json, trains.json, schedules.json into data/rail_raw/
python scripts/build_rail_catalog.py

# Run frontend locally
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

## Deploy to AWS (`ap-south-1`)

```powershell
aws s3 mb s3://<your-artifact-bucket> --region ap-south-1
aws s3 cp data/rail_compiled/rail_catalog.db.gz s3://<your-artifact-bucket>/catalog/rail_catalog.db.gz
aws cloudformation package --template-file infrastructure/template.yaml --s3-bucket <your-artifact-bucket> --output-template-file infrastructure/packaged.yaml
aws cloudformation deploy --template-file infrastructure/packaged.yaml --stack-name fog-mode-stack --capabilities CAPABILITY_IAM --parameter-overrides CatalogBucket=<your-artifact-bucket>
```

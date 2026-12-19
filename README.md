<div align="center">

# PayPilot

**AI-Powered Payment Failure Diagnostics & Financial Ops Copilot**

*Deterministic Pandas analytics isolated from single-call LLM synthesis — live SSE streaming, 3-tier speed-first failover, and zero arithmetic hallucinations.*

[![Live Demo](https://img.shields.io/badge/Live_Demo-Render-10b981?style=for-the-badge&logo=render&logoColor=white)](https://paypilot-frontend-cptp.onrender.com)
[![Backend Health](https://img.shields.io/badge/API_Health-FastAPI-059669?style=for-the-badge&logo=fastapi&logoColor=white)](https://paypilot-pjye.onrender.com/health)
[![Python](https://img.shields.io/badge/Python-3.13-3b82f6?style=for-the-badge&logo=python&logoColor=white)](requirements.txt)
[![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-6366f1?style=for-the-badge)](backend/graph/workflow.py)
[![React + Vite](https://img.shields.io/badge/Frontend-React_18_%C2%B7_Vite-38bdf8?style=for-the-badge&logo=react&logoColor=white)](frontend/package.json)
[![Tests](https://img.shields.io/badge/Tests-382_Pytest_%2B_28_Vitest-22c55e?style=for-the-badge)](.github/workflows/ci.yml)

[Live Demo](#live-demo--30-second-walkthrough) · [Verified Metrics](#verified-metrics-snapshot) · [UI Preview](#ui-preview) · [Architecture](#system-architecture) · [Benchmarks](#verified-benchmarks--latency) · [Failover & Grounding](#llm-failover--grounding-verification) · [Quickstart](#deployment-security--quickstart)

</div>

---

## Live Demo & 30-Second Walkthrough

- **Live Dashboard:** <https://paypilot-frontend-cptp.onrender.com>
- **Backend Health Endpoint:** <https://paypilot-pjye.onrender.com/health>
- **Access Model:** Public 1-click demo with **no login wall** — the frontend automatically bootstraps a scoped analyst HMAC session token (`pps_*`) via `POST /api/v1/auth/session`.
- **Render Cold-Start Handling:** On the Render free tier, the backend service spins down when idle. The first request can take **~20–40s** to wake; `BackendWarmupBanner` polls `/health` with backoff (`2s -> 4s -> 6s -> 8s -> 10s`), surfaces a non-blocking warm-up indicator when `/health` exceeds `1.5s`, and auto-dismisses once `200 OK` arrives.

**Recruiter 30-Second Walkthrough:**
1. **Verify Zero-Mock Live Data:** Open **Overview**, **Analytics**, and **Transactions** — every KPI, chart, and paginated table row is computed live from the `15,000`-row `data/processed/merchant_transactions.csv` dataset (`mockData.ts` completely removed).
2. **Run a Streaming Investigation:** Open **Intelligence** and click any 1-click preset (e.g., *"Analyze top payment failure root causes and quantify revenue at risk."*). Watch the horizontal **Pipeline Stepper** (`Supervisor -> 4 Pandas Specialists -> Aggregator -> Recovery Synthesis`) update alongside live Server-Sent Events (`POST /api/v1/analyze/stream`) token streaming.
3. **Inspect Reliability & Grounding Telemetry:** Review the **Provider Reliability** badge (`Primary` / `Failover Active`, `provider_used`, `llm_latency_ms`) and the deterministic **Numbers Verified** pill verifying every `₹`/`INR`/`Rs.` and `%` metric against specialist Pandas outputs.

---

## Verified Metrics Snapshot

| Metric | Verified Result | Source / Scope |
| :--- | :--- | :--- |
| **End-to-End AI Investigation** | **~2.58s** live SSE stream (`2,586 ms` measured) | `POST /api/v1/analyze/stream` (down from `~60s` multi-LLM baseline) |
| **Time to First Event / Token** | **2.14 ms** TTFE · **1.04s** TTFT | SSE `step` events streamed immediately while Groq warms first token |
| **4 Pandas Specialist Agents** | **42.9 ms** total (0 LLM calls) | `revenue_agent`, `payment_agent`, `checkout_agent`, `customer_agent` |
| **Warm CSV API Latency** | **1.29 ms** handler (`2.67 ms` HTTP) | `GET /api/v1/transactions` via `_TXN_RECORDS_CACHE`; `~1.2 ms` overview/breakdown |
| **Numeric Grounding Gate** | **21 / 21** verified claims (`numbers_verified=true`) | Deterministic check via `verify_grounded_numbers()` |
| **Automated Test Suite** | **382** Backend `pytest` + **28** Frontend `Vitest` | `tsc --noEmit` 0 errors · `vite build` `1.47s` (0 `>500 kB` chunk warnings) |

---

## UI Preview

| Live Operations Dashboard (`Overview` — 15k-Row CSV KPIs) | AI Intelligence Brief (`Intelligence` — Live SSE, Pipeline Stepper & Grounding Pill) |
| :---: | :---: |
| ![PayPilot Overview Dashboard](docs/screenshots/paypilot-overview.png) | ![PayPilot Intelligence Brief](docs/screenshots/paypilot-brief.png) |

---

## Table of Contents

- [Live Demo & 30-Second Walkthrough](#live-demo--30-second-walkthrough)
- [Verified Metrics Snapshot](#verified-metrics-snapshot)
- [UI Preview](#ui-preview)
- [System Architecture](#system-architecture)
- [Verified Benchmarks & Latency](#verified-benchmarks--latency)
- [LLM Failover & Grounding Verification](#llm-failover--grounding-verification)
- [Deployment, Security & Quickstart](#deployment-security--quickstart)
- [Reference & Deep-Dive Details](#reference--deep-dive-details)

---

## System Architecture

<div align="center">
  <img src="docs/architecture.svg" alt="PayPilot Multi-Agent Architecture & Grounding Pipeline" width="100%" />
</div>

### Why Pandas Does the Math and the LLM Only Synthesizes

Earlier multi-agent prototypes routed every stage through LLMs (`Supervisor -> Specialists -> Aggregator -> Recovery`), inflating wall-clock latency to ~55–65 seconds and risking fabricated rupee totals or decline percentages.

PayPilot enforces a strict boundary inside `backend/graph/workflow.py`:
1. **Heuristic-First Router (`backend/agents/supervisor.py`):** Matches domain payment/revenue queries deterministically in `<1 ms`, invoking an LLM router only when query intent is genuinely ambiguous.
2. **Deterministic Pandas Specialists (`backend/agents/*_agent.py` + `backend/tools/analytics.py`):** All revenue-at-risk totals, gateway decline comparisons, checkout funnel drop-offs, and customer cohort splits are computed over a memory-cached `15,000`-row DataFrame in `~42.9 ms` — zero LLM calls.
3. **Zero-LLM Aggregator & Scoring (`backend/agents/aggregator.py` + `recovery_agent.py`):** Specialist KPIs are merged deterministically and ranked via a deterministic `P1–P4` scoring formula (`0–100`) before prompting.
4. **Single-Call Grounded Synthesis + Verification:** One bounded synthesis call (`max_tokens=900`, `temperature=0.1`) streams tokens over SSE (`X-Accel-Buffering: no`), then passes through `verify_grounded_numbers()` to audit every emitted currency figure and percentage.

---

## Verified Benchmarks & Latency

| Component / Surface | Before | After (Verified `2fcb394`) | Primary Driver |
| :--- | :--- | :--- | :--- |
| **E2E AI Investigation** | `~55–65s` blocking (3 LLM calls) | **`~2.58s` live SSE stream** | Heuristic routing + zero-LLM aggregation + Groq primary |
| **Warm `GET /api/v1/transactions`** | `~95–132 ms` per request | **`1.29 ms` handler (`2.67 ms` HTTP)** | `_TXN_RECORDS_CACHE` keyed cleanly on shared `df` |
| **Filtered `GET /transactions`** | Re-parsed DataFrame slice | **`2.5 ms` HTTP** | Pre-formatted cached entries + server pagination |
| **Operational Frontend Tabs** | Static `mockData.ts` | **100% Live 15k-row CSV APIs** | `Overview`, `Analytics`, `Transactions` backed by `/api/v1/*` |
| **Frontend Production Build** | `>500 kB` Vite chunk warning | **`1.47s` build · 0 warnings** | Explicit `manualChunks` (`charts-vendor`, `react-vendor`, `icons-vendor`) |
| **Numeric Hallucination Check** | Unchecked LLM prose | **`21 / 21` `Numbers Verified`** | Deterministic regex + tolerance audit against specialist outputs |
| **Automated CI Verification** | Python-only CI | **6 CI Jobs (`382` pytest + `28` Vitest)** | Added dedicated Node 20 `frontend` typecheck/build/test job |

> **Engineering Takeaway:** Offloading classification, aggregation, and arithmetic to cached Pandas primitives reduced end-to-end investigation latency by >20× (`~60s -> ~2.58s`) while turning LLM reliability into a single bounded synthesis step backed by deterministic number verification.

---

## LLM Failover & Grounding Verification

### Speed-First 3-Tier Failover Chain

Configured via `LLM_PROVIDER_ORDER` (default: `groq,gemini-flash,nvidia-nemotron`) in `backend/config.py` and executed inside `backend/agents/llm_factory.py`:

| Priority Tier | Provider Key | Default Model | Env Key / Base URL | Latency Tuning |
| :--- | :--- | :--- | :--- | :--- |
| **Tier 1 (Primary)** | `groq` | `openai/gpt-oss-120b` | `GROQ_API_KEY` · `GROQ_BASE_URL` | `reasoning_effort="low"` |
| **Tier 2 (Secondary)** | `gemini-flash` | `gemini-2.5-flash` | `GEMINI_API_KEY` · `GEMINI_BASE_URL` | `reasoning_effort="none"` |
| **Tier 3 (Tertiary)** | `nvidia-nemotron` | `nvidia/nemotron-3.5-lightning-30b-a3b` | `NVIDIA_API_KEY` · `NVIDIA_BASE_URL` | `chat_template_kwargs={"enable_thinking": False}` |

- **Timeout & Retry Budget:** `LLM_REQUEST_TIMEOUT=60.0s` per call with `LLM_MAX_RETRIES=1` and jittered exponential backoff (`0.5s` base, `4.0s` max, `±20%` jitter via `execute_with_retry`) exclusively on transient faults (`Timeout`, `ConnectionError`, `RateLimitError`, HTTP `429` / `5xx`). Validation/business errors never retry.
- **Circuit Breaker & Safe Degradation:** Unset provider keys are skipped cleanly at runtime (no import-time crash). `nvidia_circuit_breaker` opens after `3` consecutive failures (`30.0s` cooldown). If all configured tiers fail, `AllLLMProvidersFailedError` returns HTTP `503` with `Retry-After: 15` (or SSE `event: error`); if zero provider keys exist, deterministic fallback synthesis runs cleanly.
- **Concurrency-Safe Telemetry:** `contextvars.ContextVar` tracks `provider_used`, `fallback_triggered`, and `llm_latency_ms` per request without cross-session bleed.

### Deterministic Post-Generation Number Verification (`verify_grounded_numbers`)

After `recovery_agent.py` emits the executive brief, `verify_grounded_numbers(final_answer, evidence_payload)`:
1. Extracts currency literals (`₹...`, `INR ...`, `Rs. ...`) and percentage values (`...%`), intentionally ignoring priority tier labels (`P1`–`P4`).
2. Compares each extracted figure against the deterministic specialist/analytics numeric truth set within rounding tolerance (`±0.5%` relative for currency, `±0.5` percentage points).
3. Populates `numbers_verified`, `verified_metric_count`, and `unverified_claims` on `AnalyzeResponse` and surfaces a green **`Numbers Verified (N metrics)`** badge (or amber warning pill if any claim falls outside deterministic tolerance).

> *Related engineering write-up:* [**"The Retry That Wasn't the Fix"**](https://dev.to/amankumar1905/the-retry-that-wasnt-the-fix-343o) by `amankumar1905` on DEV Community.

---

## Deployment, Security & Quickstart

### Production Deployment Topology (Render Blueprint — `render.yaml`)

- **Frontend (`paypilot-frontend`):** Render Static Site (`frontend/dist`, built with `npm ci && npm run build`) pointing `VITE_API_BASE_URL` to the backend web service.
- **Backend (`paypilot-api`):** Render Web Service (`uvicorn backend.api.main:app --host 0.0.0.0 --port $PORT`, Python `3.13`), configured with:
  - `healthCheckPath: /health`
  - `REQUIRE_AUTH=true` & `CORS_ALLOWED_ORIGINS=https://paypilot-frontend-cptp.onrender.com`
  - Runtime secrets (`sync: false`): `GROQ_API_KEY`, `GEMINI_API_KEY`, `NVIDIA_API_KEY`, `PAYPILOT_API_KEY`, `PAYPILOT_ADMIN_KEY`
- **Local / Self-Hosted Production-Like Stacks:** `Dockerfile`, `docker-compose.yml` (FastAPI + PostgreSQL 16 + Redis 7), and `k8s/` manifests (HPA, PDB, migration job) are included and validated in CI (`stage_4_docker_gate` + Kubernetes tests). Note: PostgreSQL/Redis Compose and `k8s/` simulate HA topologies locally rather than running on the free-tier Render deployment.

### Security & Proxy Guardrails

- **Analyst vs. Admin Session Isolation:** `POST /api/v1/auth/session` mints `pps_*` HMAC analyst tokens (or returns `{ token: null, role: "analyst", auth_required: false }` in unconfigured local dev when `REQUIRE_AUTH=false`). Frontend admin routes (`/admin/slo`, `/admin/audit`, `/admin/config`) are gated behind `role === 'admin'`, eliminating console `403` errors during public analyst demos.
- **Rate Limits & Stream Resilience:** Dedicated `job_poll` bucket (`120/60s`) paired with adaptive frontend polling (`1s × 3 -> 2.5s`) and `429 Retry-After` backoff; SSE requests include `Cache-Control: no-cache` and `X-Accel-Buffering: no`, automatically falling back to `POST /api/v1/jobs` polling if a reverse proxy interrupts the stream.
- **Secret Hygiene:** Structured log redaction guards API keys across error traces; `stage_1_secret_audit` runs on every push/PR in GitHub Actions.

### Honest Limitations & Roadmap

- **Cold Starts on Free Tier:** Render free-tier instances sleep after inactivity (~20–40s first request wake-up).
- **Synthetic Default Dataset:** Out-of-the-box analytics operate over the deterministic `15,000`-row `merchant_transactions.csv` dataset (`DATA_BACKEND=csv`) unless pointed to SQLite/Postgres via `DATABASE_URL`.
- **Single-Host Memory Stores by Default:** Rate-limit/job stores default to in-memory (`REDIS_URL` / `JOB_STORE_BACKEND=redis` available for multi-worker deployments).

### Quickstart (Local Clone & Run)

```bash
git clone https://github.com/aman-kumar1905/paypilot.git && cd paypilot
cp .env.example .env
# Add at least one key in .env (recommended: GROQ_API_KEY, GEMINI_API_KEY, NVIDIA_API_KEY)
```

Expand **Native Local Setup, Docker & Verification Commands** below for step-by-step backend/frontend commands.

---

## Reference & Deep-Dive Details

<details>
<summary><strong>1. Complete API Endpoints (17 FastAPI Routes)</strong></summary>

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/health` | Lightweight health + active default LLM provider check (`200 OK`) |
| `GET` | `/ready` | Readiness check verifying dataset/backend initialization |
| `POST` | `/api/v1/auth/session` | Issues `pps_*` HMAC analyst token (zero-login demo bootstrap) |
| `GET` | `/api/v1/analytics/overview` | Live 15k-row KPI summary & top metrics |
| `GET` | `/api/v1/analytics/breakdown` | Method, gateway, hourly/daily trends & failure breakdowns |
| `GET` | `/api/v1/transactions` | Cached, paginated, filterable live transaction explorer |
| `POST` | `/api/v1/analyze` | Synchronous multi-agent diagnosis returning `AnalyzeResponse` |
| `POST` | `/api/v1/analyze/stream` | Live SSE pipeline progress + token streaming (`text/event-stream`) |
| `POST` | `/api/v1/jobs` | Enqueues async background analysis job |
| `GET` | `/api/v1/jobs/{job_id}` | Polls async job status & completion payload (`120/60s` bucket) |
| `GET` | `/api/v1/jobs` | Lists recent jobs |
| `POST` | `/api/v1/recommendations/deploy` | Executes idempotent deployment/mitigation recommendation action |
| `GET` | `/metrics` | Prometheus-compatible operational metrics |
| `GET` | `/admin/audit` | Admin-only structured security/audit event log |
| `GET` | `/admin/traces/{trace_id}` | Admin-only distributed request trace details |
| `GET` | `/admin/slo` | Admin-only live SLO compliance & latency percentiles |
| `GET` | `/admin/config` | Admin-only redacted runtime configuration view |

</details>

<details>
<summary><strong>2. Project Structure</strong></summary>

```text
paypilot/
├── .github/workflows/ci.yml      # 6 CI jobs: security, pytest, 32-case eval, docker, release gate, frontend
├── backend/
│   ├── agents/                   # supervisor.py, 4 deterministic CSV agents, aggregator.py, recovery_agent.py, llm_factory.py
│   ├── api/                      # FastAPI entrypoint (main.py), routes.py (SSE + REST), schemas.py
│   ├── graph/                    # LangGraph StateGraph (workflow.py, state.py, run.py)
│   ├── jobs/                     # Async job runner, models, store, tasks
│   ├── observability/            # Audit log, metrics, SLO tracking, tracing
│   ├── security/                 # HMAC session auth, idempotency, rate limiter, tenant quotas, middleware
│   ├── storage/                  # SQLite/Postgres repository, versioned migrations, backup/restore
│   ├── tools/                    # Cached Pandas analytics engine (analytics.py) + tool registry
│   └── utils/                    # Retry/circuit-breaker resilience + secret redaction
├── data/
│   ├── generator.py              # Reproducible synthetic transaction dataset generator
│   └── processed/merchant_transactions.csv  # 15,000 synthetic payment records
├── docs/
│   ├── architecture.svg          # Vector system architecture diagram
│   └── phase*.md / *_runbook.md  # Engineering phase specs & DR/K8s/release runbooks
├── evaluation/                   # 32-case offline eval suite, performance & resilience benchmarks
├── frontend/
│   └── src/
│       ├── api/client.ts         # Session auth caching, SSE stream parser, 429 retry polling
│       ├── components/           # AppShell, BackendWarmupBanner, common UI primitives
│       ├── context/              # AuthContext (analyst default), CurrencyContext, SLOContext
│       ├── pages/                # Overview, Analytics, Transactions, Intelligence, AuditSecurity, Settings
│       └── tests/                # 28 Vitest unit tests
├── k8s/                          # Kubernetes deployments, HPA, PDB, Postgres StatefulSet, Redis manifests
├── tests/                        # 382 pytest unit & integration tests
├── Dockerfile                    # Multi-stage production container build
├── docker-compose.yml            # Local multi-container stack (API + Postgres 16 + Redis 7)
├── pyproject.toml                # Pyright config
├── render.yaml                   # Render Static Site + Web Service Infrastructure-as-Code
└── requirements.txt              # Python runtime dependencies
```

</details>

<details>
<summary><strong>3. Native Local Setup, Docker & Verification Commands</strong></summary>

**Python Backend:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.api.main:app --reload --port 8000
```

**React + Vite Frontend:**
```bash
cd frontend
npm ci
VITE_API_BASE_URL=http://localhost:8000 npm run dev
```

**Docker Compose Stack (API + PostgreSQL 16 + Redis 7):**
```bash
docker compose up --build
```

**Verification & CI Suite:**
```bash
# Backend unit & integration tests (382 passing)
python -m pytest -q

# Frontend typecheck, production bundle & Vitest unit suite (28 passing)
cd frontend && npx tsc --noEmit && npm run build && npm test
```

</details>

<details>
<summary><strong>4. Dataset & Sample CSV Schema (15,000 Rows)</strong></summary>

Path: `data/processed/merchant_transactions.csv` (`15,001` lines including header; `15,000` records).

**Columns (13):**
`transaction_id`, `timestamp`, `merchant_id`, `customer_id`, `amount`, `payment_method`, `payment_status`, `failure_reason`, `device_type`, `customer_type`, `product_category`, `refund_status`, `checkout_step_reached`

**Sample Row:**
```csv
transaction_id,timestamp,merchant_id,customer_id,amount,payment_method,payment_status,failure_reason,device_type,customer_type,product_category,refund_status,checkout_step_reached
TXN_100001,2025-11-20 00:01:42,mer_paypilot_01,CUST_00869,7182.06,UPI,SUCCESS,None,Desktop,NEW,Electronics,NO_REFUND,PAYMENT_COMPLETED
```

</details>

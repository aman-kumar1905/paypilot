# PayPilot — Autonomous Enterprise Revenue Recovery Engine

[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![LangGraph](https://img.shields.io/badge/LangGraph-Multi--Agent_Workflow-blue?style=flat-square)](https://langchain-ai.github.io/langgraph/)
[![3-Tier Failover](https://img.shields.io/badge/LLM_Failover-Groq_→_Gemini_→_Nemotron-76B900?style=flat-square)](https://console.groq.com)
[![React 18](https://img.shields.io/badge/React-18.3-61DAFB?style=flat-square&logo=react&logoColor=black)](https://react.dev)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178C6?style=flat-square&logo=typescript&logoColor=white)](https://www.typescriptlang.org)
[![Pytest](https://img.shields.io/badge/Pytest-382_Passed-brightgreen?style=flat-square&logo=pytest&logoColor=white)](https://pytest.org)
[![Vitest](https://img.shields.io/badge/Vitest-28_Passed-6E9F18?style=flat-square&logo=vitest&logoColor=white)](https://vitest.dev)
[![Render Live](https://img.shields.io/badge/Render-Live_Production-46E3B7?style=flat-square&logo=render&logoColor=white)](https://paypilot-frontend-cptp.onrender.com)

**PayPilot** is an AI-native financial intelligence and revenue recovery platform built with **FastAPI**, **LangGraph**, **Pandas**, and **React 18 + TypeScript**. It diagnoses e-commerce and fintech revenue leakages across payment gateways, checkout funnels, customer cohorts, and category refund anomalies from live transactional data, then streams mathematically grounded, INR-quantified recovery briefs (`P1–P4`) with deterministic verification.

---

## Live Demo & Production Links

| Component | Platform | URL | Notes |
| :--- | :--- | :--- | :--- |
| **Live App** | Render Static Site | [https://paypilot-frontend-cptp.onrender.com](https://paypilot-frontend-cptp.onrender.com) | Direct-access demo UI with automatic cold-start warmup banner |
| **Backend Health API** | Render Web Service | [https://paypilot-pjye.onrender.com/health](https://paypilot-pjye.onrender.com/health) | Live JSON probe (`groq` primary); Render free-tier cold start takes **~30–50s** on first hit after inactivity |
| **System Readiness API** | Render Web Service | [https://paypilot-pjye.onrender.com/ready](https://paypilot-pjye.onrender.com/ready) | Confirms dataset, analytics cache, LLM tiers, and job runner state |

> **Scope & Accuracy Note:** PayPilot detects revenue-at-risk, computes deterministic financial attribution over the synthetic 15,000-row benchmark dataset (`data/processed/merchant_transactions.csv`), and ranks `P1–P4` recovery recommendations. All estimated recoverable revenue figures are **model projections based on historical transaction patterns, not confirmed or actual recovered revenue**.

---

## Core Engineering Highlights

- **Zero-Mock Live Data Across Every Route:** `OverviewPage`, `TransactionsPage`, and `AnalyticsPage` run end-to-end on live 15,000-row `merchant_transactions.csv` endpoints (`/api/v1/analytics/overview`, `/api/v1/transactions`, `/api/v1/analytics/breakdown`) with strict cross-page parity (`mockData.ts` completely removed).
- **Real-Time AI Copilot (`Intelligence` Tab):**
  - Live **Server-Sent Events (SSE)** token streaming via `POST /api/v1/analyze/stream` (`X-Accel-Buffering: no`) with seamless fallback to `POST /api/v1/jobs` + adaptive polling (`1000ms` × 3 → `2500ms`, `429 Retry-After` backoff).
  - Horizontal **Agent Pipeline Stepper** (`Supervisor → 4 Pandas Specialists → Aggregator → Recovery Synthesis`) with live per-stage millisecond timings.
  - **Reliability Badge** (`Primary` vs `Failover Active` + active provider + `llm_latency_ms`) and deterministic **Numbers Verified** grounding gate (`verify_grounded_numbers`) checking currency (`INR`/`₹`/`Rs.`) and percentage claims against specialist outputs.
- **3-Tier Speed-First LLM Failover:** Configurable via `LLM_PROVIDER_ORDER` defaulting to **`groq` (`openai/gpt-oss-120b`) → `gemini-flash` (`gemini-2.5-flash`) → `nvidia-nemotron` (`nvidia/nemotron-3.5-lightning-30b-a3b`)**, backed by concurrency-safe `ContextVar` telemetry, NVIDIA circuit breaker protection, secret redaction, and clean HTTP `503` handling if all configured tiers fail.
- **Performance & Bundle Polish:**
  - Heuristic-first `<1 ms` domain routing in `supervisor.py` (with LLM fallback for ambiguous queries) and zero-LLM deterministic evidence merging in `aggregator.py`, reducing per-request LLM inference from 3 sequential calls down to 1 capped synthesis call (`max_tokens=900`, `temperature=0.1`).
  - `_TXN_RECORDS_CACHE` DataFrame keying (`(id(df), len(df))`) cutting warm transaction ledger queries to `<3 ms`.
  - Vite vendor & chart code-splitting (`charts-vendor`, `react-vendor`, `icons-vendor`, `index`) eliminating all `>500 kB` production bundle warnings.

---

## Verified Benchmarks & Testing

| Metric / Check | Before Optimization | Verified Current Result | Measurement Scope |
| :--- | :--- | :--- | :--- |
| **End-to-End AI Investigation Latency** | `~55–65s` (3 sequential LLM calls) | **`~2.58s`** live SSE stream (`TTFE 2.14 ms` · `TTFT 1.04s`) | Preset #1 on `POST /api/v1/analyze/stream` (`groq` / `openai/gpt-oss-120b`, `21/21` grounded metrics verified) |
| **4 Pandas Specialist Agents** | `~292 ms` | **`~42.9 ms`** total | Live stream execution (`revenue`, `payment`, `checkout`, `customer`) |
| **Warm `GET /api/v1/transactions`** | `~95–132 ms` | **`1.29 ms`** handler (**`2.67 ms`** HTTP; **`2.5 ms`** filtered HTTP) | Local cached DataFrame benchmark over 15,000 CSV rows |
| **Overview & Breakdown Analytics** | `—` | **`1.26 ms`** warm (`/overview`) · **`1.19 ms`** warm (`/breakdown`) | Local live probe with strict cross-endpoint parity verified |
| **Backend Automated Tests (`pytest`)** | `349 passed` | **`382 passed`** in `23.41s` | Full suite covering security, 3-tier failover, SSE streaming, grounding verifier, pagination, quotas |
| **Frontend Checks (`tsc` + `vite` + `vitest`)** | `17 passed` | **`28 passed`** (`8` gated live tests skipped) · `tsc --noEmit` `0` errors · `vite build` **`1.47s`** | Split bundles: `charts-vendor` (`393.13 kB`), `react-vendor` (`143.06 kB`), `index` (`136.40 kB`), `icons-vendor` (`19.45 kB`) |

---

## Screenshots

> Add live UI captures below once ready (e.g., under `docs/screenshots/`):

| View | Capture |
| :--- | :--- |
| **Financial Overview** | _Drop Overview screenshot here_ |
| **Transactions Ledger (15k CSV)** | _Drop Transactions screenshot here_ |
| **Diagnostic Analytics Hub** | _Drop Analytics screenshot here_ |
| **AI Intelligence Center (Live SSE & Grounding Badge)** | _Drop Intelligence screenshot here_ |

---

## System Architecture

```text
                                  +-------------------------+
                                  |     Merchant / User     |
                                  |       (React UI)        |
                                  +------------+------------+
                                               |
                         POST /api/v1/analyze/stream  (fallback: POST /api/v1/jobs)
                                               v
                                  +-------------------------+
                                  |     FastAPI Backend     |
                                  |  Session Auth / Quotas  |
                                  +------------+------------+
                                               |
                                               v
+---------------------------------------------------------------------------------------------------+
|                                   LangGraph Multi-Agent Pipeline                                  |
|                                                                                                   |
|  [ START ] --> [ Supervisor Router ]  (Heuristic-first <1ms; LLM fallback on ambiguous queries)   |
|                        |                                                                          |
|                        v                                                                          |
|      +-----------------+-----------------+-----------------+-----------------+                    |
|      | Revenue Agent   | Payment Agent   | Checkout Agent  | Customer Agent  |                    |
|      | (Pandas / CSV)  | (Pandas / CSV)  | (Pandas / CSV)  | (Pandas / CSV)  |                    |
|      +-----------------+-----------------+-----------------+-----------------+                    |
|                        |                                                                          |
|                        v                                                                          |
|            [ Deterministic Evidence Aggregator ]  (Zero-LLM consolidation, <1ms)                  |
|                        |                                                                          |
|                        v                                                                          |
|            [ Recovery Engine & Grounding Gate ]                                                   |
|              1. Deterministic P1-P4 Scoring (0-100)                                               |
|              2. 3-Tier Streaming Synthesis (Groq -> Gemini Flash -> NVIDIA Nemotron)              |
|              3. Post-Generation Verifier (verify_grounded_numbers -> Numbers Verified)            |
|                        |                                                                          |
|                        v                                                                          |
|                    [ END / SSE Complete Payload ]                                                 |
+---------------------------------------------------------------------------------------------------+
```

### Priority Scoring Formula (`backend/agents/recovery_agent.py`)

Candidate actions are scored deterministically out of `100.0` before LLM synthesis:

$$\text{Priority Score} = \left(\frac{\text{Estimated Impact}}{\text{Max Impact}} \times 40\right) + (\text{Confidence} \times 25) + (\text{Urgency Weight} \times 20) + (\text{Effort Weight} \times 15)$$

| Component | Weight | Details |
| :--- | :--- | :--- |
| **Normalized Impact** | `40.0 pts` | Relative recoverable revenue opportunity in INR |
| **Statistical Confidence** | `25.0 pts` | Data reliability score ($0.0 \le C \le 1.0$) |
| **Operational Urgency** | `20.0 pts` | `High` (`1.0`), `Medium` (`0.6`), `Low` (`0.3`) |
| **Implementation Effort** | `15.0 pts` | `Low` / Quick-Win (`1.0`), `Medium` (`0.667`), `High` (`0.333`) |

---

## Key API Endpoints

| Method & Path | Role | Description |
| :--- | :--- | :--- |
| `GET /health` | Public | Returns active top LLM tier (`provider`, `model`, `is_live_llm`) for cold-start detection |
| `GET /ready` | Public | Verifies dataset load, analytics engine, LLM tiers, and background job worker readiness |
| `POST /api/v1/auth/session` | Public (`Origin` checked) | Issues HMAC `pps_*` analyst session token (or returns `{ auth_required: false }` in local unauthenticated dev) |
| `GET /api/v1/analytics/overview` | Analyst | Cached headline KPIs, monthly trajectory, payment method health, and recent CSV rows |
| `GET /api/v1/transactions` | Analyst | Cached paginated (`1–100`/page), filterable (`status`, `payment_method`/`gateway`, `device_type`, `search`) CSV ledger |
| `GET /api/v1/analytics/breakdown` | Analyst | Cached funnel progression, mobile vs. desktop gap, payment rail comparison, top failures, category refunds, daily trend |
| `POST /api/v1/analyze/stream` | Analyst | Live SSE stream (`step`, `token`, `complete`, `error`) with per-stage timings and verified `AnalyzeResponse` |
| `POST /api/v1/analyze` | Analyst | Synchronous `AnalyzeResponse` with runtime `provider_used`, `fallback_triggered`, `llm_latency_ms`, and `numbers_verified` |
| `POST /api/v1/jobs` & `GET /api/v1/jobs/{job_id}` | Analyst | Asynchronous investigation queue & isolated-bucket (`120/60s`) polling endpoint |
| `GET /admin/slo`, `/admin/audit`, `/admin/config`, `/admin/traces/{trace_id}` | Admin | Enterprise SLO tracking, compliance audit ledger, redacted diagnostics, and trace spans |

---

## Local Development Setup

### Prerequisites
- **Python 3.11+** (Python 3.13 supported)
- **Node.js 18+** and `npm`

### 1. Backend Setup

```bash
git clone https://github.com/aman-kumar1905/paypilot.git
cd paypilot

python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1

pip install -r requirements.txt
pip install -r requirements-dev.txt

cp .env.example .env             # Optional: add GROQ_API_KEY, GEMINI_API_KEY, NVIDIA_API_KEY

uvicorn backend.api.main:app --host 0.0.0.0 --port 8000 --reload
```
Backend API: `http://localhost:8000` (Swagger docs: `http://localhost:8000/docs`).

### 2. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```
Frontend UI: `http://localhost:5173`.

### 3. Run Automated Verification

```bash
# Backend unit & integration tests (382 tests)
pytest -q

# Frontend typecheck, Vitest unit tests, and production bundle build
cd frontend
npx tsc --noEmit
npm test
npm run build
```

---

## Key Environment Variables

Copy `.env.example` to `.env` for local runs (never commit `.env`):

```ini
# Speed-First 3-Tier LLM Failover Order
LLM_PROVIDER=nvidia
LLM_PROVIDER_ORDER=groq,gemini-flash,nvidia-nemotron

# Tier 1: Groq (Fast Primary)
GROQ_API_KEY=
GROQ_MODEL=openai/gpt-oss-120b
GROQ_BASE_URL=https://api.groq.com/openai/v1

# Tier 2: Google Gemini Flash (Secondary)
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash
GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/

# Tier 3: NVIDIA NIM (Tertiary)
NVIDIA_API_KEY=
NVIDIA_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
SUPERVISOR_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
AGGREGATOR_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
RECOVERY_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1

# Origin Allowlist & Auth
CORS_ALLOWED_ORIGINS=http://localhost:5173,http://localhost:3000
REQUIRE_AUTH=false
PAYPILOT_API_KEY=
PAYPILOT_ADMIN_KEY=
```

---

## Repository Directory Structure

```text
paypilot/
├── backend/
│   ├── agents/
│   │   ├── aggregator.py          # Zero-LLM deterministic evidence consolidation
│   │   ├── checkout_agent.py      # Device conversion & funnel analytics specialist
│   │   ├── customer_agent.py      # Cohort & category refund analytics specialist
│   │   ├── llm_factory.py         # 3-tier failover + streaming + ContextVar telemetry
│   │   ├── payment_agent.py       # Payment method & failure taxonomy specialist
│   │   ├── recovery_agent.py      # P1-P4 prioritization + verify_grounded_numbers()
│   │   ├── revenue_agent.py       # Macro revenue health & what-if simulation specialist
│   │   └── supervisor.py          # Heuristic-first (<1ms) + LLM fallback router
│   ├── api/
│   │   ├── main.py                # FastAPI lifecycle, security & CORS setup
│   │   ├── routes.py              # /analyze, /analyze/stream, /transactions, /analytics/*, /jobs
│   │   └── schemas.py             # Pydantic API contracts
│   ├── graph/
│   │   ├── run.py                 # run_pipeline(), stream_pipeline(), build_analysis_payload()
│   │   ├── state.py               # PayPilotState TypedDict
│   │   └── workflow.py            # LangGraph StateGraph definition
│   ├── jobs/                      # Background async worker fleet
│   ├── observability/             # Distributed tracing, SLOs, metrics & audit log
│   ├── security/                  # Origin HMAC session auth, RBAC, rate limits, quotas
│   ├── storage/                   # Cached CSV & SQL transaction repositories
│   ├── tools/                     # Deterministic Pandas analytics & cached transaction query engine
│   └── config.py                  # Validated settings & secret classification
├── data/processed/merchant_transactions.csv
├── frontend/
│   ├── src/
│   │   ├── api/client.ts          # Typed REST + SSE stream client (zero mock fallbacks)
│   │   ├── components/            # Layout, Cold-Start Warmup Banner, common UI primitives
│   │   ├── context/               # AuthContext, CurrencyContext, SLOContext
│   │   ├── pages/                 # Overview, Transactions, Analytics, Intelligence, Audit, Settings
│   │   ├── tests/                 # Vitest suites (AppFlow, IntelligenceUpgrade, Currency, Live)
│   │   └── types/api.ts           # TypeScript contracts aligned with Pydantic schemas
│   └── vite.config.ts             # Manual vendor/chart chunk splitting
├── .github/workflows/ci.yml       # Backend + Frontend CI workflows
├── render.yaml                    # Render IaC Blueprint (web service + static site)
└── tests/                         # Pytest test suite (382 passing tests)
```

---

## License

This project is licensed under the MIT License.

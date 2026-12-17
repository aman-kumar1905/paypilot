<div align="center">

<h1>PayPilot</h1>

<p><strong>AI-powered payment failure diagnostics &amp; financial ops copilot — deterministic Python math, 3-tier LLM failover, and live SSE streaming.</strong></p>

<p>
  <a href="https://paypilot-frontend-cptp.onrender.com"><img src="https://img.shields.io/badge/Live_Demo-Render_Production-006c49?style=for-the-badge&logo=render&logoColor=white" alt="Live Demo" /></a>
  <a href="https://fastapi.tiangolo.com"><img src="https://img.shields.io/badge/Python_3.13-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="Python FastAPI" /></a>
  <a href="https://react.dev"><img src="https://img.shields.io/badge/React_18-TypeScript_%2B_Vite-3178C6?style=for-the-badge&logo=react&logoColor=white" alt="React TypeScript Vite" /></a>
  <a href="#architecture"><img src="https://img.shields.io/badge/LLM_Failover-Groq_·_Gemini_·_NVIDIA-76B900?style=for-the-badge" alt="Groq Gemini NVIDIA" /></a>
  <a href="#benchmarks"><img src="https://img.shields.io/badge/Tests-382_Backend_%2B_28_Frontend-16a34a?style=for-the-badge&logo=pytest&logoColor=white" alt="Tests Passing" /></a>
</p>

<p>
  <a href="#live-demo">Live Demo</a> &nbsp;·&nbsp;
  <a href="#architecture">Architecture</a> &nbsp;·&nbsp;
  <a href="#benchmarks">Benchmarks</a> &nbsp;·&nbsp;
  <a href="#engineering-decisions">Engineering Decisions</a> &nbsp;·&nbsp;
  <a href="#quick-start">Quick Start</a>
</p>

</div>

---

<a name="live-demo"></a>

> [!TIP]
> **Live Production Environment**
> - **Live Dashboard:** [https://paypilot-frontend-cptp.onrender.com](https://paypilot-frontend-cptp.onrender.com) *(direct analyst access — no login wall)*
> - **Backend Health API:** [https://paypilot-pjye.onrender.com/health](https://paypilot-pjye.onrender.com/health)
> - **Cold-Start Note:** Hosted on Render's free tier; initial wake-up after inactivity takes **~30–50s** and is handled automatically by the built-in frontend warmup banner.

---

<a name="architecture"></a>

## System Architecture

PayPilot strictly separates **deterministic financial math** from **natural-language synthesis** inside a LangGraph pipeline:

```mermaid
flowchart LR
    UI["React + Vite Dashboard"] -->|"POST /api/v1/analyze/stream"| API["FastAPI API Layer"]
    API -->|"Auth & Quotas"| ROUTER["Heuristic Query Router (<1ms)"]
    ROUTER -->|"Parallel Dispatch"| CSV["15k-Row CSV Analytics Engine (_TXN_RECORDS_CACHE)"]
    ROUTER -->|"Evidence Bundle"| LLM["3-Tier LLM Failover (Groq openai/gpt-oss-120b -> Gemini Flash -> NVIDIA Nemotron)"]
    CSV -->|"Deterministic Metrics"| LLM
    LLM -->|"Raw Synthesis"| VERIFIER["Deterministic Number Verifier"]
    CSV -->|"Ground Truth Pool"| VERIFIER
    VERIFIER -->|"Verified Brief + Telemetry"| SSE["Live SSE Token Stream + Pipeline Stepper"]
```

---

<a name="benchmarks"></a>

## Before vs. After Engineering Impact

All numbers below come directly from verified local/live benchmarks and automated CI test runs:

| Engineering Area | Baseline | Current Upgraded System | Impact |
| :--- | :--- | :--- | :--- |
| **End-to-End AI Investigation** | `~60s` blocking (3 sequential LLM calls) | **`~2.58s`** live SSE stream (`TTFE 2.14 ms` · `TTFT 1.04s`) | **~23× faster** end-to-end |
| **Warm `GET /api/v1/transactions`** | `~95–132 ms` (rebuilt records on explicit `df`) | **`1.29 ms` handler** (`2.67 ms` HTTP · `2.5 ms` filtered) | **~50× speedup** |
| **Data Layer** | Static mock payloads | **100% Live 15,000-row CSV pipeline** (`/overview`, `/transactions`, `/breakdown`) | Zero `mockData.ts` |
| **Hallucination Control** | Unverified LLM prose | **Deterministic `Numbers Verified` grounding gate** (`verify_grounded_numbers`) | `21/21` metrics verified |
| **Frontend Build** | `>500 kB` chunk warning | **Split vendor chunks** (`charts`, `react`, `icons`, `index`) · **`1.47s` build** | **0 warnings** |
| **Test Suite** | `349` backend tests | **`382` backend `pytest` + `28` frontend `Vitest` passing**, clean `tsc --noEmit` | Full regression gate |

---

<a name="engineering-decisions"></a>

## Core Capabilities & Why This Architecture?

- **Deterministic Python Math Before LLM Synthesis:** Four Pandas specialist nodes (`revenue_agent`, `payment_agent`, `checkout_agent`, `customer_agent`) compute exact totals, failure rates, device gaps, and `P1–P4` priority scores in **`~42.9 ms`**, ensuring the LLM never performs arithmetic and reducing synthesis prompt bloat.
- **Single-Call Inference Optimization (`~60s` → `~2.58s`):** Clear domain queries route via a `<1 ms` heuristic classifier (`supervisor.py`) with LLM fallback reserved only for ambiguous inputs, while `aggregator.py` merges specialist outputs deterministically in `<1 ms` — leaving a single bounded LLM synthesis call (`max_tokens=900`, `temperature=0.1`).
- **3-Tier Speed-First Failover (`groq` → `gemini-flash` → `nvidia-nemotron`):** Configured via `LLM_PROVIDER_ORDER` with per-request `ContextVar` telemetry isolation (`provider_used`, `fallback_triggered`, `llm_latency_ms`), circuit breaking, and automatic failover on `429`s, timeouts, or `5xx` errors without leaking keys.
- **Resilient SSE Streaming + Adaptive Job Fallback:** `POST /api/v1/analyze/stream` flushes live `step` timings and `token` deltas (`X-Accel-Buffering: no`) into the UI Pipeline Stepper; if a proxy interrupts the stream before `complete`, the client transparently falls back to `POST /api/v1/jobs` with adaptive `1000ms → 2500ms` polling and `Retry-After` handling.

---

## Product Preview

> Ready for live dashboard captures (drop screenshots under `docs/screenshots/` and replace the placeholders below).

| Screen | Focus | Preview Slot |
| :--- | :--- | :--- |
| **Overview** | Live 15k-row KPIs, monthly trajectory, payment gateway health, and multi-currency formatting (`INR`, `USD`, `GBP`, `EUR`, `JPY`). | _Overview capture slot (`docs/screenshots/overview.png`)_ |
| **Analytics** | Real CSV funnel progression (`Payment Initiated` → `Attempt Submitted` → `Completed Order`), Mobile vs. Desktop conversion gap, failure taxonomy, and category refunds. | _Analytics capture slot (`docs/screenshots/analytics.png`)_ |
| **Transactions** | Server-paginated (`25`/page), sub-3ms filtered 15,000-row ledger (`SUCCESS`, `FAILED`, `DROPPED`, `REFUNDED`) with slide-over Diagnostic Inspector Drawer. | _Transactions capture slot (`docs/screenshots/transactions.png`)_ |
| **Live SSE Intelligence** | Live Agent Pipeline Stepper, streaming executive brief, Provider Reliability badge (`Primary` / `Failover Active`), and `Numbers Verified` grounding pill. | _Intelligence capture slot (`docs/screenshots/intelligence.png`)_ |

---

<a name="quick-start"></a>

## Technical Reference & Setup

<details>
<summary><strong>1. Local Development Setup (Backend + Frontend + Tests)</strong></summary>

### Prerequisites
- **Python 3.11+** (Python 3.13 supported)
- **Node.js 18+** and `npm`

### Backend Setup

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

Backend API runs at `http://localhost:8000` (Swagger UI: `http://localhost:8000/docs`).

### Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

Frontend UI runs at `http://localhost:5173`.

### Verification Commands

```bash
# Backend unit & integration tests (382 passing)
pytest -q

# Frontend typecheck, Vitest unit tests (28 passing, 8 gated live tests skipped), and build
cd frontend
npx tsc --noEmit
npm test
npm run build
```

</details>

<details>
<summary><strong>2. Environment Variables Configuration</strong></summary>

Copy `.env.example` to `.env` for local runs (never commit `.env`):

```ini
# Speed-First 3-Tier LLM Failover Chain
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

# Origin Allowlist, Dataset & Auth
CORS_ALLOWED_ORIGINS=http://localhost:5173,http://localhost:3000
DATA_PATH=data/processed/merchant_transactions.csv
REQUIRE_AUTH=false
PAYPILOT_API_KEY=
PAYPILOT_ADMIN_KEY=
```

</details>

<details>
<summary><strong>3. API Endpoints Reference</strong></summary>

| Method & Path | Role | Purpose |
| :--- | :--- | :--- |
| `GET /health` | Public | Liveness probe reporting active primary tier (`provider`, `model`, `is_live_llm`) |
| `GET /ready` | Public | Readiness probe verifying CSV dataset, analytics engine, LLM config, and job runner |
| `POST /api/v1/auth/session` | Public (`Origin` checked) | Issues HMAC `pps_*` analyst token (or returns `auth_required: false` in local dev) |
| `GET /api/v1/analytics/overview` | Analyst | Cached KPIs, monthly trajectory, payment method health, and recent CSV rows |
| `GET /api/v1/transactions` | Analyst | Cached paginated (`1–100`), filterable (`status`, `payment_method`/`gateway`, `device_type`, `search`) CSV ledger |
| `GET /api/v1/analytics/breakdown` | Analyst | Cached funnel, mobile/desktop disparity, rail comparison, top failure reasons, category refunds, daily trend |
| `POST /api/v1/analyze/stream` | Analyst | SSE stream (`step`, `token`, `complete`, `error`) with per-stage latency and `numbers_verified` |
| `POST /api/v1/analyze` | Analyst | Synchronous `AnalyzeResponse` with runtime telemetry and `P1–P4` recovery actions |
| `POST /api/v1/jobs` & `GET /api/v1/jobs/{job_id}` | Analyst | Asynchronous background job submission and `120/60s`-bucketed polling |
| `GET /admin/slo`, `/admin/audit`, `/admin/config`, `/admin/traces/{trace_id}` | Admin | Enterprise SLO checks, compliance audit events, redacted diagnostics, and trace spans |

</details>

<details>
<summary><strong>4. Project Structure</strong></summary>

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

</details>

---

## License

This project is licensed under the MIT License.

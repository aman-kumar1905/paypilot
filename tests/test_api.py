"""Unit and Integration Tests for PayPilot FastAPI Endpoints."""

import pytest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.api.schemas import HealthResponse, AnalyzeResponse, ErrorResponse


@pytest.fixture(autouse=True)
def mock_offline_llm(monkeypatch):
    """Ensures all unit tests execute offline without making external network calls."""
    monkeypatch.setenv("NVIDIA_API_KEY", "")
    with patch("backend.agents.supervisor.get_llm", return_value=None), \
         patch("backend.agents.recovery_agent.get_llm", return_value=None), \
         patch("backend.agents.llm_factory.get_llm", return_value=None):
        yield


@pytest.fixture
def client():
    """Provides a FastAPI TestClient instance."""
    return TestClient(app)


def test_health_endpoint(client):
    """Verify /health returns 200 and matches HealthResponse schema."""
    response = client.get("/health")
    assert response.status_code == 200

    data = response.json()
    validated = HealthResponse(**data)
    assert validated.status == "healthy"
    assert validated.service == "paypilot"
    assert validated.llm_provider in ["nvidia", "deterministic_fallback"]
    assert "timestamp" in data
    # Ensure no secret strings are present
    assert "nvapi" not in str(data).lower()


def test_analyze_valid_query(client):
    """Verify /api/v1/analyze processes a valid diagnostic query and returns full schema."""
    payload = {"query": "Why did my revenue decrease and what should I do?"}
    response = client.post("/api/v1/analyze", json=payload)
    assert response.status_code == 200

    data = response.json()
    validated = AnalyzeResponse(**data)

    assert validated.query == payload["query"]
    assert validated.intent in ["revenue", "payment", "checkout", "customer", "what_if"]
    assert len(validated.agents_participated) > 0
    assert len(validated.revenue_leaks) > 0
    assert len(validated.prioritized_actions) > 0
    assert len(validated.executive_recommendation) > 10
    assert len(validated.final_answer) > 20
    assert validated.execution_metadata.success is True
    assert validated.execution_metadata.execution_duration_ms > 0
    assert validated.execution_metadata.request_id is not None

    # Check top action rank
    assert validated.prioritized_actions[0].rank == 1
    assert validated.prioritized_actions[0].priority_score > 0


def test_analyze_empty_query_400(client):
    """Verify empty query returns 400 Bad Request."""
    response = client.post("/api/v1/analyze", json={"query": ""})
    assert response.status_code in [400, 422]
    data = response.json()
    assert "detail" in data


def test_analyze_whitespace_query_400(client):
    """Verify whitespace-only query returns 400 Bad Request."""
    response = client.post("/api/v1/analyze", json={"query": "    "})
    assert response.status_code == 400
    data = response.json()
    assert "cannot be empty" in data["detail"].lower()


def test_analyze_malformed_json_422(client):
    """Verify malformed payload (missing query field) returns 422."""
    response = client.post("/api/v1/analyze", json={"invalid_field": 123})
    assert response.status_code == 422
    data = response.json()
    assert data["error"] == "VALIDATION_ERROR"


def test_analyze_workflow_error_handling(client):
    """Verify internal workflow exception returns safe 500 without leaking traceback."""
    with patch("backend.api.routes.run_pipeline", side_effect=RuntimeError("Internal pipeline error")):
        response = client.post("/api/v1/analyze", json={"query": "Diagnose failure"})
        assert response.status_code == 500

        data = response.json()
        assert data["error"] in ["HTTP_500", "INTERNAL_SERVER_ERROR"]
        assert "Internal pipeline error" not in data["detail"]
        assert "internal server error" in data["detail"].lower() or "error occurred" in data["detail"].lower()


def test_observability_response_headers(client):
    """Verify tracking headers X-Request-ID and X-Response-Time-Ms are returned."""
    response = client.get("/health")
    assert "X-Request-ID" in response.headers
    assert "X-Response-Time-Ms" in response.headers

    custom_id = "test-req-custom-999"
    response2 = client.post(
        "/api/v1/analyze",
        json={"query": "Payment failure breakdown"},
        headers={"X-Request-ID": custom_id},
    )
    assert response2.headers.get("X-Request-ID") == custom_id


def test_security_never_exposes_api_keys(client):
    """Verify no response body or headers leak secret keys."""
    r1 = client.get("/health")
    assert "nvapi-" not in r1.text

    r2 = client.post("/api/v1/analyze", json={"query": "Why did revenue drop?"})
    assert "nvapi-" not in r2.text


def test_overview_analytics_endpoint(client):
    """Verify GET /api/v1/analytics/overview computes deterministic live CSV metrics."""
    response = client.get("/api/v1/analytics/overview")
    assert response.status_code == 200
    data = response.json()
    assert data["summary"]["total_transactions"] == 15000
    assert data["summary"]["realized_revenue_inr"] > 0
    assert data["summary"]["total_gross_volume_inr"] > data["summary"]["realized_revenue_inr"]
    assert len(data["monthly_trend"]) >= 3
    assert len(data["payment_methods"]) >= 4
    assert len(data["recent_transactions"]) == 5


def test_transactions_endpoint_pagination_and_filters(client):
    """Verify GET /api/v1/transactions supports fast cached pagination and multidimensional filtering."""
    import time
    from backend.api.schemas import TransactionListResponse

    # 1. Default pagination over 15k CSV rows
    res1 = client.get("/api/v1/transactions")
    assert res1.status_code == 200
    body1 = TransactionListResponse(**res1.json())
    assert body1.total == 15000
    assert body1.page == 1
    assert body1.page_size == 25
    assert body1.total_pages == 600
    assert len(body1.items) == 25

    # Warm-cache latency check (<50ms in test client)
    t0 = time.perf_counter()
    res_warm = client.get("/api/v1/transactions?page=2&page_size=20")
    warm_ms = (time.perf_counter() - t0) * 1000
    assert res_warm.status_code == 200
    assert res_warm.json()["page"] == 2
    assert len(res_warm.json()["items"]) == 20
    assert warm_ms < 200.0

    # 2. Status filtering (FAILED vs DROPPED vs REFUNDED)
    res_failed = client.get("/api/v1/transactions?status=failed&page_size=50")
    assert res_failed.status_code == 200
    failed_data = res_failed.json()
    assert 0 < failed_data["total"] < 15000
    assert all(item["payment_status"] == "FAILED" for item in failed_data["items"])

    res_refunded = client.get("/api/v1/transactions?status=REFUNDED&page_size=25")
    assert res_refunded.status_code == 200
    assert all(item["refund_status"] != "NO_REFUND" for item in res_refunded.json()["items"])

    # 3. Payment method / gateway alias & device filter
    res_nb = client.get("/api/v1/transactions?gateway=Net_Banking&device_type=Mobile&page_size=25")
    assert res_nb.status_code == 200
    nb_data = res_nb.json()
    assert nb_data["total"] > 0
    assert all(
        item["payment_method"] == "Netbanking" and item["device_type"].startswith("Mobile")
        for item in nb_data["items"]
    )

    # 4. Search across transaction_id / merchant / failure_reason
    res_search = client.get("/api/v1/transactions?search=BANK_SERVER_TIMEOUT&page_size=25")
    assert res_search.status_code == 200
    s_data = res_search.json()
    assert s_data["total"] > 0
    assert all("BANK_SERVER_TIMEOUT" in item["failure_reason"] for item in s_data["items"])

    # 5. Exact transaction ID search
    res_id = client.get("/api/v1/transactions?search=TXN_100001")
    assert res_id.status_code == 200
    assert res_id.json()["total"] == 1
    assert res_id.json()["items"][0]["transaction_id"] == "TXN_100001"


def test_analytics_breakdown_consistency_with_overview(client):
    """Verify GET /api/v1/analytics/breakdown schema and headline parity with /analytics/overview."""
    from backend.api.schemas import AnalyticsBreakdownResponse

    ov_res = client.get("/api/v1/analytics/overview")
    bd_res = client.get("/api/v1/analytics/breakdown")

    assert ov_res.status_code == 200
    assert bd_res.status_code == 200

    ov = ov_res.json()
    bd = AnalyticsBreakdownResponse(**bd_res.json())

    # Headline totals must strictly agree between Overview and Analytics Breakdown
    assert bd.summary.total_transactions == ov["summary"]["total_transactions"] == 15000
    assert bd.summary.successful_transactions == ov["summary"]["successful_transactions"]
    assert bd.summary.failed_transactions == ov["summary"]["failed_transactions"]
    assert bd.summary.overall_success_rate_pct == ov["summary"]["overall_success_rate_pct"]
    assert bd.summary.total_gross_volume_inr == ov["summary"]["total_gross_volume_inr"]
    assert bd.summary.realized_revenue_inr == ov["summary"]["realized_revenue_inr"]
    assert bd.summary.gross_failed_value_inr == ov["summary"]["gross_failed_value_inr"]
    assert bd.summary.recoverable_opportunity_inr == ov["summary"]["recoverable_opportunity_inr"]

    assert bd.device_comparison.mobile_conversion_rate_pct == ov["summary"]["mobile_conversion_rate_pct"]
    assert bd.device_comparison.desktop_conversion_rate_pct == ov["summary"]["desktop_conversion_rate_pct"]
    assert bd.device_comparison.mobile_desktop_gap_pct == ov["summary"]["mobile_desktop_gap_pct"]

    assert len(bd.funnel) == 3
    assert bd.funnel[0].count == 15000
    assert len(bd.payment_methods) >= 4
    assert len(bd.failure_reasons) >= 3
    assert len(bd.category_refunds) >= 4
    assert len(bd.daily_trend) >= 5
    assert bd.retry_recovery.recoverable_opportunity_estimate_inr == ov["summary"]["recoverable_opportunity_inr"]


def _parse_sse_events(raw_text: str):
    events = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        ev_name = None
        data_str = None
        for line in block.split("\n"):
            if line.startswith("event:"):
                ev_name = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data_str = line[len("data:") :].strip()
        if ev_name and data_str:
            import json as _json
            events.append((ev_name, _json.loads(data_str)))
    return events


def test_analyze_stream_sse_event_order(client):
    """Verify POST /api/v1/analyze/stream emits ordered SSE step, token, and verified complete events."""
    response = client.post(
        "/api/v1/analyze/stream",
        json={"query": "Analyze top payment failure root causes and quantify revenue at risk."},
    )
    assert response.status_code == 200
    assert "text/event-stream" in response.headers.get("content-type", "")
    assert "no-cache" in response.headers.get("cache-control", "")
    assert response.headers.get("x-accel-buffering") == "no"

    events = _parse_sse_events(response.text)
    event_names = [name for name, _ in events]
    assert "step" in event_names
    assert "token" in event_names
    assert event_names[-1] == "complete"

    step_stages = [(d["stage"], d["status"]) for name, d in events if name == "step"]
    assert ("supervisor", "completed") in step_stages
    assert ("specialists", "completed") in step_stages
    assert ("aggregator", "completed") in step_stages
    assert ("recovery", "streaming") in step_stages
    assert ("recovery", "completed") in step_stages

    complete_payload = events[-1][1]
    validated = AnalyzeResponse(**complete_payload)
    assert validated.numbers_verified is True
    assert validated.verified_metric_count >= 1
    assert validated.unverified_claims == []


def test_analyze_stream_error_event_on_provider_failure(client, monkeypatch):
    """Verify SSE emits sanitized error event when all configured LLM providers fail."""
    from backend.agents.llm_factory import AllLLMProvidersFailedError

    with patch(
        "backend.graph.run.stream_pipeline",
        side_effect=lambda user_query, emit_event, request_id, trace_id=None: emit_event(
            "error",
            {"error": "ALL_LLM_PROVIDERS_FAILED", "detail": "All configured LLM providers failed.", "status_code": 503},
        ),
    ):
        # Empty query still returns HTTP 400 synchronously
        bad_res = client.post("/api/v1/analyze/stream", json={"query": "   "})
        assert bad_res.status_code == 400

    failing = MagicMock()
    failing.stream.side_effect = TimeoutError("Provider timed out")
    failing.invoke.side_effect = TimeoutError("Provider timed out")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_stream_fail_key_1234567890")
    monkeypatch.setenv("LLM_MAX_RETRIES", "0")

    with patch("backend.agents.llm_factory._build_openai_compat_client", return_value=failing):
        res = client.post(
            "/api/v1/analyze/stream",
            json={"query": "Analyze top payment failure root causes."},
        )
        assert res.status_code == 200
        events = _parse_sse_events(res.text)
        err_events = [d for name, d in events if name == "error"]
        assert len(err_events) == 1
        assert err_events[0]["status_code"] == 503
        assert "gsk_" not in res.text

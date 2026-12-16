"""Unit tests for the NVIDIA LLM Factory, Routing, and Synthesis."""

import pytest
from unittest.mock import MagicMock, patch

from backend.agents.llm_factory import get_llm, get_llm_info, is_valid_key
from backend.agents.supervisor import supervisor_node
from backend.agents.aggregator import evidence_aggregator_node
from backend.graph.state import PayPilotState, SupervisorDecision


def test_is_valid_key():
    """Verify validation of API key strings and placeholder detection."""
    assert is_valid_key("nvapi-1234567890abcdef") is True
    assert is_valid_key("sk-validkey12345") is True
    
    assert is_valid_key("") is False
    assert is_valid_key(None) is False
    assert is_valid_key("   ") is False
    assert is_valid_key("your_nvidia_api_key_here") is False
    assert is_valid_key("<insert-key-here>") is False


def test_deterministic_fallback_when_keys_missing(monkeypatch):
    """Verify that when no NVIDIA key is configured, get_llm returns None gracefully."""
    monkeypatch.setenv("NVIDIA_API_KEY", "")
    monkeypatch.setenv("LLM_PROVIDER", "nvidia")

    llm = get_llm()
    assert llm is None

    info = get_llm_info()
    assert info["is_llm_active"] is False
    assert info["is_live_llm"] is False
    assert info["active_provider"] == "deterministic_fallback"
    assert info["model"] == "none"


def test_nvidia_provider_initialization(monkeypatch):
    """Verify ChatNVIDIA / ChatOpenAI initialization when NVIDIA_API_KEY is configured."""
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-mock-test-key-12345")
    monkeypatch.setenv("LLM_PROVIDER", "nvidia")

    llm = get_llm()
    assert llm is not None
    cls_name = llm.__class__.__name__
    assert cls_name in ["ChatNVIDIA", "ChatOpenAI"]

    info = get_llm_info()
    assert info["is_llm_active"] is True
    assert info["is_live_llm"] is True
    assert info["active_provider"] == "nvidia"


def test_invalid_provider_name():
    """Verify that invalid provider names degrade gracefully to None."""
    llm = get_llm(provider="nonexistent_provider_xyz")
    assert llm is None


def test_get_llm_info_never_exposes_secret_key(monkeypatch):
    """Verify that get_llm_info never leaks the secret API key."""
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-secret-key-do-not-leak")
    info = get_llm_info()
    for v in info.values():
        assert "nvapi-secret-key" not in str(v)


def test_supervisor_heuristic_first_and_ambiguous_llm_fallback():
    """Verify domain queries route via <1ms heuristic without calling LLM, while ambiguous queries invoke LLM."""
    mock_llm = MagicMock()
    mock_llm.invoke.return_value = MagicMock(
        content='{"intent": "revenue", "required_agents": ["revenue_agent", "payment_agent"], "reasoning": "Ambiguous LLM routing"}'
    )

    with patch("backend.agents.supervisor.get_llm", return_value=mock_llm):
        # 1. Clear domain query -> heuristic-first, zero LLM calls
        domain_state: PayPilotState = {
            "user_query": "Why are UPI transactions failing?",
            "intent": "",
            "required_agents": [],
            "executed_agents": [],
            "tool_results": {},
            "evidence": {},
            "analysis": {},
            "recommendations": [],
            "final_answer": None,
            "errors": [],
        }
        out_domain = supervisor_node(domain_state)
        assert out_domain["intent"] == "payment"
        assert out_domain["required_agents"] == ["payment_agent"]
        assert mock_llm.invoke.call_count == 0

        # 2. Ambiguous query -> invokes LLM router
        ambiguous_state: PayPilotState = {
            "user_query": "Prepare the Q4 executive board briefing anomaly memo.",
            "intent": "",
            "required_agents": [],
            "executed_agents": [],
            "tool_results": {},
            "evidence": {},
            "analysis": {},
            "recommendations": [],
            "final_answer": None,
            "errors": [],
        }
        out_ambiguous = supervisor_node(ambiguous_state)
        assert mock_llm.invoke.call_count == 1
        assert out_ambiguous["intent"] == "revenue"
        assert out_ambiguous["required_agents"] == ["revenue_agent", "payment_agent"]


def test_evidence_aggregator_deterministic_zero_llm():
    """Verify evidence aggregator merges specialist outputs deterministically without calling LLM."""
    mock_get_llm = MagicMock(side_effect=AssertionError("Aggregator must not call LLM"))

    with patch("backend.agents.aggregator.get_llm", mock_get_llm):
        state: PayPilotState = {
            "user_query": "Why did revenue drop?",
            "intent": "revenue",
            "required_agents": ["revenue_agent", "payment_agent"],
            "executed_agents": ["revenue_agent", "payment_agent"],
            "tool_results": {},
            "evidence": {
                "payment": {"overall_success_rate_pct": 74.2, "gross_failed_value_inr": 500000.0},
                "revenue": {"business_health": {"total_realized_revenue_inr": 2000000.0}},
            },
            "analysis": {},
            "recommendations": [],
            "final_answer": None,
            "errors": [],
        }

        out_state = evidence_aggregator_node(state)
        assert mock_get_llm.call_count == 0
        assert "2,000,000.00" in out_state["final_answer"]
        assert "74.2%" in out_state["final_answer"]
        assert "revenue" in out_state["analysis"]["evidence_sections"]
        assert out_state["analysis"]["key_facts"]["gross_failed_value_inr"] == 500000.0


# ============================================================================
# 3-Tier Runtime Failover & Concurrency-Safe Telemetry Tests (Phase 1)
# ============================================================================

def test_failover_tier1_to_tier2_groq(monkeypatch):
    """Tier 1 (NVIDIA) failure -> Tier 2 (Groq) succeeds with fallback_triggered=True and provider_used='groq'."""
    from fastapi.testclient import TestClient
    from backend.api.main import app

    monkeypatch.setenv("LLM_PROVIDER_ORDER", "nvidia-nemotron,groq,gemini-flash")
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-primary-test-key-1234567890")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_secondary_test_key_1234567890")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyTertiaryTestKey1234567890")
    monkeypatch.setenv("LLM_MAX_RETRIES", "0")

    nvidia_client = MagicMock()
    nvidia_client.invoke.side_effect = TimeoutError("NVIDIA 429 rate limit exceeded")

    groq_client = MagicMock()

    def _groq_invoke(messages):
        sys_txt = str(messages[0].content).lower()
        if "supervisor" in sys_txt:
            return MagicMock(content='{"intent": "payment", "required_agents": ["payment_agent"], "reasoning": "Groq routing"}')
        if "chief financial" in sys_txt:
            return MagicMock(
                content=(
                    "BUSINESS DIAGNOSIS\n"
                    "Realized Revenue: INR 100.00.\n\n"
                    "TOP REVENUE LEAKS\n"
                    "1. Payment Method Friction.\n\n"
                    "PRIORITIZED ACTIONS\n"
                    "P1 — Action One\nP2 — Action Two\nP3 — Action Three\nP4 — Action Four\n\n"
                    "EXPECTED UPSIDE\n"
                    "Estimated Recoverable Opportunity: INR 10.00\n\n"
                    "EXECUTIVE RECOMMENDATION\n"
                    "Execute P1 immediately."
                )
            )
        return MagicMock(
            content=(
                "Executive Summary:\nPayment success rate analyzed.\n\n"
                "Root-Cause Breakdown:\nBank timeouts observed.\n\n"
                "Prioritized Action Plan:\n1. Add gateway retries."
            )
        )

    groq_client.invoke.side_effect = _groq_invoke

    gemini_client = MagicMock()
    gemini_client.invoke.side_effect = AssertionError("Tier 3 Gemini should not be called when Tier 2 Groq succeeds")

    with patch("backend.agents.llm_factory._build_nvidia_client", return_value=nvidia_client), \
         patch("backend.agents.llm_factory._build_openai_compat_client") as mock_compat:
        def _compat_side_effect(provider_id, **_kwargs):
            return groq_client if provider_id == "groq" else gemini_client

        mock_compat.side_effect = _compat_side_effect

        client = TestClient(app)
        res = client.post("/api/v1/analyze", json={"query": "Why are UPI payments failing?"})
        assert res.status_code == 200
        data = res.json()
        assert data["provider_used"] == "groq"
        assert data["llm_provider"] == "groq"
        assert data["fallback_triggered"] is True
        assert isinstance(data["llm_latency_ms"], int)
        assert data["llm_latency_ms"] >= 0
        assert data["execution_metadata"]["provider_used"] == "groq"
        assert data["execution_metadata"]["fallback_triggered"] is True
        assert data["execution_metadata"]["llm_latency_ms"] == data["llm_latency_ms"]


def test_failover_tier1_and_tier2_to_tier3_gemini(monkeypatch):
    """Tier 1 + Tier 2 failure -> Tier 3 (Gemini Flash) succeeds with fallback_triggered=True and provider_used='gemini-flash'."""
    from backend.agents.llm_factory import begin_llm_telemetry, end_llm_telemetry, get_llm_telemetry, invoke_with_failover
    from langchain_core.messages import HumanMessage, SystemMessage

    monkeypatch.setenv("LLM_PROVIDER_ORDER", "nvidia-nemotron,groq,gemini-flash")
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-primary-test-key-1234567890")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_secondary_test_key_1234567890")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyTertiaryTestKey1234567890")
    monkeypatch.setenv("LLM_MAX_RETRIES", "0")

    nvidia_client = MagicMock()
    nvidia_client.invoke.side_effect = ConnectionError("NVIDIA connection failed")

    groq_client = MagicMock()
    groq_client.invoke.side_effect = RuntimeError("HTTP 503 Service Unavailable from Groq")

    gemini_client = MagicMock()
    gemini_client.invoke.return_value = MagicMock(content='{"intent": "revenue", "required_agents": ["revenue_agent"]}')

    with patch("backend.agents.llm_factory._build_nvidia_client", return_value=nvidia_client), \
         patch("backend.agents.llm_factory._build_openai_compat_client") as mock_compat:
        def _compat_side_effect(provider_id, **_kwargs):
            return groq_client if provider_id == "groq" else gemini_client

        mock_compat.side_effect = _compat_side_effect

        token = begin_llm_telemetry()
        try:
            res, provider_used, _model_used = invoke_with_failover(
                messages=[SystemMessage(content="sys"), HumanMessage(content="user")],
                node_type="supervisor",
                max_retries=0,
            )
            telemetry = get_llm_telemetry()
            assert provider_used == "gemini-flash"
            assert telemetry["provider_used"] == "gemini-flash"
            assert telemetry["fallback_triggered"] is True
            assert telemetry["llm_latency_ms"] >= 0
            assert "nvidia-nemotron" in telemetry["failed_providers"]
            assert "groq" in telemetry["failed_providers"]
            assert res.content.startswith("{")
        finally:
            end_llm_telemetry(token)


def test_all_configured_tiers_fail_returns_503(monkeypatch):
    """When >=1 tiers are configured and all fail, raises AllLLMProvidersFailedError -> HTTP 503 JSON."""
    from fastapi.testclient import TestClient
    from backend.api.main import app

    monkeypatch.setenv("LLM_PROVIDER_ORDER", "nvidia-nemotron,groq,gemini-flash")
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-primary-test-key-1234567890")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_secondary_test_key_1234567890")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyTertiaryTestKey1234567890")
    monkeypatch.setenv("LLM_MAX_RETRIES", "0")

    failing_client = MagicMock()
    failing_client.invoke.side_effect = TimeoutError("Upstream 504 gateway timeout")

    with patch("backend.agents.llm_factory._build_nvidia_client", return_value=failing_client), \
         patch("backend.agents.llm_factory._build_openai_compat_client", return_value=failing_client):
        client = TestClient(app)
        res = client.post("/api/v1/analyze", json={"query": "Analyze payment failures"})
        assert res.status_code == 503
        data = res.json()
        assert data["status_code"] == 503
        assert "failed" in data["detail"].lower()
        assert "nvapi-" not in res.text
        assert "gsk_" not in res.text
        assert "AIza" not in res.text


def test_concurrent_telemetry_isolation(monkeypatch):
    """Concurrent requests must never bleed provider_used/fallback_triggered/llm_latency_ms across ContextVars."""
    import concurrent.futures
    import time as _time
    from backend.agents.llm_factory import begin_llm_telemetry, end_llm_telemetry, get_llm_telemetry, invoke_with_failover
    from langchain_core.messages import HumanMessage

    nv_client = MagicMock()
    gq_client = MagicMock()

    def _nv_invoke(messages):
        if "failover" in str(messages[0].content):
            raise RuntimeError("429 rate limit")
        _time.sleep(0.02)
        return MagicMock(content="primary_ok")

    def _gq_invoke(_messages):
        _time.sleep(0.02)
        return MagicMock(content="groq_ok")

    nv_client.invoke.side_effect = _nv_invoke
    gq_client.invoke.side_effect = _gq_invoke

    def _run_session(tag: str):
        token = begin_llm_telemetry()
        try:
            invoke_with_failover([HumanMessage(content=tag)], node_type="supervisor", max_retries=0)
            return get_llm_telemetry()
        finally:
            end_llm_telemetry(token)

    monkeypatch.setenv("LLM_PROVIDER_ORDER", "nvidia-nemotron,groq,gemini-flash")
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-primary-test-key-1234567890")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_secondary_test_key_1234567890")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("LLM_MAX_RETRIES", "0")

    with patch("backend.agents.llm_factory._build_nvidia_client", return_value=nv_client), \
         patch("backend.agents.llm_factory._build_openai_compat_client", return_value=gq_client):
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_primary = pool.submit(_run_session, "primary")
            f_failover = pool.submit(_run_session, "failover")
            t_primary = f_primary.result()
            t_failover = f_failover.result()

    assert t_primary["provider_used"] == "nvidia-nemotron"
    assert t_primary["fallback_triggered"] is False
    assert t_primary["llm_latency_ms"] >= 15
    assert t_failover["provider_used"] == "groq"
    assert t_failover["fallback_triggered"] is True
    assert t_failover["llm_latency_ms"] >= 15


def test_default_speed_first_provider_order(monkeypatch):
    """Default LLM_PROVIDER_ORDER resolves to speed-first order: groq -> gemini-flash -> nvidia-nemotron."""
    from backend.agents.llm_factory import get_configured_provider_tiers, get_llm_provider_order

    monkeypatch.delenv("LLM_PROVIDER_ORDER", raising=False)
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-primary-test-key-1234567890")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_secondary_test_key_1234567890")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyTertiaryTestKey1234567890")

    assert get_llm_provider_order() == ["groq", "gemini-flash", "nvidia-nemotron"]
    tiers = get_configured_provider_tiers()
    assert [t.provider_id for t in tiers] == ["groq", "gemini-flash", "nvidia-nemotron"]
    assert [t.tier_index for t in tiers] == [1, 2, 3]

    info = get_llm_info()
    assert info["active_provider"] == "groq"
    assert info["configured_tiers"] == ["groq", "gemini-flash", "nvidia-nemotron"]


def test_speed_first_failover_groq_to_gemini_to_nvidia(monkeypatch):
    """In default speed-first order, Groq + Gemini failure fails over to NVIDIA Nemotron."""
    from backend.agents.llm_factory import begin_llm_telemetry, end_llm_telemetry, get_llm_telemetry, invoke_with_failover
    from langchain_core.messages import HumanMessage, SystemMessage

    monkeypatch.delenv("LLM_PROVIDER_ORDER", raising=False)
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-primary-test-key-1234567890")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_secondary_test_key_1234567890")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyTertiaryTestKey1234567890")
    monkeypatch.setenv("LLM_MAX_RETRIES", "0")

    groq_client = MagicMock()
    groq_client.invoke.side_effect = RuntimeError("HTTP 429 rate limited")

    gemini_client = MagicMock()
    gemini_client.invoke.side_effect = TimeoutError("Gemini timed out")

    nvidia_client = MagicMock()
    nvidia_client.invoke.return_value = MagicMock(content="nvidia_fallback_ok")

    with patch("backend.agents.llm_factory._build_nvidia_client", return_value=nvidia_client), \
         patch("backend.agents.llm_factory._build_openai_compat_client") as mock_compat:
        mock_compat.side_effect = lambda provider_id, **_kwargs: groq_client if provider_id == "groq" else gemini_client

        token = begin_llm_telemetry()
        try:
            res, provider_used, _ = invoke_with_failover(
                messages=[SystemMessage(content="sys"), HumanMessage(content="user")],
                node_type="recovery",
                max_retries=0,
            )
            telemetry = get_llm_telemetry()
            assert res.content == "nvidia_fallback_ok"
            assert provider_used == "nvidia-nemotron"
            assert telemetry["provider_used"] == "nvidia-nemotron"
            assert telemetry["fallback_triggered"] is True
            assert telemetry["failed_providers"] == ["groq", "gemini-flash"]
        finally:
            end_llm_telemetry(token)


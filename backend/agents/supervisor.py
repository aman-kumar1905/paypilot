"""Supervisor / Router Agent for PayPilot.

Determines merchant intent and selects the optimal specialist agents required to
investigate the query using deterministic analytics tools.
Uses NVIDIA LLMs for intelligent routing with a three-stage reliability architecture:
  Stage 1: NVIDIA structured output
  Stage 2: NVIDIA JSON prompt parsing fallback
  Stage 3: Deterministic heuristic routing fallback (when NVIDIA is unavailable)
"""

import json
import logging
import re
from typing import List, Optional, Tuple
from langchain_core.messages import SystemMessage, HumanMessage

from backend.graph.state import PayPilotState, SupervisorDecision
from backend.agents.llm_factory import (
    AllLLMProvidersFailedError,
    get_llm,
    invoke_agent_llm,
)
from backend.observability.tracing import trace_span

logger = logging.getLogger(__name__)


SUPERVISOR_SYSTEM_PROMPT = """You are the Lead Orchestrator for PayPilot, an Agentic Revenue Recovery & Growth System.
Your job is to analyze the merchant's query and decide which specialist diagnostic agents must be dispatched.

Available Specialist Agents:
- "revenue_agent": Investigates overarching revenue trends, macro leakages, high-level business health KPIs, period deltas, and what-if simulation impact.
- "payment_agent": Investigates payment methods (UPI, Cards, Netbanking), failure rates, error reasons (BANK_SERVER_TIMEOUT, UPI_APP_NOT_RESPONDING), and lost payment amounts.
- "checkout_agent": Investigates device conversions (Mobile Android, iOS, Desktop), checkout funnel drop-offs, and device-specific latency friction.
- "customer_agent": Investigates customer cohort behavior (NEW, RETURNING, VIP), repeat purchase friction, and category-level refund spikes (e.g. Fashion).

Routing Guidelines:
1. Holistic/Root-Cause inquiries (e.g. "Why did my revenue decrease?", "Where is my biggest revenue leakage?", "What should I prioritize?") require multi-agent investigation: ["revenue_agent", "payment_agent", "checkout_agent", "customer_agent"].
2. Targeted payment inquiries (e.g. "Which payment method is failing?", "Why is UPI failing?") require: ["payment_agent"].
3. Device/Funnel inquiries (e.g. "Why are mobile users converting less?", "How is Desktop vs Android performing?") require: ["checkout_agent"].
4. Customer/Cohort/Refund inquiries (e.g. "Why are refunds high?", "How do returning customers behave?") require: ["customer_agent"].
5. What-If/Simulation inquiries (e.g. "What if success rate improves by 3%?", "How much revenue can we recover?") require: ["revenue_agent", "payment_agent"].

Respond ONLY in valid JSON format matching this schema:
{
  "intent": "<revenue|payment|checkout|customer|category|comparison|what_if|general_business_analysis>",
  "required_agents": ["<agent_name>", ...],
  "reasoning": "<brief explanation>"
}

Do NOT output any thinking process, reasoning steps, chain-of-thought, or preamble. Output ONLY the raw JSON object and nothing else.
"""


def _classify_query_heuristic(query: str) -> Tuple[SupervisorDecision, bool]:
    """Deterministic heuristic keyword/intent router with confidence flag.

    Returns:
        Tuple of (SupervisorDecision, is_high_confidence).
        High-confidence domain queries bypass LLM routing for <1ms latency.
    """
    q = query.lower()

    # What-if scenario queries
    if any(
        k in q
        for k in [
            "what if",
            "what-if",
            "improve by",
            "uplift",
            "increase by",
            "simulate",
            "if we improve",
            "if payment success",
            "sensitivity",
        ]
    ):
        return (
            SupervisorDecision(
                intent="what_if",
                required_agents=["revenue_agent", "payment_agent"],
                reasoning="Deterministic rule: Query requests a scenario simulation or revenue recovery projection.",
            ),
            True,
        )

    # Holistic revenue & recovery action prioritization inquiries
    if any(
        k in q
        for k in [
            "why did",
            "revenue decrease",
            "revenue drop",
            "revenue fall",
            "biggest leakage",
            "what is happening",
            "what should i do",
            "what should the merchant",
            "audit",
            "prioritize",
            "health",
            "recoverable opportunity",
            "total realized",
            "recovery priorities",
            "top 3 revenue",
            "revenue recovery",
            "where am i losing",
            "revenue at risk",
            "root cause",
            "root causes",
            "revenue leak",
            "revenue leakage",
            "lost revenue",
        ]
    ):
        return (
            SupervisorDecision(
                intent="revenue",
                required_agents=["revenue_agent", "payment_agent", "checkout_agent", "customer_agent"],
                reasoning="Deterministic rule: Holistic diagnosis requires cross-functional evidence from all specialist agents.",
            ),
            True,
        )

    # Customer cohorts, product categories, and refund queries
    if any(
        k in q
        for k in [
            "customer",
            "cohort",
            "vip",
            "returning",
            "refund",
            "fashion",
            "category",
            "electronics",
            "segment",
            "segments",
        ]
    ):
        return (
            SupervisorDecision(
                intent="customer",
                required_agents=["customer_agent"],
                reasoning="Deterministic rule: Query targets customer cohorts, product categories, or refund patterns.",
            ),
            True,
        )

    # Specific payment methods, gateway declines, retry recovery, and failure inquiries
    if any(
        k in q
        for k in [
            "payment method",
            "payment failure",
            "payment failures",
            "upi",
            "credit card",
            "debit card",
            "card failure",
            "cards",
            "netbanking",
            "wallet",
            "failure reason",
            "failure pattern",
            "failure rate",
            "failed transaction",
            "failed transactions",
            "payment success",
            "gateway",
            "decline",
            "declines",
            "retry",
            "failed payment",
            "transaction value",
            "lost due to failed",
        ]
    ):
        return (
            SupervisorDecision(
                intent="payment",
                required_agents=["payment_agent"],
                reasoning="Deterministic rule: Query specifically targets payment method, gateway, retry, or failure reason metrics.",
            ),
            True,
        )

    # Device & checkout funnel conversion queries
    if any(
        k in q
        for k in [
            "mobile",
            "android",
            "ios",
            "desktop",
            "device",
            "conversion",
            "funnel",
            "drop-off",
            "drop off",
            "drop-offs",
            "drop offs",
            "checkout",
        ]
    ):
        return (
            SupervisorDecision(
                intent="checkout",
                required_agents=["checkout_agent"],
                reasoning="Deterministic rule: Query targets device-level conversion and checkout funnel performance.",
            ),
            True,
        )

    # Low-confidence ambiguous default
    return (
        SupervisorDecision(
            intent="revenue",
            required_agents=["revenue_agent", "payment_agent", "checkout_agent", "customer_agent"],
            reasoning="Deterministic rule: General business health analysis requires complete diagnostic sweep.",
        ),
        False,
    )


def _rule_based_routing(query: str) -> SupervisorDecision:
    """Deterministic heuristic routing for clear domain queries and LLM fallback."""
    decision, _ = _classify_query_heuristic(query)
    return decision


def _parse_llm_json_response(raw_text: str) -> Optional[SupervisorDecision]:
    """Stage 2: Extracts and parses JSON from raw NVIDIA LLM text if structured output fails."""
    try:
        clean_text = raw_text.strip()
        if "```json" in clean_text:
            clean_text = re.sub(r"```json\s*", "", clean_text)
            clean_text = re.sub(r"```\s*$", "", clean_text).strip()
        elif "```" in clean_text:
            clean_text = re.sub(r"```\s*", "", clean_text).strip()

        try:
            data = json.loads(clean_text)
            if "intent" in data and "required_agents" in data:
                return SupervisorDecision(
                    intent=str(data["intent"]),
                    required_agents=list(data["required_agents"]),
                    reasoning=str(data.get("reasoning", "NVIDIA LLM JSON parsed routing")),
                )
        except Exception:
            pass

        for pattern in [r"\{[^{}]*\}", r"\{.*\}"]:
            json_match = re.search(pattern, clean_text, re.DOTALL)
            if json_match:
                try:
                    data = json.loads(json_match.group(0))
                    if "intent" in data and "required_agents" in data:
                        return SupervisorDecision(
                            intent=str(data["intent"]),
                            required_agents=list(data["required_agents"]),
                            reasoning=str(data.get("reasoning", "NVIDIA LLM JSON parsed routing")),
                        )
                except Exception:
                    continue
    except Exception:
        pass
    return None


@trace_span("agent.supervisor", component="supervisor")
def supervisor_node(state: PayPilotState) -> PayPilotState:
    """Supervisor node in the LangGraph workflow.

    Classifies user intent and routes execution to specialist agents using NVIDIA LLM.
    """
    import time
    from backend.observability.metrics import record_llm_call, record_error

    query = state.get("user_query", "").strip()
    if not query:
        state["errors"] = state.get("errors", []) + ["Empty user query received by supervisor."]
        state["intent"] = "unknown"
        state["required_agents"] = []
        return state

    heuristic_decision, is_high_confidence = _classify_query_heuristic(query)
    decision: Optional[SupervisorDecision] = heuristic_decision if is_high_confidence else None

    if decision is not None:
        logger.info(
            f"Supervisor heuristic-first routing succeeded (<1ms): "
            f"intent='{decision.intent}', agents={decision.required_agents}"
        )
    else:
        t_llm = time.perf_counter()
        try:
            prompt_content = (
                f"{SUPERVISOR_SYSTEM_PROMPT}\n\n"
                f"Merchant Query: {query}\n\n"
                f'Respond ONLY with valid JSON in this exact structure: {{"intent": "<category>", "required_agents": ["<agent_name>", ...]}}'
            )
            messages = [
                SystemMessage(content="You are PayPilot's Supervisor Agent. Return only valid raw JSON without markdown wrapping."),
                HumanMessage(content=prompt_content),
            ]
            llm_res = invoke_agent_llm(
                module_get_llm=get_llm,
                messages=messages,
                node_type="supervisor",
                temperature=0.0,
                max_tokens=256,
            )
            if llm_res is not None:
                raw_res, used_provider, _used_model = llm_res
                lat_ms = round((time.perf_counter() - t_llm) * 1000, 2)
                content = getattr(raw_res, "content", str(raw_res))
                decision = _parse_llm_json_response(content)
                if decision:
                    logger.info(
                        f"Supervisor LLM routing succeeded via '{used_provider}': "
                        f"intent='{decision.intent}', agents={decision.required_agents}"
                    )
                else:
                    record_llm_call(duration_ms=lat_ms, success=False, is_timeout=False, is_fallback=True)
                    record_error("routing_error")
        except AllLLMProvidersFailedError:
            raise
        except Exception as e:
            lat_ms = round((time.perf_counter() - t_llm) * 1000, 2)
            is_timeout = "timeout" in str(e).lower() or "timed out" in str(e).lower()
            record_llm_call(duration_ms=lat_ms, success=False, is_timeout=is_timeout, is_fallback=True)
            record_error("timeout" if is_timeout else "provider_error")
            logger.warning(f"Supervisor LLM routing notice ({type(e).__name__}), falling back to deterministic heuristic.")

        # Fallback to deterministic sweep if LLM router was unavailable or returned malformed output
        if decision is None:
            decision = heuristic_decision
            logger.info(f"Supervisor deterministic fallback executed: {decision.intent}")


    # Update state
    state["intent"] = decision.intent
    state["required_agents"] = decision.required_agents
    state["executed_agents"] = []
    
    if "tool_results" not in state or state["tool_results"] is None:
        state["tool_results"] = {}
    if "evidence" not in state or state["evidence"] is None:
        state["evidence"] = {}
    if "analysis" not in state or state["analysis"] is None:
        state["analysis"] = {}
    if "recommendations" not in state or state["recommendations"] is None:
        state["recommendations"] = []
    if "errors" not in state or state["errors"] is None:
        state["errors"] = []

    logger.info(f"Supervisor routed query '{query}' to intent='{decision.intent}', agents={decision.required_agents}")
    return state


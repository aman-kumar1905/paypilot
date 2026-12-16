"""PayPilot CLI Entry Point.

Allows testing and demonstrating the complete LangGraph agentic recovery workflow directly from the terminal.
"""

import argparse
import io
import sys
from typing import Any, Dict, List, Optional
from backend.graph.workflow import paypilot_graph
from backend.agents.llm_factory import (
    begin_llm_telemetry,
    end_llm_telemetry,
    get_llm_info,
    get_llm_telemetry,
)

if isinstance(sys.stdout, io.TextIOWrapper):
    sys.stdout.reconfigure(line_buffering=True)


def extract_revenue_leaks(evidence: Dict[str, Any]) -> List[str]:
    """Extracts human-readable summary of identified revenue leaks from evidence."""
    leaks: List[str] = []
    if "payment" in evidence:
        pay = evidence["payment"]
        worst_m = pay.get("highest_failure_method", {})
        reasons = pay.get("top_overall_failure_reasons", [])
        if worst_m and worst_m.get("method"):
            leaks.append(
                f"Payment Method Friction: {worst_m['method']} failure rate is {worst_m.get('failure_rate_pct', 0)}%."
            )
        if reasons:
            r0 = reasons[0]
            cnt = r0.get("count", r0.get("failure_count", 0))
            loss = r0.get("lost_revenue_inr", r0.get("lost_amount_inr", 0.0))
            leaks.append(
                f"Technical Drop-off: '{r0.get('failure_reason', 'Unknown')}' ({cnt} txns, INR {loss:,.2f} lost)."
            )

    if "checkout" in evidence:
        chk = evidence["checkout"]
        gap = chk.get("mobile_desktop_conversion_gap_pct", 0.0)
        if gap > 0:
            leaks.append(f"Device Conversion Gap: Mobile checkout conversion lags Desktop by {gap}%.")

    if "customer" in evidence:
        high_ref = evidence["customer"].get("highest_refund_category", {})
        if high_ref and high_ref.get("category"):
            leaks.append(
                f"Refund Anomaly: {high_ref['category']} product category shows an elevated refund rate of {high_ref.get('refund_rate_pct', 0)}%."
            )

    return leaks if leaks else ["No critical revenue leaks detected."]


def extract_executive_recommendation(
    actions: List[Dict[str, Any]],
    final_answer: str,
) -> str:
    """Extracts or constructs a concise executive recommendation."""
    if actions:
        p1 = actions[0]
        rec = (
            f"Execute P1 ({p1.get('action', 'Immediate Action')}) as primary priority to recover an estimated "
            f"INR {p1.get('estimated_revenue_impact_inr', 0.0):,.2f} ({p1.get('effort', 'Medium')} Effort, {p1.get('urgency', 'High')} Urgency)."
        )
        if len(actions) > 1:
            p2 = actions[1]
            rec += (
                f" Follow with P2 ({p2.get('action', 'Secondary Action')}) to unlock an additional estimated "
                f"INR {p2.get('estimated_revenue_impact_inr', 0.0):,.2f}."
            )
        return rec

    if "EXECUTIVE RECOMMENDATION" in final_answer:
        parts = final_answer.split("EXECUTIVE RECOMMENDATION")
        if len(parts) > 1:
            return parts[1].strip().lstrip("-").strip()

    return "Maintain continuous monitoring across active payment gateways and checkout funnels."


def build_analysis_payload(
    query: str,
    result: Dict[str, Any],
    duration_ms: float,
    request_id: str,
    trace_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Builds a unified, truthful analysis payload from LangGraph output and runtime telemetry."""
    from datetime import datetime, timezone

    intent = result.get("intent", "general_business_analysis")
    executed_agents = result.get("executed_agents", []) or []
    evidence = result.get("evidence", {}) or {}
    analysis = result.get("analysis", {}) or {}
    key_facts = analysis.get("key_facts", {}) or {}
    raw_actions = result.get("priority_actions", []) or result.get("recovery_actions", []) or []
    final_answer = result.get("final_answer", "") or ""
    estimated_recovery = result.get("estimated_recovery", {}) or {}

    telemetry = result.get("llm_telemetry") or {}
    provider_used = result.get("provider_used") or telemetry.get("provider_used") or "deterministic_fallback"
    llm_provider_compat = "nvidia" if provider_used == "nvidia-nemotron" else provider_used
    fallback_triggered = bool(result.get("fallback_triggered", telemetry.get("fallback_triggered", False)))
    llm_latency_ms = int(result.get("llm_latency_ms", telemetry.get("llm_latency_ms", 0)))
    is_live_llm = bool(telemetry.get("is_live_llm", provider_used != "deterministic_fallback"))
    active_model = str(telemetry.get("model_used") or "none")
    node_models = telemetry.get("node_models") or None

    prioritized_items: List[Dict[str, Any]] = []
    for a in raw_actions:
        prioritized_items.append({
            "rank": a.get("rank", len(prioritized_items) + 1),
            "action": a.get("action", "Action Item"),
            "problem": a.get("problem", "Identified friction point"),
            "affected_area": a.get("affected_area", "Payment Operations"),
            "estimated_revenue_impact_inr": float(a.get("estimated_revenue_impact_inr", 0.0)),
            "observed_loss_inr": float(a.get("observed_loss_inr", 0.0)),
            "confidence": float(a.get("confidence", 0.8)),
            "effort": a.get("effort", "Medium"),
            "urgency": a.get("urgency", "Medium"),
            "priority_score": float(a.get("priority_score", 0.0)),
            "reasoning": a.get("reasoning", ""),
            "metrics": a.get("metrics"),
        })

    revenue_leaks = extract_revenue_leaks(evidence)
    exec_recommendation = extract_executive_recommendation(raw_actions, final_answer)
    now_iso = datetime.now(timezone.utc).isoformat()

    execution_metadata = {
        "request_id": request_id,
        "trace_id": trace_id,
        "query": query,
        "detected_intent": intent,
        "executed_agents": executed_agents,
        "execution_duration_ms": duration_ms,
        "llm_provider": llm_provider_compat,
        "provider_used": provider_used,
        "fallback_triggered": fallback_triggered,
        "llm_latency_ms": llm_latency_ms,
        "model": active_model,
        "node_models": node_models if is_live_llm else None,
        "is_live_llm": is_live_llm,
        "success": True,
        "timestamp": now_iso,
    }

    return {
        "query": query,
        "intent": intent,
        "agents_participated": executed_agents,
        "executed_agents": executed_agents,
        "key_facts": key_facts,
        "revenue_leaks": revenue_leaks,
        "prioritized_actions": prioritized_items,
        "priority_actions": prioritized_items,
        "executive_recommendation": exec_recommendation,
        "final_answer": final_answer,
        "estimated_recovery": estimated_recovery,
        "llm_provider": llm_provider_compat,
        "provider_used": provider_used,
        "fallback_triggered": fallback_triggered,
        "llm_latency_ms": llm_latency_ms,
        "model": active_model,
        "node_models": node_models if is_live_llm else None,
        "is_live_llm": is_live_llm,
        "duration_ms": duration_ms,
        "execution_metadata": execution_metadata,
    }


def run_pipeline(user_query: str) -> dict:
    """Executes the PayPilot LangGraph workflow on a user query with isolated per-request LLM telemetry."""
    initial_state = {
        "user_query": user_query,
        "intent": "",
        "required_agents": [],
        "executed_agents": [],
        "tool_results": {},
        "evidence": {},
        "analysis": {},
        "root_cause_analysis": {},
        "recommendations": [],
        "recovery_actions": [],
        "priority_actions": [],
        "prioritized_actions": [],
        "estimated_recovery": {},
        "executive_summary": {},
        "final_answer": None,
        "errors": [],
        "provider_used": "deterministic_fallback",
        "fallback_triggered": False,
        "llm_latency_ms": 0,
        "llm_telemetry": {},
    }

    token = begin_llm_telemetry()
    try:
        result = paypilot_graph.invoke(initial_state)
        telemetry = get_llm_telemetry()
        result["provider_used"] = telemetry["provider_used"]
        result["fallback_triggered"] = telemetry["fallback_triggered"]
        result["llm_latency_ms"] = telemetry["llm_latency_ms"]
        result["llm_telemetry"] = telemetry
        return result
    finally:
        end_llm_telemetry(token)


def main():
    parser = argparse.ArgumentParser(description="Run PayPilot LangGraph Multi-Agent Revenue Recovery Workflow.")
    parser.add_argument(
        "--query",
        type=str,
        default="Why did my revenue decrease and what should I do?",
        help="Merchant question to analyze",
    )
    args = parser.parse_args()

    llm_info = get_llm_info()

    print("\n=======================================================")
    print("       PAYPILOT — REVENUE RECOVERY & ACTION RUNNER    ")
    print("=======================================================")
    print(f"Merchant Query   : '{args.query}'")
    print(f"LLM Provider     : {llm_info['active_provider'].upper()} (Configured: {llm_info['configured_provider']})")
    print(f"Active Model     : {llm_info['active_model']}")
    print(f"Is Live LLM Call : {llm_info['is_live_llm']}")
    if not llm_info['is_live_llm'] and llm_info.get('status_reason'):
        print(f"Provider Status  : {llm_info['status_reason']}")
    print("-------------------------------------------------------\n")

    result = run_pipeline(args.query)

    print("--- 1. SUPERVISOR ROUTING DECISION ---")
    print(f"Detected Intent  : {result.get('intent')}")
    print(f"Required Agents  : {result.get('required_agents')}")
    print(f"Executed Agents  : {result.get('executed_agents')}\n")

    print("--- 2. AGGREGATED NUMERICAL EVIDENCE ---")
    evidence = result.get("evidence", {})
    for section_name, section_data in evidence.items():
        print(f"\n[Specialist: {section_name.upper()} AGENT]")
        if section_name == "payment":
            print(f"  • Overall Success Rate : {section_data.get('overall_success_rate_pct')}%")
            print(f"  • Gross Failed Value   : INR {section_data.get('gross_failed_value_inr'):,.2f}")
            print(f"  • Highest Failure Mtd  : {section_data.get('highest_failure_method')}")
            reasons = section_data.get('top_overall_failure_reasons', [])
            if reasons:
                cnt = reasons[0].get('count', reasons[0].get('failure_count', 0))
                loss = reasons[0].get('lost_revenue_inr', reasons[0].get('lost_amount_inr', 0))
                print(f"  • Top Failure Reason   : {reasons[0].get('failure_reason')} ({cnt} txns, INR {loss:,.2f})")
        elif section_name == "checkout":
            print(f"  • Mobile Conversion    : {section_data.get('mobile_conversion_rate_pct')}%")
            print(f"  • Desktop Conversion   : {section_data.get('desktop_conversion_rate_pct')}%")
            print(f"  • Conversion Gap       : {section_data.get('mobile_desktop_conversion_gap_pct')}%")
            print(f"  • Lowest Conv. Device  : {section_data.get('lowest_converting_device')}")
        elif section_name == "customer":
            print(f"  • Overall Refund Rate  : {section_data.get('overall_refund_rate_pct')}%")
            print(f"  • High Refund Category : {section_data.get('highest_refund_category')}")
        elif section_name == "revenue":
            health = section_data.get("business_health", {})
            sim = section_data.get("what_if_simulation", {})
            print(f"  • Total Revenue        : INR {health.get('total_realized_revenue_inr', 0):,.2f}")
            print(f"  • Recoverable Oppty    : INR {health.get('recoverable_opportunity_inr', 0):,.2f}")
            print(f"  • What-If Simulation  : +INR {sim.get('estimated_additional_revenue_inr', 0):,.2f} (+{sim.get('additional_successful_transactions', 0)} txns)")

    print("\n--- 3. PHASE 4: EXECUTIVE REVENUE RECOVERY REPORT ---")
    if result.get("final_answer"):
        print(result.get("final_answer"))
    else:
        print("No final synthesis generated.")

    if result.get("errors"):
        print(f"\n⚠️ Errors encountered: {result.get('errors')}")

    print("\n=======================================================")
    print("                  EXECUTION COMPLETE                  ")
    print("=======================================================")


if __name__ == "__main__":
    main()

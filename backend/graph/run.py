"""PayPilot CLI Entry Point.

Allows testing and demonstrating the complete LangGraph agentic recovery workflow directly from the terminal.
"""

import argparse
import io
import sys
from typing import Any, Callable, Dict, List, Optional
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

    num_ver = result.get("number_verification")
    if not isinstance(num_ver, dict) or "numbers_verified" not in num_ver:
        from backend.agents.recovery_agent import verify_grounded_numbers
        num_ver = verify_grounded_numbers(
            final_answer,
            {
                "diagnosis_key_facts": key_facts,
                "evidence": evidence,
                "prioritized_actions": prioritized_items,
                "estimated_recovery": estimated_recovery,
                "executive_summary": result.get("executive_summary", {}),
            },
        )
    numbers_verified = bool(num_ver.get("numbers_verified", False))
    verified_metric_count = int(num_ver.get("verified_metric_count", 0))
    unverified_claims = list(num_ver.get("unverified_claims", []))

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
        "numbers_verified": numbers_verified,
        "verified_metric_count": verified_metric_count,
        "unverified_claims": unverified_claims,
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


def stream_pipeline(
    user_query: str,
    emit_event: Callable[[str, Dict[str, Any]], None],
    request_id: str,
    trace_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Executes the PayPilot multi-agent pipeline with live SSE node steps and token streaming."""
    import json
    import time
    from langchain_core.messages import HumanMessage, SystemMessage
    from backend.agents.aggregator import evidence_aggregator_node
    from backend.agents.checkout_agent import checkout_agent_node
    from backend.agents.customer_agent import customer_agent_node
    from backend.agents.llm_factory import AllLLMProvidersFailedError, get_llm, stream_agent_llm
    from backend.agents.payment_agent import payment_agent_node
    from backend.agents.recovery_agent import (
        EXECUTIVE_SYNTHESIS_PROMPT,
        _clean_llm_synthesis,
        generate_candidate_recovery_actions,
        generate_deterministic_executive_report,
        prioritize_actions,
        verify_grounded_numbers,
    )
    from backend.agents.revenue_agent import revenue_agent_node
    from backend.agents.supervisor import supervisor_node

    t_pipeline = time.perf_counter()
    state: Dict[str, Any] = {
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
        "number_verification": {},
        "errors": [],
        "provider_used": "deterministic_fallback",
        "fallback_triggered": False,
        "llm_latency_ms": 0,
        "llm_telemetry": {},
    }

    token = begin_llm_telemetry()
    try:
        # 1. Supervisor Router
        t0 = time.perf_counter()
        state = supervisor_node(state)
        emit_event(
            "step",
            {
                "stage": "supervisor",
                "status": "completed",
                "intent": state.get("intent", ""),
                "agents": list(state.get("required_agents", [])),
                "duration_ms": round((time.perf_counter() - t0) * 1000, 2),
            },
        )

        # 2. Deterministic Pandas Specialist Agents
        t0 = time.perf_counter()
        state = revenue_agent_node(state)
        state = payment_agent_node(state)
        state = checkout_agent_node(state)
        state = customer_agent_node(state)
        emit_event(
            "step",
            {
                "stage": "specialists",
                "status": "completed",
                "agents": list(state.get("executed_agents", [])),
                "duration_ms": round((time.perf_counter() - t0) * 1000, 2),
            },
        )

        # 3. Deterministic Evidence Aggregator
        t0 = time.perf_counter()
        state = evidence_aggregator_node(state)
        emit_event(
            "step",
            {
                "stage": "aggregator",
                "status": "completed",
                "duration_ms": round((time.perf_counter() - t0) * 1000, 2),
            },
        )

        # 4. Recovery Synthesis (Streaming LLM + Grounding Verifier)
        emit_event("step", {"stage": "recovery", "status": "streaming"})
        t_rec = time.perf_counter()
        evidence = state.get("evidence", {}) or {}
        analysis = state.get("analysis", {}) or {}
        candidate_actions = generate_candidate_recovery_actions(evidence, analysis)
        prioritized = prioritize_actions(candidate_actions)

        state["recovery_actions"] = prioritized
        state["priority_actions"] = prioritized
        state["prioritized_actions"] = prioritized
        state["recommendations"] = prioritized

        total_recoverable_impact = sum(float(a.get("estimated_revenue_impact_inr", 0.0)) for a in prioritized)
        sim_uplift_val = 0.0
        identified_recoverable_inr = 0.0
        if "revenue" in evidence and isinstance(evidence["revenue"], dict):
            sim = evidence["revenue"].get("what_if_simulation", {})
            sim_uplift_val = sim.get("estimated_additional_revenue_inr", 0.0)
            business_health = evidence["revenue"].get("business_health", {})
            if isinstance(business_health, dict):
                identified_recoverable_inr = business_health.get("recoverable_opportunity_inr", 0.0) or 0.0

        state["estimated_recovery"] = {
            "total_estimated_recoverable_inr": round(total_recoverable_impact, 2),
            "estimated_recovery_from_prioritized_actions_inr": round(total_recoverable_impact, 2),
            "identified_recoverable_opportunity_inr": round(identified_recoverable_inr, 2),
            "total_actions_identified": len(prioritized),
            "simulated_uplift_inr": round(sim_uplift_val, 2),
            "note": (
                "All figures above are model-estimated recoverable amounts based on historical "
                "transaction patterns. They are projections, not confirmed or actual recovered revenue."
            ),
        }

        det_report = generate_deterministic_executive_report(user_query, evidence, prioritized)
        state["executive_summary"] = det_report["executive_summary"]

        raw_chunks: List[str] = []
        used_live_stream = False
        if prioritized:
            payload = {
                "user_query": user_query,
                "diagnosis_key_facts": analysis.get("key_facts", {}),
                "prioritized_actions": prioritized,
                "estimated_recovery": state["estimated_recovery"],
            }
            prompt_content = (
                f"Merchant Question: {user_query}\n\n"
                f"Structured Recovery Evidence & Ranked Actions:\n{json.dumps(payload, indent=2, default=str)}\n\n"
                f"Generate the final Executive Decision Briefing following the required format."
            )
            messages = [
                SystemMessage(content=EXECUTIVE_SYNTHESIS_PROMPT),
                HumanMessage(content=prompt_content),
            ]
            for delta, _prov, _mod, _is_done in stream_agent_llm(
                module_get_llm=get_llm,
                messages=messages,
                node_type="recovery",
                temperature=0.1,
                max_tokens=900,
            ):
                if delta:
                    used_live_stream = True
                    raw_chunks.append(delta)
                    emit_event("token", {"delta": delta})

        if used_live_stream:
            cleaned = _clean_llm_synthesis("".join(raw_chunks).strip())
            state["final_answer"] = cleaned if cleaned else det_report["final_answer"]
        else:
            det_text = det_report["final_answer"]
            state["final_answer"] = det_text
            for idx in range(0, len(det_text), 120):
                emit_event("token", {"delta": det_text[idx : idx + 120]})

        verification_bundle = {
            "diagnosis_key_facts": analysis.get("key_facts", {}),
            "evidence": evidence,
            "prioritized_actions": prioritized,
            "estimated_recovery": state["estimated_recovery"],
            "executive_summary": det_report.get("executive_summary", {}),
        }
        state["number_verification"] = verify_grounded_numbers(
            state.get("final_answer") or "",
            verification_bundle,
        )

        executed = list(state.get("executed_agents", []) or [])
        executed.append("recovery_agent")
        state["executed_agents"] = executed

        emit_event(
            "step",
            {
                "stage": "recovery",
                "status": "completed",
                "duration_ms": round((time.perf_counter() - t_rec) * 1000, 2),
            },
        )

        telemetry = get_llm_telemetry()
        state["provider_used"] = telemetry["provider_used"]
        state["fallback_triggered"] = telemetry["fallback_triggered"]
        state["llm_latency_ms"] = telemetry["llm_latency_ms"]
        state["llm_telemetry"] = telemetry

        total_duration_ms = round((time.perf_counter() - t_pipeline) * 1000, 2)
        final_payload = build_analysis_payload(
            query=user_query,
            result=state,
            duration_ms=total_duration_ms,
            request_id=request_id,
            trace_id=trace_id,
        )
        emit_event("complete", final_payload)
        return final_payload
    except AllLLMProvidersFailedError as exc:
        emit_event(
            "error",
            {
                "error": "ALL_LLM_PROVIDERS_FAILED",
                "detail": str(exc.message),
                "status_code": 503,
            },
        )
        return {}
    except Exception as exc:
        emit_event(
            "error",
            {
                "error": "INTERNAL_SERVER_ERROR",
                "detail": f"Streaming pipeline failed: {type(exc).__name__}",
                "status_code": 500,
            },
        )
        return {}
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

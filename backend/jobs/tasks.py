"""Executable Background Tasks for PayPilot Job Processing.

Implements asynchronous workflow execution routines for LangGraph diagnostics
and maintenance jobs.
"""

import logging
import time
from typing import Any, Dict, Optional

from backend.graph.run import build_analysis_payload, run_pipeline
from backend.observability.tracing import get_current_trace_context
from backend.storage.migrator import seed_database_from_csv
from backend.utils.redaction import summarize_query_safely

logger = logging.getLogger("paypilot.jobs.tasks")


def run_async_analysis_task(query: str, request_id: Optional[str] = None) -> Dict[str, Any]:
    """Executes the full PayPilot LangGraph multi-agent diagnostic analysis asynchronously."""
    start_time = time.perf_counter()
    cleaned_query = query.strip()
    safe_summary = summarize_query_safely(cleaned_query, max_chars=60)

    logger.info(f"[{request_id or 'job'}] Starting background analysis: '{safe_summary}'")

    result = run_pipeline(cleaned_query)
    duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
    trace_ctx = get_current_trace_context()
    trace_id = trace_ctx.trace_id if trace_ctx else None

    payload = build_analysis_payload(
        query=cleaned_query,
        result=result,
        duration_ms=duration_ms,
        request_id=request_id or "async_job",
        trace_id=trace_id,
    )

    logger.info(
        f"[{request_id or 'job'}] Background analysis finished in {duration_ms}ms | "
        f"Intent: '{payload['intent']}' | Provider: '{payload['provider_used']}' | "
        f"Agents: {payload['agents_participated']} | Actions: {len(payload['prioritized_actions'])}"
    )

    return payload


def run_database_migration_task(
    csv_path: Optional[str] = None,
    overwrite: bool = False,
) -> Dict[str, Any]:
    """Executes deterministic database migration/seeding in the background."""
    logger.info("Executing background database migration task...")
    return seed_database_from_csv(csv_path=csv_path, overwrite=overwrite)

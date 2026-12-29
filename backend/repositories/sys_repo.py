"""Repository for SysValue and JobExecutionLog tracking operations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Optional

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.db.models import JobExecutionLog, SysValue
from backend.schemas.transactions import SysValueTransactionInput


@dataclass(frozen=True)
class AIRuntimeConfig:
    """Resolved AI cost-control configuration (public.sysvalue overrides + config.py defaults)."""

    fast_model: str
    deep_model: str
    max_output_tokens_specialist: int
    max_output_tokens_summary: int
    max_output_tokens_chat: int
    thinking_budget_fast: int
    thinking_budget_deep: int
    macro_cache_ttl_hours: int
    chat_max_turns: int
    daily_reuse_enabled: bool


def _parse_bool_sysvalue(raw: Optional[str], default: bool) -> bool:
    if raw is None or not str(raw).strip():
        return default
    return str(raw).strip().lower() in ("true", "1", "yes", "on")


def get_ai_runtime_config(db: Optional[Session] = None) -> AIRuntimeConfig:
    """Resolve AI cost-control parameters from public.sysvalue with backend/config.py fallbacks."""
    settings = get_settings()
    overrides: dict[str, SysValue] = {}
    if db is not None:
        ai_keys = (
            "AI_FAST_MODEL",
            "AI_DEEP_MODEL",
            "AI_MAX_OUTPUT_TOKENS_SPECIALIST",
            "AI_MAX_OUTPUT_TOKENS_SUMMARY",
            "AI_MAX_OUTPUT_TOKENS_CHAT",
            "AI_THINKING_BUDGET_FAST",
            "AI_THINKING_BUDGET_DEEP",
            "AI_MACRO_CACHE_TTL_HOURS",
            "AI_CHAT_MAX_TURNS",
            "AI_DAILY_REUSE_ENABLED",
        )
        try:
            rows = list(db.scalars(select(SysValue).where(SysValue.name.in_(ai_keys))).all())
            overrides = {r.name: r for r in rows}
        except Exception:
            overrides = {}

    def _str(key: str, default: str) -> str:
        row = overrides.get(key)
        if row and row.strvalue and row.strvalue.strip():
            return row.strvalue.strip()
        return default

    def _int(key: str, default: int, minimum: int = 0) -> int:
        row = overrides.get(key)
        if row is not None:
            if row.numvalue is not None:
                return max(minimum, int(row.numvalue))
            if row.strvalue and row.strvalue.strip().isdigit():
                return max(minimum, int(row.strvalue.strip()))
        return max(minimum, int(default))

    reuse_row = overrides.get("AI_DAILY_REUSE_ENABLED")
    daily_reuse = (
        _parse_bool_sysvalue(reuse_row.strvalue, settings.ai_daily_reuse_enabled)
        if reuse_row is not None
        else settings.ai_daily_reuse_enabled
    )

    return AIRuntimeConfig(
        fast_model=_str("AI_FAST_MODEL", settings.gemini_fast_model),
        deep_model=_str("AI_DEEP_MODEL", settings.gemini_default_model),
        max_output_tokens_specialist=_int(
            "AI_MAX_OUTPUT_TOKENS_SPECIALIST", settings.ai_max_output_tokens_specialist, 64
        ),
        max_output_tokens_summary=_int("AI_MAX_OUTPUT_TOKENS_SUMMARY", settings.ai_max_output_tokens_summary, 64),
        max_output_tokens_chat=_int("AI_MAX_OUTPUT_TOKENS_CHAT", settings.ai_max_output_tokens_chat, 64),
        thinking_budget_fast=_int("AI_THINKING_BUDGET_FAST", settings.ai_thinking_budget_fast, 0),
        thinking_budget_deep=_int("AI_THINKING_BUDGET_DEEP", settings.ai_thinking_budget_deep, 0),
        macro_cache_ttl_hours=_int("AI_MACRO_CACHE_TTL_HOURS", settings.ai_macro_cache_ttl_hours, 0),
        chat_max_turns=_int("AI_CHAT_MAX_TURNS", settings.ai_chat_max_turns, 1),
        daily_reuse_enabled=daily_reuse,
    )


def get_sysvalues(db: Session) -> list[SysValue]:
    """Retrieve all configuration parameters in public.sysvalue."""
    stmt = select(SysValue).order_by(SysValue.name)
    return list(db.scalars(stmt).all())


def get_sysvalue(db: Session, name: str) -> Optional[SysValue]:
    """Retrieve single configuration parameter by key name."""
    return db.scalar(select(SysValue).where(SysValue.name == name))


def upsert_sysvalue(db: Session, item: SysValueTransactionInput) -> SysValue:
    """Create or update a sysvalue record."""
    record = get_sysvalue(db, item.name)
    d_obj = datetime.fromisoformat(item.datevalue).date() if item.datevalue else None

    if record:
        record.type = item.type
        record.strvalue = item.strvalue
        record.numvalue = item.numvalue
        record.datevalue = d_obj
        record.description = item.description or record.description
        db.commit()
        db.refresh(record)
        return record

    new_record = SysValue(
        name=item.name,
        type=item.type,
        strvalue=item.strvalue,
        numvalue=item.numvalue,
        datevalue=d_obj,
        description=item.description,
    )
    db.add(new_record)
    db.commit()
    db.refresh(new_record)
    return new_record


def delete_sysvalue(db: Session, name: str) -> bool:
    """Delete a configuration parameter."""
    record = get_sysvalue(db, name)
    if record:
        db.delete(record)
        db.commit()
        return True
    return False


def get_job_execution_logs(db: Session, limit: int = 50) -> list[JobExecutionLog]:
    """Retrieve recent Cloud Run Job and pipeline execution logs."""
    stmt = select(JobExecutionLog).order_by(desc(JobExecutionLog.started_at), desc(JobExecutionLog.id)).limit(limit)
    return list(db.scalars(stmt).all())


def create_job_execution_log(
    db: Session,
    job_name: str,
    trigger_source: str,
    status_val: str = "RUNNING",
    global_today: Optional[date] = None,
    details: Optional[dict[str, Any]] = None,
) -> JobExecutionLog:
    """Record initiation of a daily batch or pipeline job."""
    log_entry = JobExecutionLog(
        job_name=job_name,
        trigger_source=trigger_source,
        started_at=datetime.now(timezone.utc),
        status=status_val,
        global_today=global_today,
        details=details or {},
    )
    db.add(log_entry)
    db.commit()
    db.refresh(log_entry)
    return log_entry


def update_job_execution_log(
    db: Session,
    log_id: int,
    status_val: str,
    completed_at: Optional[datetime] = None,
    details: Optional[dict[str, Any]] = None,
    error_message: Optional[str] = None,
) -> Optional[JobExecutionLog]:
    """Record completion or failure of a job execution log."""
    log_entry = db.scalar(select(JobExecutionLog).where(JobExecutionLog.id == log_id))
    if not log_entry:
        return None

    log_entry.status = status_val
    log_entry.completed_at = completed_at or datetime.now(timezone.utc)
    if details:
        current_details = dict(log_entry.details or {})
        current_details.update(details)
        log_entry.details = current_details
    if error_message:
        log_entry.error_message = error_message

    db.commit()
    db.refresh(log_entry)
    return log_entry

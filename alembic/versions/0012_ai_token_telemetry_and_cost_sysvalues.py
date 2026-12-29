"""Add AI token telemetry columns and seed AI cost-control sysvalue parameters.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-29
"""

from __future__ import annotations

from typing import Optional, Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0012"
down_revision: Union[str, None] = "0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

AI_SYSVALUE_SEEDS: list[tuple[str, str, Optional[str], Optional[float], str]] = [
    (
        "AI_FAST_MODEL",
        "STRING",
        "gemini-4-hydrogen",
        None,
        "Fast-tier Gemini model for technical, risk, executive summary, portfolio commentary, and chat.",
    ),
    (
        "AI_DEEP_MODEL",
        "STRING",
        "gemini-4-neon",
        None,
        "Deep-tier Gemini model for search-grounded fundamental and macro research.",
    ),
    (
        "AI_MAX_OUTPUT_TOKENS_SPECIALIST",
        "NUMBER",
        None,
        1500.0,
        "Output token safety ceiling (max_output_tokens) for specialist analyst calls.",
    ),
    (
        "AI_MAX_OUTPUT_TOKENS_SUMMARY",
        "NUMBER",
        None,
        900.0,
        "Output token safety ceiling (max_output_tokens) for executive summary and portfolio commentary.",
    ),
    (
        "AI_MAX_OUTPUT_TOKENS_CHAT",
        "NUMBER",
        None,
        1000.0,
        "Output token safety ceiling (max_output_tokens) for contextual agent chat replies.",
    ),
    (
        "AI_THINKING_BUDGET_FAST",
        "NUMBER",
        None,
        256.0,
        "Internal thinking token budget for Fast-tier Gemini calls.",
    ),
    (
        "AI_THINKING_BUDGET_DEEP",
        "NUMBER",
        None,
        1024.0,
        "Internal thinking token budget for Deep-tier Gemini calls.",
    ),
    (
        "AI_MACRO_CACHE_TTL_HOURS",
        "NUMBER",
        None,
        24.0,
        "Hours a live MACRO workbench run remains fresh for Stock Committee macro reuse without search grounding.",
    ),
    (
        "AI_CHAT_MAX_TURNS",
        "NUMBER",
        None,
        8.0,
        "Maximum recent conversation messages included in contextual agent chat prompts.",
    ),
    (
        "AI_DAILY_REUSE_ENABLED",
        "STRING",
        "true",
        None,
        "When 'true', Stock Committee and Macro runs reuse today's live run unless force_refresh is set.",
    ),
]


def _has_column(inspector: sa.Inspector, table_name: str, col_name: str) -> bool:
    return any(col["name"] == col_name for col in inspector.get_columns(table_name))


def upgrade() -> None:
    """Add nullable token telemetry columns and seed AI_* sysvalue defaults."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "agent_committee_runs" in existing_tables:
        for col_name in ("prompt_tokens", "output_tokens", "thinking_tokens", "total_tokens"):
            if not _has_column(inspector, "agent_committee_runs", col_name):
                op.add_column("agent_committee_runs", sa.Column(col_name, sa.Integer(), nullable=True))

    if "agent_analyst_outputs" in existing_tables:
        for col_name in ("prompt_tokens", "output_tokens", "thinking_tokens", "total_tokens"):
            if not _has_column(inspector, "agent_analyst_outputs", col_name):
                op.add_column("agent_analyst_outputs", sa.Column(col_name, sa.Integer(), nullable=True))
        if not _has_column(inspector, "agent_analyst_outputs", "model_used"):
            op.add_column("agent_analyst_outputs", sa.Column("model_used", sa.String(length=64), nullable=True))

    if "sysvalue" in existing_tables:
        if bind.dialect.name == "postgresql":
            name_col = next((c for c in inspector.get_columns("sysvalue") if c["name"] == "name"), None)
            col_len = getattr(name_col["type"], "length", None) if name_col else None
            if col_len is not None and col_len < 64:
                op.alter_column(
                    "sysvalue",
                    "name",
                    existing_type=sa.String(length=col_len),
                    type_=sa.String(length=64),
                    existing_nullable=False,
                )
        sysvalue_table = "public.sysvalue" if bind.dialect.name == "postgresql" else "sysvalue"
        for name, val_type, str_val, num_val, desc in AI_SYSVALUE_SEEDS:
            exists = bind.execute(
                sa.text(f"SELECT 1 FROM {sysvalue_table} WHERE name = :name LIMIT 1"),
                {"name": name},
            ).scalar()
            if not exists:
                bind.execute(
                    sa.text(
                        f"""
                        INSERT INTO {sysvalue_table} (name, type, strvalue, numvalue, description)
                        VALUES (:name, :type, :strvalue, :numvalue, :description)
                        """
                    ),
                    {
                        "name": name,
                        "type": val_type,
                        "strvalue": str_val,
                        "numvalue": num_val,
                        "description": desc,
                    },
                )


def downgrade() -> None:
    """Remove seeded AI_* sysvalues and drop token telemetry columns."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "sysvalue" in existing_tables:
        sysvalue_table = "public.sysvalue" if bind.dialect.name == "postgresql" else "sysvalue"
        for name, _, _, _, _ in AI_SYSVALUE_SEEDS:
            bind.execute(
                sa.text(f"DELETE FROM {sysvalue_table} WHERE name = :name"),
                {"name": name},
            )

    if "agent_analyst_outputs" in existing_tables:
        for col_name in ("model_used", "total_tokens", "thinking_tokens", "output_tokens", "prompt_tokens"):
            if _has_column(inspector, "agent_analyst_outputs", col_name):
                op.drop_column("agent_analyst_outputs", col_name)

    if "agent_committee_runs" in existing_tables:
        for col_name in ("total_tokens", "thinking_tokens", "output_tokens", "prompt_tokens"):
            if _has_column(inspector, "agent_committee_runs", col_name):
                op.drop_column("agent_committee_runs", col_name)

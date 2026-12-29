# Walkthrough — Epic 1.2: AI Analysis Cost Optimization (Option B)

**Project**: `Alpha_Insight`  
**Milestone**: Epic 1.2  
**PRD**: [Epics/1.2/PRD.md](file:///c:/Users/ferri/devt/Alpha_Insight/Epics/1.2/PRD.md)  
**Implementation Plan**: [Epics/1.2/IMPLEMENTATION_PLAN.md](file:///c:/Users/ferri/devt/Alpha_Insight/Epics/1.2/IMPLEMENTATION_PLAN.md)  
**Audit Status**: `[UAT PASSED]` — Full 3-Tier CI-Parity Gate passed with exit code `0`.

---

## 1. PRD Requirement-to-Code Mapping

| PRD Section | Deliverable | Implemented File(s) |
| :--- | :--- | :--- |
| **3.1 Hybrid Config** | Alembic `0012` seeding 10 `AI_*` keys in `public.sysvalue` + `Settings` fallback defaults + `get_ai_runtime_config(db)` | [0012_ai_token_telemetry_and_cost_sysvalues.py](file:///c:/Users/ferri/devt/Alpha_Insight/alembic/versions/0012_ai_token_telemetry_and_cost_sysvalues.py), [config.py](file:///c:/Users/ferri/devt/Alpha_Insight/backend/config.py), [sys_repo.py](file:///c:/Users/ferri/devt/Alpha_Insight/backend/repositories/sys_repo.py) |
| **3.2 Length Rules, Thinking Budgets & Caps** | Conciseness prompt rules, `max_output_tokens`, `thinking_config` with fallback, and `MAX_TOKENS` warning log | [prompt_builder.py](file:///c:/Users/ferri/devt/Alpha_Insight/backend/services/prompt_builder.py), [agent_orchestrator.py](file:///c:/Users/ferri/devt/Alpha_Insight/backend/services/agent_orchestrator.py) |
| **3.3 2-Tier Model Routing** | `_resolve_role_model` routing Fast roles (`technical`, `risk`, `executive_summary`, `portfolio_commentary`, `chat`) to `AI_FAST_MODEL` (`gemini-4-hydrogen`) and Deep roles (`fundamental`, `macro*`) to `AI_DEEP_MODEL` (`gemini-4-neon`) | [agent_orchestrator.py](file:///c:/Users/ferri/devt/Alpha_Insight/backend/services/agent_orchestrator.py) |
| **3.4 Selective Search Grounding** | Disabled on Sector `technical`/`risk`, disabled on Sector `fundamental`/`macro` when RSS headlines exist, disabled on Stock `macro` when a fresh `MACRO` run exists within `AI_MACRO_CACHE_TTL_HOURS`, and gated on `/api/analyze` modules | [agent_orchestrator.py](file:///c:/Users/ferri/devt/Alpha_Insight/backend/services/agent_orchestrator.py), [committee_repo.py](file:///c:/Users/ferri/devt/Alpha_Insight/backend/repositories/committee_repo.py), [committee.py](file:///c:/Users/ferri/devt/Alpha_Insight/backend/api/v1/committee.py), [research.py](file:///c:/Users/ferri/devt/Alpha_Insight/backend/api/v1/research.py) |
| **3.5 Input & Chat Compaction** | `_compact_json`, role-filtered prompt history, removed `recent_candles`, headline-only Stock `executive_summary`, `max_turns` chat window, and pruned `onContextUpdate` payloads in UI views | [prompt_builder.py](file:///c:/Users/ferri/devt/Alpha_Insight/backend/services/prompt_builder.py), [committee_repo.py](file:///c:/Users/ferri/devt/Alpha_Insight/backend/repositories/committee_repo.py), [AnalystCommitteeView.tsx](file:///c:/Users/ferri/devt/Alpha_Insight/frontend/src/components/research/AnalystCommitteeView.tsx), [MacroeconomicsView.tsx](file:///c:/Users/ferri/devt/Alpha_Insight/frontend/src/components/research/MacroeconomicsView.tsx), [IndustrySectorView.tsx](file:///c:/Users/ferri/devt/Alpha_Insight/frontend/src/components/research/IndustrySectorView.tsx) |
| **3.6 Daily Reuse Guard** | Generalized `find_today_live_run`, `force_refresh` flag on `/committee/run` and `/committee/macro/run`, plus `Force Refresh` checkbox and reuse notice in UI | [committee_repo.py](file:///c:/Users/ferri/devt/Alpha_Insight/backend/repositories/committee_repo.py), [committee.py](file:///c:/Users/ferri/devt/Alpha_Insight/backend/api/v1/committee.py), [committee.py (schemas)](file:///c:/Users/ferri/devt/Alpha_Insight/backend/schemas/committee.py), [AnalystCommitteeView.tsx](file:///c:/Users/ferri/devt/Alpha_Insight/frontend/src/components/research/AnalystCommitteeView.tsx), [MacroeconomicsView.tsx](file:///c:/Users/ferri/devt/Alpha_Insight/frontend/src/components/research/MacroeconomicsView.tsx) |
| **3.7 Token Telemetry & UI Badge** | Nullable token columns + `model_used` on ORM models, `usage_metadata` extraction/persistence, `TokenUsageDTO`, and shared `TokenUsageBadge` in `AnalystOutputPanel` and `IndustrySectorView` | [models.py](file:///c:/Users/ferri/devt/Alpha_Insight/backend/db/models.py), [TokenUsageBadge.tsx](file:///c:/Users/ferri/devt/Alpha_Insight/frontend/src/design-system/components/TokenUsageBadge.tsx), [AnalystOutputPanel.tsx](file:///c:/Users/ferri/devt/Alpha_Insight/frontend/src/design-system/components/AnalystOutputPanel.tsx), [IndustrySectorView.tsx](file:///c:/Users/ferri/devt/Alpha_Insight/frontend/src/components/research/IndustrySectorView.tsx) |
| **3.8 CI/CD Branch Promotion Policy** | `Tier 0: Branch Promotion Policy` (`branch-promotion-guard`) enforcing `feature/local -> dev` and `dev -> main` only | [ci-gate.yml](file:///c:/Users/ferri/devt/Alpha_Insight/.github/workflows/ci-gate.yml), [test_epic_1_2_ai_cost_optimization.py](file:///c:/Users/ferri/devt/Alpha_Insight/tests/backend/test_epic_1_2_ai_cost_optimization.py) |

---

## 2. Full CI-Parity Verification Results

| Gate / Tier | Command | Result |
| :--- | :--- | :--- |
| **Tier 1 (Lint)** | `uv run ruff check .` | Passed (`All checks passed!`) |
| **Tier 1 (Format)** | `uv run ruff format --check .` | Passed (`170 files already formatted`) |
| **Tier 2 (Python Types)** | `uv run mypy backend` | Passed (`0 issues in 50 source files`) |
| **Tier 2 (Frontend Types)** | `npx.cmd tsc --noEmit` | Passed (`0 errors`) |
| **Tier 3 (Backend Tests)** | `uv run pytest` | Passed (`160 passed`, including 7 new tests in [test_epic_1_2_ai_cost_optimization.py](file:///c:/Users/ferri/devt/Alpha_Insight/tests/backend/test_epic_1_2_ai_cost_optimization.py)) |
| **Tier 3 (Frontend Tests)** | `npx.cmd vitest run` | Passed (`23/23` files, `135/135` tests, including 2 new tests in [epic_1_2_ai_cost_optimization.test.tsx](file:///c:/Users/ferri/devt/Alpha_Insight/tests/frontend/epic_1_2_ai_cost_optimization.test.tsx)) |

---

## 3. Audit Notes & Deployment Checklist

- **Hardcoding / DRY Check**: No magic numbers or hardcoded URLs introduced; all cost parameters resolve from `public.sysvalue` with `backend/config.py` defaults. `TokenUsageBadge`, `find_today_live_run`, `_compact_json`, and `get_ai_runtime_config` are shared across all consumers.
- **Missing Items**: None. All Epic 1.2 requirements are implemented and verified.
- **Database Migration Step**: Run `uv run alembic upgrade head` against your active PostgreSQL database (`4leafclover_dev` / `4leafclover_uat` / `4leafclover`) before starting the updated backend so migration `0012` adds the token columns and seeds the `AI_*` `sysvalue` rows.

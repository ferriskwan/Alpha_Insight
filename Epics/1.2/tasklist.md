# Task List — Epic 1.2: AI Analysis Cost Optimization (Option B)

**Implementation Plan**: [Epics/1.2/IMPLEMENTATION_PLAN.md](file:///c:/Users/ferri/devt/Alpha_Insight/Epics/1.2/IMPLEMENTATION_PLAN.md)  
**Execution Mode**: Single-Engineering Thread Mode (`logic-generator` -> `deterministic-resolver` -> `spec-orchestrator`)

---

## Tasks

- [x] **1. Database Migration, ORM Models & AI Runtime Config**
  - Created `alembic/versions/0012_ai_token_telemetry_and_cost_sysvalues.py` (adds nullable token columns + `model_used` and seeds 10 `AI_*` sysvalue rows idempotently).
  - Updated `AgentCommitteeRun` and `AgentAnalystOutput` in `backend/db/models.py`.
  - Added typed fallback defaults in `backend/config.py`.
  - Added `AIRuntimeConfig` dataclass and `get_ai_runtime_config(db)` in `backend/repositories/sys_repo.py`.

- [x] **2. Backend Schemas & Repository Helpers**
  - Added `TokenUsageDTO`, `force_refresh`, `reused_today_run`, `reused_message`, `model_used` in `backend/schemas/committee.py`.
  - Updated `backend/repositories/committee_repo.py`: dropped `recent_candles`, generalized `find_today_live_run`, added `has_fresh_live_macro_run`, added `serialize_token_usage`, and persisted token counts + `model_used`.

- [x] **3. Prompt Compaction & AI Orchestrator Routing**
  - Replaced indented JSON with `_compact_json`, added output length rules, `use_cached_macro_only`, and chat `max_turns` in `backend/services/prompt_builder.py`.
  - Updated `backend/services/agent_orchestrator.py`: added `_resolve_role_model` (2-tier Gemini routing), `_extract_gemini_token_usage` / `_extract_kimi_token_usage` / `_aggregate_token_usage`, `_filter_past_outputs_for_role`, `max_output_tokens` + `thinking_budget` + `MAX_TOKENS` logging in `_call_gemini_sync`, headline-only Stock executive summary, selective search grounding for Sector/Stock/`/api/analyze`, and Fast-tier Portfolio Commentary + Chat.

- [x] **4. API Routes Wiring**
  - Updated `backend/api/v1/committee.py`: wired `get_ai_runtime_config(db)`, same-day reuse guard with `force_refresh` on `/run` and `/macro/run`, fresh macro cache check, and `token_usage` DTOs across all committee/macro/chat endpoints.
  - Updated `backend/api/v1/research.py`: passed `ai_config=get_ai_runtime_config(db)` into `run_sector_committee_orchestration`.

- [x] **5. Frontend Types, Shared Token Badge & UI Views**
  - Updated `frontend/src/types/api.ts` and `frontend/src/services/apiClient.ts` with `TokenUsageDTO`, `force_refresh`, `reused_today_run`, `reused_message`, and `model_used`.
  - Created reusable `frontend/src/design-system/components/TokenUsageBadge.tsx` and exported from `design-system/index.ts`; integrated in `AnalystOutputPanel.tsx` and `IndustrySectorView.tsx`.
  - Added `Force Refresh` checkbox, reuse notice, and pruned `onContextUpdate` payloads in `AnalystCommitteeView.tsx`, `MacroeconomicsView.tsx`, and `IndustrySectorView.tsx`.

- [x] **6. Unit & Integration Tests**
  - Created `tests/backend/test_epic_1_2_ai_cost_optimization.py` (7 tests passing).
  - Created `tests/frontend/epic_1_2_ai_cost_optimization.test.tsx` (2 tests passing).
  - Resolved 2 regression assertions in `tests/backend/test_committee_and_notes.py` (kept `referenced_output_ids` linking all prior run IDs while role-filtering LLM prompts; honored explicit non-default model overrides in contextual chat).

- [x] **7. Refactoring, Full CI-Parity Gate & Walkthrough**
  - Tier 1: `uv run ruff check .` and `uv run ruff format --check .` passed (0 issues, 170 files formatted).
  - Tier 2: `uv run mypy backend` (0 issues in 50 files) and `npx.cmd tsc --noEmit` (0 errors) passed.
  - Tier 3: `uv run pytest` (160/160 passed) and `npx.cmd vitest run` (23/23 files, 135/135 tests passed).
  - Generated `Epics/1.2/WALKTHROUGH.md`.

- [x] **8. CI/CD Branch Promotion Policy & `dev` Alignment**
  - Added `Tier 0: Branch Promotion Policy` (`branch-promotion-guard`) to `.github/workflows/ci-gate.yml` enforcing `feature -> dev` and `dev -> main` only.
  - Updated `Epics/1.2/PRD.md`, `IMPLEMENTATION_PLAN.md`, `WALKTHROUGH.md`, and added unit test coverage in `tests/backend/test_epic_1_2_ai_cost_optimization.py`.

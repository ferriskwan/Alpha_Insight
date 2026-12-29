# Product Requirements Document (PRD) — Epic 1.2.1: Full AI Cost Optimization (Option C)

**Project**: `Alpha_Insight`  
**Milestone**: Epic 1.2.1 (Follow-up to Epic 1.2)  
**Status**: Draft / Backlog (Pending Epic 1.2 Completion & Explicit User Sign-off)  
**Scope Classification**: `[SCOPE: MAJOR_ARCHITECTURAL]` (Single/Dual-call Economy orchestration mode, Gemini Explicit Context Caching, and Admin Token Cost Analytics view)

---

## 1. Objective

Build on Epic 1.2's token controls, model tiering, reuse guard, and telemetry to deliver the remaining **Option C** structural cost optimizations:
1. **Consolidated "Economy Mode" Orchestration (1–2 LLM Calls Instead of 5)**: Reduce Stock Committee and Sector Committee from 5 separate LLM calls down to 1–2 structured JSON calls, eliminating repeated system prompt boilerplate and cross-call overhead.
2. **Gemini Explicit Context Caching**: Cache large static prompt prefixes and multi-turn chat screen contexts on Gemini's Context Caching API when eligible, reducing repeated input token billing across chat turns and same-day runs.
3. **Token & Cost Analytics Dashboard**: Surface historical token consumption and estimated USD cost per feature, model, and symbol in the Admin suite using the telemetry persisted in Epic 1.2.

---

## 2. Dependency on Epic 1.2

Epic 1.2.1 assumes the following Epic 1.2 deliverables are already in place:
- `public.sysvalue` AI configuration resolver (`get_ai_runtime_config`).
- Token usage columns (`prompt_tokens`, `output_tokens`, `thinking_tokens`, `total_tokens`, `model_used`) on `agent_committee_runs` and `agent_analyst_outputs`.
- Compact JSON prompt builders and 2-tier model routing (`AI_FAST_MODEL` / `AI_DEEP_MODEL`).

---

## 3. Planned Scope

### 3.1 Consolidated "Economy Mode" for Stock & Sector Committee

Provide an analysis execution mode selectable via `public.sysvalue` (`AI_COMMITTEE_EXECUTION_MODE`: `standard` | `economy`) and optionally toggleable in the UI (`Economy` vs `Deep Committee`):

- **Standard Mode (from Epic 1.2)**: 5 segregated calls (4 analysts + headline-only Executive Summary).
- **Economy Mode (New in Epic 1.2.1)**:
  - **Call 1 (Fast Tier, Structured JSON, `use_search_grounding=False`)**: Synthesizes `technical`, `risk`, and (when a fresh `MACRO` run exists) `macro` in a single JSON response with strict per-role keys (`directional_bias`, `confidence_score`, `trend_status`, `summary_headline`, `markdown_output`).
  - **Call 2 (Deep Tier, `use_search_grounding=True`)**: Synthesizes `fundamental` (and `macro` only if no fresh `MACRO` run exists) + consolidates `executive_summary` in a single structured JSON response.
  - **Result Persistence**: Parses the JSON responses back into the exact same 5 `AgentAnalystOutput` rows (`executive_summary`, `technical`, `fundamental`, `macro`, `risk`) so all existing UI tabs, historical output lookbacks, and Investment Notes linking work identically.
  - **Expected Savings**: Cuts Stock/Sector Committee from **5 calls -> 2 calls** (or **1 call** when search grounding is not needed, such as Sector Committee with RSS news), reducing total tokens by an additional ~40–60% beyond Epic 1.2.

### 3.2 Gemini Context Caching for Multi-Turn Chat & Shared Prefixes

- For long-running `FloatingAgentChat` sessions (or when `displayed_context` + system instructions exceed Gemini's minimum cacheable token threshold), optionally create a short-TTL Gemini `CachedContent` resource keyed by `(user_id, symbol, run_id)` and reuse it across follow-up turns.
- Controlled by `public.sysvalue` keys: `AI_CONTEXT_CACHE_ENABLED` (`true`/`false`) and `AI_CONTEXT_CACHE_TTL_MINUTES` (default `15`).
- Automatic fallback to standard uncached requests if the payload is below the provider's minimum cache threshold or if caching returns an error.

### 3.3 Admin AI Token & Cost Analytics Panel

- New read-only API endpoint `GET /api/v1/admin/ai-usage` (Admin RBAC) aggregating `agent_committee_runs` and `agent_analyst_outputs` by:
  - Time window (`7D`, `30D`, `90D`, `ALL`),
  - Feature / symbol type (`Stock Committee`, `Sector Committee`, `Macroeconomics`, `Portfolio Commentary`),
  - Model (`gemini-4-neon`, `gemini-4-hydrogen`, `kimi-k2-0711-preview`, etc.).
- Estimated USD cost calculation using configurable per-1M-token rate entries stored in `public.sysvalue` (no hardcoded pricing).
- Compact summary table and daily token trend bar chart embedded inside the Admin suite (`AdminPanel`), adhering to the White Paper design system.

---

## 4. Success Criteria

1. **Economy Mode Parity**: Running a Stock or Sector Committee in `economy` mode produces all 5 persisted `AgentAnalystOutput` records with valid biases, confidence scores, headlines, and Markdown bodies using at most 2 LLM calls.
2. **Additional Token Reduction**: `economy` mode reduces total tokens per Stock Committee run by at least **40%** compared to Epic 1.2 `standard` mode (cumulative ~70–80% reduction vs pre-Epic 1.2).
3. **Graceful Cache Fallback**: If Gemini context caching is unavailable or payload size is below minimum threshold, contextual chat falls back cleanly with zero user-facing errors.
4. **Cost Visibility**: Administrators can view 7D/30D token totals, call counts, and estimated spend per model and workflow in the Admin panel.

---

## 5. Open Design Questions (To Be Finalized When Starting Epic 1.2.1)

1. Should `economy` mode become the default for Stock and Sector Committee, or remain an opt-in toggle (`Economy` vs `Deep Committee`) in the toolbar?
2. Should contextual chat token usage also be persisted on `agent_chat_messages` so chat spend appears in the Admin AI Usage dashboard?
3. What model-specific per-1M-token USD pricing keys should be seeded in `public.sysvalue` for estimated cost reporting?

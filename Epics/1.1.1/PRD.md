# Product Requirements Document (PRD) — Epic 1.1.1: Transactions, Industry/Sector Redesign & Responsive Reflow

**Project**: `Alpha_Insight`  
**Milestone**: Epic 1.1.1  
**Status**: Pending Explicit User Sign-off (`proceed`)  
**Scope Classification**: `[SCOPE: MINOR_ISOLATED]` (Frontend presentation, responsive container layout across `IndustrySectorView.tsx`, `App.tsx`, and associated tests)

---

## 1. Objective

Epic 1.1.1 addresses tool enhancements and UI refinements across three core areas, plus responsive layout optimization for split-screen workflows:
1. **Transactions View**: Introduce the **Invested Amount (`Inv Amt`)** aggregation metric in the grouped transactions table and multi-currency footer summaries ($\text{Total Buy Consideration} - \text{Total Sell Consideration}$). *(Completed & Verified)*
2. **Portfolio Overview Refinements**: Smart Space Reflow (moving Commentary below charts when width $< 1400$px), whitespace optimization, and integer currency formatting without decimals. *(Completed & Verified)*
3. **By Industry / Sector Research Suite**:
   - 2-column workstation layout in full pane:
     - **Top Left**: Feature-rich **GICS Sector Performance Heatmap** integrating Relative Rotation measures and RRG formula popup.
     - **Bottom Left**: **Charts & Technicals** with **Multi-Index Relative % Performance Comparison** and **Single Sector Candlestick**.
     - **Top Right**: **Sector Committee Synthesis** with historical `<Date>` run stepper & dropdown.
     - **Bottom Right**: **Cited Sector News & Feed** panel.
   - **Split View Adaptive 1-Column Layout (New Enhancement)**:
     - When the tool is being used via **Split View** (`splitMode !== 'single'`) or in constrained width environments ($< 1100$px), automatically change the 2-column display to a **1-column display**.
     - All 4 sections reflow into a clean, vertical single-column stack:
       1. **GICS Sector Performance Heatmap** (Full Width)
       2. **Charts & Technicals** (Full Width)
       3. **Sector Committee Synthesis** (Full Width, below the charts)
       4. **Cited Sector News & Feed** (Full Width, at bottom)
     - Add explicit layout switcher (`Auto` / `1 Column` / `2 Columns`) in the toolbar for user preference control.

---

## 2. Scope Item Breakdown

### Area A: Transactions "Inv Amt" Aggregation *(Completed)*
- **File**: `frontend/src/components/portfolio/TransactionsView.tsx`
- Calculated $\text{invAmt} = \text{buyConsideration} - \text{sellConsideration}$. Positioned between `Bal` and `Realized` with `Bal` color tokens.

### Area B: Portfolio Overview Refinements *(Completed)*
- **File**: `frontend/src/components/portfolio/PortfolioOverview.tsx`
- Responsive space ascertainment with layout modes (`Auto`, `Stacked`, `Side-by-Side`), zero decimals on currency KPI cards and holdings.

### Area C: [By Industry/Sector] Split View Adaptive 1-Column Layout *(Current Enhancement)*
- **Files**:
  - `frontend/src/components/research/IndustrySectorView.tsx`
  - `frontend/src/App.tsx`
  - `tests/frontend/epic_1_1_1.test.tsx`
- **Specification**:
  1. **Split View Awareness**:
     - Pass `isSplitView={splitMode !== 'single'}` from `App.tsx` into `IndustrySectorView`.
     - Mount a `ResizeObserver` on `IndustrySectorView` container to ascertain actual pixel width ($< 1100$px).
  2. **1-Column Reflow Structure**:
     - When `isSplitView` is true or container width $< 1100$px (or when layout mode is set to `'1-col'`), restructure the layout into a single column (`grid-cols-1`).
     - Display sequence:
       - **Top**: Column 1 items: GICS Sector Performance Heatmap, followed by Charts & Technicals.
       - **Bottom**: Column 2 items: Sector Committee Synthesis, followed by Cited Sector News & Feed.
     - When `isSplitView` is false and container width $\ge 1100$px (in `'2-col'` or `'auto'`), display the side-by-side 2-column layout.
  3. **Toolbar Layout Toggle**:
     - Provide optional layout pills (`Auto`, `1 Col`, `2 Col`) in the header toolbar next to the sector selector, with active state styling.

---

### Area E: [Transactions -> Costs] Grouping & Aggregation *(New Scope)*
- **Files**:
  - `frontend/src/components/portfolio/TransactionsView.tsx`
  - `tests/frontend/transactions_capital_cost_crud.test.tsx`
- **Specification**:
  1. **Default View Mode**:
     - `costViewMode` defaults to `'list'` (flat table mode).
     - Persists user selection in `localStorage` under `alpha_insight_cost_view_mode`.
  2. **Grouping Dimensions**:
     - Candidate fields: `cost_type` (Cost Type), `currency` (Currency), `date` (Date).
     - Initial active group-by chips when switching to `'grouped'` mode: `[ Cost Type ] -> [ Currency ]` (with `[ + Date ]` in `Available:`).
     - Drag-to-reorder, left/right nudging, remove (`x`), and add (`+`) dynamic chip controls matching Trades and Capital.
     - `Reset` restores default grouping hierarchy.
  3. **Ascending Hierarchy Sorting**:
     - Groups are sorted in ascending alphabetical/chronological order strictly following the active grouping sequence.
     - Child cost records within each group are sorted chronologically by date.
  4. **Multi-Currency Header Subtotals**:
     - Group headers display record count (e.g. `7 costs`) and sum of amounts per currency (e.g. `Total: -$849.00 SGD`).
     - Rendered in bold monospace with red tokens reflecting cash deductions.
  5. **Collapsible Hierarchy**:
     - Individual groups expand/collapse via header chevron (`ChevronDown` / `ChevronRight`).
     - Global `Collapse All` / `Expand All` toggle button.
     - Collapsed state tracking per group key.

---

---

### Area F: [Transactions -> Costs] Dynamic Cost Type Combobox (Free Text Entry & Distinct Extraction) *(New Enhancement)*
- **Files**:
  - `frontend/src/components/portfolio/TransactionsView.tsx`
  - `tests/frontend/transactions_capital_cost_crud.test.tsx`
- **Specification**:
  1. **Dynamic Distinct Cost Types Derivation**:
     - Compute a memoized distinct list of cost types from loaded records (`costs.map(c => c.cost_type)`).
     - Merge with standard baseline options (`Commission`, `Borrow Fee`, `Platform Fee`, `Margin Cost`, `SEC Fee`, `FINRA TAF`, `Stamp Duty`, `Exchange Fee`, `Other`).
     - Deduplicate case-insensitively and sort alphabetically.
  2. **Native Combobox Interaction (Input with Datalist)**:
     - Replace rigid `<select>` dropdowns in both the **New Cost Modal** and **Edit Cost Modal** with an `<input list="cost-types-datalist" ... />` backed by a `<datalist id="cost-types-datalist">`.
     - Clicking or focusing the input allows selecting any existing distinct cost type.
     - Typing into the input filters options or allows freely entering any new custom cost type (e.g. `Margin Cost`).
  3. **Preserve User Casing**:
     - Value is saved with the exact casing keyed in by the user.
     - Enforce `required` validation and maximum length of 32 characters (`VARCHAR(32)`).
  4. **Dynamic Grouping Integration**:
     - In Grouped mode, newly keyed cost types automatically form distinct group rows, calculate currency subtotals, and sort in ascending order.

## 3. Success Criteria

1. **Split View Behavior**:
   - When the app is in Split View (`Split 50 / 50`, `Split 30 / 70`, `Split 70 / 30`), `IndustrySectorView` renders in a **1-column display** with zero squashed content.
   - Heatmap and Charts & Technicals render at full pane width on top.
   - Sector Committee Synthesis and Cited Sector News & Feed render at full pane width below.
2. **Single Pane Behavior**:
   - When the app is in Single Pane mode (`100%`) on standard/large displays ($\ge 1100$px), `IndustrySectorView` renders in its spacious **2-column layout** (Heatmap & Charts on left; Committee & News on right).
3. **Manual Override**:
   - User can manually switch between `Auto`, `1 Col`, and `2 Col` via toolbar toggles.
4. **Capital Grouping & Aggregation**:
   - `[Transactions] -> "Capital"` defaults to `List` mode on initial load.
   - Switching to `Grouped` mode renders toolbar with active chips `[ Broker ]`, `[ Account Type ]`, `[ Currency ]` and available chip `[ + Date ]`.
   - Group headers display record count, deposits sum, withdrawals sum, and net amount sum cleanly segmented per currency.
   - Individual group rows can be collapsed/expanded, and `Collapse All` / `Expand All` operates across all groups.
   - Adding `Date` to grouping partitions records by date within broker/account/currency.
5. **Costs Grouping & Aggregation**:
   - `[Transactions] -> "Costs"` defaults to `List` mode on initial load.
   - Switching to `Grouped` mode renders toolbar with active chips (`Cost Type`, `Currency`) and available chip (`+ Date`).
   - Groups are sorted in ascending order following the active grouping sequence.
   - Group headers display cost count and total amount sum cleanly segmented per currency.
   - Collapsing, expanding, and chip reordering function identically to Trades and Capital.
7. **Dynamic Cost Type Combobox**:
   - The Cost Type input in both New Cost and Edit Cost modals accepts free-text entry while offering an autocomplete datalist of all distinct cost types in `trans_cost`.
   - Users can key in a new cost type (e.g. `Margin Cost`), submit the form, and have the record persisted with exact casing.
   - Newly created cost types are dynamically reflected in the combobox datalist for subsequent cost creations/edits.
   - Newly added cost types group and aggregate correctly in the grouped costs table.

6. **Deterministic Gate**:
   - All tests in `tests/frontend/epic_1_1_1.test.tsx`, `tests/frontend/epic_1_1.test.tsx`, `tests/frontend/portfolio_overview.test.tsx`, `tests/frontend/transactions_capital_cost_crud.test.tsx`, and `tests/frontend/transactions_dual_ledger.test.tsx` pass with exit code `0`.
   - `tsc --noEmit` and `uv run ruff check .` pass with exit code `0`.

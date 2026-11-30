# UI/UX Design Specification — Epic 1.1.1: Transactions, Industry/Sector Redesign & Portfolio Overview Smart Reflow

**Components**: 
- `TransactionsView` (`frontend/src/components/portfolio/TransactionsView.tsx`)
- `IndustrySectorView` (`frontend/src/components/research/IndustrySectorView.tsx`)
- `SectorComparisonChart` (`frontend/src/components/research/SectorComparisonChart.tsx`)
- `PortfolioOverview` (`frontend/src/components/portfolio/PortfolioOverview.tsx`)

---

## 1. Transactions View: "Inv Amt"

- **Location**: Between `Bal` and `Realized` in group header strip.
- **Tokens**:
  - `invAmt > 0`: `text-blue-700 font-bold font-mono` (`+S$34,440.00`)
  - `invAmt < 0`: `text-amber-700 font-bold font-mono` (`-S$7,500.00`)
  - `invAmt === 0`: `text-slate-600 font-bold font-mono` (`S$0.00`)
- **Footer**: Displayed in currency subtotals and consolidated USD grand total.

---

## 2. [By Industry / Sector] Layout Redesign

- **Top Left**: Enhanced Heatmap (with RS, RS Momentum, Quadrant badges, horizon pills, and Formula modal).
- **Bottom Left**: Charts & Technicals:
  - **Mode 1**: Multi-Index Relative % Comparison (toggle pills for sectors + SPY, 0% baseline multi-line curve).
  - **Mode 2**: Single Sector Candlestick (OHLCV + volume).
- **Top Right**: Sector Committee Synthesis with historical `<Date>` run stepper `< [YYYY-MM-DD HH:MM] >` and dropdown.
- **Bottom Right**: Cited Sector News & Feed (Yahoo Finance RSS).

---

## 3. [Portfolio Overview] Smart Layout Reflow & Refinements

### 3.1 Smart Spatial Reflow
- **Breakpoints & Layout Logic**:
  - **Stacked Mode (Default for width $< 1536$px / Laptop / Split views)**:
    - 4 Charts container occupies full width (`col-span-12`), rendering in a spacious 2-column grid (`grid-cols-1 md:grid-cols-2 gap-4`). Each chart gets full breathing room ($\ge 600$px).
    - "Executive Commentary" is positioned **below the charts** across the full width, rendering its 4 quadrants in a clean 2x2 grid or horizontal row, eliminating squashing and filling horizontal whitespace.
  - **Side-by-Side Mode (Ultra-wide $\ge 1536$px or explicit toggle)**:
    - Charts in left 8 columns, Commentary in right 4 columns.
  - **Layout Controls**: Compact toolbar pill toggle (`Auto` / `Stacked` / `Side-by-Side`).

### 3.2 Whitespace Optimization
- Maximize chart SVG plotting area by increasing `plotW` and `plotH` relative to outer padding.
- Reduce vertical margin gaps between KPI cards, chart containers, and commentary.

### 3.3 Decimal Formatting
- In top KPI cards (`Realized PnL`, `Unrealized PnL`, `Total PnL`, `Capital`, `Margin`, `Total Portfolio`):
  - Currency amount: rounded to nearest whole dollar (`maximumFractionDigits: 0`, e.g. `SGD 45,210`).
  - Percentage: 2 decimal places (`+12.45%`).
- In Holdings Donut / Legend:
  - Market values formatted without decimals (`SGD 12,450`).

---

## 4. [Transactions -> Capital] Grouping & Aggregation UI

### 4.1 Toolbar Controls
- **Segmented View Switcher**:
  - [ Grouped | List ]
  - Default: List mode (g-blue-700 text-white shadow-xs on active button).
- **Group By Chips Bar**:
  - Group By: label with active pills:
    - [ Broker x ] [ Account Type x ] [ Currency x ]
    - Styling: g-blue-50/90 text-blue-900 border border-blue-200 rounded text-xs font-semibold with GripVertical drag handle, left/right move nudges, and X close button.
  - Available: pool with remaining pills:
    - [ + Date ]
    - Styling: g-white hover:bg-blue-50 text-slate-600 hover:text-blue-700 border border-dashed border-slate-300 rounded text-xs
  - Reset button (RotateCcw icon) restoring default: ['broker', 'accounttype', 'currency'].
  - Collapse All / Expand All button (ChevronsUpDown icon) toggling all groups.

### 4.2 Group Header Rows
- **Visual Styling**:
  - g-slate-50/80 hover:bg-slate-100/80 border-b border-slate-200 transition-colors cursor-pointer
  - Primary group title in bold text with Chevron icon (ChevronDown when expanded, ChevronRight when collapsed).
  - Item count badge: 	ext-xs text-slate-500 font-sans (e.g., 4 transfers).
  - Subtotals strip (right-aligned or pill-based):
    - DEPOSITS: 	ext-emerald-700 font-bold font-mono (e.g. +,000.00 SGD)
    - WITHDRAWALS: 	ext-red-700 font-bold font-mono (e.g. -,000.00 SGD)
    - NET: 	ext-slate-900 font-extrabold font-mono (e.g. Net: +,000.00 SGD)
    - If multiple currencies exist in a compound group: cleanly render per-currency sub-blocks.

### 4.3 Child Record Rows
- Follows the existing Capital table schema:
  - Date | Broker | Flow Type Badge (DEPOSIT / WITHDRAWAL) | Account Type | Amount | Currency | Remarks | Actions (Edit, Delete)

---

## 5. [Transactions -> Costs] Grouping & Aggregation UI

### 5.1 Toolbar Controls
- **Segmented View Switcher**:
  - `[ Grouped | List ]`
  - Default: `List` mode (`bg-blue-700 text-white shadow-xs` on active button).
- **Group By Chips Bar**:
  - `Group By:` label with active pills:
    - Default: `[ Cost Type x ]` `[ Currency x ]`
    - Styling: `bg-blue-50/90 text-blue-900 border border-blue-200 rounded text-xs font-semibold` with `GripVertical` drag handle, left/right move nudges, and `X` close button.
  - `Available:` pool with remaining pills:
    - `[ + Date ]`
    - Styling: `bg-white hover:bg-blue-50 text-slate-600 hover:text-blue-700 border border-dashed border-slate-300 rounded text-xs`
  - `Reset` button restoring default (`['cost_type', 'currency']`).
  - `Collapse All` / `Expand All` button toggling all groups.

### 5.2 Group Header Rows
- **Visual Styling**:
  - `bg-slate-50/80 hover:bg-slate-100/80 border-b border-slate-200 transition-colors cursor-pointer`
  - Primary group title in bold text with Chevron icon (`ChevronDown` when expanded, `ChevronRight` when collapsed).
  - Item count badge: `text-xs text-slate-500 font-sans` (e.g., `7 costs`).
  - Subtotals strip (right-aligned):
    - Currency badge: `getCurrencyBadgeClasses(currency)`
    - Total Cost Amount: `text-red-700 font-bold font-mono` (e.g. `-$216.00 SGD`).
  - Sorted ascending by active grouping dimensions.

### 5.3 Child Record Rows
- Follows existing Costs table schema:
  - Date | Cost Type | Trade Link | Amount | Currency | Remarks | Actions (Edit, Delete)

---

## 6. [Transactions -> Costs] Dynamic Cost Type Combobox UI

### 6.1 Modal Form Controls
- **Input Replacement**:
  - Replace `<select>` in both the **New Cost Ticket Modal** and **Edit Cost Modal** with an `<input>` element connected to a `<datalist id="cost-types-datalist">`.
  - **Input Styling**:
    - `w-full px-3 py-1.5 border border-slate-300 rounded font-medium text-slate-800 bg-white focus:ring-1 focus:ring-blue-700 outline-hidden placeholder:text-slate-400`
    - Placeholder: `Select or type cost type (e.g., Margin Cost)`
    - Attributes: `list="cost-types-datalist"`, `required`, `maxLength={32}`
- **Autocomplete Suggestions (`<datalist>`)**:
  - Populated with distinct values extracted from `costs` plus standard baseline options (`Commission`, `Borrow Fee`, `Platform Fee`, `Margin Cost`, `SEC Fee`, `FINRA TAF`, `Stamp Duty`, `Exchange Fee`, `Other`).
  - Rendered as `<option value={type} />`.
  - Native browser combobox behavior: clicking reveals matching options or full list on double-click/down-arrow, while typing freely filters or enters any new custom type.

### 6.2 Table Display & Grouping
- **List Mode**: Displays exact casing as entered (e.g., `Margin Cost`).
- **Grouped Mode**: Forms distinct group row with formatted title, item count, and currency subtotal chip.

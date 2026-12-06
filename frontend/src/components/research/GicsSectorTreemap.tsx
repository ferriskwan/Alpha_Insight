import React, { useMemo } from 'react';
import { SectorItem } from '../../types/api';

export interface GicsSectorMeta {
  ticker: string;
  name: string;
  defaultWeight: number;
}

export const GICS_SECTORS: GicsSectorMeta[] = [
  { ticker: 'XLK', name: 'Information Technology', defaultWeight: 29.5 },
  { ticker: 'XLF', name: 'Financials', defaultWeight: 13.2 },
  { ticker: 'XLV', name: 'Healthcare', defaultWeight: 12.4 },
  { ticker: 'XLY', name: 'Consumer Discretionary', defaultWeight: 10.3 },
  { ticker: 'XLC', name: 'Communication Services', defaultWeight: 9.1 },
  { ticker: 'XLI', name: 'Industrials', defaultWeight: 8.7 },
  { ticker: 'XLP', name: 'Consumer Staples', defaultWeight: 5.9 },
  { ticker: 'XLE', name: 'Energy', defaultWeight: 3.8 },
  { ticker: 'XLB', name: 'Materials', defaultWeight: 2.4 },
  { ticker: 'XLU', name: 'Utilities', defaultWeight: 2.3 },
  { ticker: 'XLRE', name: 'Real Estate', defaultWeight: 2.2 },
];

export const SECTOR_HORIZONS: readonly string[] = ['1D', '1W', '1M', '3M', '6M', '1Y'] as const;

export const QUADRANT_PRIORITY: Record<string, number> = {
  Leading: 1,
  Weakening: 2,
  Improving: 3,
  Lagging: 4,
};

export type TreemapSortBy = 'quadrant' | 'weight' | 'return';

export function getHeatColorClass(val: number): { bg: string; text: string; border: string } {
  if (val >= 2.0) {
    return { bg: 'bg-emerald-700', text: 'text-white', border: 'border-emerald-800' };
  }
  if (val >= 1.0) {
    return { bg: 'bg-emerald-600', text: 'text-white', border: 'border-emerald-700' };
  }
  if (val >= 0.2) {
    return { bg: 'bg-emerald-500', text: 'text-white', border: 'border-emerald-600' };
  }
  if (val >= -0.2) {
    return { bg: 'bg-slate-600', text: 'text-white', border: 'border-slate-700' };
  }
  if (val > -1.0) {
    return { bg: 'bg-rose-500', text: 'text-white', border: 'border-rose-600' };
  }
  if (val > -2.0) {
    return { bg: 'bg-rose-600', text: 'text-white', border: 'border-rose-700' };
  }
  return { bg: 'bg-rose-700', text: 'text-white', border: 'border-rose-800' };
}

export function normalizeGicsSectors(sectors: SectorItem[] = []): SectorItem[] {
  const sectorsMap: Record<string, SectorItem> = {};
  sectors.forEach((s) => {
    sectorsMap[s.ticker] = s;
  });

  return GICS_SECTORS.map(
    (g) =>
      sectorsMap[g.ticker] || {
        id: g.ticker,
        ticker: g.ticker,
        label: g.name,
        value: 0.0,
        weight: g.defaultWeight,
        subtext: g.ticker,
        relativeRotation: 'Leading',
        rsScore: 1.0,
        rsMomentum: 0.0,
      }
  );
}

export function sortGicsSectors(sectors: SectorItem[], sortBy: TreemapSortBy): SectorItem[] {
  const list = [...sectors];
  if (sortBy === 'quadrant') {
    list.sort((a, b) => {
      const orderA = QUADRANT_PRIORITY[a.relativeRotation] ?? 5;
      const orderB = QUADRANT_PRIORITY[b.relativeRotation] ?? 5;
      if (orderA !== orderB) return orderA - orderB;
      return b.weight - a.weight;
    });
  } else if (sortBy === 'weight') {
    list.sort((a, b) => b.weight - a.weight);
  } else if (sortBy === 'return') {
    list.sort((a, b) => b.value - a.value);
  }
  return list;
}

export interface GicsSectorTreemapProps {
  sectors: SectorItem[];
  sortBy?: TreemapSortBy;
  selectedTicker?: string;
  onSelectTicker?: (ticker: string) => void;
  compact?: boolean;
}

const TREEMAP_WEIGHT_EXPONENT = 0.5;
const COMPACT_MIN_FLEX_WEIGHT = 2.2;
const FULL_MIN_FLEX_WEIGHT = 2.0;
const NARROW_TILE_SHARE_THRESHOLD_PCT = 24;
const COMPACT_WEIGHT_SHARE_THRESHOLD_PCT = 26;

export function computeTileFlexWeight(weight: number, compact: boolean): number {
  const floor = compact ? COMPACT_MIN_FLEX_WEIGHT : FULL_MIN_FLEX_WEIGHT;
  return Math.max(Math.pow(Math.max(weight, 0), TREEMAP_WEIGHT_EXPONENT), floor);
}

export const GicsSectorTreemap: React.FC<GicsSectorTreemapProps> = ({
  sectors,
  sortBy = 'return',
  selectedTicker,
  onSelectTicker,
  compact = false,
}) => {
  const treemapRows = useMemo(() => {
    const normalized = normalizeGicsSectors(sectors);
    const sorted = sortGicsSectors(normalized, sortBy);
    const row1 = sorted.slice(0, 3);
    const row2 = sorted.slice(3, 7);
    const row3 = sorted.slice(7, 11);

    const getRowFlexTotal = (r: SectorItem[]) =>
      r.reduce((sum, s) => sum + computeTileFlexWeight(s.weight, compact), 0);

    return [
      {
        rowId: 1,
        sectors: row1,
        totalFlexWeight: getRowFlexTotal(row1),
        minHeight: compact ? 'min-h-[76px]' : 'min-h-[115px]',
      },
      {
        rowId: 2,
        sectors: row2,
        totalFlexWeight: getRowFlexTotal(row2),
        minHeight: compact ? 'min-h-[74px]' : 'min-h-[110px]',
      },
      {
        rowId: 3,
        sectors: row3,
        totalFlexWeight: getRowFlexTotal(row3),
        minHeight: compact ? 'min-h-[72px]' : 'min-h-[110px]',
      },
    ];
  }, [sectors, sortBy, compact]);

  const isInteractive = typeof onSelectTicker === 'function';

  return (
    <div
      data-testid="gics-sector-treemap"
      className={`w-full overflow-hidden select-none ${compact ? 'space-y-1.5' : 'space-y-2'}`}
    >
      {treemapRows.map((row) => (
        <div key={row.rowId} className={`flex w-full min-w-0 ${compact ? 'gap-1.5' : 'gap-2'} ${row.minHeight}`}>
          {row.sectors.map((sec) => {
            const heat = getHeatColorClass(sec.value);
            const isSelected = isInteractive && sec.ticker === selectedTicker;
            const effWeight = computeTileFlexWeight(sec.weight, compact);
            const sharePct = Math.round((effWeight / (row.totalFlexWeight || 1)) * 100);
            const isNarrowTile = !compact && sharePct < NARROW_TILE_SHARE_THRESHOLD_PCT;
            const formattedReturn = `${sec.value >= 0 ? '+' : ''}${sec.value.toFixed(2)}%`;
            const nativeTooltip = `${sec.ticker} — ${sec.label} | Return: ${formattedReturn} | Weight: ${sec.weight.toFixed(1)}% | ${sec.relativeRotation}`;
            const badgeColorClass =
              sec.relativeRotation === 'Leading'
                ? 'bg-emerald-950/40 text-emerald-100 border border-emerald-400/30'
                : sec.relativeRotation === 'Weakening'
                ? 'bg-amber-950/40 text-amber-100 border border-amber-400/30'
                : sec.relativeRotation === 'Improving'
                ? 'bg-blue-950/40 text-blue-100 border border-blue-400/30'
                : 'bg-rose-950/40 text-rose-100 border border-rose-400/30';

            return (
              <div
                key={sec.ticker}
                data-testid={`sector-tile-${sec.ticker}`}
                data-layout={isNarrowTile ? 'stacked' : 'wide'}
                data-share-pct={sharePct}
                title={nativeTooltip}
                onClick={isInteractive ? () => onSelectTicker(sec.ticker) : undefined}
                style={{ flex: `${effWeight} 1 0%` }}
                className={`min-w-0 overflow-hidden ${compact ? 'p-1.5 sm:p-2' : isNarrowTile ? 'p-2' : 'p-2.5'} rounded-lg flex flex-col justify-between transition-all ${heat.bg} ${heat.text} ${
                  isInteractive
                    ? isSelected
                      ? 'cursor-pointer ring-4 ring-blue-600 shadow-md z-10'
                      : 'cursor-pointer hover:opacity-95'
                    : 'hover:opacity-95'
                }`}
              >
                <div
                  className={
                    isNarrowTile
                      ? 'flex flex-col items-start gap-0.5 min-w-0'
                      : 'flex items-start justify-between gap-1 min-w-0'
                  }
                >
                  <div className="min-w-0 w-full flex-1">
                    <span
                      className={`block font-extrabold tracking-tight leading-tight truncate ${
                        compact ? 'text-[11px] sm:text-xs' : isNarrowTile ? 'text-xs sm:text-sm' : 'text-sm sm:text-base'
                      }`}
                    >
                      {sec.ticker}
                    </span>
                    <div
                      className={`opacity-90 truncate font-medium ${
                        compact ? 'text-[9px]' : 'text-[10px] sm:text-[11px]'
                      }`}
                    >
                      {sec.label}
                    </div>
                  </div>
                  {!compact && (
                    <span
                      className={`px-1 py-0.5 rounded text-[8px] ${
                        isNarrowTile ? 'leading-none' : 'sm:px-1.5 sm:text-[9px]'
                      } font-mono font-bold uppercase tracking-wider shrink-0 ${badgeColorClass}`}
                    >
                      {sec.relativeRotation}
                    </span>
                  )}
                </div>
                <div
                  className={
                    isNarrowTile
                      ? 'flex flex-col items-start gap-0.5 font-mono min-w-0 mt-1.5'
                      : `flex items-end justify-between gap-1 font-mono min-w-0 ${compact ? 'mt-1' : 'mt-2'}`
                  }
                >
                  <span
                    className={`font-black whitespace-nowrap leading-tight ${
                      compact ? 'text-xs truncate' : isNarrowTile ? 'text-xs sm:text-sm' : 'text-sm sm:text-lg'
                    }`}
                  >
                    {formattedReturn}
                  </span>
                  {(!compact || sharePct >= COMPACT_WEIGHT_SHARE_THRESHOLD_PCT) && (
                    <span
                      className={`opacity-85 font-medium whitespace-nowrap shrink-0 leading-tight ${
                        compact ? 'text-[9px] hidden xl:inline' : isNarrowTile ? 'text-[9px] sm:text-[10px]' : 'text-[10px] sm:text-xs'
                      }`}
                    >
                      {sec.weight.toFixed(1)}% wt
                    </span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      ))}
    </div>
  );
};

export default GicsSectorTreemap;

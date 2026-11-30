import React from 'react';
import { AlertTriangle } from 'lucide-react';

const AI_STUDIO_BILLING_URL =
  (import.meta as unknown as { env?: Record<string, string | undefined> }).env?.VITE_AI_STUDIO_BILLING_URL ||
  'https://ai.studio/projects';

const BILLING_OR_QUOTA_PATTERN = /402|429|resource_exhausted|credit|credits|billing|quota|rate limit/i;

export function isBillingOrQuotaWarning(warning: string): boolean {
  return BILLING_OR_QUOTA_PATTERN.test(warning);
}

export interface ProviderFallbackBannerProps {
  warning?: string | null;
  compact?: boolean;
  rounded?: 'md' | 'xl';
}

export const ProviderFallbackBanner: React.FC<ProviderFallbackBannerProps> = ({
  warning,
  compact = false,
  rounded = 'md',
}) => {
  if (!warning) {
    return null;
  }

  const showBillingLink = isBillingOrQuotaWarning(warning);

  if (compact) {
    return (
      <div className="p-3 bg-amber-50 border border-amber-300 rounded-lg text-xs text-amber-900 flex items-start gap-2">
        <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
        <div className="leading-snug">
          <span className="font-bold">Provider Notice: </span>
          {warning}
          {showBillingLink && (
            <>
              {' '}
              <a
                href={AI_STUDIO_BILLING_URL}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-0.5 underline font-bold text-amber-950"
              >
                Manage Credits ↗
              </a>
            </>
          )}
        </div>
      </div>
    );
  }

  const radiusClass = rounded === 'xl' ? 'rounded-xl' : 'rounded-md';

  return (
    <div className={`p-3.5 bg-amber-50 border border-amber-300 ${radiusClass} flex items-start gap-3 shadow-xs`}>
      <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
      <div className="flex-1 text-xs text-amber-900 leading-relaxed">
        <span className="font-bold">AI Provider Service Notice: </span>
        {warning}
        {showBillingLink && (
          <>
            {' '}
            <a
              href={AI_STUDIO_BILLING_URL}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-0.5 font-bold text-amber-950 underline hover:text-amber-800 ml-1"
            >
              Manage Billing & Credits ↗
            </a>
          </>
        )}
        <div className="text-[11px] text-amber-800 mt-1">
          Deterministic fallback analytics applied with standard quantitative technical rules.
        </div>
      </div>
    </div>
  );
};

export default ProviderFallbackBanner;

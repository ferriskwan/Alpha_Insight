import React from 'react';
import { AlertTriangle } from 'lucide-react';

const VITE_ENV = (import.meta as unknown as { env?: Record<string, string | undefined> }).env;

const AI_STUDIO_BILLING_URL = VITE_ENV?.VITE_AI_STUDIO_BILLING_URL || 'https://ai.studio/projects';
const AI_STUDIO_SPEND_CAP_URL = VITE_ENV?.VITE_AI_STUDIO_SPEND_CAP_URL || 'https://ai.studio/spend';

const SPEND_CAP_PATTERN = /spend(?:ing)?\s*cap/i;
const BILLING_OR_QUOTA_PATTERN = /402|429|resource_exhausted|credit|credits|billing|quota|rate limit|spend(?:ing)?\s*cap/i;

export function isSpendCapWarning(warning: string): boolean {
  return SPEND_CAP_PATTERN.test(warning);
}

export function isBillingOrQuotaWarning(warning: string): boolean {
  return BILLING_OR_QUOTA_PATTERN.test(warning);
}

interface ActionLinkSpec {
  href: string;
  label: string;
}

function resolveActionLink(warning: string, compact: boolean): ActionLinkSpec | null {
  if (isSpendCapWarning(warning)) {
    return {
      href: AI_STUDIO_SPEND_CAP_URL,
      label: 'Manage Spend Cap ↗',
    };
  }
  if (isBillingOrQuotaWarning(warning)) {
    return {
      href: AI_STUDIO_BILLING_URL,
      label: compact ? 'Manage Credits ↗' : 'Manage Billing & Credits ↗',
    };
  }
  return null;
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

  const actionLink = resolveActionLink(warning, compact);

  if (compact) {
    return (
      <div className="p-3 bg-amber-50 border border-amber-300 rounded-lg text-xs text-amber-900 flex items-start gap-2">
        <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
        <div className="leading-snug">
          <span className="font-bold">Provider Notice: </span>
          {warning}
          {actionLink && (
            <>
              {' '}
              <a
                href={actionLink.href}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-0.5 underline font-bold text-amber-950"
              >
                {actionLink.label}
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
        {actionLink && (
          <>
            {' '}
            <a
              href={actionLink.href}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-0.5 font-bold text-amber-950 underline hover:text-amber-800 ml-1"
            >
              {actionLink.label}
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

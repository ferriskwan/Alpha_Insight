import React from 'react';
import { TokenUsageDTO } from '../../types/api';

export interface TokenUsageBadgeProps {
  tokenUsage?: TokenUsageDTO | null;
  className?: string;
}

export const TokenUsageBadge: React.FC<TokenUsageBadgeProps> = ({
  tokenUsage,
  className = '',
}) => {
  if (!tokenUsage || !tokenUsage.total_tokens || tokenUsage.total_tokens <= 0) {
    return null;
  }

  const totalFmt = tokenUsage.total_tokens.toLocaleString();
  const inFmt = (tokenUsage.prompt_tokens || 0).toLocaleString();
  const outFmt = (tokenUsage.output_tokens || 0).toLocaleString();
  const thinkVal = tokenUsage.thinking_tokens || 0;
  const tooltip =
    thinkVal > 0
      ? `Prompt: ${inFmt} | Output: ${outFmt} | Thinking: ${thinkVal.toLocaleString()} | Total: ${totalFmt}`
      : `Prompt: ${inFmt} | Output: ${outFmt} | Total: ${totalFmt}`;

  return (
    <span
      data-testid="token-usage-badge"
      title={tooltip}
      className={`inline-flex items-center px-2 py-0.5 rounded bg-slate-50 border border-slate-200 text-slate-600 font-mono text-[11px] whitespace-nowrap ${className}`}
    >
      Tokens: {totalFmt} (in {inFmt} / out {outFmt})
    </span>
  );
};

export default TokenUsageBadge;

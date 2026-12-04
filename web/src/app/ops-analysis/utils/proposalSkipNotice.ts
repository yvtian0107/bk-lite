export type ProposalSkipReason =
  | 'radar-required'
  | 'card-title-required'
  | 'card-leading-required'
  | 'query-failed'
  | 'no-overlap'
  | 'filter-remove-ignored'
  | 'filter-unmatched'
  | 'dashboard-no-auto-scroll'
  | 'overlay-series-conflict';

export interface ProposalSkip {
  i?: string;
  name?: string;
  reason: ProposalSkipReason;
  kept?: boolean;
  removed?: { i: string; name?: string }[];
}

const NOTICE_KEYS: Record<ProposalSkipReason, { added: string; kept: string }> = {
  'radar-required': {
    added: 'dashboard.aiSkipRadarAdded',
    kept: 'dashboard.aiSkipRadarKept',
  },
  'card-title-required': {
    added: 'dashboard.aiSkipCardTitleAdded',
    kept: 'dashboard.aiSkipCardTitleKept',
  },
  'card-leading-required': {
    added: 'dashboard.aiSkipCardLeadingAdded',
    kept: 'dashboard.aiSkipCardLeadingKept',
  },
  'query-failed': {
    added: 'dashboard.aiSkipQueryFailedAdded',
    kept: 'dashboard.aiSkipQueryFailedKept',
  },
  'no-overlap': {
    added: 'dashboard.aiSkipNoOverlapAdded',
    kept: 'dashboard.aiSkipNoOverlapKept',
  },
  'filter-remove-ignored': {
    added: 'dashboard.aiSkipFilterKept',
    kept: 'dashboard.aiSkipFilterKept',
  },
  'filter-unmatched': {
    added: 'dashboard.aiSkipFilterUnmatched',
    kept: 'dashboard.aiSkipFilterUnmatched',
  },
  'dashboard-no-auto-scroll': {
    added: 'dashboard.aiSkipDashboardScroll',
    kept: 'dashboard.aiSkipDashboardScroll',
  },
  'overlay-series-conflict': {
    added: 'dashboard.aiSkipOverlaySeriesConflict',
    kept: 'dashboard.aiSkipOverlaySeriesConflict',
  },
};

const WIDGET_SKIP_REASONS = new Set<ProposalSkipReason>([
  'radar-required',
  'card-title-required',
  'card-leading-required',
  'query-failed',
  'no-overlap',
]);

const labelOf = (item: { i?: string; name?: string }) => {
  if (item.name && item.i && item.name !== item.i) return `${item.name} (${item.i})`;
  return item.name || item.i || '';
};

export const proposalSkipMessageParts = (
  skip: ProposalSkip,
): Array<{ key: string; values: Record<string, string> }> => {
  const keys = NOTICE_KEYS[skip.reason];
  const parts: Array<{ key: string; values: Record<string, string> }> = [{
    key: skip.kept ? keys.kept : keys.added,
    values: { label: labelOf(skip) },
  }];
  if (!skip.kept && skip.removed?.length) {
    const names = skip.removed.map((item) => labelOf(item)).filter(Boolean).join(', ');
    if (names) {
      parts.push({ key: 'dashboard.aiSkipRemovedNote', values: { names } });
    }
  }
  return parts;
};

export const explainProposalSkips = (
  skips: readonly ProposalSkip[],
  layout: readonly { i: string; name?: string }[],
  proposal: { layout?: readonly { i?: string; id?: string; name?: string; removed?: boolean }[] },
): ProposalSkip[] => {
  const removed = (proposal.layout || []).flatMap((item) => {
    const id = item.i || item.id;
    if (!item.removed || !id) return [];
    const stored = layout.find((widget) => widget.i === id);
    return [{ i: id, name: item.name || stored?.name }];
  });
  const seen = new Set<string>();
  const next: ProposalSkip[] = [];
  skips.forEach((skip) => {
    const token = `${skip.reason}:${skip.i || ''}:${skip.name || ''}`;
    if (seen.has(token)) return;
    seen.add(token);
    const kept = skip.kept ?? Boolean(skip.i && layout.some((item) => item.i === skip.i));
    const removedWith = !kept && WIDGET_SKIP_REASONS.has(skip.reason)
      ? (skip.removed?.length ? skip.removed : (removed.length ? removed : undefined))
      : undefined;
    next.push({ ...skip, kept, removed: removedWith });
  });
  return next;
};

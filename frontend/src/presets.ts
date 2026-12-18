export interface SamplePreset {
  id: string;
  label: string;
  name: string;
  sourceType: 'chat' | 'call_notes' | 'email' | 'intake_form';
  text: string;
}

export const SAMPLE_PRESETS: SamplePreset[] = [
  {
    id: 'hot-relocation',
    label: 'Hot Relocation',
    name: 'Maya Lin',
    sourceType: 'email',
    text: 'Hi! We are relocating to the Austin area and are pre-approved up to $620k. We need a 3 bedroom, 2 bath single-family home and plan to move within 2 months. A garage and yard are must-haves.',
  },
  {
    id: 'negated',
    label: 'Negated Constraints',
    name: 'Devon Brooks',
    sourceType: 'call_notes',
    text: 'Spoke with Devon. Budget is under $500k for a 3 bed home. They are not pre-approved yet and do not want a garage, but want a quiet neighborhood.',
  },
  {
    id: 'vague',
    label: 'Vague Browser',
    name: 'Sam Patel',
    sourceType: 'chat',
    text: 'Just browsing for now to see what is out there.',
  },
  {
    id: 'tight-budget',
    label: 'Tight Budget (No Match)',
    name: 'Chris Morgan',
    sourceType: 'intake_form',
    text: 'Looking for 3 beds, 2 baths single-family home under $180k, pre-approved, moving within 3 months.',
  },
];

export function computeAnalysisDiff(current: any, previous: any): string[] {
  if (!current || !previous || current.id === previous.id) return [];
  const changes: string[] = [];

  const prevScore = previous.score?.score ?? null;
  const currScore = current.score?.score ?? null;
  if (prevScore !== currScore) {
    changes.push(`Score: ${prevScore ?? '—'} → ${currScore ?? '—'}`);
  }

  const prevTier = previous.score?.tier ?? null;
  const currTier = current.score?.tier ?? null;
  if (prevTier !== currTier) {
    changes.push(`Tier: ${prevTier ?? '—'} → ${currTier ?? '—'}`);
  }

  const prevBudget = previous.profile?.budget_max ?? null;
  const currBudget = current.profile?.budget_max ?? null;
  if (prevBudget !== currBudget) {
    const fmt = (v: number | null) => (v == null ? '—' : `$${v.toLocaleString()}`);
    changes.push(`Budget max: ${fmt(prevBudget)} → ${fmt(currBudget)}`);
  }

  const prevBeds = previous.profile?.bedrooms ?? null;
  const currBeds = current.profile?.bedrooms ?? null;
  if (prevBeds !== currBeds) {
    changes.push(`Bedrooms: ${prevBeds ?? '—'} → ${currBeds ?? '—'}`);
  }

  const prevTown = previous.matches?.[0]?.name ?? null;
  const currTown = current.matches?.[0]?.name ?? null;
  if (prevTown !== currTown) {
    changes.push(`Top town: ${prevTown ?? '—'} → ${currTown ?? '—'}`);
  }

  return changes;
}

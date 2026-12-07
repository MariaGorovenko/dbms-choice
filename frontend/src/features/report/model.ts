import type { Candidate, Criterion, CriterionDetail, ReportFacts, ReportRequirement } from '../../api/workflow'

export function criterionName(code: string, catalog: readonly Criterion[] = []): string {
  return catalog.find(c => c.code === code)?.name || code
}

export function formatNumber(value: string | number | null | undefined, digits = 2): string {
  if (value == null || String(value).trim() === '' || !Number.isFinite(Number(value))) return '—'
  return Number(value).toLocaleString('ru-RU', { maximumFractionDigits: digits })
}

export function reportValue(value: string | null | undefined, kind: ReportRequirement['value_type']): string {
  if (value == null) return 'Нет данных'
  if (kind === 'boolean') {
    if (value.toLowerCase() === 'true') return 'Да'
    if (value.toLowerCase() === 'false') return 'Нет'
  }
  return kind === 'numeric' ? formatNumber(value, 6) : value
}

export function matchStatus(detail?: CriterionDetail): 'missing' | 'matched' | 'unmatched' {
  if (!detail || detail.actual == null) return 'missing'
  return detail.matched ? 'matched' : 'unmatched'
}

export function weightShare(req: ReportRequirement, requirements: readonly ReportRequirement[]): number {
  const total = requirements.reduce((sum, r) => sum + Number(r.weight), 0)
  return total > 0 ? Number(req.weight) / total * 100 : 0
}

export function contributionPoints(detail?: CriterionDetail): number | null {
  if (!detail || !detail.weighted_contribution.trim()) return null
  const value = Number(detail.weighted_contribution)
  return Number.isFinite(value) ? value * 100 : null
}

// Server ranks are sequential even within a tie. Show the first rank of the
// explicit tie group for each member, without inventing a different rating.
export function displayRank(candidate: Candidate, facts: ReportFacts): number | null {
  if (!candidate.eligible) return null
  const tie = facts.ties.find(t => t.candidate_keys.includes(candidate.key))
  if (!tie) return candidate.rank
  const ranks = facts.candidates.filter(c => c.eligible && tie.candidate_keys.includes(c.key) && c.rank != null).map(c => c.rank as number)
  return ranks.length ? Math.min(...ranks) : candidate.rank
}

export function leaders(facts: ReportFacts): Candidate[] {
  const eligible = facts.candidates.filter(c => c.eligible)
  if (!eligible.length) return []
  const first = eligible[0] // Backend returns eligible candidates in descending score order.
  const tie = facts.ties.find(t => t.candidate_keys.includes(first.key))
  return tie ? eligible.filter(c => tie.candidate_keys.includes(c.key)) : [first]
}

export function readableWarning(warning: string, catalog: readonly Criterion[]): string {
  // Replace complete criterion codes only, not substrings of other codes.
  return warning.replace(/[A-Za-z][A-Za-z0-9_]*/g, code => criterionName(code, catalog))
}

export function boundedPercent(value: number): number {
  return Number.isFinite(value) ? Math.max(0, Math.min(100, value)) : 0
}

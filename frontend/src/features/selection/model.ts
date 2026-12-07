import type { Criterion, Draft, Policy, Value } from '../../api/workflow'

export const steps = ['Описание', 'Уточнение', 'Требования', 'Приоритеты', 'Расчёт']
export const groups = ['Функциональные', 'Технические', 'Экономические', 'Экологические'] as const
export function criterionGroup(c: Criterion): typeof groups[number] {
  if (c.category === 'economics') return 'Экономические'
  if (c.category === 'ecology') return 'Экологические'
  if (['data_model', 'queries', 'integrity', 'analytics'].includes(c.category ?? '')) return 'Функциональные'
  return 'Технические'
}
export function confirmedCodes(draft: Draft): string[] {
  return Object.keys(draft.answers).filter(code => draft.answers[code].status === 'confirmed').sort()
}
export function policyFor(draft: Draft): Policy {
  const old = draft.decision_policy ?? {}
  const codes = confirmedCodes(draft)
  const max = Math.max(0, ...codes.map(code => old[code]?.weight ?? 0))
  // Old API policies may have fractional or >10 weights. Rescale for review,
  // never persist them until the user explicitly saves the new policy.
  const rescale = max > 10 || (max > 0 && max <= 1 && codes.some(code => old[code] && old[code].weight < 1))
  return Object.fromEntries(codes.map(code => {
    const saved = old[code]
    const weight = saved ? (rescale ? saved.weight / max * 10 : saved.weight) : 5
    return [code, { weight: Math.max(1, Math.min(10, Math.round(weight))), mandatory: saved?.mandatory ?? false }]
  }))
}
export function parseValue(kind: Criterion['value_type'], raw: string): Value | undefined {
  if (kind === 'boolean') return raw === 'true' ? true : raw === 'false' ? false : undefined
  if (kind === 'numeric') {
    if (!raw.trim()) return undefined
    const v = Number(raw)
    return Number.isFinite(v) && v >= 0 ? v : undefined
  }
  const value = raw.trim()
  return value && value.length <= 500 ? value : undefined
}
export function displayValue(value: Value | null | undefined): string {
  return value === true ? 'Да' : value === false ? 'Нет' : value == null ? '—' : String(value)
}
export function resumeStep(draft: Draft): number {
  if (draft.last_report) return 4
  if (Object.keys(draft.decision_policy ?? {}).length) return 3
  if (confirmedCodes(draft).length) return 2
  return 1
}

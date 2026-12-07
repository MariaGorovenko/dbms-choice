import type { CatalogCriterion, Characteristic, CharacteristicInput } from '../../api/catalog'

const dbmsCategories: Record<string, string> = { relational: 'Реляционная', document: 'Документная', columnar_olap: 'Колоночная аналитическая', embedded_relational: 'Встраиваемая реляционная' }
const criterionCategories: Record<string, string> = { data_model: 'Модель данных', integrity: 'Целостность', queries: 'Запросы', analytics: 'Аналитика', workload: 'Нагрузка', scaling: 'Масштабирование', reliability: 'Надёжность', operations: 'Эксплуатация', security: 'Безопасность', deployment: 'Развёртывание', economics: 'Экономика', ecology: 'Экология', performance: 'Производительность' }
export const categoryName = (code: string, kind: 'dbms' | 'criterion' = 'criterion') => (kind === 'dbms' ? dbmsCategories : criterionCategories)[code] ?? code
export const dbmsCategoryOptions = Object.keys(dbmsCategories)
export const criterionCategoryOptions = Object.keys(criterionCategories)
export const typeName = (type: CatalogCriterion['value_type']) => ({ boolean: 'Логический', numeric: 'Числовой', text: 'Текстовый' })[type]
export const directionName = (direction: CatalogCriterion['direction']) => ({ MAX: 'Максимизация', MIN: 'Минимизация', TARGET: 'Целевое значение' })[direction]
export const pairKey = (dbmsId: string, criterionId: string) => `${dbmsId}:${criterionId}`
export const indexValues = (values: Characteristic[]) => new Map(values.map(v => [pairKey(v.dbms_id, v.criterion_id), v]))
export function valueLabel(value?: Characteristic, unit?: string | null): string {
  if (!value) return 'Нет данных'
  if (value.value_bool !== null) return value.value_bool ? 'Да' : 'Нет'
  if (value.value_numeric !== null) return `${value.value_numeric}${unit ? ` ${unit}` : ''}`
  return value.value_text ?? 'Нет данных'
}
export function rawValue(value?: Characteristic): string {
  if (!value) return ''
  if (value.value_bool !== null) return String(value.value_bool)
  return value.value_numeric ?? value.value_text ?? ''
}
export function safeUrl(raw?: string | null): string | null {
  if (!raw?.trim()) return null
  try { const url = new URL(raw.trim()); return ['http:', 'https:'].includes(url.protocol) && !!url.hostname ? url.href : null } catch { return null }
}
export function localDateTime(raw?: string | null): string {
  if (!raw) return ''
  const d = new Date(raw)
  if (!Number.isFinite(d.getTime())) return ''
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}
export function valuePayload(kind: CatalogCriterion['value_type'], raw: string, source: string, date: string): CharacteristicInput {
  const value = raw.trim()
  const source_url = safeUrl(source)
  if (source.trim() && !source_url) throw new Error('Укажите корректную ссылку HTTP или HTTPS.')
  const measured = date ? new Date(date) : null
  if (measured && !Number.isFinite(measured.getTime())) throw new Error('Проверьте дату измерения.')
  const body: CharacteristicInput = { value_numeric: null, value_text: null, value_bool: null, source_url, measured_at: measured?.toISOString() ?? null }
  if (kind === 'boolean') {
    if (value !== 'true' && value !== 'false') throw new Error('Выберите Да или Нет.')
    body.value_bool = value === 'true'
  } else if (kind === 'numeric') {
    const decimal = value.replace(',', '.')
    if (!/^\+?(?:\d+(?:\.\d*)?|\.\d+)$/.test(decimal) || !Number.isFinite(Number(decimal))) throw new Error('Введите конечное неотрицательное число.')
    body.value_numeric = decimal
  } else {
    if (!value) throw new Error('Введите текстовое значение.')
    body.value_text = value
  }
  return body
}
export function coverage(dbmsIds: string[], criteriaIds: string[], index: Map<string, Characteristic>) {
  let known = 0, sourced = 0
  for (const d of dbmsIds) for (const c of criteriaIds) {
    const value = index.get(pairKey(d, c))
    if (value) { known++; if (safeUrl(value.source_url)) sourced++ }
  }
  const total = dbmsIds.length * criteriaIds.length
  return { total, known, missing: total-known, sourced, withoutSource: known-sourced, percent: total ? Math.round(known/total*100) : 0 }
}

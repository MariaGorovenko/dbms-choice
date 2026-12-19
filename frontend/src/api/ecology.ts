import axios from 'axios'
import { api } from './client'
import type { InventorySource } from './inventory'

export type Category = { category: string | null; assets_found: number; size_bytes: number }
export type Overview = {
  sources: InventorySource[]; sources_found: number; active_sources: number; assets_found: number; total_size_bytes: number
  categories: Category[]; registry_statuses: { status: string; assets_found: number; size_bytes: number }[]
  users: { total: number; by_role: Record<string, number> } | null
}
export type AssessmentParams = { stale_days: number; monthly_cost_per_gb: number | null; annual_kwh_per_gb: number | null; volume_budget_gb?: number | null }
export type HistoryItem = {
  id: string; scan_id: string; created_at: string; assets_found: number; total_size_bytes: number
  duplicate_size_bytes: number; stale_size_bytes: number; potential_optimization_bytes: number | null
  quality_score: number | null; ecology_score: number | null; stale_days: number | null
}
export type Assessment = Omit<HistoryItem, 'potential_optimization_bytes' | 'stale_days'> & {
  source_id: string; estimated_cost: number | null; estimated_energy_kwh: number | null; categories: Category[] | null
  effect: { remaining_bytes: number; potential_monthly_savings: number | null; potential_annual_energy_savings_kwh: number | null } | null
  calculation_details: {
    extended_metrics?: {
      score: number | null; budget_gb: number | null; components: Record<string, number | null>;
      backup_share: number | null; older_version_share: number | null; compression_ratio: number | null;
      compression_coverage: number | null; mean_age_days: number | null; max_age_days: number | null;
      stale_share_of_known: number | null; expired_share_of_covered: number | null;
      missing_metadata_share: number | null; invalid_metadata_share: number | null; inconsistent_date_share: number | null;
      known_age_objects: number; known_freshness_objects: number; retention_covered_objects: number
    }
    methodology?: { version: string; stale_days: number; gb_definition: number }
    potential_optimization_bytes?: number; unknown_age_assets?: number
    monthly_cost_per_gb?: number | null; annual_kwh_per_gb?: number | null
    snapshot?: { id: string; name: string; size_bytes: number; asset_type?: string; content_hash: string | null;
      modified_at: string | null; accessed_at: string | null }[]
  }
  recommendations: { type: string; description: string; asset_id: string | null; estimated_savings_bytes: number | null }[]
}
const path = (source: string) => `/ecology/sources/${encodeURIComponent(source)}/assessments`
export const ecologyApi = {
  async overview(signal?: AbortSignal) {
    return (await api.get<Overview>('/ecology/overview', { signal })).data
  },
  async history(source: string, signal?: AbortSignal) {
    return (await api.get<HistoryItem[]>(path(source), { signal })).data
  },
  async detail(id: string, signal?: AbortSignal) {
    return (await api.get<Assessment>(`/ecology/assessments/${encodeURIComponent(id)}`, { signal })).data
  },
  async assess(source: string, params: AssessmentParams) {
    return (await api.post<{ assessment_id: string }>(path(source), params)).data
  },
}

export function ecologyError(error: unknown) {
  if (axios.isAxiosError(error)) {
    if (error.response?.status === 409) return 'Для оценки нужен активный источник и последнее полностью завершенное сканирование. Проверьте инвентаризацию.'
    if (error.response?.status === 422) return 'Проверьте параметры оценки: срок, коэффициенты и допустимый диапазон результата.'
    if (error.response?.status === 403 || error.response?.status === 404) return 'Нет доступа к источнику или оценке.'
  }
  return 'Не удалось выполнить запрос. Повторите попытку.'
}

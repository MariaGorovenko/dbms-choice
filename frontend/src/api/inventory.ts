import axios from 'axios'
import { api } from './client'

export type InventorySource = {
  id: string; name: string; source_type: string; is_active: boolean; demo: boolean
  inventory_directory: string | null; last_scanned_at: string | null
}
export type Asset = {
  id: string; path_or_name: string; asset_type: string; size_bytes: number; content_hash: string | null
  owner_name: string | null; created_at_source: string | null; modified_at_source: string | null
  accessed_at_source: string | null; status: string
}
export type SnapshotFile = {
  path: string; asset_type: string; size_bytes: number; content_hash: string
  owner_name: string | null; created_at: string | null; modified_at: string | null; accessed_at: string | null
}
export type Scan = {
  id: string; source_id: string; status: 'completed' | 'partial' | 'failed'
  scan_type: string; assets_found: number; total_size_bytes: number; started_at: string; completed_at: string | null
}
export type ScanDetail = Scan & { details: {
  summary: {
    total_size_bytes: number; duplicate_size_bytes: number; stale_size_bytes: number
    older_version_bytes: number; combined_candidate_bytes: number; potential_optimization_bytes: number
    quality_score: number; ecology_score: number; unknown_age_assets: number
    candidate_reasons: Record<string, string[]>; version_groups: { latest_version: number; current: string[]; older: string[] }[]
    methodology: { stale_days: number }
  }
  snapshot: SnapshotFile[]
  issues: { path: string; reason: string; incomplete: boolean }[]
}}

export const inventoryApi = {
  async sources(signal?: AbortSignal) {
    const { data } = await api.get<InventorySource[]>('/ecology/sources', { signal })
    return data.filter(source => source.source_type === 'filesystem' && source.inventory_directory)
  },
  async create(name: string, demo: boolean) {
    return (await api.post<InventorySource>('/ecology/inventory/sources', { name, demo })).data
  },
  async scan(id: string, staleDays: number) {
    return (await api.post<ScanDetail>(`/ecology/sources/${encodeURIComponent(id)}/scans`, { stale_days: staleDays })).data
  },
  async scans(id: string, signal?: AbortSignal) {
    const scans: Scan[] = []
    for (let offset = 0; ; offset += 100) {
      const { data } = await api.get<Scan[]>(`/ecology/sources/${encodeURIComponent(id)}/scans`, {
        signal, params: { limit: 100, offset },
      })
      scans.push(...data)
      if (data.length < 100) return scans
    }
  },
  async detail(id: string, signal?: AbortSignal) {
    return (await api.get<ScanDetail>(`/ecology/scans/${encodeURIComponent(id)}`, { signal })).data
  },
  async assets(id: string, signal?: AbortSignal) {
    const rows: Asset[] = []
    for (let offset = 0; ; offset += 500) {
      const { data } = await api.get<Asset[]>(`/ecology/sources/${encodeURIComponent(id)}/assets`, {
        signal, params: { limit: 500, offset },
      })
      rows.push(...data)
      if (data.length < 500) return rows
    }
  },
}

export function inventoryError(error: unknown) {
  if (axios.isAxiosError(error)) {
    if (error.response?.status === 503) return 'Каталог инвентаризации недоступен. Проверьте подключение каталога Docker.'
    if (error.response?.status === 403 || error.response?.status === 404) return 'Нет доступа к источнику данных.'
    if (error.response?.status === 409) return 'Источник неактивен или операция недоступна.'
    if (error.response?.status === 422) return 'Проверьте параметры инвентаризации.'
  }
  return 'Не удалось выполнить запрос. Повторите попытку.'
}

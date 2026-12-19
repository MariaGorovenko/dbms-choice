import { api } from './client'

export type PolicyInput = {
  name: string; asset_type: 'export' | 'report' | 'other' | null
  retention_days: number; action: 'ARCHIVE' | 'DELETE'; is_active: boolean
}
export type Policy = PolicyInput & { id: string; requires_confirmation: boolean }
export type Candidate = {
  asset_id: string; path: string; size_bytes: number; modified_at: string
  content_hash: string | null; expires_at: string; policy: Policy; actionable: boolean
}
export type RetentionView = {
  ready: boolean; demo: boolean; editable: boolean; policies: Policy[]; candidates: Candidate[]
  candidate_bytes: number; archived_bytes: number; deleted_bytes: number
  assets: { id: string; path: string; size_bytes: number; status: string; asset_type: string; protected: boolean }[]
  activity: { id: string; action: string; actor_id: string | null; created_at: string; details: Record<string, unknown> }[]
}
const path = (id: string) => `/ecology/sources/${encodeURIComponent(id)}/retention`
export const retentionApi = {
  async view(id: string, signal?: AbortSignal) {
    return (await api.get<RetentionView>(path(id), { signal })).data
  },
  async save(id: string, data: PolicyInput, policyId?: string) {
    return (policyId
      ? await api.put<Policy>(`${path(id)}/policies/${encodeURIComponent(policyId)}`, data)
      : await api.post<Policy>(`${path(id)}/policies`, data)).data
  },
  async apply(id: string) {
    return (await api.post<{ archived: number; archived_bytes: number; errors: number }>(`${path(id)}/apply`)).data
  },
  async confirm(id: string, candidate: Candidate) {
    return (await api.post<{ confirmation_id: string; expires_in_seconds: number }>(`${path(id)}/confirm`,
      { asset_id: candidate.asset_id, content_hash: candidate.content_hash, confirmed: true })).data
  },
  async delete(id: string, assetId: string, confirmationId: string) {
    return (await api.post<{ status: string; deleted_bytes: number }>(`${path(id)}/delete`,
      { asset_id: assetId, confirmation_id: confirmationId })).data
  },
}

import axios from 'axios'
import { api } from './client'

export type Value = string | number | boolean
export type AnswerStatus = 'unknown' | 'inferred' | 'confirmed' | 'not_applicable'
export type Source = 'user' | 'llm' | 'template'
export type Answer = { status: AnswerStatus; value: Value | null; source: Source; evidence: string }
export type Decision = { weight: number; mandatory: boolean }
export type Policy = Record<string, Decision>
export type Criterion = { code: string; name: string; category: string | null; description: string; value_type: 'boolean' | 'numeric' | 'text'; direction: 'MAX' | 'MIN' | 'TARGET'; unit: string | null; question: string; example: string }
export type ContextQuestion = { code: string; question: string; example: string }
export type Catalog = { criteria: Criterion[]; context_questions: ContextQuestion[] }
export type Template = { id: string; name: string; description: string | null; scenario_type: string }
export type DraftSummary = { id: string; name: string; description: string; revision: number; status: 'draft' | 'completed'; confirmed_count: number; updated_at: string; created_at: string }
export type Coverage = { known: number; total: number; missing: number; complete: boolean }
export type ReportRequirement = { code: string; target: string; weight: string; mandatory: boolean; direction: Criterion['direction']; value_type: Criterion['value_type'] }
export type CriterionDetail = { target: string; actual: string | null; matched: boolean; mandatory: boolean; normalized_score: string; weighted_contribution: string }
export type Candidate = { key: string; name: string; identifier: string | null; eligible: boolean; score: string; rank: number | null; failed_requirements: string[]; missing_criteria: string[]; details: Record<string, CriterionDetail> }
export type ContextualAnalysis = { contextual_analysis: string; advantages: string[]; limitations: string[]; recommended_role: string; additional_checks: string[] }
export type ReportFacts = { status: 'ranked' | 'ranked_with_gaps'; requirements: ReportRequirement[]; candidates: Candidate[]; ties: { score: string; candidate_keys: string[]; note: string }[]; warnings: string[]; coverage: Record<string, Coverage>; context_used_for_scoring: boolean }
export type ReportCommentary = { summary: string; notes: Record<string, string>; contextual_analysis: Record<string, ContextualAnalysis>; contextual_recommendation: string; suggested_criteria: string[]; disclaimer: string }
export type Report = { facts: ReportFacts; commentary_status: 'generated' | 'not_requested' | 'unavailable'; commentary: ReportCommentary | null }
export type Draft = { id: string; name?: string; description: string; revision: number; template_id?: string; scenario_type?: string; answers: Record<string, Answer>; context: Record<string, { value: Value | null; source: Source }>; questions: { code: string | null; text: string }[]; decision_policy?: Policy; last_report?: Report }
export type Readiness = { revision: number; ready: boolean; blockers: string[]; warnings: string[]; confirmed_count: number; mandatory_count: number; missing_policy: string[]; coverage: Record<string, Coverage>; matrix: { code: string; available: Record<string, boolean> }[]; candidates: { id: string; name: string }[] }
export type DraftInput = { name: string; description: string; template_id?: string }
export type HistorySummary = { id: string; draft_id: string; revision: number; created_at: string; name: string; scenario_type: string | null; archived: boolean; recovered: boolean; status: ReportFacts['status']; eligible_count: number; candidate_count: number; commentary_status: Report['commentary_status'] }
export type SnapshotCriterion = Pick<Criterion, 'code' | 'name' | 'category' | 'description' | 'value_type' | 'direction' | 'unit'>
export type HistoryDetail = HistorySummary & { snapshot: { draft: Omit<Draft, 'last_report'>; report: Report; catalog: SnapshotCriterion[]; sources: { candidate_id: string; code: string; source_url: string | null; measured_at: string | null }[]; recovered: boolean; algorithm_version: string } }
export type SelectionSummary = { drafts: number; completed: number; reports: number }
const root = '/requirements-workflow'
const path = (id: string) => `${root}/drafts/${encodeURIComponent(id)}`
const slow = { timeout: 300_000 }
export const workflow = {
  catalog: async (signal?: AbortSignal) => (await api.get<Catalog>(`${root}/catalog`, { signal })).data,
  templates: async (signal?: AbortSignal) => (await api.get<Template[]>(`${root}/templates`, { signal })).data,
  drafts: async (signal?: AbortSignal, params?: { limit?: number; offset?: number; status?: DraftSummary['status'] }) => (await api.get<DraftSummary[]>(`${root}/drafts`, { signal, params })).data,
  summary: async (signal?: AbortSignal) => (await api.get<SelectionSummary>(`${root}/summary`, { signal })).data,
  history: async (signal?: AbortSignal, params?: { limit?: number; offset?: number; draft_id?: string }) => (await api.get<HistorySummary[]>(`${root}/history`, { signal, params })).data,
  historyDetail: async (id: string, signal?: AbortSignal) => (await api.get<HistoryDetail>(`${root}/history/${encodeURIComponent(id)}`, { signal })).data,
  remove: async (id: string, revision: number) => (await api.delete<{ mode: 'deleted' | 'archived' }>(path(id), { params: { expected_revision: revision } })).data,
  create: async (body: DraftInput) => (await api.post<{ id: string; draft: Draft }>(`${root}/drafts`, body)).data,
  get: async (id: string, signal?: AbortSignal) => (await api.get<Draft>(path(id), { signal })).data,
  patch: async (id: string, revision: number, body: Pick<DraftInput, 'name' | 'description'>) => (await api.patch<Draft>(path(id), { ...body, expected_revision: revision })).data,
  analyze: async (id: string, revision: number) => (await api.post<{ draft: Draft }>(`${path(id)}/analyze`, { expected_revision: revision }, slow)).data.draft,
  answer: async (id: string, revision: number, code: string, status: Exclude<AnswerStatus, 'inferred'>, value: Value | null) => (await api.post<Draft>(`${path(id)}/answers`, { expected_revision: revision, code, status, value })).data,
  context: async (id: string, revision: number, code: string, value: Value | null) => (await api.put<Draft>(`${path(id)}/context`, { expected_revision: revision, code, value })).data,
  policy: async (id: string, revision: number, decisions: Policy) => (await api.put<Draft>(`${path(id)}/policy`, { expected_revision: revision, decisions })).data,
  readiness: async (id: string, signal?: AbortSignal) => (await api.get<Readiness>(`${path(id)}/readiness`, { signal })).data,
  run: async (id: string, revision: number, with_llm: boolean) => (await api.post<{ report: Report; revision: number }>(`${path(id)}/run`, { expected_revision: revision, with_llm }, slow)).data,
}
export function workflowError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status
    const detail: unknown = error.response?.data?.detail
    if (status === 409) return 'Черновик изменился в другой вкладке. Проверьте актуальные данные перед повтором.'
    if (status === 503) return 'GigaChat недоступна. Можно продолжить вручную или повторить анализ.'
    if (status === 404) return 'Подбор, отчёт или шаблон не найден либо недоступен.'
    if (status === 403) return 'Недостаточно прав.'
    if (status === 422) return typeof detail === 'string' ? detail : 'Проверьте заполненные значения и настройки.'
    if (!error.response) return 'Ответ сервера не получен. Операция могла сохраниться; проверьте актуальное состояние.'
  }
  return 'Не удалось выполнить операцию. Повторите проверку состояния.'
}

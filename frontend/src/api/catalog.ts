import axios from 'axios'
import { api } from './client'

export type DBMSInput = { name: string; category: string; description: string; license_type: string; official_url: string | null; is_active: boolean }
export type DBMS = DBMSInput & { id: string; created_at: string; updated_at: string }
export type CriterionInput = { code: string; name: string; category: string; description: string; value_type: 'numeric' | 'text' | 'boolean'; unit: string | null; direction: 'MAX' | 'MIN' | 'TARGET'; is_active: boolean }
export type CatalogCriterion = CriterionInput & { id: string }
export type CharacteristicInput = { value_numeric: string | null; value_text: string | null; value_bool: boolean | null; source_url: string | null; measured_at: string | null }
export type Characteristic = CharacteristicInput & { id: string; dbms_id: string; criterion_id: string; updated_at: string }
const dbmsPath = (id: string) => `/dbms/${encodeURIComponent(id)}`
const criteriaPath = (id: string) => `/criteria/${encodeURIComponent(id)}`
const valuePath = (id: string, criterionId: string) => `${dbmsPath(id)}/values/${encodeURIComponent(criterionId)}`

async function all<T>(path: string, signal?: AbortSignal, params: Record<string, unknown> = {}): Promise<T[]> {
  const result: T[] = []
  for (let offset = 0; ; offset += 100) {
    const { data } = await api.get<T[]>(path, { signal, params: { ...params, limit: 100, offset } })
    result.push(...data)
    if (data.length < 100) return result
  }
}
export const catalogApi = {
  dbms: (signal?: AbortSignal, active?: boolean) => all<DBMS>('/dbms', signal, active === undefined ? {} : { active }),
  dbmsDetail: async (id: string, signal?: AbortSignal) => (await api.get<DBMS>(dbmsPath(id), { signal })).data,
  criteria: (signal?: AbortSignal) => all<CatalogCriterion>('/criteria', signal),
  values: async (id: string, signal?: AbortSignal) => (await api.get<Characteristic[]>(`${dbmsPath(id)}/values`, { signal })).data,
  createDBMS: async (body: DBMSInput) => (await api.post<DBMS>('/dbms', body)).data,
  updateDBMS: async (id: string, body: Partial<DBMSInput>) => (await api.patch<DBMS>(dbmsPath(id), body)).data,
  createCriterion: async (body: CriterionInput) => (await api.post<CatalogCriterion>('/criteria', body)).data,
  updateCriterion: async (id: string, body: Partial<CriterionInput>) => (await api.patch<CatalogCriterion>(criteriaPath(id), body)).data,
  putValue: async (id: string, criterionId: string, body: CharacteristicInput) => (await api.put<Characteristic>(valuePath(id, criterionId), body)).data,
  deleteValue: async (id: string, criterionId: string) => { await api.delete(valuePath(id, criterionId)) },
}
export function catalogError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status
    if (status === 403) return 'Недостаточно прав для изменения каталога.'
    if (status === 404) return 'Запись не найдена. Обновите каталог.'
    if (status === 409) return 'Конфликт данных: запись уже существует или связана с другими объектами.'
    if (status === 422) return 'Проверьте тип, формат и обязательные поля.'
    if (!error.response) return 'Ответ сервера не получен. Проверьте актуальные данные перед повтором.'
  }
  return 'Не удалось выполнить операцию. Повторите проверку состояния.'
}

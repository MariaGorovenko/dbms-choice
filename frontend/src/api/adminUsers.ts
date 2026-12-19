import axios from 'axios'
import { api } from './client'
import type { User } from './auth'

export const adminUsersApi = {
  async list(q: string, limit: number, offset: number, signal?: AbortSignal) {
    const { data } = await api.get<{ items: User[]; total: number }>('/admin/users', {
      signal, params: { q: q || undefined, limit, offset },
    })
    return data
  },
  async changeRole(id: string, role: User['role']) {
    const { data } = await api.patch<User>(`/admin/users/${encodeURIComponent(id)}/role`, { role })
    return data
  },
}

export function adminUsersError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    if (error.response?.status === 403) return 'Недостаточно прав администратора.'
    if (error.response?.status === 409) {
      if (error.response.data?.detail === 'Cannot demote the last active administrator') return 'Нельзя понизить роль последнего действующего администратора.'
      return 'Нельзя изменить роль собственной учетной записи.'
    }
    if (error.response?.status === 404) return 'Учетная запись не найдена.'
    if (error.response?.status === 422) return 'Некорректные параметры запроса.'
  }
  return 'Не удалось выполнить операцию. Повторите попытку.'
}

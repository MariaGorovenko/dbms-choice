import axios from 'axios'
import { api } from './client'

export type User = { id: string; email: string; full_name: string; role: 'analyst' | 'admin'; is_active: boolean }
export type Credentials = { email: string; password: string }
export type Registration = Credentials & { full_name: string }

export async function login(data: Credentials): Promise<string> {
  const body = new URLSearchParams({ username: data.email.trim(), password: data.password })
  const { data: result } = await api.post<{ access_token: string; token_type: string }>('/auth/login', body,
    { headers: { 'Content-Type': 'application/x-www-form-urlencoded' } })
  if (!result || typeof result.access_token !== 'string' || !result.access_token || result.token_type?.toLowerCase() !== 'bearer') {
    throw new Error('Некорректный ответ сервера при входе')
  }
  return result.access_token
}
export async function register(data: Registration): Promise<User> {
  const response = await api.post<User>('/auth/register', { ...data, email: data.email.trim(), full_name: data.full_name.trim() })
  return response.data
}
export async function getMe(signal?: AbortSignal): Promise<User> {
  const { data } = await api.get<User>('/auth/me', { signal })
  if (!data || typeof data.id !== 'string' || typeof data.email !== 'string' || typeof data.full_name !== 'string' ||
      (data.role !== 'analyst' && data.role !== 'admin') || data.is_active !== true) {
    throw new Error('Некорректные данные пользователя')
  }
  return data
}
export function authError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    switch (error.response?.status) {
      case 401: return 'Неверная почта или пароль. Проверьте данные и повторите вход.'
      case 403: return 'Недостаточно прав для выполнения операции.'
      case 409: return 'Пользователь с такой почтой уже зарегистрирован.'
      case 422: return 'Проверьте корректность заполнения полей.'
      default: return 'Не удалось связаться с сервером. Повторите попытку.'
    }
  }
  return 'Не удалось обработать ответ сервера. Повторите попытку.'
}

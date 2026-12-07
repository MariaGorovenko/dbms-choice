import { api } from './client'

type ServiceState = 'ok' | 'error'
export type Health = {
  status: 'ok' | 'error'
  database: ServiceState
  redis: ServiceState
}

export function parseHealth(payload: unknown, httpStatus: number): Health {
  if (typeof payload !== 'object' || payload === null) {
    throw new Error('Некорректный ответ API')
  }
  const body = payload as Record<string, unknown>
  const details = httpStatus === 503 ? body.detail : body
  if (typeof details !== 'object' || details === null) {
    throw new Error('Некорректный ответ API')
  }
  const { database, redis } = details as Record<string, unknown>
  if ((database !== 'ok' && database !== 'error') ||
      (redis !== 'ok' && redis !== 'error')) {
    throw new Error('Некорректный ответ API')
  }
  if (httpStatus === 200 && body.status === 'ok' && database === 'ok' && redis === 'ok') {
    return { status: 'ok', database, redis }
  }
  if (httpStatus === 503 && (database === 'error' || redis === 'error')) {
    return { status: 'error', database, redis }
  }
  throw new Error('Некорректный статус API')
}

export async function getHealth(signal?: AbortSignal): Promise<Health> {
  const response = await api.get<unknown>('/health', {
    signal,
    timeout: 10_000,
    validateStatus: (status) => status === 200 || status === 503,
  })
  return parseHealth(response.data, response.status)
}

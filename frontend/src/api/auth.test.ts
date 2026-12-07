import { AxiosError, type AxiosAdapter, type InternalAxiosRequestConfig } from 'axios'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from './client'
import { authError, getMe, login, register } from './auth'
import { getSession, setToken } from '../features/auth/session'

const user = { id: '1', email: 'user@example.com', full_name: 'Анна', role: 'analyst', is_active: true }
const originalAdapter = api.defaults.adapter
function respond(data: unknown, inspect?: (config: InternalAxiosRequestConfig) => void) {
  const adapter: AxiosAdapter = async config => {
    inspect?.(config)
    return { data, status: 200, statusText: 'OK', headers: {}, config }
  }
  api.defaults.adapter = adapter
}
function reject401(beforeReject?: () => void) {
  api.defaults.adapter = async config => {
    beforeReject?.()
    throw new AxiosError('Unauthorized', 'ERR_BAD_REQUEST', config, undefined,
      { data: {}, status: 401, statusText: 'Unauthorized', headers: {}, config })
  }
}
afterEach(() => { setToken(null); api.defaults.adapter = originalAdapter; vi.restoreAllMocks() })

describe('authentication API', () => {
  it('uses the form-encoded login contract without Authorization', async () => {
    setToken('old-token')
    respond({ access_token: 'new-token', token_type: 'bearer' }, config => {
      expect(config.url).toBe('/auth/login')
      expect(config.headers.get('Content-Type')).toBe('application/x-www-form-urlencoded')
      expect(config.headers.get('Authorization')).toBeUndefined()
      expect(new URLSearchParams(config.data).get('username')).toBe(user.email)
      expect(new URLSearchParams(config.data).get('password')).toBe('test+password&123')
    })
    expect(await login({ email: user.email, password: 'test+password&123' })).toBe('new-token')
  })
  it('registers with only the three server fields', async () => {
    respond(user, config => {
      expect(config.url).toBe('/auth/register')
      expect(JSON.parse(config.data)).toEqual({ email: user.email, full_name: user.full_name, password: 'test-password' })
    })
    expect(await register({ email: user.email, full_name: user.full_name, password: 'test-password' })).toEqual(user)
  })
  it('sends a Bearer token and reads the role from /auth/me', async () => {
    setToken('jwt')
    respond(user, config => {
      expect(config.url).toBe('/auth/me')
      expect(config.headers.get('Authorization')).toBe('Bearer jwt')
    })
    expect(await getMe()).toEqual(user)
  })
  it('rejects invalid user data', async () => {
    respond({ ...user, role: 'unknown' })
    await expect(getMe()).rejects.toThrow('Некорректные данные пользователя')
  })
  it('clears the current session on an authenticated 401', async () => {
    setToken('expired')
    reject401()
    await expect(getMe()).rejects.toThrow()
    expect(getSession().token).toBeNull()
    expect(sessionStorage.getItem('dbms-choice.access-token')).toBeNull()
  })
  it('does not clear a newer session for a stale 401 response', async () => {
    setToken('old')
    reject401(() => setToken('new'))
    await expect(getMe()).rejects.toThrow()
    expect(getSession().token).toBe('new')
  })
  it('preserves session on login 401 and maps error', async () => {
    setToken('existing')
    reject401()
    const error = await login({ email: user.email, password: 'invalid' }).catch(err => err)
    expect(authError(error)).toContain('Неверная почта или пароль')
    expect(getSession().token).toBe('existing')
  })
  it('stores token in sessionStorage and removes it on logout', () => {
    setToken('jwt')
    expect(sessionStorage.getItem('dbms-choice.access-token')).toBe('jwt')
    setToken(null)
    expect(sessionStorage.getItem('dbms-choice.access-token')).toBeNull()
  })
})

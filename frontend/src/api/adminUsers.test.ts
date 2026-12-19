import { describe, expect, it, vi } from 'vitest'
import { api } from './client'
import { adminUsersApi } from './adminUsers'

vi.mock('./client', () => ({ api: { get: vi.fn(), patch: vi.fn() } }))

describe('admin users API', () => {
  it('loads a paginated directory with the filter', async () => {
    vi.mocked(api.get).mockResolvedValueOnce({ data: { items: [], total: 0 } })
    expect(await adminUsersApi.list('Maria', 25, 50)).toEqual({ items: [], total: 0 })
    expect(api.get).toHaveBeenCalledWith('/admin/users', { signal: undefined, params: { q: 'Maria', limit: 25, offset: 50 } })
  })
  it('changes only the role with the protected endpoint', async () => {
    vi.mocked(api.patch).mockResolvedValueOnce({ data: { id: 'user-id', role: 'admin' } })
    expect(await adminUsersApi.changeRole('user-id', 'admin')).toEqual({ id: 'user-id', role: 'admin' })
    expect(api.patch).toHaveBeenCalledWith('/admin/users/user-id/role', { role: 'admin' })
  })
})

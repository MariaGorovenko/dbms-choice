import { describe, expect, it, vi, beforeEach } from 'vitest'
import { api } from './client'
import { inventoryApi } from './inventory'

vi.mock('./client', () => ({ api: { get: vi.fn(), post: vi.fn() } }))
beforeEach(() => vi.resetAllMocks())

describe('inventory API', () => {
  it('only includes actual filesystem sources', async () => {
    vi.mocked(api.get).mockResolvedValueOnce({ data: [{ id: 'manual', source_type: 'manual_metadata' }, { id: 'file', source_type: 'filesystem', inventory_directory: 'inventory-data/file' }] })
    expect((await inventoryApi.sources()).map(s => s.id)).toEqual(['file'])
  })
  it('lets the server assign the directory', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({ data: { id: 's' } })
    await inventoryApi.create('Demo', true)
    expect(api.post).toHaveBeenCalledWith('/ecology/inventory/sources', { name: 'Demo', demo: true })
  })
  it('triggers the real inventory scan with the requested threshold', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({ data: { id: 'scan' } })
    await inventoryApi.scan('s', 365)
    expect(api.post).toHaveBeenCalledWith('/ecology/sources/s/scans', { stale_days: 365 })
  })
  it('loads all registry pages instead of truncating the first page', async () => {
    vi.mocked(api.get).mockResolvedValueOnce({ data: Array.from({ length: 500 }, (_, i) => ({ id: String(i) })) }).mockResolvedValueOnce({ data: [{ id: '500' }] })
    expect(await inventoryApi.assets('s')).toHaveLength(501)
    expect(api.get).toHaveBeenLastCalledWith('/ecology/sources/s/assets', { signal: undefined, params: { limit: 500, offset: 500 } })
  })
})

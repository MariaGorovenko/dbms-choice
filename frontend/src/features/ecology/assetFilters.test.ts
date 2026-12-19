import { describe, expect, it } from 'vitest'
import { matchesMetadata } from './assetFilters'
import type { Asset } from '../../api/inventory'
describe('metadata filters', () => {
  const row = { size_bytes: 10, accessed_at_source: '2024-01-01T03:00:00Z' } as Asset
  it('filters by both volume and access date, retaining unknowns only when no date filter is set', () => {
    expect(matchesMetadata(row, 10, '2024-01-02')).toBe(true)
    expect(matchesMetadata(row, 11, '')).toBe(false)
    expect(matchesMetadata(row, null, '2024-01-01')).toBe(false)
    expect(matchesMetadata({ ...row, accessed_at_source: null }, null, '2024-01-02')).toBe(false)
    expect(matchesMetadata({ ...row, accessed_at_source: null }, null, '')).toBe(true)
  })
})

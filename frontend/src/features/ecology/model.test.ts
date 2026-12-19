import { describe, expect, it } from 'vitest'
import { historyPoints, percent, scorePercent } from './model'
import type { HistoryItem } from '../../api/ecology'

describe('ecology display model', () => {
  it('never treats unknown amounts or empty volumes as a measured ratio', () => {
    expect(percent(undefined, 100)).toBeNull()
    expect(percent(0, 0)).toBeNull()
    expect(percent(0, 100)).toBe(0)
    expect(percent(25, 100)).toBe(25)
    expect(scorePercent(1, 0)).toBeNull()
    expect(scorePercent(0, 1)).toBe(0)
  })
  it('uses only actual saved points, orders them and preserves different thresholds', () => {
    const base: HistoryItem = { id: 'a', scan_id: 's', created_at: '2026-12-01T00:00:00Z', assets_found: 2,
      total_size_bytes: 200, duplicate_size_bytes: 100, stale_size_bytes: 100, potential_optimization_bytes: 100,
      ecology_score: .5, quality_score: 1, stale_days: 365 }
    const empty = { ...base, id: 'b', created_at: '2026-12-02T00:00:00Z', assets_found: 0, total_size_bytes: 0, stale_days: 600 }
    const points = historyPoints([empty, base])
    expect(points.map(p => p.id)).toEqual(['a','b'])
    expect(points.map(p => p.stale_days)).toEqual([365,600])
    expect(points.map(p => p.ecology)).toEqual([50,null])
    expect(historyPoints([])).toEqual([])
  })
})

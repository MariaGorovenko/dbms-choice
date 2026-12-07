import { describe, expect, it } from 'vitest'
import { formatDate, pageParams, pageRows } from './model'

describe('history pagination', () => {
  it('requests one extra row to determine whether there is another page', () => {
    expect(pageParams(0)).toEqual({limit:21,offset:0})
    expect(pageParams(2)).toEqual({limit:21,offset:40})
  })
  it('does not show the extra row', () => {
    const result = pageRows(Array.from({length:21},(_,i)=>i))
    expect(result.rows).toHaveLength(20); expect(result.hasNext).toBe(true)
  })
  it('handles empty and last pages', () => {
    expect(pageRows([])).toEqual({rows:[],hasNext:false})
    expect(pageRows([1,2])).toEqual({rows:[1,2],hasNext:false})
  })
  it('formats valid dates and handles invalid values', () => {
    expect(formatDate('invalid')).toBe('—')
    expect(formatDate('2026-01-01T12:00:00Z')).not.toBe('—')
  })
})

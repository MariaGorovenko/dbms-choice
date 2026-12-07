import { describe, expect, it } from 'vitest'
import { parseHealth } from './health'

describe('FastAPI health response', () => {
  it('accepts a healthy response', () => {
    const data = { status: 'ok', database: 'ok', redis: 'ok' }
    expect(parseHealth(data, 200)).toEqual(data)
  })

  it('reads service errors from HTTP 503 detail', () => {
    expect(parseHealth({ detail: { database: 'error', redis: 'ok' } }, 503))
      .toEqual({ status: 'error', database: 'error', redis: 'ok' })
  })

  it('rejects HTML returned by a misconfigured proxy', () => {
    expect(() => parseHealth('<html></html>', 200)).toThrow()
  })

  it('rejects a contradictory health response', () => {
    expect(() => parseHealth({ status: 'ok', database: 'error', redis: 'ok' }, 200)).toThrow()
  })
})

import { describe, expect, it } from 'vitest'
import type { Answer, Criterion, Draft } from '../../api/workflow'
import { confirmedCodes, criterionGroup, displayValue, parseValue, policyFor, resumeStep } from './model'

function answer(status: Answer['status'], value: Answer['value']): Answer {
  return { status, value, source: status === 'inferred' ? 'llm' : 'user', evidence: '' }
}
function draft(overrides: Partial<Draft> = {}): Draft {
  return { id: 'inner', revision: 7, description: 'Test', answers: {}, context: {}, questions: [], ...overrides }
}
describe('wizard rules', () => {
  it('includes only confirmed answers, including false and zero', () => {
    const d = draft({ answers: { z: answer('confirmed', 0), f: answer('confirmed', false), x: answer('inferred', true), y: answer('not_applicable', null) } })
    expect(confirmedCodes(d)).toEqual(['f', 'z'])
    expect(policyFor(d)).toEqual({ f: { weight: 5, mandatory: false }, z: { weight: 5, mandatory: false } })
  })
  it('does not conflate false with missing or not applicable', () => {
    expect(parseValue('boolean', 'false')).toBe(false)
    expect(parseValue('boolean', 'true')).toBe(true)
    expect(parseValue('boolean', '')).toBeUndefined()
    expect(displayValue(false)).toBe('Нет')
    expect(displayValue(null)).toBe('—')
  })
  it('accepts numeric zero and rejects invalid numbers', () => {
    expect(parseValue('numeric', '0')).toBe(0)
    expect(parseValue('numeric', '2.5')).toBe(2.5)
    for (const s of ['', ' ', '-2', 'Infinity', 'abc']) expect(parseValue('numeric', s)).toBeUndefined()
  })
  it('validates text values', () => {
    expect(parseValue('text', '  PostgreSQL  ')).toBe('PostgreSQL')
    expect(parseValue('text', ' ')).toBeUndefined()
    expect(parseValue('text', 'x'.repeat(501))).toBeUndefined()
  })
  it('preserves existing 1–10 policies without adding inferred answers', () => {
    const d = draft({ answers: { a: answer('confirmed', true), b: answer('inferred', true) }, decision_policy: { a: { weight: 7, mandatory: true }, b: { weight: 2, mandatory: false } } })
    expect(policyFor(d)).toEqual({ a: { weight: 7, mandatory: true } })
  })
  it('offers a legacy weight conversion without mutating the draft', () => {
    const d = draft({ answers: { a: answer('confirmed', true), b: answer('confirmed', true) }, decision_policy: { a: { weight: .7, mandatory: true }, b: { weight: .3, mandatory: false } } })
    expect(policyFor(d)).toEqual({ a: { weight: 10, mandatory: true }, b: { weight: 4, mandatory: false } })
    expect(d.decision_policy?.a.weight).toBe(.7)
  })
  it('maps existing backend categories to four groups', () => {
    const c = (category: string) => ({ category } as Criterion)
    expect(criterionGroup(c('integrity'))).toBe('Функциональные')
    expect(criterionGroup(c('scaling'))).toBe('Технические')
    expect(criterionGroup(c('economics'))).toBe('Экономические')
    expect(criterionGroup(c('ecology'))).toBe('Экологические')
  })
  it('resumes a draft at its existing stage', () => {
    expect(resumeStep(draft())).toBe(1)
    expect(resumeStep(draft({ answers: { a: answer('confirmed', false) } }))).toBe(2)
    expect(resumeStep(draft({ decision_policy: { a: { weight: 5, mandatory: false } } }))).toBe(3)
  })
})

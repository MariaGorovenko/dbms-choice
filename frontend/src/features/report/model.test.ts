import { describe, expect, it } from 'vitest'
import type { Candidate, Criterion, CriterionDetail, ReportFacts, ReportRequirement } from '../../api/workflow'
import { boundedPercent, contributionPoints, criterionName, displayRank, formatNumber, leaders, matchStatus, readableWarning, reportValue, weightShare } from './model'

const req: ReportRequirement = { code: 'sql_queries', target: 'True', weight: '0.8', mandatory: true, direction: 'MAX', value_type: 'boolean' }
const criterion: Criterion = { ...req, name: 'Поддержка SQL', description: '', category: 'queries', unit: null, question: '', example: '' }
const detail: CriterionDetail = { target: 'True', actual: 'False', matched: false, mandatory: true, normalized_score: '0', weighted_contribution: '0' }
const candidate = (key: string, rank: number | null, score: string): Candidate => ({ key, name: `DB ${key}`, identifier: key, rank, score, eligible: rank !== null, failed_requirements: rank === null ? [req.code] : [], missing_criteria: [], details: { [req.code]: detail } })
const facts: ReportFacts = { status: 'ranked', requirements: [req], candidates: [candidate('0',1,'100'), candidate('1',2,'100.0'), candidate('2',3,'60'), candidate('3',null,'0')], coverage: {}, warnings: [], ties: [{ score:'100', candidate_keys:['0','1'], note:'' }], context_used_for_scoring: false }

describe('saved report presentation', () => {
  it('uses catalog names and falls back to the saved code', () => {
    expect(criterionName('sql_queries',[criterion])).toBe('Поддержка SQL')
    expect(criterionName('unknown',[criterion])).toBe('unknown')
  })
  it('localizes Python boolean strings without changing text criteria', () => {
    expect(reportValue('True','boolean')).toBe('Да')
    expect(reportValue('False','boolean')).toBe('Нет')
    expect(reportValue('False','text')).toBe('False')
  })
  it('distinguishes absent values from negative and zero values', () => {
    expect(reportValue(null,'boolean')).toBe('Нет данных')
    expect(reportValue('0','numeric')).toBe('0')
    expect(matchStatus(detail)).toBe('unmatched')
    expect(matchStatus({...detail,actual:null})).toBe('missing')
    expect(matchStatus({...detail,actual:'False',matched:true})).toBe('matched')
  })
  it('formats zero and rejects missing numbers without inventing zero', () => {
    expect(formatNumber('0')).toBe('0')
    expect(formatNumber('')).toBe('—')
    expect(formatNumber(null)).toBe('—')
    expect(formatNumber('Infinity')).toBe('—')
  })
  it('computes only relative weight shares from the stored weights', () => {
    const r2 = {...req,code:'foreign_keys',weight:'0.2'}
    expect(weightShare(req,[req,r2])).toBeCloseTo(80)
    expect(weightShare(r2,[req,r2])).toBeCloseTo(20)
  })
  it('converts contribution fractions to points without replacing server score', () => {
    expect(contributionPoints({...detail,weighted_contribution:'0.35'})).toBeCloseTo(35)
    expect(contributionPoints(detail)).toBe(0)
    expect(contributionPoints(undefined)).toBeNull()
    expect(contributionPoints({...detail,weighted_contribution:''})).toBeNull()
  })
  it('groups ranks using the exact server tie keys', () => {
    expect(facts.candidates.map(c => displayRank(c,facts))).toEqual([1,1,3,null])
  })
  it('does not group distinct candidates with equal rounded display scores', () => {
    const different = {...facts, ties:[], candidates:[candidate('0',1,'99.999999'),candidate('1',2,'100')]}
    expect(displayRank(different.candidates[1],different)).toBe(2)
  })
  it('recognizes multiple leaders without selecting a winner', () => {
    expect(leaders(facts).map(c => c.key)).toEqual(['0','1'])
  })
  it('handles all-excluded and eligible zero cases separately', () => {
    expect(leaders({...facts,candidates:[candidate('3',null,'0')],ties:[]})).toEqual([])
    expect(leaders({...facts,candidates:[candidate('3',1,'0')],ties:[]}).map(c=>c.key)).toEqual(['3'])
  })
  it('localizes whole criterion codes in warnings', () => {
    expect(readableWarning('Нет данных: sql_queries, sql_queries_extra',[criterion])).toBe('Нет данных: Поддержка SQL, sql_queries_extra')
  })
  it('bounds visual bar widths without modifying the displayed score', () => {
    expect([boundedPercent(-2),boundedPercent(110),boundedPercent(50),boundedPercent(NaN)]).toEqual([0,100,50,0])
  })
})

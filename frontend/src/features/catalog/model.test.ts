import { describe, expect, it } from 'vitest'
import type { Characteristic } from '../../api/catalog'
import { categoryName, coverage, indexValues, localDateTime, pairKey, rawValue, safeUrl, valueLabel, valuePayload } from './model'
const value: Characteristic = {id:'v', dbms_id:'d',criterion_id:'c',value_bool:false,value_numeric:null,value_text:null,source_url:null,measured_at:null,updated_at:'2026-01-01T00:00:00Z'}
describe('catalog model',()=>{
  it('distinguishes false from missing',()=>{expect(valueLabel(value)).toBe('Нет');expect(valueLabel()).toBe('Нет данных');expect(rawValue(value)).toBe('false')})
  it('preserves zero and unit',()=>{expect(valueLabel({...value,value_bool:null,value_numeric:'0'},'ms')).toBe('0 ms')})
  it('sends a single typed value with explicit nulls',()=>{expect(valuePayload('boolean','false','','')).toEqual({value_bool:false,value_numeric:null,value_text:null,source_url:null,measured_at:null})})
  it('preserves decimal precision and accepts decimal comma',()=>{expect(valuePayload('numeric','0,123456789012345678','','').value_numeric).toBe('0.123456789012345678')})
  it('rejects missing boolean and invalid numbers',()=>{expect(()=>valuePayload('boolean','','','')).toThrow();expect(()=>valuePayload('numeric','NaN','','')).toThrow();expect(()=>valuePayload('numeric','1x','','')).toThrow();expect(()=>valuePayload('numeric','-1','','')).toThrow()})
  it('rejects blank text and unsafe links',()=>{expect(()=>valuePayload('text',' ','','')).toThrow();expect(()=>valuePayload('text','abc','javascript:alert(1)','')).toThrow();expect(safeUrl('data:text/plain,hello')).toBeNull();expect(safeUrl('https://example.com')).toBe('https://example.com/')})
  it('converts dates and keeps absent dates blank',()=>{const date='2026-01-01T12:34:56Z';expect(valuePayload('text','abc','',localDateTime(date)).measured_at).toBe('2026-01-01T12:34:56.000Z');expect(localDateTime(null)).toBe('');expect(()=>valuePayload('text','x','','invalid')).toThrow()})
  it('counts known false and distinguishes unsourced from missing',()=>{const index=indexValues([value,{...value,id:'v2',criterion_id:'c2',source_url:'https://example.com'}]);expect(index.get(pairKey('d','c'))).toEqual(value);expect(coverage(['d','d2'],['c','c2'],index)).toEqual({total:4,known:2,missing:2,sourced:1,withoutSource:1,percent:50})})
  it('handles an empty matrix and unknown categories',()=>{expect(coverage([],['c'],new Map()).percent).toBe(0);expect(categoryName('custom')).toBe('custom')})
})

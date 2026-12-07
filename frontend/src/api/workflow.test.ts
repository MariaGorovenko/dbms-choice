import { AxiosError, type AxiosAdapter, type InternalAxiosRequestConfig } from 'axios'
import { afterEach, describe, expect, it } from 'vitest'
import { api } from './client'
import { workflow, workflowError } from './workflow'
import { setToken } from '../features/auth/session'

const adapter = api.defaults.adapter
const root = '/requirements-workflow'
const route = `${root}/drafts/outer`
function response(data: unknown, check: (c: InternalAxiosRequestConfig) => void) {
  const next: AxiosAdapter = async config => {
    check(config)
    return { data, config, status: 200, statusText: 'OK', headers: {} }
  }
  api.defaults.adapter = next
}
function verify(url: string, method: string, body?: unknown) {
  return (c: InternalAxiosRequestConfig) => {
    expect(c.url).toBe(url); expect(c.method).toBe(method)
    if (body !== undefined) expect(JSON.parse(c.data)).toEqual(body)
  }
}
afterEach(() => { api.defaults.adapter = adapter; setToken(null) })
describe('workflow API', () => {
  it('creates from a real template and keeps the external record ID', async () => {
    const body = { name: 'Shop', description: 'Orders', template_id: 'template-id' }
    response({ id: 'outer', draft: { id: 'inner', revision: 2 } }, verify(`${root}/drafts`, 'post', body))
    expect((await workflow.create(body)).id).toBe('outer')
  })
  it('creates a custom draft without a template', async () => {
    const body = { name: 'Shop', description: 'Orders' }
    response({ id: 'outer', draft: {} }, verify(`${root}/drafts`, 'post', body))
    await workflow.create(body)
  })
  it('gets catalog, templates, drafts and external ID state', async () => {
    response({}, verify(`${root}/catalog`, 'get')); await workflow.catalog()
    response([], verify(`${root}/templates`, 'get')); await workflow.templates()
    response([], verify(`${root}/drafts`, 'get')); await workflow.drafts()
    response({ revision: 4 }, verify(route, 'get')); expect((await workflow.get('outer')).revision).toBe(4)
  })
  it('patches description and passes the exact current revision', async () => {
    response({ revision: 8 }, verify(route, 'patch', { expected_revision: 7, name: 'Shop', description: 'SQL' }))
    expect((await workflow.patch('outer', 7, { name: 'Shop', description: 'SQL' })).revision).toBe(8)
  })
  it('reads the updated draft from analyze wrapper and allows revision jumps', async () => {
    response({ draft: { revision: 22 }, analysis: {} }, verify(`${route}/analyze`, 'post', { expected_revision: 8 }))
    expect((await workflow.analyze('outer', 8)).revision).toBe(22)
  })
  it('preserves false and sends null when undoing confirmation', async () => {
    response({}, verify(`${route}/answers`, 'post', { expected_revision: 22, code: 'sql_queries', status: 'confirmed', value: false }))
    await workflow.answer('outer', 22, 'sql_queries', 'confirmed', false)
    response({}, verify(`${route}/answers`, 'post', { expected_revision: 23, code: 'sql_queries', status: 'not_applicable', value: null }))
    await workflow.answer('outer', 23, 'sql_queries', 'not_applicable', null)
    response({}, verify(`${route}/answers`, 'post', { expected_revision: 24, code: 'sql_queries', status: 'unknown', value: null }))
    await workflow.answer('outer', 24, 'sql_queries', 'unknown', null)
  })
  it('saves context separately from requirements', async () => {
    response({}, verify(`${route}/context`, 'put', { expected_revision: 25, code: 'peak_users', value: '100' }))
    await workflow.context('outer', 25, 'peak_users', '100')
  })
  it('sends raw relative weights and mandatory flags', async () => {
    const decisions = { sql_queries: { weight: 10, mandatory: true } }
    response({}, verify(`${route}/policy`, 'put', { expected_revision: 26, decisions }))
    await workflow.policy('outer', 26, decisions)
  })
  it('checks readiness and requests a manual calculation', async () => {
    response({ ready: true, revision: 27 }, verify(`${route}/readiness`, 'get'))
    expect((await workflow.readiness('outer')).ready).toBe(true)
    response({ revision: 28, report: { commentary_status: 'not_requested' } }, verify(`${route}/run`, 'post', { expected_revision: 27, with_llm: false }))
    expect((await workflow.run('outer', 27, false)).revision).toBe(28)
  })
  it('maps conflict and model failure without retrying writes', async () => {
    let calls = 0
    api.defaults.adapter = async config => { calls++; throw new AxiosError('Conflict', 'ERR_BAD_REQUEST', config, undefined, { data: {}, status: 409, statusText: 'Conflict', headers: {}, config }) }
    const e = await workflow.answer('outer', 7, 'sql_queries', 'confirmed', true).catch(error => error)
    expect(workflowError(e)).toContain('другой вкладке'); expect(calls).toBe(1)
    api.defaults.adapter = async config => { throw new AxiosError('Unavailable', 'ERR_BAD_RESPONSE', config, undefined, { data: {}, status: 503, statusText: 'Unavailable', headers: {}, config }) }
    expect(workflowError(await workflow.analyze('outer', 7).catch(error => error))).toContain('продолжить вручную')
  })
})

describe('history API', () => {
  it('lists filtered selections and paginated history', async () => {
    response([], c => { verify(`${root}/drafts`, 'get')(c); expect(c.params).toEqual({status:'completed',limit:21,offset:20}) })
    await workflow.drafts(undefined, {status:'completed',limit:21,offset:20})
    response([], c => { verify(`${root}/history`, 'get')(c); expect(c.params).toEqual({draft_id:'outer',limit:21}) })
    await workflow.history(undefined, {draft_id:'outer',limit:21})
  })
  it('loads immutable report and counts', async () => {
    response({id:'historic'}, verify(`${root}/history/historic`, 'get'))
    expect((await workflow.historyDetail('historic')).id).toBe('historic')
    response({drafts:2,completed:3,reports:4}, verify(`${root}/summary`, 'get'))
    expect((await workflow.summary()).reports).toBe(4)
  })
  it('deletes with the exact revision in query parameters', async () => {
    response({mode:'archived'}, c => {verify(route, 'delete')(c); expect(c.params).toEqual({expected_revision:7})})
    expect((await workflow.remove('outer',7)).mode).toBe('archived')
  })
})

import { useEffect, useRef, useState } from 'react'
import axios from 'axios'
import { Alert, Button, Card, Space, Spin, Steps, Typography } from 'antd'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { workflow, workflowError, type Draft, type Policy, type Value } from '../api/workflow'
import { useAuth } from '../features/auth/AuthProvider'
import { getSession } from '../features/auth/session'
import { confirmedCodes, resumeStep, steps } from '../features/selection/model'
import { ClarificationStep, DescriptionStep, PolicyStep, RequirementsStep } from '../features/selection/Steps'
import { ReadinessStep } from '../features/selection/ReadinessStep'

type Change = (revision: number) => Promise<Draft>
type Pending = { change: Change; label: string; next?: number }
export function SelectionWizardPage() {
  const { id } = useParams()
  const { user } = useAuth()
  return id && user ? <Wizard key={`${user.id}:${id}`} id={id} userId={user.id} /> : null
}
function Wizard({ id, userId }: { id: string; userId: string }) {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const [draft, setDraft] = useState<Draft | null>(null)
  const current = useRef<Draft | null>(null)
  const initialStep = useRef<number | null>(null)
  const lock = useRef(false)
  const mounted = useRef(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [blocked, setBlocked] = useState(false)
  const [retry, setRetry] = useState<Pending | null>(null)
  const [editorEpoch, setEditorEpoch] = useState(0)
  const catalog = useQuery({ queryKey: ['workflow', userId, 'catalog'], queryFn: ({ signal }) => workflow.catalog(signal) })
  function accept(value: Draft) {
    if (initialStep.current === null) initialStep.current = resumeStep(value)
    current.current = value; setDraft(value)
  }
  function go(step: number) { setParams({ step: String(step + 1) }) }
  useEffect(() => {
    mounted.current = true
    const controller = new AbortController()
    workflow.get(id, controller.signal).then(value => { if (!controller.signal.aborted) accept(value) }).catch(e => { if (!controller.signal.aborted) setError(workflowError(e)) })
    return () => { mounted.current = false; controller.abort() }
  }, [id])
  const selected = Number(params.get('step'))
  const step = Number.isInteger(selected) && selected >= 1 && selected <= 5 ? selected - 1 : initialStep.current ?? 0
  const count = draft ? confirmedCodes(draft).length : 0
  async function refresh() {
    if (lock.current) return
    lock.current = true; setBusy('Загрузка актуального черновика…')
    try { accept(await workflow.get(id)); setBlocked(false); setError(retry ? 'Актуальная версия загружена. Проверьте последнее изменение.' : ''); setEditorEpoch(v => v+1) }
    catch(e) { setError(workflowError(e)); setBlocked(true) }
    finally { lock.current = false; setBusy('') }
  }
  async function change(action: Change, label: string, next?: number, replayable = true): Promise<boolean> {
    if (lock.current || !current.current || blocked) return false
    lock.current = true; setBusy(label); setError(''); setRetry(null)
    const generation = getSession().generation
    const active = () => mounted.current && getSession().generation === generation
    try {
      const updated = await action(current.current.revision)
      if (!active()) return false
      accept(updated); if (next !== undefined) go(next)
      return true
    } catch(e) {
      if (!active()) return false
      setError(workflowError(e))
      const status = axios.isAxiosError(e) ? e.response?.status : undefined
      if (status === 409 || status === undefined || status >= 500 && status !== 503) {
        if (status === 409 && replayable) setRetry({ change: action, label, next })
        try {
          const latest = await workflow.get(id)
          if (active()) { accept(latest); setEditorEpoch(v => v+1); setBlocked(false) }
        } catch { if (active()) setBlocked(true) }
      }
      return false
    } finally { lock.current = false; if (active()) setBusy('') }
  }
  const saveAnswer = (code: string, status: 'confirmed' | 'unknown' | 'not_applicable', value: Value | null) => change(rev => workflow.answer(id, rev, code, status, value), `Требование ${code}: ${status === 'confirmed' ? String(value) : status === 'unknown' ? 'не определено' : 'не применимо'}`)
  const saveContext = (code: string, value: Value | null) => change(rev => workflow.context(id, rev, code, value), `Сохранение контекста: ${code}`)
  const savePolicy = (policy: Policy) => change(rev => workflow.policy(id, rev, policy), 'Сохранение приоритетов…', 4)
  function run(withLlm: boolean) {
    void change(async rev => {
      const response = await workflow.run(id, rev, withLlm)
      // run returns report+revision, unlike the other mutations.
      return { ...current.current!, revision: response.revision, last_report: response.report }
    }, withLlm ? 'Выполняется расчёт и анализ GigaChat…' : 'Выполняется математический расчёт…', undefined, false).then(ok => { if (ok && mounted.current) navigate(`/selection/${id}/report`) })
  }
  const disabled = !!busy || blocked || !!retry
  return <section className="page-stack">
    <div><Typography.Title level={2}>{draft?.name || 'Подбор СУБД'}</Typography.Title><Space wrap><Link to="/selection/new">Новый или существующий подбор</Link>{draft && <Typography.Text type="secondary">Версия {draft.revision} · Подтверждено: {count}</Typography.Text>}{draft?.last_report && <Link to={`/selection/${id}/report`}>Открыть сохранённый отчёт</Link>}</Space></div>
    {error && <Alert type="error" showIcon title={error} description={retry ? `Серверная версия загружена. Операция: ${retry.label}. Можно явно повторить изменение или отказаться от него.` : blocked ? 'Изменения заблокированы до успешной загрузки черновика.' : undefined} action={retry && !blocked ? <Space wrap><Button disabled={!!busy} onClick={() => void change(retry.change, retry.label, retry.next)}>Повторить моё изменение</Button><Button disabled={!!busy} onClick={() => { setRetry(null); setError('') }}>Отказаться</Button></Space> : <Button disabled={!!busy} onClick={() => void refresh()}>Загрузить черновик</Button>} />}
    {busy && <Alert type="info" showIcon title={<Space><Spin size="small" />{busy}</Space>} description="Не отправляйте повторный запрос. Состояние обновится после ответа сервера." />}
    {catalog.isError && <Alert type="error" title="Не удалось получить каталог критериев" action={<Button onClick={() => void catalog.refetch()}>Повторить</Button>} />}
    {!draft || !catalog.data ? (!error && !catalog.isError && <Card><Spin /></Card>) : <>
      <Card><Steps current={step} size="small" items={steps.map(title => ({ title }))} onChange={disabled ? undefined : i => go(i)} /></Card>
      <div key={`${step}:${editorEpoch}`}>
        {step === 0 && <DescriptionStep draft={draft} busy={disabled} save={(name, description) => change(rev => workflow.patch(id, rev, { name, description }), 'Сохранение описания…')} />}
        {step === 1 && <ClarificationStep draft={draft} catalog={catalog.data} busy={disabled} analyze={() => void change(rev => workflow.analyze(id, rev), 'GigaChat анализирует описание…', undefined, false)} saveAnswer={saveAnswer} saveContext={saveContext} />}
        {step === 2 && <RequirementsStep draft={draft} catalog={catalog.data} busy={disabled} save={saveAnswer} />}
        {step === 3 && <PolicyStep draft={draft} catalog={catalog.data} busy={disabled} save={savePolicy} />}
        {step === 4 && <ReadinessStep id={id} userId={userId} draft={draft} catalog={catalog.data} busy={disabled} run={run} reload={() => void refresh()} />}
      </div>
      <Card><div className="wizard-footer"><Button disabled={disabled || step === 0} onClick={() => go(step-1)}>Назад</Button><Typography.Text type="secondary">Шаг {step+1} из 5 · сохраняйте изменения перед переходом</Typography.Text>{step < 3 ? <Button type="primary" disabled={disabled || step === 2 && count === 0} onClick={() => go(step+1)}>{step === 1 ? 'К требованиям (можно без ИИ)' : 'Продолжить'}</Button> : <span />}</div></Card>
    </>}
  </section>
}

import { useRef, useState } from 'react'
import { Alert, Button, Card, Input, Radio, Spin, Typography } from 'antd'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { workflow, workflowError } from '../api/workflow'
import { useAuth } from '../features/auth/AuthProvider'
import { getSession } from '../features/auth/session'

export function NewSelectionPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const templates = useQuery({ queryKey: ['workflow', user?.id, 'templates'], queryFn: ({ signal }) => workflow.templates(signal) })
  const drafts = useQuery({ queryKey: ['workflow', user?.id, 'drafts', 'recent'], queryFn: ({ signal }) => workflow.drafts(signal, { limit: 5 }), refetchOnMount: 'always' })
  const [selected, setSelected] = useState('custom')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const lock = useRef(false)
  const valid = !!name.trim() && !!description.trim()
  async function create() {
    if (lock.current || !valid) return
    lock.current = true; setBusy(true); setError('')
    const generation = getSession().generation
    try {
      const result = await workflow.create({ name: name.trim(), description: description.trim(), ...(selected !== 'custom' ? { template_id: selected } : {}) })
      if (generation === getSession().generation) navigate(`/selection/${result.id}?step=2`)
    } catch (e) {
      setError(workflowError(e)); void drafts.refetch()
    } finally { lock.current = false; setBusy(false) }
  }
  return <section className="page-stack">
    <div><Typography.Title level={2}>Новый подбор СУБД</Typography.Title><Typography.Paragraph type="secondary">Шаг 1 из 5 · Описание информационной системы</Typography.Paragraph></div>
    {error && <Alert type="error" showIcon title={error} />}
    <Card title="Выберите сценарий">
      {templates.isPending && <Spin />}
      {templates.isError && <Alert type="warning" title="Не удалось загрузить шаблоны" action={<Button onClick={() => void templates.refetch()}>Повторить</Button>} />}
      <Radio.Group value={selected} disabled={busy} className="scenario-grid" onChange={e => {
        const id = String(e.target.value); setSelected(id)
        const t = templates.data?.find(item => item.id === id)
        setName(t?.name ?? ''); setDescription(t?.description || t?.name || '')
      }}>
        {(templates.data ?? []).map(t => <Radio key={t.id} value={t.id} className="scenario-option"><strong>{t.name}</strong><span>{t.description}</span></Radio>)}
        <Radio value="custom" className="scenario-option"><strong>Свой сценарий</strong><span>Самостоятельное описание системы</span></Radio>
      </Radio.Group>
    </Card>
    <Card title="Описание системы">
      <div className="wizard-fields">
        <label>Название подбора<Input maxLength={150} value={name} disabled={busy} onChange={e => setName(e.target.value)} placeholder="Например, интернет-магазин" /></label>
        <label>Назначение, данные, нагрузка и ограничения<Input.TextArea rows={5} maxLength={8000} showCount value={description} disabled={busy} onChange={e => setDescription(e.target.value)} /></label>
        <Typography.Text type="secondary">Шаблон предлагает требования, но не подтверждает их. На следующем шаге можно использовать GigaChat или продолжить вручную.</Typography.Text>
        <div><Button type="primary" loading={busy} disabled={!valid} onClick={() => void create()}>Создать черновик и продолжить</Button></div>
      </div>
    </Card>
    <Card title="Продолжить существующий подбор" extra={<Link to="/history">Все подборы</Link>}>
      {drafts.isPending && <Spin />}
      {drafts.isError && <Alert type="warning" title="Не удалось загрузить черновики" action={<Button onClick={() => void drafts.refetch()}>Повторить</Button>} />}
      {drafts.data?.length === 0 && <Typography.Text type="secondary">Черновиков пока нет.</Typography.Text>}
      {drafts.data?.map(d => <div className="draft-list-row" key={d.id}><div><strong>{d.name}</strong><div className="wizard-muted">{d.confirmed_count} подтверждено · {d.status === 'completed' ? 'Отчёт готов' : 'Черновик'}</div></div><Link to={d.status === 'completed' ? `/selection/${d.id}/report` : `/selection/${d.id}`}>Открыть</Link></div>)}
    </Card>
  </section>
}

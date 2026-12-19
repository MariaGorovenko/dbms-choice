import { useState } from 'react'
import { Alert, Button, Card, Checkbox, Col, Empty, Input, InputNumber, Popconfirm, Row, Select, Space, Statistic, Table, Tag, Typography } from 'antd'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { inventoryApi, inventoryError } from '../api/inventory'
import { retentionApi, type Candidate, type Policy, type PolicyInput } from '../api/retention'
import { useAuth } from '../features/auth/AuthProvider'
import { getSession } from '../features/auth/session'
import { bytes, fileCategory } from './InventoryPage'

const initial: PolicyInput = { name: '', asset_type: null, retention_days: 365, action: 'ARCHIVE', is_active: true }
const actionName = (action: string) => action === 'ARCHIVE' ? 'Архивировать' : 'Удалить после подтверждения'
const date = (value: string) => new Date(value).toLocaleString('ru-RU')
const statusName = (status: string) => ({ ACTIVE: 'В наличии', ARCHIVED: 'В архиве', DELETED: 'Удален', MISSING: 'Отсутствует', UNVERIFIED: 'Не проверен' }[status] ?? status)
const eventName = (action: string) => ({
  RETENTION_POLICY_CREATE: 'Создание политики', RETENTION_POLICY_UPDATE: 'Изменение политики',
  RETENTION_ARCHIVE: 'Архивирование', RETENTION_DELETE_CONFIRMED: 'Подтверждение удаления',
  RETENTION_DELETE_STARTED: 'Начато удаление', RETENTION_DELETE: 'Фактическое удаление', RETENTION_ERROR: 'Ошибка операции',
}[action] ?? action)

export function LifecyclePage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const [selected, setSelected] = useState('')
  const [draft, setDraft] = useState<PolicyInput>(initial)
  const [editing, setEditing] = useState<string>()
  const [confirmation, setConfirmation] = useState<{ source: string; asset: string; id: string }>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const sources = useQuery({ queryKey: ['inventory', user?.id, 'sources'], queryFn: ({ signal }) => inventoryApi.sources(signal), retry: false })
  const sourceId = sources.data?.find(s => s.id === selected)?.id ?? sources.data?.[0]?.id ?? ''
  const view = useQuery({ queryKey: ['retention', user?.id, sourceId], queryFn: ({ signal }) => retentionApi.view(sourceId, signal),
    enabled: !!sourceId, retry: false, refetchInterval: 10000 })
  const data = view.data
  const canManage = user?.role === 'admin' && data?.editable
  const canApply = canManage && data?.ready && data?.demo
  function resetDraft() { setDraft(initial); setEditing(undefined) }
  async function perform(operation: () => Promise<string>) {
    if (busy) return
    const generation = getSession().generation
    setBusy(true); setError(''); setNotice('')
    try {
      const message = await operation()
      if (generation !== getSession().generation) return
      setNotice(message)
      await Promise.all([qc.invalidateQueries({ queryKey: ['retention', user?.id] }),
        qc.invalidateQueries({ queryKey: ['inventory', user?.id] })])
    } catch (err) {
      if (generation === getSession().generation) setError(inventoryError(err))
    } finally { setBusy(false) }
  }
  function edit(p: Policy) {
    setEditing(p.id)
    setDraft({ name: p.name, asset_type: p.asset_type, retention_days: p.retention_days, action: p.action, is_active: p.is_active })
  }
  async function confirm(c: Candidate) {
    const generation = getSession().generation
    const result = await retentionApi.confirm(sourceId, c)
    if (generation === getSession().generation) setConfirmation({ source: sourceId, asset: c.asset_id, id: result.confirmation_id })
    return 'Подтверждение сохранено на 10 минут. Файл пока не удален.'
  }
  return <section className="page-stack">
    <div><Typography.Title level={2}>Жизненный цикл данных</Typography.Title>
      <Typography.Paragraph type="secondary">Политики срока хранения, архивирование и контролируемое удаление файлов.</Typography.Paragraph></div>
    <Alert type="info" showIcon title="Безопасный демонстрационный режим" description="Операции разрешены только для заранее созданных синтетических устаревших файлов с исходным содержимым. Рабочие данные, резервные копии и исторические отчеты системы защищены. Срок считается по дате изменения. Архивирование перемещает файл в локальный архив, но не освобождает место на том же диске." />
    <Card title="Источник данных">
      {sources.isError ? <Alert type="error" title={inventoryError(sources.error)} /> :
        sourceId ? <Select aria-label="Источник для политик" value={sourceId} disabled={busy} style={{ width: '100%' }}
          onChange={id => { setSelected(id); resetDraft(); setConfirmation(undefined); setError(''); setNotice('') }}
          options={sources.data?.map(s => ({ value: s.id, label: s.name + (s.demo ? ' (демо)' : '') }))} /> :
        <Empty description={sources.isPending ? 'Загрузка…' : 'Сначала зарегистрируйте источник в разделе инвентаризации'} />}
      {view.isError && <Alert type="error" title={inventoryError(view.error)} action={<Button onClick={() => void view.refetch()}>Повторить</Button>} />}
      {data && !data.demo && <Alert type="info" title="Для обычного источника доступны политики и рекомендации без файловых операций." />}
      {data && !data.ready && <Alert type="warning" title={data.editable ? 'Выполните полное сканирование источника.' : 'Источник неактивен.'} />}
    </Card>
    {data && <>
      <Row gutter={[16,16]}>
        {Object.entries({ 'Кандидаты по сроку хранения': data.candidate_bytes, 'В локальном архиве': data.archived_bytes, 'Удалено (логический объем)': data.deleted_bytes }).map(([label, value]) =>
          <Col xs={24} md={8} key={label}><Card><Statistic title={label} value={bytes(value)} /></Card></Col>)}
      </Row>
      <Card title="Политики хранения" extra={canApply && <Button loading={busy} disabled={busy} onClick={() => void perform(async () => {
        const result = await retentionApi.apply(sourceId)
        return `Архивировано: ${result.archived}, объем: ${bytes(result.archived_bytes)}, ошибок: ${result.errors}.`
      })}>Применить архивирование</Button>}>
        <Typography.Paragraph type="secondary">Правило категории имеет приоритет над общим правилом. Автоматический процесс проверяет правила архивирования каждые 60 секунд; удаление всегда выполняется вручную.</Typography.Paragraph>
        {canManage && <Space wrap style={{ marginBottom: 16 }}>
          <Input aria-label="Название политики" placeholder="Название политики" maxLength={150} value={draft.name} disabled={busy} onChange={e => setDraft({ ...draft, name: e.target.value })} />
          <Select<'all' | 'export' | 'report' | 'other'> aria-label="Категория политики" value={draft.asset_type ?? 'all'} disabled={busy} onChange={v => setDraft({ ...draft, asset_type: v === 'all' ? null : v })} options={[
            { value: 'all', label: 'Все разрешенные' }, { value: 'export', label: 'Выгрузки' }, { value: 'report', label: 'Отчеты' }, { value: 'other', label: 'Прочее' }]} />
          <InputNumber aria-label="Срок хранения, дней" min={1} max={36500} precision={0} value={draft.retention_days} disabled={busy} onChange={v => { if (v && v >= 1 && v <= 36500) setDraft({ ...draft, retention_days: v }) }} />
          <Select aria-label="Действие политики" value={draft.action} disabled={busy} onChange={v => setDraft({ ...draft, action: v })}
            options={[{ value: 'ARCHIVE', label: 'Архивировать' }, { value: 'DELETE', label: 'Удалять с подтверждением' }]} />
          <Checkbox checked={draft.is_active} disabled={busy} onChange={e => setDraft({ ...draft, is_active: e.target.checked })}>Активна</Checkbox>
          <Button type="primary" disabled={!draft.name.trim() || busy} loading={busy} onClick={() => void perform(async () => {
            const generation = getSession().generation
            await retentionApi.save(sourceId, { ...draft, name: draft.name.trim() }, editing)
            if (generation === getSession().generation) resetDraft()
            return 'Политика сохранена.'
          })}>{editing ? 'Сохранить изменения' : 'Создать политику'}</Button>
          {editing && <Button disabled={busy} onClick={resetDraft}>Отмена</Button>}
        </Space>}
        {error && <Alert type="error" showIcon title={error} />}
        {notice && <Alert type="success" showIcon title={notice} />}
        <Table<Policy> rowKey="id" dataSource={data.policies} pagination={false} scroll={{ x: 700 }} columns={[
          { title: 'Правило', dataIndex: 'name' }, { title: 'Категория', render: (_, p) => p.asset_type ? fileCategory(p.asset_type) : 'Все разрешенные' },
          { title: 'Дней', dataIndex: 'retention_days' }, { title: 'Действие', dataIndex: 'action', render: actionName },
          { title: 'Активность', render: (_, p) => <Tag color={p.is_active ? 'green' : 'default'}>{p.is_active ? 'Активна' : 'Выключена'}</Tag> },
          ...(canManage ? [{ title: '', render: (_: unknown, p: Policy) => <Button disabled={busy} onClick={() => edit(p)}>Редактировать</Button> }] : []),
        ]} />
      </Card>
      <Card title="Объекты с истекшим сроком хранения">
        <Table<Candidate> rowKey="asset_id" dataSource={data.candidates} pagination={{ pageSize: 10 }} scroll={{ x: 800 }} columns={[
          { title: 'Объект', dataIndex: 'path' }, { title: 'Объем', dataIndex: 'size_bytes', render: bytes },
          { title: 'Срок истек', dataIndex: 'expires_at', render: date }, { title: 'Рекомендация', render: (_, c) => c.actionable ? actionName(c.policy.action) : 'Проверить вручную: ' + actionName(c.policy.action) },
          { title: 'Подтверждение и выполнение', render: (_, c) => {
            if (!canApply || !c.actionable || c.policy.action !== 'DELETE') return '—'
            if (confirmation?.source === sourceId && confirmation.asset === c.asset_id) return <Popconfirm title={'Безвозвратно удалить ' + c.path + '?'} okText="Удалить файл" cancelText="Отмена"
              onConfirm={() => void perform(async () => {
                try {
                  const result = await retentionApi.delete(sourceId, c.asset_id, confirmation.id)
                  return `Файл удален. Логический объем: ${bytes(result.deleted_bytes)}.`
                } finally { setConfirmation(undefined) }
              })}><Button danger disabled={busy}>Фактически удалить</Button></Popconfirm>
            return <Popconfirm title={'Подтвердить удаление ' + c.path + '?'} description="Это только подтверждение; файл пока останется на диске." okText="Подтвердить" cancelText="Отмена"
              onConfirm={() => void perform(() => confirm(c))}><Button disabled={busy}>Подтвердить удаление</Button></Popconfirm>
          } },
        ]} />
      </Card>
      <Card title="Статусы объектов">
        <Table rowKey="id" dataSource={data.assets} pagination={{ pageSize: 10 }} scroll={{ x: 600 }} columns={[
          { title: 'Файл', dataIndex: 'path' }, { title: 'Категория', dataIndex: 'asset_type', render: fileCategory },
          { title: 'Объем', dataIndex: 'size_bytes', render: bytes }, { title: 'Статус', dataIndex: 'status', render: statusName },
          { title: 'Защита', render: (_, a) => a.protected ? <Tag>Защищен</Tag> : 'Демо-объект' },
        ]} />
      </Card>
      <Card title="Журнал операций (последние 100)">
        <Table rowKey="id" dataSource={data.activity} pagination={{ pageSize: 10 }} scroll={{ x: 700 }} columns={[
          { title: 'Время', dataIndex: 'created_at', render: date }, { title: 'Операция', dataIndex: 'action', render: eventName },
          { title: 'Объект / политика', render: (_, a) => String(a.details?.path ?? a.details?.name ?? '—') },
          { title: 'Исполнитель', render: (_, a) => a.actor_id ?? 'Планировщик (система)' },
        ]} />
      </Card>
    </>}
  </section>
}

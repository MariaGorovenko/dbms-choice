import { useState } from 'react'
import { Link } from 'react-router-dom'
import { matchesMetadata } from '../features/ecology/assetFilters'
import { Alert, Button, Card, Checkbox, Col, Empty, Input, InputNumber, Row, Select, Space, Statistic, Table, Tag, Typography } from 'antd'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { inventoryApi, inventoryError, type Asset, type Scan, type SnapshotFile } from '../api/inventory'
import { useAuth } from '../features/auth/AuthProvider'
import { getSession } from '../features/auth/session'

export const fileCategory = (type: string) => (({ export: 'Выгрузка', backup: 'Резервная копия', report: 'Отчет', other: 'Прочее' } as Record<string, string>)[type] ?? type)
export const bytes = (size: number) => size >= 1e9 ? `${(size / 1e9).toLocaleString('ru-RU', { maximumFractionDigits: 2 })} ГБ` :
  size >= 1e6 ? `${(size / 1e6).toLocaleString('ru-RU', { maximumFractionDigits: 2 })} МБ` :
    size >= 1e3 ? `${(size / 1e3).toLocaleString('ru-RU', { maximumFractionDigits: 2 })} КБ` : `${size} Б`
const date = (value: string | null) => value ? new Date(value).toLocaleString('ru-RU') : 'Нет данных'
const scanStatus = (value: string) => <Tag color={value === 'completed' ? 'green' : value === 'partial' ? 'orange' : 'red'}>{(({ completed: 'Завершено', partial: 'Частично', failed: 'Ошибка' } as Record<string, string>)[value] ?? value)}</Tag>
const assetStatus = (value: string) => <Tag color={value === 'ACTIVE' ? 'green' : 'default'}>{(({ ACTIVE: 'В наличии', MISSING: 'Отсутствует', UNVERIFIED: 'Не проверен', ARCHIVED: 'В архиве', DELETED: 'Удален' } as Record<string, string>)[value] ?? value)}</Tag>
const reasonLabel = (reason: string) => (({
  REVIEW_DUPLICATE: 'Дубликат', REVIEW_STALE: 'Неактуальный', REVIEW_OLDER_VERSION: 'Прежняя версия',
  source_unavailable: 'Каталог недоступен', link_or_mount_excluded: 'Ссылка или иной том исключены',
  special_or_hardlink_excluded: 'Специальный файл или жесткая ссылка исключены',
  hidden_excluded: 'Скрытый файл исключен', access_time_unreliable: 'Дата обращения недостоверна',
  unavailable_or_changed: 'Ошибка доступа или изменение файла', changed_during_scan: 'Изменен во время сканирования',
  size_limit: 'Превышен лимит размера', scan_limit: 'Превышен лимит сканирования',
  time_limit: 'Превышено время сканирования', depth_limit: 'Превышена глубина каталогов',
  file_replaced_or_unsafe: 'Файл заменен или небезопасен', directory_replaced: 'Каталог заменен',
  unsupported_filename: 'Неподдерживаемое имя файла', path_limit: 'Превышена длина пути',
} as Record<string, string>)[reason] ?? reason)

export function InventoryPage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const [name, setName] = useState('')
  const [demo, setDemo] = useState(true)
  const [chosen, setChosen] = useState('')
  const [days, setDays] = useState(365)
  const [historyId, setHistoryId] = useState('')
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('all')
  const [minimum, setMinimum] = useState<number | null>(null)
  const [accessBefore, setAccessBefore] = useState('')
  const sources = useQuery({ queryKey: ['inventory', user?.id, 'sources'], queryFn: ({ signal }) => inventoryApi.sources(signal), retry: false })
  const source = sources.data?.find(s => s.id === chosen) ?? sources.data?.[0]
  const sourceId = source?.id ?? ''
  const scans = useQuery({ queryKey: ['inventory', user?.id, sourceId, 'scans'], queryFn: ({ signal }) => inventoryApi.scans(sourceId, signal), enabled: !!sourceId, retry: false })
  const assets = useQuery({ queryKey: ['inventory', user?.id, sourceId, 'assets'], queryFn: ({ signal }) => inventoryApi.assets(sourceId, signal), enabled: !!sourceId, retry: false })
  const scanId = scans.data?.find(s => s.id === historyId)?.id ?? scans.data?.[0]?.id ?? ''
  const detail = useQuery({ queryKey: ['inventory', user?.id, sourceId, 'scan', scanId], queryFn: ({ signal }) => inventoryApi.detail(scanId, signal), enabled: !!scanId, retry: false })
  const create = useMutation({ mutationFn: () => inventoryApi.create(name.trim(), demo) })
  const scan = useMutation({ mutationFn: () => inventoryApi.scan(sourceId, days) })
  const busy = create.isPending || scan.isPending
  async function register() {
    if (!name.trim() || busy) return
    const generation = getSession().generation
    try {
      const result = await create.mutateAsync()
      if (generation !== getSession().generation) return
      setName(''); setChosen(result.id); setHistoryId('')
      await qc.invalidateQueries({ queryKey: ['inventory', user?.id] })
    } catch { /* show mutation error */ }
  }
  async function startScan() {
    if (!sourceId || busy) return
    const generation = getSession().generation
    try {
      const result = await scan.mutateAsync()
      if (generation !== getSession().generation) return
      setHistoryId(result.id)
      qc.setQueryData(['inventory', user?.id, sourceId, 'scan', result.id], result)
      await qc.invalidateQueries({ queryKey: ['inventory', user?.id] })
    } catch { /* show mutation error */ }
  }
  const selected = detail.data
  const summary = selected?.details.summary
  const visibleAssets = (assets.data ?? []).filter(row =>
    (status === 'all' || row.status === status) && matchesMetadata(row, minimum, accessBefore) && `${row.path_or_name} ${row.owner_name ?? ''} ${fileCategory(row.asset_type)}`.toLowerCase().includes(search.trim().toLowerCase()))

  return <section className="page-stack">
    <div><Typography.Title level={2}>Инвентаризация данных</Typography.Title>
      <Typography.Paragraph type="secondary">Сбор метаданных и контрольных сумм файлов из выделенного каталога. Сканирование не изменяет содержимое и не удаляет файлы.</Typography.Paragraph></div>
    <Card title="Новый источник" extra={<Link to="/metadata">Ручной реестр метаданных</Link>}>
      <Space wrap>
        <Input aria-label="Название источника" placeholder="Название источника" value={name} onChange={e => setName(e.target.value)} maxLength={150} disabled={busy} />
        <Checkbox checked={demo} onChange={e => setDemo(e.target.checked)} disabled={busy}>Создать демонстрационные файлы</Checkbox>
        <Button type="primary" onClick={() => void register()} disabled={!name.trim() || busy} loading={create.isPending}>Зарегистрировать источник</Button>
      </Space>
      {create.isError && <Alert type="error" showIcon title={inventoryError(create.error)} />}
    </Card>
    {sources.isError ? <Alert type="error" showIcon title={inventoryError(sources.error)} action={<Button onClick={() => void sources.refetch()}>Повторить</Button>} /> :
      <Card title="Источники данных">
        <Space orientation="vertical" style={{ width: '100%' }}>
          {source ? <>
            <Select aria-label="Источник данных" value={sourceId} disabled={busy} onChange={id => { setChosen(id); setHistoryId(''); setSearch(''); setStatus('all'); setMinimum(null); setAccessBefore(''); scan.reset() }}
              options={sources.data?.map(s => ({ value: s.id, label: `${s.name}${s.demo ? ' (демо)' : ''}` }))} style={{ width: '100%' }} />
            <Typography.Text>Локальная папка: <Typography.Text code copyable>{source.inventory_directory}</Typography.Text></Typography.Text>
            <Typography.Text type="secondary">Последнее сканирование: {date(source.last_scanned_at)}</Typography.Text>
            <Space wrap><Typography.Text>Порог неактуальности (дней)</Typography.Text>
              <InputNumber aria-label="Порог неактуальности" min={1} max={36500} precision={0} value={days} onChange={v => { if (v && v >= 1 && v <= 36500) setDays(v) }} disabled={busy} />
              <Button type="primary" loading={scan.isPending} disabled={busy || !source.is_active} onClick={() => void startScan()}>Сканировать источник</Button>
            </Space>
          </> : <Empty description={sources.isPending ? 'Загрузка источников…' : 'Зарегистрируйте первый источник'} />}
          {scan.isError && <Alert type="error" showIcon title={inventoryError(scan.error)} />}
        </Space>
      </Card>}
    {source && <>
      <Card title="Текущий реестр файлов">
        <Space wrap style={{ marginBottom: 12 }}>
          <Input.Search aria-label="Поиск по метаданным" allowClear placeholder="Имя, тип или владелец" value={search} onChange={e => setSearch(e.target.value)} />
          <InputNumber aria-label="Минимальный объем (Б)" placeholder="Объем от, Б" min={0} precision={0} value={minimum} onChange={setMinimum} />
          <label>Обращение до (UTC) <Input type="date" aria-label="Обращение до" value={accessBefore} onChange={e => setAccessBefore(e.target.value)} /></label>
          <Select aria-label="Статус файла" value={status} onChange={setStatus} options={[{ value: 'all', label: 'Все статусы' }, { value: 'ACTIVE', label: 'В наличии' }, { value: 'MISSING', label: 'Отсутствует' }, { value: 'UNVERIFIED', label: 'Не проверен' }, { value: 'ARCHIVED', label: 'В архиве' }, { value: 'DELETED', label: 'Удален' }]} />
        </Space>
        {assets.isError ? <Alert type="error" title={inventoryError(assets.error)} action={<Button onClick={() => void assets.refetch()}>Повторить</Button>} /> :
          <Table<Asset> rowKey="id" dataSource={visibleAssets} loading={assets.isPending || scan.isPending} scroll={{ x: 1120 }} pagination={{ pageSize: 10 }}
            columns={[
              { title: 'Файл', dataIndex: 'path_or_name', sorter: (a, b) => a.path_or_name.localeCompare(b.path_or_name), ellipsis: true },
              { title: 'Категория', dataIndex: 'asset_type', render: fileCategory, filters: ['export', 'backup', 'report', 'other'].map(v => ({ text: fileCategory(v), value: v })), onFilter: (v, row) => row.asset_type === v },
              { title: 'Объем', dataIndex: 'size_bytes', render: bytes, sorter: (a, b) => a.size_bytes - b.size_bytes },
              { title: 'Владелец', dataIndex: 'owner_name', render: (v: string | null) => v ?? 'Нет данных' },
              { title: 'Создан', dataIndex: 'created_at_source', render: date },
              { title: 'Изменен', dataIndex: 'modified_at_source', render: date, sorter: (a,b) => (a.modified_at_source ?? '').localeCompare(b.modified_at_source ?? '') },
              { title: 'Доступ', dataIndex: 'accessed_at_source', render: date },
              { title: 'SHA-256', dataIndex: 'content_hash', render: (v: string | null) => v ? <Typography.Text copyable={{ text: v }} title={v}>{v.slice(0, 12)}…</Typography.Text> : 'Нет данных' },
              { title: 'Статус', dataIndex: 'status', render: assetStatus },
            ]} />}
      </Card>
      <Card title="История сканирований">
        {scans.isError ? <Alert type="error" title={inventoryError(scans.error)} action={<Button onClick={() => void scans.refetch()}>Повторить</Button>} /> :
          <Table<Scan> rowKey="id" dataSource={scans.data ?? []} loading={scans.isPending} pagination={{ pageSize: 5 }} scroll={{ x: 650 }}
            columns={[
              { title: 'Начало', dataIndex: 'started_at', render: date }, { title: 'Статус', dataIndex: 'status', render: scanStatus },
              { title: 'Файлов', dataIndex: 'assets_found' }, { title: 'Объем', dataIndex: 'total_size_bytes', render: bytes },
              { title: 'Действие', render: (_, row) => <Button type={row.id === scanId ? 'primary' : 'default'} size="small" onClick={() => setHistoryId(row.id)}>Результаты</Button> },
            ]} />}
      </Card>
      {detail.isError && <Alert type="error" title={inventoryError(detail.error)} action={<Button onClick={() => void detail.refetch()}>Повторить</Button>} />}
      {selected && summary && <Card title={`Результаты сканирования: ${date(selected.started_at)}`} extra={scanStatus(selected.status)}>
        {selected.status !== 'completed' && <Alert type="warning" showIcon title="Сканирование не завершено полностью; показатели относятся только к успешно прочитанным файлам." />}
        <Row gutter={[16, 16]} style={{ margin: '12px 0' }}>
          {([['Объем', bytes(summary.total_size_bytes)], ['Дубликаты', bytes(summary.duplicate_size_bytes)], ['Неактуальные', bytes(summary.stale_size_bytes)], ['Прежние версии', bytes(summary.older_version_bytes)], ['Кандидаты без двойного учета', bytes(summary.combined_candidate_bytes)]] as const).map(([label, value]) =>
            <Col key={label} xs={24} sm={12} lg={8}><Card size="small"><Statistic title={label} value={value} /></Card></Col>)}
        </Row>
        <Typography.Paragraph type="secondary">Порог: {summary.methodology.stale_days} дней. Версии определяются по суффиксу _vN, -vN или .vN. Кандидаты требуют проверки; фактическое высвобождение объема не выполняется. Дата создания и обращения может отсутствовать. Дата изменения используется как запасной показатель давности.</Typography.Paragraph>
        <Table<SnapshotFile> rowKey="path" dataSource={selected.details.snapshot} pagination={{ pageSize: 10 }} scroll={{ x: 700 }}
          columns={[
            { title: 'Файл на момент сканирования', dataIndex: 'path' }, { title: 'Объем', dataIndex: 'size_bytes', render: bytes },
            { title: 'SHA-256', dataIndex: 'content_hash', render: (v: string) => <Typography.Text copyable={{ text: v }} title={v}>{v.slice(0, 12)}…</Typography.Text> },
            { title: 'Рекомендации', render: (_, file) => (summary.candidate_reasons[file.path] ?? []).map(r => <Tag color="orange" key={r}>{reasonLabel(r)}</Tag>) },
          ]} />
        {!!selected.details.issues.length && <><Typography.Title level={5}>Ограничения и ошибки сканирования</Typography.Title>
          <Table rowKey="key" dataSource={selected.details.issues.map((issue, i) => ({ ...issue, key: String(i) }))} pagination={{ pageSize: 5 }}
            columns={[{ title: 'Объект', dataIndex: 'path' }, { title: 'Причина', dataIndex: 'reason', render: reasonLabel }]} /></>}
      </Card>}
    </>}
  </section>
}

import { useState } from 'react'
import { Alert, Button, Card, Col, Empty, Input, InputNumber, Progress, Row, Select, Space, Statistic, Table, Tag, Typography } from 'antd'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ecologyApi, ecologyError, type Assessment, type Category, type HistoryItem } from '../api/ecology'
import { inventoryApi, inventoryError } from '../api/inventory'
import { useAuth } from '../features/auth/AuthProvider'
import { getSession } from '../features/auth/session'
import { percent, scorePercent, historyPoints } from '../features/ecology/model'
import { bytes, fileCategory } from './InventoryPage'

const date = (value: string | null) => value ? new Date(value).toLocaleString('ru-RU') : 'Нет данных'
const format = (n: number | null | undefined, unit = '') => n == null ? 'Нет данных' : `${n.toLocaleString('ru-RU', { maximumFractionDigits: 4 })}${unit}`
const categoryName = (category: string | null) => category ? fileCategory(category) : 'Категория не сохранена'
const statusName = (status: string) => ({ ACTIVE: 'В наличии', ARCHIVED: 'В архиве', DELETED: 'Удален', MISSING: 'Отсутствует', UNVERIFIED: 'Не проверен' }[status] ?? status)
const typeName = (type: string) => (({ REVIEW_DUPLICATE: 'Дубликат', REVIEW_STALE: 'Неактуальные данные', CHECK_METADATA: 'Уточнить метаданные' } as Record<string, string>)[type] ?? type)
function Stat({ label, value }: { label: string; value: string | number }) {
  return <Col xs={24} sm={12} lg={8}><Card size="small"><Statistic title={label} value={value} /></Card></Col>
}
function CategoryChart({ values }: { values: Category[] | null }) {
  if (!values?.length) return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Нет сохраненных данных о категориях" />
  const total = values.reduce((sum, v) => sum + v.size_bytes, 0)
  return <div className="report-chart" aria-label="Распределение объема по категориям">
    {values.map(v => <div className="report-chart-row" key={v.category ?? 'unknown-category'}>
      <span>{categoryName(v.category)}</span>
      <div className="report-bar" title={`${v.assets_found} объектов · ${bytes(v.size_bytes)}`}>
        <span style={{ width: `${percent(v.size_bytes, total) ?? 0}%`, background: '#2563eb' }} />
      </div>
      <span style={{ textAlign: 'right' }}>{bytes(v.size_bytes)} ({v.assets_found} шт.)</span>
    </div>)}
  </div>
}
function Share({ label, size, total, color }: { label: string; size: number | null | undefined; total: number; color: string }) {
  const share = percent(size, total)
  return <div><Space wrap><Typography.Text strong>{label}</Typography.Text><Typography.Text>{size == null ? 'Нет данных' : bytes(size)} · {format(share, '%')}</Typography.Text></Space>
    {share != null && <Progress percent={Math.round(share * 100) / 100} showInfo={false} strokeColor={color} />}</div>
}
function HistoryChart({ history }: { history: HistoryItem[] }) {
  const points = historyPoints(history)
  if (!points.length) return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Оценок пока нет" />
  // Each row is an actual saved assessment, not an interpolated or generated point.
  return <div aria-label="Динамика сохраненных экологических оценок">
    <Space wrap style={{ marginBottom: 12 }}><Tag color="blue">Экологический индекс</Tag><Tag color="green">Полнота дат</Tag></Space>
    {points.map(point => <div key={point.id} style={{ padding: '8px 0', borderBottom: '1px solid #e2e8f0' }}>
      <Typography.Text strong>{date(new Date(point.time).toISOString())}</Typography.Text><Typography.Text type="secondary"> · порог: {point.stale_days ?? 'не сохранен'} дн. · {bytes(point.volume)}</Typography.Text>
      <div aria-label="Экологический индекс">{point.ecology == null ? 'Нет данных' : <Progress percent={Math.round(point.ecology * 100) / 100} strokeColor="#2563eb" />}</div>
      <div aria-label="Полнота дат">{point.quality == null ? 'Нет данных' : <Progress percent={Math.round(point.quality * 100) / 100} strokeColor="#16a34a" />}</div>
    </div>)}
    <Typography.Paragraph type="secondary" style={{ marginTop: 12 }}>Каждая строка соответствует сохраненной оценке этого источника. Разные пороги давности и состав данных влияют на сопоставимость.</Typography.Paragraph>
  </div>
}
function AssessmentView({ data }: { data: Assessment }) {
  const details = data.calculation_details
  const potential = details.potential_optimization_bytes
  const extended = details.extended_metrics
  const pct = (v: number | null | undefined) => format(v == null ? null : v*100, "%")
  const model = details.methodology
  const eco = data.total_size_bytes ? scorePercent(data.ecology_score, data.assets_found) : null
  return <>
    <Card title="Экологическая оценка — сохраненный снимок" extra={date(data.created_at)}>
      <Row gutter={[12,12]}>
        <Stat label="Объем на момент оценки" value={bytes(data.total_size_bytes)} />
        <Stat label="Объектов на момент оценки" value={data.assets_found} />
        <Stat label="Экологический индекс E" value={format(eco, '%')} />
        <Stat label="Полнота дат изменения / доступа" value={format(scorePercent(data.quality_score, data.assets_found), '%')} />
        <Stat label="Условная стоимость хранения, ₽/мес." value={format(data.estimated_cost)} />
        <Stat label="Расчетная энергия хранения, кВт·ч/год" value={format(data.estimated_energy_kwh)} />
      </Row>
      {!data.assets_found && <Alert style={{ marginTop: 12 }} showIcon type="info" title="Пустой источник: индекс и качество не интерпретируются." />}
      <Row gutter={[20,20]} style={{ marginTop: 20 }}>
        <Col xs={24} lg={12}>
          <Typography.Title level={5}>Избыточность и актуальность</Typography.Title>
          <Share label="Дубликаты" size={data.duplicate_size_bytes} total={data.total_size_bytes} color="#d97706" />
          <Share label="Неактуальные данные" size={data.stale_size_bytes} total={data.total_size_bytes} color="#dc2626" />
          <Share label="Кандидаты без двойного учета" size={potential} total={data.total_size_bytes} color="#2563eb" />
          <Typography.Text type="secondary">Дубликаты и неактуальные данные могут пересекаться. Объем кандидатов не равен их сумме.</Typography.Text>
        </Col>
        <Col xs={24} lg={12}>
          <Typography.Title level={5}>Категории снимка</Typography.Title>
          <CategoryChart values={data.categories} />
        </Col>
      </Row>
    </Card>
    {extended && <Card title="Взвешенная экологическая оценка (четыре группы)">
      <Row gutter={[12,12]}>
        <Stat label="Интегральный индекс" value={pct(extended.score)} />
        <Stat label="Объем (относительно бюджета)" value={pct(extended.components.volume)} />
        <Stat label="Избыточность" value={pct(extended.components.redundancy)} />
        <Stat label="Актуальность" value={pct(extended.components.freshness)} />
        <Stat label="Качество метаданных" value={pct(extended.components.quality)} />
        <Stat label="Доля резервных копий" value={pct(extended.backup_share)} />
        <Stat label="Доля прежних версий" value={pct(extended.older_version_share)} />
        <Stat label="Сжатый / исходный объем (gzip)" value={pct(extended.compression_ratio)} />
        <Stat label="Охват измерения сжимаемости" value={pct(extended.compression_coverage)} />
        <Stat label="Средний возраст, дней" value={format(extended.mean_age_days)} />
        <Stat label="Максимальный возраст, дней" value={format(extended.max_age_days)} />
        <Stat label="Неактуальные (с известной датой)" value={pct(extended.stale_share_of_known)} />
        <Stat label="Просроченные (охваченные политиками)" value={pct(extended.expired_share_of_covered)} />
        <Stat label="Неполные метаданные" value={pct(extended.missing_metadata_share)} />
        <Stat label="Ошибки формата хеша или дат" value={pct(extended.invalid_metadata_share)} />
        <Stat label="Противоречивые даты" value={pct(extended.inconsistent_date_share)} />
      </Row>
      <Typography.Paragraph type="secondary">Равные веса групп (по 0,25); бюджет объема {format(extended.budget_gb,' ГБ')} — условный предел хранения. Если хотя бы одна группа неизвестна, индекс отсутствует. Возраст от даты создания: доступно {extended.known_age_objects} объектов; давность: {extended.known_freshness_objects}; сроки хранения: {extended.retention_covered_objects}. Сжимаемость измеряется при безопасном сканировании gzip в памяти. Качество оценивает только доступность метаданных и формат хеша/дат, не содержимое. Исходный индекс E и рейтинг СУБД не изменяются.</Typography.Paragraph>
    </Card>}
    <Card title="Ожидаемый эффект оптимизации">
      <Row gutter={[12,12]}>
        <Stat label="Потенциально высвобождаемый объем" value={potential == null ? 'Нет данных' : bytes(potential)} />
        <Stat label="Условно остающийся объем" value={data.effect ? bytes(data.effect.remaining_bytes) : 'Нет данных'} />
        <Stat label="Доля кандидатов" value={format(percent(potential, data.total_size_bytes), '%')} />
        <Stat label="Условное снижение стоимости, ₽/мес." value={format(data.effect?.potential_monthly_savings)} />
        <Stat label="Условное снижение энергии, кВт·ч/год" value={format(data.effect?.potential_annual_energy_savings_kwh)} />
        <Stat label="Объекты без надежной даты давности" value={details.unknown_age_assets ?? 'Нет данных'} />
      </Row>
      <Alert style={{ marginTop: 12 }} type="info" showIcon title="Сценарная оценка, не фактическая экономия" description="Эффект предполагает исключение всех кандидатов из хранения с теми же коэффициентами. Не учитывает необходимые резервные копии, затраты на миграцию и перенос в архив на том же диске. Рекомендации требуют проверки." />
    </Card>
    <Card title="Параметры и ограничения модели">
      <Space orientation="vertical" size="small">
        <Typography.Text>Методика: {model?.version ?? 'Не сохранена'}; порог давности: {model?.stale_days ?? 'не сохранен'} дней; 1 ГБ = 10⁹ Б.</Typography.Text>
        <Typography.Text>Коэффициенты снимка: {format(details.monthly_cost_per_gb, ' ₽/(ГБ·мес.)')}; {format(details.annual_kwh_per_gb, ' кВт·ч/(ГБ·год)')}.</Typography.Text>
        <Typography.Text>E = 1 − объем объединения дубликатов и неактуальных данных / общий объем. Полнота дат — доля объектов с доступной датой изменения или обращения.</Typography.Text>
        <Typography.Text type="secondary">Дубликаты: совпадают хеш и размер; одна копия сохраняется. Давность определяется последней из доступных дат. Метаданные ручных источников считаются предоставленными пользователем. Энергия и стоимость рассчитываются по введенным коэффициентам, не измеряются. Индекс не является рейтингом пригодности СУБД.</Typography.Text>
      </Space>
    </Card>
    <Card title="Рекомендации">
      <Table rowKey={(_, index) => String(index)} dataSource={data.recommendations} pagination={{ pageSize: 10 }} scroll={{ x: 600 }} columns={[
        { title: 'Тип', dataIndex: 'type', render: typeName }, { title: 'Описание', dataIndex: 'description' },
        { title: 'Объем кандидата', dataIndex: 'estimated_savings_bytes', render: (n: number | null) => n == null ? 'Нет данных' : bytes(n) },
      ]} />
      <Typography.Paragraph type="secondary">Строки рекомендаций могут относиться к одному объекту. Итоговый объем рассчитан сервером без двойного учета. Фактические операции выполняются в разделе <Link to="/lifecycle">«Жизненный цикл»</Link>.</Typography.Paragraph>
    </Card>
  </>
}

export function EcologyPage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const [sourceChoice, setSourceChoice] = useState('')
  const [assessmentChoice, setAssessmentChoice] = useState('')
  const [days, setDays] = useState<number | null>(365)
  const [cost, setCost] = useState<number | null>(null)
  const [energy, setEnergy] = useState<number | null>(null)
  const [budget, setBudget] = useState<number | null>(1)
  const [search, setSearch] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const overview = useQuery({ queryKey: ['ecology', user?.id, 'overview'], queryFn: ({signal}) => ecologyApi.overview(signal), retry: false, refetchOnMount: 'always' })
  const source = overview.data?.sources.find(s => s.id === sourceChoice) ?? overview.data?.sources[0]
  const sid = source?.id ?? ''
  const history = useQuery({ queryKey: ['ecology', user?.id, sid, 'history'], queryFn: ({signal}) => ecologyApi.history(sid, signal), enabled: !!sid, retry: false })
  const requested = history.data?.find(item => item.id === assessmentChoice)?.id ?? history.data?.[0]?.id ?? ''
  const detail = useQuery({ queryKey: ['ecology', user?.id, sid, requested], queryFn: ({signal}) => ecologyApi.detail(requested, signal), enabled: !!requested && !!sid, retry: false })
  const assets = useQuery({ queryKey: ['inventory', user?.id, sid, 'assets'], queryFn: ({signal}) => inventoryApi.assets(sid, signal), enabled: !!sid, retry: false, refetchOnMount: 'always' })
  const valid = days != null && Number.isInteger(days) && days >= 1 && days <= 36500 &&
    [cost,energy].every(n => n == null || (Number.isFinite(n) && n >= 0))
  async function run(kind: 'scan' | 'assess') {
    if (busy || !source?.is_active || !valid || days == null) return
    setBusy(true); setError(''); setNotice('')
    const generation = getSession().generation
    try {
      if (kind === 'scan') {
        const result = await inventoryApi.scan(sid, days)
        if (generation !== getSession().generation) return
        setNotice(result.status === 'completed' ? 'Сканирование завершено. Можно выполнить оценку.' : 'Сканирование неполное или неуспешное. Подробности в инвентаризации.')
        await qc.invalidateQueries({ queryKey: ['inventory', user?.id] })
      } else {
        const result = await ecologyApi.assess(sid, { stale_days: days, monthly_cost_per_gb: cost, annual_kwh_per_gb: energy, volume_budget_gb: budget })
        if (generation !== getSession().generation) return
        setAssessmentChoice(result.assessment_id)
        setNotice('Экологическая оценка сохранена.')
      }
      await qc.invalidateQueries({ queryKey: ['ecology', user?.id] })
    } catch (e) { if (generation === getSession().generation) setError(kind === 'scan' ? inventoryError(e) : ecologyError(e)) }
    finally { setBusy(false) }
  }
  const stats = overview.data
  return <section className="page-stack">
    <div><Typography.Title level={2}>Экологический дашборд</Typography.Title>
      <Typography.Paragraph type="secondary">Инвентаризация, оценка избыточности и эффективность хранения данных.</Typography.Paragraph>
      <Space wrap><Link to="/inventory">Регистрация и история сканирований</Link><Link to="/lifecycle">Политики хранения и операции</Link><Button onClick={() => void Promise.all([overview.refetch(), sid && history.refetch(), sid && assets.refetch()])}>Обновить данные</Button></Space></div>
    {overview.isError ? <Alert type="error" showIcon title={ecologyError(overview.error)} action={<Button onClick={() => void overview.refetch()}>Повторить</Button>} /> :
      <Card title="Текущий реестр доступных источников" loading={overview.isPending}>
        {stats && <>
          <Row gutter={[12,12]}>
            <Stat label="Активный объем данных" value={bytes(stats.total_size_bytes)} />
            <Stat label="Активные объекты" value={stats.assets_found} />
            <Stat label="Источники (активные / всего)" value={`${stats.active_sources} / ${stats.sources_found}`} />
            {stats.users && <Stat label="Пользователи системы" value={stats.users.total} />}
          </Row>
          <Typography.Paragraph type="secondary" style={{ marginTop: 12 }}>Последние зарегистрированные метаданные активных источников; не измерение диска в реальном времени. Архивные, удаленные и непроверенные записи исключены из активного объема.</Typography.Paragraph>
          <CategoryChart values={stats.categories} />
          <Space wrap>{stats.registry_statuses.map(s => <Tag key={s.status}>{statusName(s.status)}: {s.assets_found} ({bytes(s.size_bytes)})</Tag>)}</Space>
        </>}
      </Card>}
    {stats && !sid && <Card><Empty description="Нет зарегистрированных источников"><Link to="/inventory">Зарегистрировать источник</Link></Empty></Card>}
    {source && <>
      <Card title="Оценка выбранного источника">
        <Space orientation="vertical" style={{ width: '100%' }}>
          <Select aria-label="Источник для экологической оценки" style={{ width: '100%' }} value={sid} disabled={busy} options={stats?.sources.map(s => ({ value: s.id, label: s.name + (s.demo ? ' (демо)' : '') }))}
            onChange={id => { setSourceChoice(id); setAssessmentChoice(''); setSearch(''); setError(''); setNotice('') }} />
          <Typography.Text type="secondary">Последнее сканирование: {date(source.last_scanned_at)} · {source.is_active ? 'Активный' : 'Неактивный источник'}</Typography.Text>
          <Row gutter={[12,12]}>
            <Col xs={24} md={8}><label style={{ display: 'grid', gap: 6 }}>Порог давности, дней<InputNumber aria-label="Порог давности" value={days} min={1} max={36500} precision={0} onChange={setDays} disabled={busy} style={{ width: '100%' }} /></label></Col>
            <Col xs={24} md={8}><label style={{ display: 'grid', gap: 6 }}>Стоимость, ₽/(ГБ·мес.)<InputNumber aria-label="Коэффициент стоимости" value={cost} min={0} onChange={setCost} disabled={busy} placeholder="Не задан" style={{ width: '100%' }} /></label></Col>
            <Col xs={24} md={8}><label style={{ display: 'grid', gap: 6 }}>Энергия, кВт·ч/(ГБ·год)<InputNumber aria-label="Коэффициент энергии" value={energy} min={0} onChange={setEnergy} disabled={busy} placeholder="Не задан" style={{ width: '100%' }} /></label></Col>
          </Row>
          <label>Условный бюджет объема для взвешенного индекса, ГБ <InputNumber aria-label="Бюджет объема" min={0.000001} max={1e12} value={budget} onChange={setBudget} disabled={busy} /></label>
          <Typography.Text type="secondary">Коэффициенты вводятся по вашим исходным данным или как явно условный сценарий. Если не заданы, оценка стоимости и энергии не рассчитывается.</Typography.Text>
          <Space wrap>
            {source.source_type === 'filesystem' && <Button disabled={!source.is_active || busy || !valid} onClick={() => void run('scan')}>Сканировать источник</Button>}
            <Button type="primary" disabled={!source.is_active || busy || !valid} loading={busy} onClick={() => void run('assess')}>Выполнить экологическую оценку</Button>
          </Space>
          {error && <Alert type="error" showIcon title={error} />}
          {notice && <Alert type="info" showIcon title={notice} />}
        </Space>
      </Card>
      <Card title="История экологических оценок" loading={history.isPending}>
        {history.isError ? <Alert type="error" title={ecologyError(history.error)} action={<Button onClick={() => void history.refetch()}>Повторить</Button>} /> :
          <><HistoryChart history={history.data ?? []} />
            <Table<HistoryItem> rowKey="id" dataSource={history.data ?? []} pagination={{ pageSize: 5 }} scroll={{ x: 800 }} columns={[
              { title: 'Дата', dataIndex: 'created_at', render: date }, { title: 'Объем', dataIndex: 'total_size_bytes', render: bytes },
              { title: 'Порог, дней', dataIndex: 'stale_days', render: (n: number | null) => n ?? 'Нет данных' },
              { title: 'Индекс E', render: (_, h) => format(h.total_size_bytes ? scorePercent(h.ecology_score, h.assets_found) : null, '%') },
              { title: 'Кандидаты', render: (_, h) => h.potential_optimization_bytes == null ? 'Нет данных' : bytes(h.potential_optimization_bytes) },
              { title: 'Действие', render: (_, h) => <Button type={h.id === requested ? 'primary' : 'default'} onClick={() => setAssessmentChoice(h.id)}>Открыть оценку</Button> },
            ]} /></>}
      </Card>
      {requested && detail.isPending && <Card loading />}
      {detail.isError && <Alert type="error" title={ecologyError(detail.error)} action={<Button onClick={() => void detail.refetch()}>Повторить</Button>} />}
      {detail.data && <AssessmentView data={detail.data} />}
      <Card title="Текущие объекты выбранного источника" extra={<Link to="/inventory">Полная инвентаризация</Link>}>
        <Input.Search aria-label="Поиск объектов" placeholder="Имя, категория или владелец" value={search} onChange={e => setSearch(e.target.value)} allowClear style={{ marginBottom: 12 }} />
        {assets.isError ? <Alert type="error" title={inventoryError(assets.error)} action={<Button onClick={() => void assets.refetch()}>Повторить</Button>} /> :
          <Table rowKey="id" dataSource={(assets.data ?? []).filter(a => `${a.path_or_name} ${fileCategory(a.asset_type)} ${a.owner_name ?? ''}`.toLowerCase().includes(search.trim().toLowerCase()))} loading={assets.isPending} pagination={{ pageSize: 10 }} scroll={{ x: 750 }} columns={[
            { title: 'Объект', dataIndex: 'path_or_name', sorter: (a,b) => a.path_or_name.localeCompare(b.path_or_name) },
            { title: 'Категория', dataIndex: 'asset_type', render: fileCategory },
            { title: 'Объем', dataIndex: 'size_bytes', render: bytes, sorter: (a,b) => a.size_bytes - b.size_bytes },
            { title: 'Изменен', dataIndex: 'modified_at_source', render: date },
            { title: 'Статус', dataIndex: 'status', render: statusName, filters: [...new Set(assets.data?.map(a => a.status))].map(s => ({ text: statusName(s), value: s })), onFilter: (v,a) => v === a.status },
          ]} />}
      </Card>
    </>}
  </section>
}

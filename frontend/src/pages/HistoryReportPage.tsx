import { Alert, Button, Card, Space, Spin, Tag, Typography } from 'antd'
import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { workflow, workflowError } from '../api/workflow'
import { useAuth } from '../features/auth/AuthProvider'
import { ReportView } from '../features/report/ReportView'
import { formatDate } from '../features/history/model'

export function HistoryReportPage() {
  const { evaluationId = '' } = useParams()
  const { user } = useAuth()
  const query = useQuery({ queryKey: ['workflow', user?.id, 'history-detail', evaluationId], queryFn: ({signal}) => workflow.historyDetail(evaluationId, signal), refetchOnMount: 'always' })
  if (query.isPending) return <Card><Spin/> Загрузка исторического отчёта…</Card>
  if (query.isError) return <Alert type="error" showIcon title={workflowError(query.error)} action={<Button onClick={() => void query.refetch()}>Повторить</Button>}/>
  const h = query.data
  const s = h.snapshot
  const catalog = s.catalog.map(c => ({...c, question:'', example:''}))
  return <section className="page-stack">
    <div><Typography.Title level={2}>{h.name}</Typography.Title><Space wrap><Tag color="blue">Исторический снимок</Tag>{h.archived && <Tag>Подбор удалён из активных</Tag>}<Typography.Text type="secondary">Версия {h.revision} · {formatDate(h.created_at)}</Typography.Text></Space><div className="history-pager"><Space wrap><Link to="/history?tab=history">Все расчёты</Link>{!h.archived && <Link to={`/selection/${h.draft_id}`}>Перейти к текущему подбору</Link>}</Space></div></div>
    {h.recovered && <Alert type="warning" showIcon title="Отчёт перенесён из старого черновика" description="Сохранены исходные оценки и комментарии. Названия критериев, источники и точная дата расчёта ранее не фиксировались; указана дата последнего изменения черновика."/>}
    <Card title="Описание на момент сохранения"><Typography.Paragraph style={{whiteSpace:'pre-wrap'}}>{s.draft.description}</Typography.Paragraph><Typography.Text type="secondary">Версия алгоритма: {s.algorithm_version === 'unknown' ? 'не зафиксирована' : s.algorithm_version}</Typography.Text></Card>
    <ReportView report={s.report} catalog={catalog} historical/>
    <Card title="Исходная политика и контекст"><div className="wizard-table-wrap"><table className="wizard-table"><thead><tr><th>Критерий</th><th>Исходный вес</th><th>Обязательность</th></tr></thead><tbody>{Object.entries(s.draft.decision_policy ?? {}).map(([code,p]) => <tr key={code}><th scope="row">{catalog.find(c=>c.code===code)?.name ?? code}</th><td>{p.weight}</td><td>{p.mandatory?'Да':'Нет'}</td></tr>)}</tbody></table></div>{Object.entries(s.draft.context ?? {}).map(([code,c]) => <div className="draft-list-row" key={code}><Typography.Text>{code}</Typography.Text><Typography.Text>{c.value == null ? '—' : String(c.value)} ({c.source === 'user' ? 'пользователь' : c.source === 'llm' ? 'ИИ' : 'шаблон'})</Typography.Text></div>)}</Card>
    <Card title="Источники характеристик на момент расчёта">{s.sources.length === 0 ? <Typography.Text type="secondary">Источники в снимке не зафиксированы.</Typography.Text> : <div className="wizard-table-wrap"><table className="wizard-table"><thead><tr><th>СУБД</th><th>Критерий</th><th>Источник</th><th>Дата измерения</th></tr></thead><tbody>{s.sources.map((source,i) => <tr key={i}><th scope="row">{s.report.facts.candidates.find(c=>c.identifier===source.candidate_id)?.name ?? source.candidate_id}</th><td>{catalog.find(c=>c.code===source.code)?.name ?? source.code}</td><td className="history-source">{source.source_url || 'Не указан'}</td><td>{source.measured_at ? formatDate(source.measured_at) : 'Не указана'}</td></tr>)}</tbody></table></div>}<Typography.Paragraph type="secondary">Наличие ссылки не означает, что характеристика независимо проверена.</Typography.Paragraph></Card>
  </section>
}

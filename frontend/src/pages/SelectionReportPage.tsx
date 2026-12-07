import { Alert, Button, Card, Spin, Tag, Typography } from 'antd'
import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { workflow, workflowError } from '../api/workflow'
import { useAuth } from '../features/auth/AuthProvider'

// Minimal server-backed result for the wizard. Full report UI is task 5.
export function SelectionReportPage() {
  const { id = '' } = useParams()
  const { user } = useAuth()
  const query = useQuery({ queryKey: ['workflow', user?.id, id, 'report'], queryFn: ({ signal }) => workflow.get(id, signal), staleTime: 0, refetchOnMount: 'always' })
  if (query.isPending || query.isFetching && !query.isError) return <Card><Spin /></Card>
  if (query.isError) return <Alert type="error" showIcon title={workflowError(query.error)} action={<Button onClick={() => void query.refetch()}>Повторить</Button>} />
  const report = query.data?.last_report
  return <section className="page-stack">
    <div><Typography.Title level={2}>Результат подбора</Typography.Title><Typography.Paragraph type="secondary">{query.data?.name}</Typography.Paragraph><Link to={`/selection/${id}?step=5`}>Вернуться к подбору</Link></div>
    {!report ? <Alert type="info" title="Актуального отчёта нет. Выполните расчёт." /> : <>
      <Alert type="success" showIcon title="Расчёт выполнен, отчёт сохранён в черновике" />
      <Card title="Математический рейтинг"><div className="wizard-table-wrap"><table className="wizard-table"><thead><tr><th>СУБД</th><th>Баллы</th><th>Статус</th><th>Причины исключения / пробелы</th></tr></thead><tbody>{report.facts.candidates.map(c => <tr key={c.key}><th scope="row">{c.name}</th><td>{c.score}</td><td><Tag color={c.eligible ? 'green' : 'red'}>{c.eligible ? 'Допущена' : 'Исключена'}</Tag></td><td>{[...c.failed_requirements, ...c.missing_criteria].join(', ') || '—'}</td></tr>)}</tbody></table></div>
      {report.facts.ties.map(t => <Alert key={t.score} type="info" title={`Равная оценка ${t.score}: ${t.candidate_keys.map(k => report.facts.candidates.find(c => c.key === k)?.name || k).join(', ')}`} description="Порядок отображения не означает преимущества." />)}
      {!report.facts.candidates.some(c => c.eligible) && <Alert type="warning" title="Все кандидаты исключены. Победителя нет." />}
      {report.facts.warnings.map((w,i) => <Alert type="warning" key={i} title={w} />)}</Card>
      <Card title="Комментарий GigaChat" className="ai-panel"><Typography.Paragraph>{report.commentary_status === 'generated' ? report.commentary?.summary : report.commentary_status === 'not_requested' ? 'Интеллектуальный анализ не запрашивался.' : 'ИИ-анализ недоступен. Математический рейтинг сохранён.'}</Typography.Paragraph><Typography.Text type="secondary">Комментарии ИИ не меняют формальный рейтинг. Подробный интерфейс отчёта будет добавлен на следующем этапе.</Typography.Text></Card>
    </>}
  </section>
}

import { Alert, Button, Card, Space, Spin, Typography } from 'antd'
import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { workflow, workflowError } from '../api/workflow'
import { useAuth } from '../features/auth/AuthProvider'
import { ReportView } from '../features/report/ReportView'

export function SelectionReportPage() {
  const { id = '' } = useParams()
  const { user } = useAuth()
  const query = useQuery({ queryKey: ['workflow', user?.id, id, 'report'], queryFn: ({ signal }) => workflow.get(id, signal), staleTime: 0, refetchOnMount: 'always' })
  const catalog = useQuery({ queryKey: ['workflow', user?.id, 'catalog'], queryFn: ({ signal }) => workflow.catalog(signal), enabled: Boolean(query.data?.last_report) })
  if (query.isPending || query.isFetching && !query.isError) return <Card><Spin /> <Typography.Text>Загрузка сохранённого отчёта…</Typography.Text></Card>
  if (query.isError) return <Alert type="error" showIcon title={workflowError(query.error)} action={<Button onClick={() => void query.refetch()}>Повторить</Button>} />
  const report = query.data?.last_report
  return <section className="page-stack">
    <div><Typography.Title level={2}>Результат подбора</Typography.Title><Typography.Paragraph type="secondary">{query.data?.name || 'Информационная система'}</Typography.Paragraph><Space wrap><Link to={`/selection/${id}?step=5`}>Вернуться к подбору</Link><Link to={`/history?tab=history&draft=${encodeURIComponent(id)}`}>История расчётов</Link></Space></div>
    {!report ? <Alert type="info" showIcon title="Актуального отчёта нет" description="Выполните расчёт в мастере подбора. При изменении требований предыдущий отчёт перестаёт быть актуальным." /> : <>
      {catalog.isError && <Alert type="warning" showIcon title="Названия критериев недоступны" description="Используются сохранённые коды; результаты расчёта не изменены." action={<Button onClick={() => void catalog.refetch()}>Повторить</Button>}/>}
      <ReportView report={report} catalog={catalog.data?.criteria ?? []}/>
    </>}
  </section>
}

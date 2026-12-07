import { Alert, Button, Card, Col, Row, Space, Spin, Statistic, Tag, Typography } from 'antd'
import { useQuery } from '@tanstack/react-query'
import { FilePlus2, History } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { workflow, workflowError } from '../api/workflow'
import { useAuth } from '../features/auth/AuthProvider'
import { formatDate } from '../features/history/model'

export function DashboardPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const summary = useQuery({ queryKey: ['workflow', user?.id, 'summary'], queryFn: ({ signal }) => workflow.summary(signal), refetchOnMount: 'always' })
  const drafts = useQuery({ queryKey: ['workflow', user?.id, 'drafts', 'recent'], queryFn: ({ signal }) => workflow.drafts(signal, { limit: 5 }), refetchOnMount: 'always' })
  return <section className="page-stack">
    <div className="hero">
      <span className="eyebrow">Рабочее пространство</span>
      <Typography.Title level={2}>Личный кабинет</Typography.Title>
      <Typography.Paragraph>Добро пожаловать, {user?.full_name}! Создайте новый подбор или продолжите работу с сохранёнными требованиями.</Typography.Paragraph>
      <Space wrap><Button type="primary" icon={<FilePlus2 size={18}/>} onClick={() => navigate('/selection/new')}>Новый подбор</Button><Button icon={<History size={18}/>} onClick={() => navigate('/history')}>Мои подборы</Button></Space>
    </div>
    {summary.isError ? <Alert type="warning" showIcon title={workflowError(summary.error)} action={<Button onClick={() => void summary.refetch()}>Повторить</Button>}/> : <Row gutter={[16,16]}>
      {([['Черновики', summary.data?.drafts], ['Завершённые подборы', summary.data?.completed], ['Сохранённые расчёты', summary.data?.reports]] as const).map(([title,value]) => <Col xs={24} sm={8} key={title}><Card><Statistic title={title} value={value ?? '—'} loading={summary.isPending}/></Card></Col>)}
    </Row>}
    <Card title="Последние подборы" extra={<Link to="/history">Все подборы</Link>}>
      {drafts.isPending && <Spin/>}{drafts.isError && <Alert type="warning" showIcon title={workflowError(drafts.error)} action={<Button onClick={() => void drafts.refetch()}>Повторить</Button>}/>}
      {drafts.data?.length === 0 && <Typography.Paragraph type="secondary">Подборов пока нет. Начните с описания вашей информационной системы.</Typography.Paragraph>}
      {drafts.data?.map(d => <div className="draft-list-row" key={d.id}><div><strong>{d.name}</strong><div className="wizard-muted">{formatDate(d.updated_at)} · {d.confirmed_count} подтверждено</div></div><Space wrap><Tag color={d.status === 'completed' ? 'green' : 'default'}>{d.status === 'completed' ? 'Отчёт готов' : 'Черновик'}</Tag><Link to={d.status === 'completed' ? `/selection/${d.id}/report` : `/selection/${d.id}`}>Открыть</Link></Space></div>)}
    </Card>
  </section>
}

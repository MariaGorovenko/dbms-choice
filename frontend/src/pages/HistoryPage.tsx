import { useRef, useState } from 'react'
import { Alert, Button, Card, Empty, Modal, Space, Spin, Tabs, Tag, Typography } from 'antd'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { workflow, workflowError, type DraftSummary } from '../api/workflow'
import { useAuth } from '../features/auth/AuthProvider'
import { getSession } from '../features/auth/session'
import { formatDate, pageParams, pageRows } from '../features/history/model'

function Pager({ page, next, change }: { page: number; next: boolean; change: (p: number) => void }) {
  return <Space wrap><Button disabled={page === 0} onClick={() => change(page-1)}>Назад</Button><Typography.Text>Страница {page+1}</Typography.Text><Button disabled={!next} onClick={() => change(page+1)}>Далее</Button></Space>
}
export function HistoryPage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') === 'history' ? 'history' : params.get('tab') === 'completed' ? 'completed' : 'draft'
  const filter = tab === 'history' ? params.get('draft') : null
  const [page, setPage] = useState(0)
  const [target, setTarget] = useState<DraftSummary | null>(null)
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const drafts = useQuery({ queryKey: ['workflow', user?.id, 'drafts', tab, page], queryFn: ({ signal }) => workflow.drafts(signal, { ...pageParams(page), status: tab === 'completed' ? 'completed' : 'draft' }), enabled: tab !== 'history', refetchOnMount: 'always' })
  const history = useQuery({ queryKey: ['workflow', user?.id, 'history', filter, page], queryFn: ({ signal }) => workflow.history(signal, { ...pageParams(page), ...(filter ? { draft_id: filter } : {}) }), enabled: tab === 'history', refetchOnMount: 'always' })
  const dp = pageRows(drafts.data ?? [])
  const hp = pageRows(history.data ?? [])
  async function remove() {
    if (!target || lock.current) return
    lock.current = true; setBusy(true); setError(''); setNotice('')
    const generation = getSession().generation
    try {
      const response = await workflow.remove(target.id, target.revision)
      if (generation !== getSession().generation) return
      setNotice(response.mode === 'archived' ? 'Подбор убран из активных. Сохранённые расчёты остались в истории.' : 'Черновик удалён.')
      setPage(0)
    } catch(e) { if (generation === getSession().generation) setError(workflowError(e)) }
    finally {
      lock.current = false
      if (generation === getSession().generation) {
        setBusy(false); setTarget(null)
        await qc.invalidateQueries({ queryKey: ['workflow', user?.id] })
      }
    }
  }
  function switchTab(key: string) { setPage(0); setError(''); setNotice(''); setParams({tab:key}) }
  const query = tab === 'history' ? history : drafts
  return <section className="page-stack">
    <div><Typography.Title level={2}>Мои подборы</Typography.Title><Typography.Paragraph type="secondary">Продолжайте работу с черновиками и просматривайте сохранённые версии расчётов.</Typography.Paragraph><Link to="/selection/new"><Button type="primary">Новый подбор</Button></Link></div>
    {error && <Alert type="error" showIcon title={error}/>}{notice && <Alert type="success" showIcon title={notice}/>}
    <Card><Tabs activeKey={tab} onChange={switchTab} items={[{key:'draft',label:'Черновики'},{key:'completed',label:'Завершённые подборы'},{key:'history',label:'История расчётов'}]}/>
      {filter && <Space wrap><Tag>Расчёты одного подбора</Tag><Button size="small" onClick={() => switchTab('history')}>Показать все</Button></Space>}
      {query.isPending ? <Spin/> : query.isError ? <Alert type="error" showIcon title={workflowError(query.error)} action={<Button onClick={() => void query.refetch()}>Повторить</Button>}/> : <>
        {tab === 'history' ? hp.rows.length === 0 ? <Empty description="Сохранённых расчётов на этой странице нет"/> : <div className="wizard-table-wrap"><table className="wizard-table"><thead><tr><th>Подбор</th><th>Дата</th><th>Результат</th><th>Действие</th></tr></thead><tbody>{hp.rows.map(h => <tr key={h.id}><th scope="row">{h.name}<div className="wizard-muted">Версия {h.revision} {h.archived && <Tag>Архив</Tag>}</div></th><td>{formatDate(h.created_at)}{h.recovered && <div className="wizard-muted">Дата сохранения черновика</div>}</td><td>{h.eligible_count}/{h.candidate_count} допущено{h.status === 'ranked_with_gaps' && <div><Tag color="orange">Есть пробелы</Tag></div>}</td><td><Link to={`/history/${h.id}`}>Открыть расчёт</Link></td></tr>)}</tbody></table></div> : dp.rows.length === 0 ? <Empty description="Подборов на этой странице нет"/> : <div className="wizard-table-wrap"><table className="wizard-table"><thead><tr><th>Название</th><th>Изменён</th><th>Требования</th><th>Действия</th></tr></thead><tbody>{dp.rows.map(d => <tr key={d.id}><th scope="row">{d.name}</th><td>{formatDate(d.updated_at)}</td><td>{d.confirmed_count} подтверждено</td><td><Space wrap><Link to={`/selection/${d.id}`}>Продолжить</Link>{d.status === 'completed' && <Link to={`/selection/${d.id}/report`}>Отчёт</Link>}<Link to={`/history?tab=history&draft=${d.id}`} onClick={() => setPage(0)}>История</Link><Button size="small" danger disabled={busy} onClick={() => {setTarget(d);setNotice('');setError('')}}>Удалить</Button></Space></td></tr>)}</tbody></table></div>}
        <div className="history-pager"><Pager page={page} next={tab === 'history' ? hp.hasNext : dp.hasNext} change={setPage}/></div>
      </>}
    </Card>
    <Modal open={!!target} title="Удалить подбор?" okText="Удалить" cancelText="Отмена" okButtonProps={{ danger:true }} confirmLoading={busy} closable={!busy} maskClosable={!busy} keyboard={!busy} cancelButtonProps={{disabled:busy}} onCancel={() => {if (!busy) setTarget(null)}} onOk={() => void remove()}>
      <Typography.Paragraph strong>{target?.name}</Typography.Paragraph><Typography.Paragraph>Черновик без расчётов будет удалён. Если подбор ранее рассчитывался, он будет убран из активных, а неизменяемые отчёты останутся в истории. Продолжить удалённый подбор нельзя.</Typography.Paragraph>
    </Modal>
  </section>
}

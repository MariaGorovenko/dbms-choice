import { useState } from 'react'
import { Alert, Button, Card, Checkbox, Spin, Typography } from 'antd'
import { useQuery } from '@tanstack/react-query'
import { workflow, workflowError, type Catalog, type Draft } from '../../api/workflow'

export function ReadinessStep({ id, userId, draft, catalog, busy, run, reload }: { id: string; userId: string; draft: Draft; catalog: Catalog; busy: boolean; run: (withLlm: boolean) => void; reload: () => void }) {
  const [withLlm, setWithLlm] = useState(() => draft.questions.length > 0 || Object.values(draft.answers).some(a => a.source === 'llm') || Object.values(draft.context).some(c => c.source === 'llm'))
  const query = useQuery({ queryKey: ['workflow', userId, id, 'readiness', draft.revision], queryFn: ({ signal }) => workflow.readiness(id, signal), staleTime: 0, refetchOnMount: 'always', retry: false })
  const result = query.data
  const stale = !!result && result.revision !== draft.revision
  const name = (code: string) => catalog.criteria.find(c => c.code === code)?.name || code
  return <div className="page-stack">
    <Card title="Проверка готовности расчёта">
      {query.isPending && <Spin />}
      {query.isError && <Alert type="error" showIcon title={workflowError(query.error)} action={<Button disabled={busy} onClick={() => void query.refetch()}>Повторить</Button>} />}
      {stale && <Alert type="warning" showIcon title="На сервере более новая версия черновика" action={<Button disabled={busy} onClick={reload}>Загрузить</Button>} />}
      {result && <div className="wizard-fields">
        <div className="wizard-stats"><div><strong>{result.confirmed_count}</strong><span>Подтверждено</span></div><div><strong>{result.mandatory_count}</strong><span>Обязательно</span></div><div><strong>{result.candidates.length}</strong><span>СУБД</span></div></div>
        <Alert showIcon type={result.ready ? 'success' : 'error'} title={result.ready ? 'Расчёт доступен' : 'Расчёт заблокирован'} description={result.blockers.length > 0 ? <ul>{result.blockers.map((b,i) => <li key={i}>{b}</li>)}</ul> : undefined} />
        {result.missing_policy.length > 0 && <Alert type="warning" title="Не настроены веса" description={result.missing_policy.map(name).join(', ')} />}
        {result.warnings.length > 0 && <Alert type="warning" showIcon title="Ограничения данных" description={<ul>{result.warnings.map((w,i) => <li key={i}>{w}</li>)}</ul>} />}
        {result.matrix.length > 0 && <><Typography.Title level={5}>Наличие характеристик</Typography.Title><div className="wizard-table-wrap"><table className="wizard-table"><thead><tr><th>Критерий</th>{result.candidates.map(c => <th key={c.id}>{c.name}</th>)}<th>Полнота</th></tr></thead><tbody>{result.matrix.map(row => <tr key={row.code}><th scope="row">{name(row.code)}</th>{result.candidates.map(c => <td key={c.id} className={row.available[c.id] ? 'value-known' : 'value-missing'}>{row.available[c.id] ? 'Есть' : 'Нет данных'}</td>)}<td>{result.coverage[row.code]?.known}/{result.coverage[row.code]?.total}</td></tr>)}</tbody></table></div><Typography.Text type="secondary">«Есть» означает, что значение известно, а не что СУБД удовлетворяет требованию.</Typography.Text></>}
        <div><Button disabled={busy || query.isFetching} onClick={() => void query.refetch()}>Обновить проверку</Button></div>
      </div>}
    </Card>
    <Card title="Запуск подбора"><div className="wizard-fields"><Checkbox checked={withLlm} disabled={busy} onChange={e => setWithLlm(e.target.checked)}>Дополнить математический рейтинг анализом GigaChat</Checkbox><Typography.Text type="secondary">Математический расчёт выполняется независимо от языковой модели. Если ИИ недоступен, сервер возвращает формальные результаты.</Typography.Text><div><Button type="primary" size="large" disabled={busy || !result?.ready || stale || query.isFetching || query.isError} onClick={() => run(withLlm)}>Рассчитать рейтинг</Button></div></div></Card>
  </div>
}

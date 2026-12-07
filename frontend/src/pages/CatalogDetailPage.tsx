import { useState } from 'react'
import { Alert, Button, Card, Empty, Input, Progress, Space, Spin, Tag, Typography } from 'antd'
import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { catalogApi, catalogError } from '../api/catalog'
import { useAuth } from '../features/auth/AuthProvider'
import { categoryName, coverage, indexValues, pairKey, safeUrl, typeName, valueLabel } from '../features/catalog/model'
import { formatDate } from '../features/history/model'

export function CatalogDetailPage() {
  const { id = '' } = useParams()
  const { user } = useAuth()
  const [search,setSearch] = useState('')
  const d = useQuery({queryKey:['catalog',user?.id,'detail',id], queryFn:({signal}) => catalogApi.dbmsDetail(id,signal)})
  const c = useQuery({queryKey:['catalog',user?.id,'criteria'], queryFn:({signal}) => catalogApi.criteria(signal)})
  const v = useQuery({queryKey:['catalog',user?.id,'values',id], queryFn:({signal}) => catalogApi.values(id,signal)})
  const retry = () => { void d.refetch(); void c.refetch(); void v.refetch() }
  if (d.isError || c.isError || v.isError) return <section className="page-stack"><Link to="/catalog">← Каталог</Link><Alert type="error" showIcon title={catalogError(d.error ?? c.error ?? v.error)} action={<Button onClick={retry}>Повторить</Button>}/></section>
  if (!d.data || !c.data || !v.data) return <Spin/>
  const item = d.data
  const criteria = c.data.filter(x => x.is_active)
  const index = indexValues(v.data)
  const stats = coverage([id],criteria.map(x => x.id),index)
  const rows = criteria.filter(x => `${x.name} ${x.code} ${categoryName(x.category)}`.toLowerCase().includes(search.trim().toLowerCase()))
  return <section className="page-stack"><Link to="/catalog">← Каталог СУБД</Link><div><Typography.Title level={2}>{item.name}</Typography.Title><Space wrap><Tag>{categoryName(item.category,'dbms')}</Tag>{!item.is_active && <Tag color="orange">Неактивна</Tag>}</Space></div>
    <Card><Typography.Paragraph>{item.description}</Typography.Paragraph><Typography.Paragraph>Лицензия: {item.license_type}</Typography.Paragraph>{safeUrl(item.official_url) && <a href={safeUrl(item.official_url)!} target="_blank" rel="noreferrer">Официальный сайт</a>}</Card>
    <Card title="Полнота характеристик"><Progress percent={stats.percent}/><Typography.Paragraph>{stats.known} из {stats.total} активных критериев заполнено; {stats.sourced} со ссылкой на источник.</Typography.Paragraph><Typography.Text type="secondary">Наличие значения или ссылки не гарантирует достоверность. Численные оценки зависят от условий измерения.</Typography.Text></Card>
    <Card title="Характеристики"><Input.Search allowClear placeholder="Найти критерий" value={search} onChange={e=>setSearch(e.target.value)}/>{rows.length === 0 ? <Empty description="Критерии не найдены"/> : <div className="wizard-table-wrap"><table className="wizard-table catalog-table"><thead><tr><th>Критерий</th><th>Значение</th><th>Источник</th><th>Дата измерения</th></tr></thead><tbody>{rows.map(x=>{const value=index.get(pairKey(id,x.id));const source=safeUrl(value?.source_url);return <tr key={x.id}><th scope="row">{x.name}<div className="wizard-muted">{categoryName(x.category)} · {typeName(x.value_type)}</div><div className="wizard-muted">{x.description}</div></th><td><span className={value?'value-known':'value-missing'}>{valueLabel(value,x.unit)}</span></td><td>{source ? <a href={source} target="_blank" rel="noreferrer">Источник</a> : '—'}</td><td>{value?.measured_at ? formatDate(value.measured_at) : '—'}</td></tr>})}</tbody></table></div>}</Card>
  </section>
}

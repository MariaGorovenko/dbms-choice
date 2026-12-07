import { useState } from 'react'
import { Alert, Button, Card, Col, Empty, Input, Row, Space, Spin, Tag, Typography } from 'antd'
import { Link } from 'react-router-dom'
import { Database } from 'lucide-react'
import { catalogError } from '../api/catalog'
import { categoryName, safeUrl } from '../features/catalog/model'
import { useCatalogData } from '../features/catalog/queries'

export function CatalogPage() {
  const { dbms } = useCatalogData()
  const [search,setSearch] = useState('')
  const rows = (dbms.data ?? []).filter(d => `${d.name} ${d.description} ${categoryName(d.category,'dbms')}`.toLowerCase().includes(search.trim().toLowerCase()))
  return <section className="page-stack">
    <div><Typography.Title level={2}>Каталог СУБД</Typography.Title><Typography.Paragraph type="secondary">Изучите рассматриваемые системы, их возможности и источники характеристик.</Typography.Paragraph></div>
    <Input.Search placeholder="Поиск по названию или категории" value={search} onChange={e => setSearch(e.target.value)} allowClear/>
    {dbms.isPending ? <Spin/> : dbms.isError ? <Alert type="error" showIcon title={catalogError(dbms.error)} action={<Button onClick={() => void dbms.refetch()}>Повторить</Button>}/> : rows.length === 0 ? <Empty description="СУБД не найдены"/> : <Row gutter={[16,16]}>{rows.map(d => <Col xs={24} md={12} key={d.id}><Card className="catalog-card" title={<Space><Database size={20}/>{d.name}</Space>} extra={<Link to={`/catalog/${d.id}`}>Подробнее</Link>}><Tag>{categoryName(d.category,'dbms')}</Tag><Typography.Paragraph>{d.description}</Typography.Paragraph><div className="wizard-muted">Лицензия: {d.license_type}</div>{safeUrl(d.official_url) && <a href={safeUrl(d.official_url)!} target="_blank" rel="noreferrer">Официальный сайт</a>}</Card></Col>)}</Row>}
  </section>
}

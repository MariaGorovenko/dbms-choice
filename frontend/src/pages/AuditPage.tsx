import { useState } from 'react'
import { Alert, Button, Card, Input, Space, Table, Typography } from 'antd'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { useAuth } from '../features/auth/AuthProvider'
type Entry = { id:string; user_id:string|null; actor:string|null; action:string; entity_type:string; entity_id:string|null; created_at:string }
export function AuditPage() {
  const { user } = useAuth()
  const [q,setQ]=useState('')
  const [page,setPage]=useState(0)
  const query=useQuery({queryKey:['audit',user?.id,q,page],queryFn:async({signal})=>(await api.get<Entry[]>('/admin/audit',{signal,params:{q,offset:page*100,limit:100}})).data})
  return <section className="page-stack"><Typography.Title level={2}>Журнал операций</Typography.Title>
    <Card><Input.Search placeholder="Пользователь, операция или сущность" onSearch={v=>{setQ(v);setPage(0)}} allowClear/>
      {query.isError && <Alert type="error" title="Не удалось загрузить журнал"/>}
      <Table<Entry> rowKey="id" loading={query.isPending} dataSource={query.data??[]} pagination={false} scroll={{x:800}} columns={[
        {title:'Время',dataIndex:'created_at',render:v=>new Date(v).toLocaleString('ru-RU'),sorter:(a,b)=>a.created_at.localeCompare(b.created_at)},
        {title:'Пользователь',render:(_,r)=>r.actor??'Система / неизвестен'},
        {title:'Операция',dataIndex:'action'}, {title:'Сущность',dataIndex:'entity_type'}, {title:'Идентификатор',dataIndex:'entity_id'}]}/>
      <Space><Button disabled={!page} onClick={()=>setPage(p=>p-1)}>Назад</Button><Typography.Text>Страница {page+1}</Typography.Text><Button disabled={(query.data?.length??0)<100} onClick={()=>setPage(p=>p+1)}>Далее</Button></Space>
    </Card></section>
}

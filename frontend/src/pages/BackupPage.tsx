import { useState } from 'react'
import { Alert, Button, Card, Popconfirm, Space, Table, Tag, Typography } from 'antd'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { useAuth } from '../features/auth/AuthProvider'
import { bytes } from './InventoryPage'

type Backup = {id:string; backup_type:'FULL'|'INCREMENTAL'; parent_backup_id:string|null; storage_path:string; checksum:string; size_bytes:number; status:string; pending_action:string|null; created_at:string; verified_at:string|null; restored_at:string|null; details:{ encrypted?:boolean; verification?:string; corruption_detected?:boolean; restore?:{marker_restored:boolean; catalog_matches:boolean; catalog_count:number}; last_error?:string }}
type Operation = 'VERIFY'|'RESTORE'|'CORRUPTION_TEST'
export function BackupPage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const query=useQuery({queryKey:['backups',user?.id],queryFn:async({signal})=>(await api.get<Backup[]>('/admin/backups',{signal})).data,refetchInterval:3000,retry:false})
  const rows=query.data??[]
  const pending=busy||rows.some(r=>['QUEUED','RUNNING'].includes(r.status))
  async function perform(path:string, body:object) {
    if (pending) return
    setBusy(true);setError('')
    try {await api.post(path,body);await qc.invalidateQueries({queryKey:['backups',user?.id]})}
    catch {setError('Операция не принята. Проверьте права, наличие полной копии и состояние очереди.')}
    finally {setBusy(false)}
  }
  function operation(row:Backup, action:Operation) {return perform('/admin/backups/'+row.id+'/operations',{action})}
  return <section className="page-stack">
    <Typography.Title level={2}>Резервное копирование и восстановление</Typography.Title>
    <Alert type="info" showIcon title="pgBackRest: шифрование репозитория AES-256-CBC, восстановление только в изолированный временный экземпляр PostgreSQL. Рабочая БД не заменяется."/>
    <Card title="Создание копии"><Space wrap>
      <Button type="primary" disabled={pending||query.isError||query.isPending} onClick={()=>void perform('/admin/backups',{backup_type:'FULL'})}>Полная копия</Button>
      <Button disabled={pending||!rows.some(r=>r.backup_type==='FULL'&&r.status==='AVAILABLE')} onClick={()=>void perform('/admin/backups',{backup_type:'INCREMENTAL'})}>Инкрементальная копия</Button>
      <Button onClick={()=>void query.refetch()}>Обновить</Button>
    </Space>{pending&&<Typography.Paragraph type="secondary">Операция в очереди или выполняется. Статус обновляется автоматически.</Typography.Paragraph>}</Card>
    {(error||query.isError)&&<Alert type="error" showIcon title={error||'Не удалось получить сведения о копиях'}/>}
    <Card title="История операций">
      <Table<Backup> rowKey="id" dataSource={rows} loading={query.isPending} scroll={{x:1200}} pagination={{pageSize:10}} columns={[
        {title:'Дата',dataIndex:'created_at',render:v=>new Date(v).toLocaleString('ru-RU')},
        {title:'Тип',render:(_,r)=>r.backup_type==='FULL'?'Полная':'Инкрементальная'},
        {title:'Копия',dataIndex:'storage_path'}, {title:'Записано в репозиторий',dataIndex:'size_bytes',render:bytes},
        {title:'Статус',render:(_,r)=><Tag color={r.status==='AVAILABLE'?'green':r.status==='FAILED'?'red':'blue'}>{r.status==='AVAILABLE'?'Готова':r.status==='FAILED'?'Ошибка':r.status==='RUNNING'?'Выполняется':'В очереди'}</Tag>},
        {title:'Контрольная сумма',render:(_,r)=>r.checksum?<Typography.Text copyable={{text:r.checksum}} title={r.checksum}>{r.checksum.slice(0,12)}…</Typography.Text>:'Нет данных'},
        {title:'Проверки',render:(_,r)=><Space orientation="vertical" size="small">
          {r.details.encrypted&&<Tag>Шифрование AES-256</Tag>}{r.verified_at&&<Tag color="green">Целостность проверена</Tag>}{r.details.corruption_detected&&<Tag color="green">Повреждение обнаружено</Tag>}
          {r.details.restore?.catalog_matches&&<Tag color="green">Восстановлено: {r.details.restore.catalog_count} СУБД, записи совпадают</Tag>}{r.details.last_error&&<Typography.Text type="danger">{r.details.last_error}</Typography.Text>}</Space>},
        {title:'Действия',render:(_,r)=><Space orientation="vertical">
          <Button size="small" disabled={pending||!r.checksum} onClick={()=>void operation(r,'VERIFY')}>Проверить целостность</Button>
          <Button size="small" disabled={pending||r.status!=='AVAILABLE'||!r.verified_at} onClick={()=>void operation(r,'CORRUPTION_TEST')}>Тест повреждения копии</Button>
          <Popconfirm okText="Подтвердить восстановление" cancelText="Отмена" title="Восстановить в отдельную временную БД?" onConfirm={()=>operation(r,'RESTORE')}><Button size="small" disabled={pending||r.status!=='AVAILABLE'||!r.verified_at}>Проверить восстановление</Button></Popconfirm>
        </Space>}
      ]}/>
      <Typography.Paragraph type="secondary">Контрольная сумма SHA-256 относится к зашифрованному манифесту. pgBackRest дополнительно проверяет контрольные суммы файлов и WAL. Тест повреждения изменяет только временную копию манифеста; оригинал не затрагивается.</Typography.Paragraph>
    </Card>
  </section>
}

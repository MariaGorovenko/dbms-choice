import { useState } from 'react'
import { Alert, Button, Card, Form, Input, InputNumber, Modal, Popconfirm, Select, Space, Table, Typography } from 'antd'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { inventoryApi, inventoryError, type Asset, type InventorySource } from '../api/inventory'
import { useAuth } from '../features/auth/AuthProvider'
import { getSession } from '../features/auth/session'
import { bytes } from './InventoryPage'

type Fields = Pick<Asset, 'path_or_name' | 'asset_type' | 'size_bytes' | 'owner_name' | 'content_hash' | 'modified_at_source' | 'accessed_at_source' | 'created_at_source'>
export function MetadataPage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const [sourceName, setSourceName] = useState('')
  const [choice, setChoice] = useState('')
  const [editing, setEditing] = useState<Asset | 'new' | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [form] = Form.useForm<Fields>()
  const sources = useQuery({ queryKey: ['manual', user?.id, 'sources'], queryFn: async ({ signal }) => (await api.get<InventorySource[]>('/ecology/sources', { signal })).data.filter(s => s.source_type === 'manual_metadata') })
  const source = sources.data?.find(s => s.id === choice) ?? sources.data?.[0]
  const id = source?.id ?? ''
  const rows = useQuery({ queryKey: ['manual', user?.id, id], queryFn: ({ signal }) => inventoryApi.assets(id, signal), enabled: !!id })
  const path = '/ecology/sources/' + id + '/assets'
  async function act(fn: () => Promise<unknown>) {
    if (busy) return
    setBusy(true); setError('')
    const generation = getSession().generation
    try {
      await fn()
      if (getSession().generation === generation) {
        setEditing(null)
        await Promise.all(['manual','inventory','ecology'].map(key => qc.invalidateQueries({ queryKey: [key, user?.id] })))
      }
    } catch (e) { if (getSession().generation === generation) setError(inventoryError(e)) }
    finally { setBusy(false) }
  }
  function open(row: Asset | 'new') {
    form.resetFields()
    if (row === 'new') form.setFieldsValue({ asset_type: 'file', size_bytes: 0 })
    else form.setFieldsValue({ ...row })
    setEditing(row)
  }
  return <section className="page-stack">
    <Typography.Title level={2}>Ручной реестр метаданных</Typography.Title>
    <Alert type="info" showIcon title="Записи этого раздела не являются файлами на сервере. Удаление действует только на запись метаданных. Ссылки исторических рекомендаций защищены." />
    <Card title="Источник">
      <Space wrap><Input aria-label="Название ручного источника" value={sourceName} onChange={e => setSourceName(e.target.value)} maxLength={150} placeholder="Название" />
        <Button disabled={!sourceName.trim() || busy} onClick={() => void act(async () => { const { data } = await api.post<InventorySource>('/ecology/sources', {name: sourceName.trim()}); setChoice(data.id); setSourceName('') })}>Создать ручной источник</Button>
      </Space>
      {source && <Select aria-label="Ручной источник" style={{ width: '100%', marginTop: 12 }} value={id} onChange={setChoice} disabled={busy} options={sources.data?.map(s => ({value:s.id,label:s.name}))} />}
    </Card>
    {(sources.isError || rows.isError || error) && <Alert type="error" showIcon title={error || 'Не удалось загрузить метаданные'} />}
    {source && <Card title="Объекты" extra={<Button type="primary" disabled={busy} onClick={() => open('new')}>Добавить объект</Button>}>
      <Table<Asset> rowKey="id" dataSource={rows.data ?? []} loading={rows.isPending} scroll={{x:760}} columns={[
        {title:'Наименование',dataIndex:'path_or_name',sorter:(a,b)=>a.path_or_name.localeCompare(b.path_or_name)},
        {title:'Тип',dataIndex:'asset_type'}, {title:'Объем',dataIndex:'size_bytes',render:bytes,sorter:(a,b)=>a.size_bytes-b.size_bytes},
        {title:'Владелец',dataIndex:'owner_name'}, {title:'Последнее обращение',dataIndex:'accessed_at_source'},
        {title:'Действия',render:(_,row)=><Space><Button disabled={busy} onClick={()=>open(row)}>Изменить</Button>
          <Popconfirm title="Удалить запись метаданных?" onConfirm={()=>act(()=>api.delete(path+'/'+row.id))}><Button danger disabled={busy}>Удалить</Button></Popconfirm></Space>}
      ]}/>
    </Card>}
    <Modal open={editing !== null} title={editing === 'new' ? 'Новый объект' : 'Редактирование объекта'} onCancel={()=>setEditing(null)} onOk={()=>form.submit()} confirmLoading={busy} okText="Сохранить" cancelText="Отмена">
      <Form form={form} layout="vertical" onFinish={(values:Fields)=>void act(()=>{
        const payload = {...values, owner_name:values.owner_name||null, content_hash:values.content_hash||null, created_at_source:values.created_at_source||null, modified_at_source:values.modified_at_source||null, accessed_at_source:values.accessed_at_source||null}
        return editing === 'new' ? api.post(path,payload) : api.put(path+'/'+(editing as Asset).id,payload)
      })}>
        <Form.Item name="path_or_name" label="Наименование" rules={[{required:true, whitespace:true}]}><Input maxLength={1024}/></Form.Item>
        <Form.Item name="asset_type" label="Тип" rules={[{required:true}]}><Input maxLength={30}/></Form.Item>
        <Form.Item name="size_bytes" label="Размер, Б" rules={[{required:true}]}><InputNumber min={0} max={Number.MAX_SAFE_INTEGER} precision={0} style={{width:'100%'}}/></Form.Item>
        <Form.Item name="owner_name" label="Владелец"><Input maxLength={255}/></Form.Item>
        <Form.Item name="content_hash" label="Контрольная сумма (если известна)"><Input maxLength={128}/></Form.Item>
        {(['created_at_source','modified_at_source','accessed_at_source'] as const).map((field,i)=><Form.Item key={field} name={field} label={['Создан','Изменен','Последнее обращение'][i]}><Input placeholder="2026-01-01T12:00:00Z"/></Form.Item>)}
        {error && <Alert type="error" title={error}/>}
      </Form>
    </Modal>
  </section>
}

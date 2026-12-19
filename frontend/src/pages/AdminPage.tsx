import { useRef, useState } from 'react'
import { Alert, Button, Card, Empty, Input, Modal, Progress, Select, Space, Spin, Tabs, Tag, Typography } from 'antd'
import { useQueryClient } from '@tanstack/react-query'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { catalogApi, catalogError, type CatalogCriterion, type Characteristic, type DBMS } from '../api/catalog'
import { useAuth } from '../features/auth/AuthProvider'
import { getSession } from '../features/auth/session'
import { DBMSEditor, CriterionEditor, ValueEditor } from '../features/catalog/Editors'
import { categoryName, coverage, directionName, indexValues, pairKey, safeUrl, typeName, valueLabel } from '../features/catalog/model'
import { useAllValues, useCatalogData } from '../features/catalog/queries'

type Edit = { kind: 'dbms'; item?: DBMS } | { kind: 'criterion'; item?: CatalogCriterion } | { kind: 'value'; dbms: DBMS; criterion: CatalogCriterion; item?: Characteristic }
export function AdminPage() {
  const { user } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const tab = location.pathname.endsWith('/criteria') ? 'criteria' : location.pathname.endsWith('/values') ? 'values' : 'dbms'
  const { dbms, criteria } = useCatalogData(true)
  const [edit,setEdit] = useState<Edit|null>(null)
  const [busy,setBusy] = useState(false)
  const lock = useRef(false)
  const [error,setError] = useState('')
  const [notice,setNotice] = useState('')
  const [search,setSearch] = useState('')
  const [filter,setFilter] = useState('all')
  const [scope,setScope] = useState('active')
  const [database,setDatabase] = useState('all')
  const [chooseValue,setChooseValue] = useState(false)
  const [selectedPair,setSelectedPair] = useState<string>()
  const allD = dbms.data ?? [], allC = criteria.data ?? []
  const matrixD = allD.filter(d=>scope==='all'||d.is_active).filter(d=>database==='all'||d.id===database)
  const matrixC = allC.filter(c=>scope==='all'||c.is_active)
  const values = useAllValues(matrixD.map(d=>d.id),tab==='values'&&dbms.isSuccess&&criteria.isSuccess)
  const index = indexValues(values.data ?? [])
  const missingPairs = matrixD.flatMap(dbms=>matrixC.filter(criterion=>!index.has(pairKey(dbms.id,criterion.id))).map(criterion=>({dbms,criterion,key:pairKey(dbms.id,criterion.id),label:`${dbms.name} — ${criterion.name}`})))
  const selected = missingPairs.find(pair=>pair.key===selectedPair)
  const stats = coverage(matrixD.map(d=>d.id),matrixC.map(c=>c.id),index)
  const matches = (text: string) => text.toLowerCase().includes(search.trim().toLowerCase())
  const matrixRows = matrixC.filter(c=>matches(`${c.name} ${c.code} ${categoryName(c.category)}`)).filter(c=>filter==='all'||matrixD.some(d=>{const v=index.get(pairKey(d.id,c.id));return filter==='missing'?!v:!!v&&!safeUrl(v.source_url)}))
  const open = (target: Edit) => {if(lock.current)return;setError('');setNotice('');setEdit(target)}
  async function save(action: () => Promise<unknown>, message='Изменения сохранены.') {
    if(lock.current)return
    lock.current=true;setBusy(true);setError('');setNotice('')
    const generation = getSession().generation
    try {
      await action()
      if(generation!==getSession().generation)return
      setEdit(null);setNotice(message)
    } catch(e) { if(generation===getSession().generation)setError(catalogError(e)) }
    finally {
      lock.current=false
      if(generation===getSession().generation){setBusy(false);await Promise.all([qc.invalidateQueries({queryKey:['catalog',user?.id]}),qc.invalidateQueries({queryKey:['workflow',user?.id]})])}
    }
  }
  const changeTab = (key: string) => {setChooseValue(false);setSelectedPair(undefined);setSearch('');setFilter('all');setError('');setNotice('');navigate(`/admin/${key}`)}
  const loading = dbms.isPending || criteria.isPending || tab==='values'&&values.isPending
  const failed = dbms.isError || criteria.isError || tab==='values'&&values.isError
  const retry = () => {void dbms.refetch();void criteria.refetch();if(tab==='values')void values.refetch()}
  return <section className="page-stack">
    <div><Typography.Title level={2}>Администрирование</Typography.Title><Typography.Paragraph type="secondary">Управление каталогом, критериями и источниками данных для многокритериальной оценки.</Typography.Paragraph><Space wrap><Link to="/catalog">Открыть пользовательский каталог</Link><Link to="/admin/users">Управление пользователями</Link><Link to="/admin/audit">Журнал операций</Link><Link to="/admin/backups">Резервные копии</Link></Space></div>
    {notice && <Alert type="success" showIcon title={notice}/>}
    <Card><Tabs activeKey={tab} onChange={changeTab} items={[{key:'dbms',label:'СУБД'},{key:'criteria',label:'Критерии'},{key:'values',label:'Характеристики'}]}/>
      <div className="catalog-toolbar"><Input.Search allowClear value={search} onChange={e=>setSearch(e.target.value)} placeholder={tab==='dbms'?'Найти СУБД':'Найти критерий'}/>{tab==='dbms'&&<Button type="primary" disabled={loading||failed||busy} onClick={()=>open({kind:'dbms'})}>Добавить СУБД</Button>}{tab==='criteria'&&<Button type="primary" disabled={loading||failed||busy} onClick={()=>open({kind:'criterion'})}>Добавить критерий</Button>}{tab==='values'&&<Button type="primary" disabled={loading||failed||busy||values.isFetching||missingPairs.length===0} onClick={()=>{setSelectedPair(undefined);setChooseValue(true)}}>Добавить характеристику</Button>}</div>
      {loading?<Spin/>:failed?<Alert type="error" showIcon title={catalogError(dbms.error??criteria.error??values.error)} action={<Button onClick={retry}>Повторить</Button>}/>:tab==='dbms'?<>
        <Typography.Paragraph type="secondary">Неактивные системы не участвуют в новых расчётах. Для сохранения связей вместо физического удаления используйте деактивацию.</Typography.Paragraph>
        <div className="wizard-table-wrap"><table className="wizard-table catalog-table"><thead><tr><th>СУБД</th><th>Категория</th><th>Лицензия</th><th>Статус</th><th>Действие</th></tr></thead><tbody>{allD.filter(d=>matches(`${d.name} ${d.category} ${categoryName(d.category,'dbms')}`)).map(d=><tr key={d.id}><th scope="row"><Link to={`/catalog/${d.id}`}>{d.name}</Link></th><td>{categoryName(d.category,'dbms')}</td><td>{d.license_type}</td><td><Tag color={d.is_active?'green':'default'}>{d.is_active?'Активна':'Неактивна'}</Tag></td><td><Button size="small" onClick={()=>open({kind:'dbms',item:d})}>Редактировать</Button></td></tr>)}</tbody></table></div>
        {!allD.some(d=>matches(`${d.name} ${d.category} ${categoryName(d.category,'dbms')}`))&&<Empty description="СУБД не найдены"/>}
      </>:tab==='criteria'?<>
        <Typography.Paragraph type="secondary">Деактивируйте устаревшие критерии вместо удаления. Снимки прежних расчётов не меняются.</Typography.Paragraph>
        <div className="wizard-table-wrap"><table className="wizard-table catalog-table"><thead><tr><th>Критерий</th><th>Категория</th><th>Тип / направление</th><th>Статус</th><th>Действие</th></tr></thead><tbody>{allC.filter(c=>matches(`${c.name} ${c.code} ${categoryName(c.category)}`)).map(c=><tr key={c.id}><th scope="row">{c.name}<div className="wizard-muted">{c.code}</div></th><td>{categoryName(c.category)}</td><td>{typeName(c.value_type)}<div className="wizard-muted">{directionName(c.direction)}{c.unit&&` · ${c.unit}`}</div></td><td><Tag color={c.is_active?'green':'default'}>{c.is_active?'Активен':'Неактивен'}</Tag></td><td><Button size="small" onClick={()=>open({kind:'criterion',item:c})}>Редактировать</Button></td></tr>)}</tbody></table></div>
        {!allC.some(c=>matches(`${c.name} ${c.code} ${categoryName(c.category)}`))&&<Empty description="Критерии не найдены"/>}
      </>:<>
        <Space wrap className="catalog-filters"><Select aria-label="Состав матрицы" value={scope} onChange={v=>{setScope(v);setDatabase('all')}} options={[{value:'active',label:'Только активные'},{value:'all',label:'Включая неактивные'}]}/><Select aria-label="СУБД" value={database} onChange={setDatabase} options={[{value:'all',label:'Все СУБД'},...allD.filter(d=>scope==='all'||d.is_active).map(d=>({value:d.id,label:d.name}))]}/><Select aria-label="Фильтр характеристик" value={filter} onChange={setFilter} options={[{value:'all',label:'Все характеристики'},{value:'missing',label:'Есть пропуски'},{value:'unsourced',label:'Есть значения без источника'}]}/></Space>
        <div className="catalog-metrics"><div><strong>{stats.known}/{stats.total}</strong><span>Заполнено</span></div><div><strong>{stats.missing}</strong><span>Нет данных</span></div><div><strong>{stats.withoutSource}</strong><span>Без источника</span></div></div><Progress percent={stats.percent}/><Typography.Paragraph type="secondary">Показатели рассчитаны для выбранных СУБД и состава критериев, до фильтра строк. Наличие источника не подтверждает достоверность. Нажмите на пустую ячейку, чтобы добавить значение, или на заполненную — чтобы изменить его.</Typography.Paragraph>
        {matrixRows.length===0||matrixD.length===0?<Empty description="Нет характеристик по выбранным фильтрам"/>:<div className="wizard-table-wrap"><table className="wizard-table catalog-table catalog-matrix"><thead><tr><th>Критерий</th>{matrixD.map(d=><th key={d.id}>{d.name}{!d.is_active&&<div className="wizard-muted">Неактивна</div>}</th>)}</tr></thead><tbody>{matrixRows.map(c=><tr key={c.id}><th scope="row">{c.name}<div className="wizard-muted">{c.code}{c.unit&&` · ${c.unit}`}{!c.is_active&&' · Неактивен'}</div></th>{matrixD.map(d=>{const item=index.get(pairKey(d.id,c.id));return <td key={d.id}><button className={`catalog-cell ${!item?'catalog-cell-missing':''}`} aria-label={`${item?'Редактировать':'Добавить'} ${d.name}: ${c.name}`} onClick={()=>open({kind:'value',dbms:d,criterion:c,item})}><span>{valueLabel(item,c.unit)}</span><small>{item?(safeUrl(item.source_url)?'Источник указан':'Без источника'):'+ Добавить'}</small></button></td>})}</tr>)}</tbody></table></div>}
      </>}
    </Card>
    {chooseValue&&tab==='values'&&<Modal open title="Добавить характеристику" okText="Далее" cancelText="Отмена" onCancel={()=>setChooseValue(false)} okButtonProps={{disabled:!selected||loading||failed||busy||values.isFetching}} onOk={()=>{if(selected&&!loading&&!failed&&!busy&&!values.isFetching){setChooseValue(false);open({kind:'value',dbms:selected.dbms,criterion:selected.criterion})}}}>
      <Typography.Paragraph type="secondary">Выберите СУБД и критерий без сохранённого значения. Список учитывает выбранные СУБД и активность записей.</Typography.Paragraph>
      <Select<string> aria-label="СУБД и критерий" style={{width:'100%'}} showSearch optionFilterProp="label" placeholder="Выберите СУБД и критерий" value={selectedPair} onChange={setSelectedPair} options={missingPairs.map(pair=>({value:pair.key,label:pair.label}))}/>
    </Modal>}
    {edit?.kind==='dbms'&&<DBMSEditor key={edit.item?.id??'new-dbms'} item={edit.item} busy={busy} error={error} close={()=>{if(!lock.current)setEdit(null)}} onSave={body=>void save(()=>edit.item?catalogApi.updateDBMS(edit.item.id,body):catalogApi.createDBMS(body))}/>}
    {edit?.kind==='criterion'&&<CriterionEditor key={edit.item?.id??'new-criterion'} item={edit.item} busy={busy} error={error} close={()=>{if(!lock.current)setEdit(null)}} onSave={body=>void save(()=>edit.item?catalogApi.updateCriterion(edit.item.id,{name:body.name,description:body.description,category:body.category,is_active:body.is_active}):catalogApi.createCriterion(body))}/>}
    {edit?.kind==='value'&&<ValueEditor key={pairKey(edit.dbms.id,edit.criterion.id)} dbms={edit.dbms} criterion={edit.criterion} item={edit.item} busy={busy} error={error} close={()=>{if(!lock.current)setEdit(null)}} onSave={body=>void save(()=>catalogApi.putValue(edit.dbms.id,edit.criterion.id,body))} onRemove={()=>void save(()=>catalogApi.deleteValue(edit.dbms.id,edit.criterion.id),'Характеристика удалена.')}/>}
  </section>
}

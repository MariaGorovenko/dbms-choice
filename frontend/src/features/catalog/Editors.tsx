import { useState, type ReactNode } from 'react'
import { Alert, Button, Checkbox, Input, Modal, Select, Typography } from 'antd'
import type { CatalogCriterion, Characteristic, CharacteristicInput, CriterionInput, DBMS, DBMSInput } from '../../api/catalog'
import { categoryName, criterionCategoryOptions, dbmsCategoryOptions, directionName, localDateTime, rawValue, safeUrl, typeName, valuePayload } from './model'

type Common = { busy: boolean; error: string; close: () => void }
function Editor({ title, busy, error, close, save, children, extra }: Common & { title: string; save: () => void; children: ReactNode; extra?: ReactNode }) {
  return <Modal open title={title} onCancel={close} onOk={save} okText="Сохранить" cancelText="Отмена" confirmLoading={busy} closable={!busy} maskClosable={!busy} keyboard={!busy} cancelButtonProps={{disabled:busy}}>
    {error && <Alert type="error" showIcon title={error} className="form-alert"/>}
    <fieldset disabled={busy} className="catalog-fieldset">{children}</fieldset>{extra}
  </Modal>
}
function required(raw: string, label: string, max?: number) {
  const value=raw.trim()
  if (!value || (max !== undefined && value.length > max)) throw new Error(`Проверьте поле «${label}».`)
  return value
}
function url(raw: string) { const result=safeUrl(raw); if(raw.trim()&&!result) throw new Error('Укажите корректную ссылку HTTP или HTTPS.'); return result }
function options(codes: string[], kind: 'dbms' | 'criterion') { return codes.map(value=>({value,label:`${categoryName(value,kind)} (${value})`})) }
function categoryOptions(codes: string[], current: string, kind: 'dbms' | 'criterion') { return options([...new Set([...codes,current].filter(Boolean))],kind) }
export function DBMSEditor({ item, onSave, ...common }: Common & { item?: DBMS; onSave: (body: DBMSInput) => void }) {
  const [name,setName]=useState(item?.name ?? '')
  const [category,setCategory]=useState(item?.category ?? 'relational')
  const [description,setDescription]=useState(item?.description ?? '')
  const [license,setLicense]=useState(item?.license_type ?? '')
  const [official,setOfficial]=useState(item?.official_url ?? '')
  const [active,setActive]=useState(item?.is_active ?? true)
  const [local,setLocal]=useState('')
  function save(){if(common.busy)return;setLocal('');try{onSave({name:required(name,'Название',100),category:required(category,'Категория',50),description:required(description,'Описание'),license_type:required(license,'Лицензия',100),official_url:url(official),is_active:active})}catch(e){setLocal((e as Error).message)}}
  return <Editor {...common} error={local || common.error} title={item ? `Редактировать ${item.name}` : 'Добавить СУБД'} save={save}>
    <label>Название *<Input value={name} maxLength={100} onChange={e=>setName(e.target.value)} disabled={common.busy}/></label>
    <label>Категория *<Select value={category} options={categoryOptions(dbmsCategoryOptions,category,'dbms')} onChange={setCategory} disabled={common.busy}/></label>
    <label>Описание *<Input.TextArea rows={3} value={description} onChange={e=>setDescription(e.target.value)} disabled={common.busy}/></label>
    <label>Лицензия *<Input maxLength={100} value={license} onChange={e=>setLicense(e.target.value)} disabled={common.busy}/></label>
    <label>Официальный сайт<Input value={official} placeholder="https://..." onChange={e=>setOfficial(e.target.value)} disabled={common.busy}/></label>
    <Checkbox checked={active} onChange={e=>setActive(e.target.checked)} disabled={common.busy}>Активна (участвует в новых подборах)</Checkbox>
  </Editor>
}
export function CriterionEditor({ item, onSave, ...common }: Common & { item?: CatalogCriterion; onSave: (body: CriterionInput) => void }) {
  const [code,setCode]=useState(item?.code ?? '')
  const [name,setName]=useState(item?.name ?? '')
  const [category,setCategory]=useState(item?.category ?? 'data_model')
  const [description,setDescription]=useState(item?.description ?? '')
  const [kind,setKind]=useState<CriterionInput['value_type']>(item?.value_type ?? 'boolean')
  const [direction,setDirection]=useState<CriterionInput['direction']>(item?.direction ?? 'MAX')
  const [unit,setUnit]=useState(item?.unit ?? '')
  const [active,setActive]=useState(item?.is_active ?? true)
  const [local,setLocal]=useState('')
  function save(){if(common.busy)return;setLocal('');try{const normalized=required(code,'Код',100);if(!item&&!/^[a-z][a-z0-9_]*$/.test(normalized))throw new Error('Код: латинские строчные буквы, цифры и подчёркивания.');onSave({code:normalized,name:required(name,'Название',150),category:required(category,'Категория',50),description:required(description,'Описание'),value_type:kind,direction,unit:unit.trim()||null,is_active:active})}catch(e){setLocal((e as Error).message)}}
  return <Editor {...common} error={local || common.error} title={item?'Редактировать критерий':'Добавить критерий'} save={save}>
    <label>Код *<Input maxLength={100} value={code} onChange={e=>setCode(e.target.value)} disabled={!!item||common.busy}/></label>
    <label>Название *<Input maxLength={150} value={name} onChange={e=>setName(e.target.value)} disabled={common.busy}/></label>
    <label>Категория *<Select value={category} options={categoryOptions(criterionCategoryOptions,category,'criterion')} onChange={setCategory} disabled={common.busy}/></label>
    <label>Описание *<Input.TextArea rows={3} value={description} onChange={e=>setDescription(e.target.value)} disabled={common.busy}/></label>
    <label>Тип значения<Select<CriterionInput['value_type']> value={kind} options={(['boolean','numeric','text'] as const).map(value=>({value,label:typeName(value)}))} onChange={value=>{setKind(value);setDirection(value==='text'?'TARGET':'MAX');if(value!=='numeric')setUnit('')}} disabled={!!item||common.busy}/></label>
    <label>Направление оценки<Select<CriterionInput['direction']> value={direction} options={(['MAX','MIN','TARGET'] as const).filter(value=>kind==='numeric'||value!=='MIN'||!!item&&value===direction).map(value=>({value,label:directionName(value)}))} onChange={setDirection} disabled={!!item||common.busy}/></label>
    <label>Единица измерения<Input maxLength={30} value={unit} onChange={e=>setUnit(e.target.value)} disabled={!!item||common.busy||kind!=='numeric'}/></label>
    {item && <Typography.Text type="secondary">Код, тип, направление и единица существующего критерия защищены от изменения в интерфейсе: они используются в сохранённых требованиях и характеристиках. Для иной методики создайте новый критерий.</Typography.Text>}
    <Checkbox checked={active} onChange={e=>setActive(e.target.checked)} disabled={common.busy}>Активен</Checkbox>
  </Editor>
}
export function ValueEditor({ dbms, criterion, item, onSave, onRemove, ...common }: Common & { dbms: DBMS; criterion: CatalogCriterion; item?: Characteristic; onSave: (body: CharacteristicInput) => void; onRemove: () => void }) {
  const [raw,setRaw]=useState(rawValue(item))
  const [source,setSource]=useState(item?.source_url ?? '')
  const [date,setDate]=useState(localDateTime(item?.measured_at))
  const [local,setLocal]=useState('')
  const [removing,setRemoving]=useState(false)
  function save(){if(common.busy||removing)return;setLocal('');try{onSave(valuePayload(criterion.value_type,raw,source,date))}catch(e){setLocal((e as Error).message)}}
  return <Editor {...common} error={local || common.error} title={`${dbms.name} — ${criterion.name}`} save={save}>
    <Typography.Paragraph type="secondary">{criterion.description}{criterion.unit && ` · ${criterion.unit}`}</Typography.Paragraph>
    <label>Значение *{criterion.value_type==='boolean'?<Select value={raw||undefined} placeholder="Выберите значение" options={[{value:'true',label:'Да'},{value:'false',label:'Нет'}]} onChange={setRaw} disabled={common.busy||removing}/>:<Input value={raw} onChange={e=>setRaw(e.target.value)} placeholder={criterion.value_type==='numeric'?'Неотрицательное число (например, 12,5)':'Текст'} disabled={common.busy||removing}/>}</label>
    <label>Ссылка на источник<Input value={source} onChange={e=>setSource(e.target.value)} placeholder="https://..." disabled={common.busy||removing}/></label>
    <label>Дата измерения (местное время)<Input type="datetime-local" step="1" value={date} onChange={e=>setDate(e.target.value)} disabled={common.busy||removing}/></label>
    <Typography.Text type="secondary">Не заполняйте неизвестные значения догадками. Отсутствие записи отличается от «Нет» или нуля.</Typography.Text>
    {item && (!removing?<Button danger disabled={common.busy} onClick={()=>{setRemoving(true);setLocal('')}}>Удалить характеристику</Button>:<Alert type="warning" title="Удалить значение и источник?" description={<><Typography.Paragraph>В новых расчётах характеристика станет неизвестной. Исторические снимки не изменятся.</Typography.Paragraph><Button danger disabled={common.busy} onClick={onRemove}>Подтвердить удаление</Button> <Button disabled={common.busy} onClick={()=>setRemoving(false)}>Отмена</Button></>}/>)}
  </Editor>
}

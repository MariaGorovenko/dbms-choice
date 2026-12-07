import { useState } from 'react'
import { Alert, Button, Card, Checkbox, Input, Slider, Space, Tag, Typography } from 'antd'
import type { Answer, Catalog, Criterion, Draft, Policy, Value } from '../../api/workflow'
import { confirmedCodes, criterionGroup, displayValue, groups, parseValue, policyFor } from './model'

type AnswerSave = (code: string, status: 'confirmed' | 'unknown' | 'not_applicable', value: Value | null) => Promise<boolean>
export function DescriptionStep({ draft, busy, save }: { draft: Draft; busy: boolean; save: (name: string, description: string) => Promise<boolean> }) {
  const [name, setName] = useState(draft.name || draft.description.slice(0, 150))
  const [description, setDescription] = useState(draft.description)
  const changed = name.trim() !== (draft.name || draft.description.slice(0, 150)) || description.trim() !== draft.description
  return <Card title="Описание информационной системы"><div className="wizard-fields">
    <label>Название<Input value={name} maxLength={150} disabled={busy} onChange={e => setName(e.target.value)} /></label>
    <label>Описание<Input.TextArea value={description} maxLength={8000} showCount rows={6} disabled={busy} onChange={e => setDescription(e.target.value)} /></label>
    <Alert type="warning" showIcon title="При изменении описания предположения ИИ и шаблона сбрасываются. Подтверждённые требования нужно перепроверить." />
    <div><Button type="primary" disabled={busy || !changed || !name.trim() || !description.trim()} onClick={() => void save(name.trim(), description.trim())}>Сохранить описание</Button> {changed && <Typography.Text type="warning">Есть несохранённые изменения</Typography.Text>}</div>
  </div></Card>
}

const statusNames = { unknown: 'Не определено', inferred: 'Предложено', confirmed: 'Подтверждено', not_applicable: 'Не применимо' }
export function RequirementEditor({ criterion: c, answer, busy, save, question }: { criterion: Criterion; answer?: Answer; busy: boolean; save: AnswerSave; question?: string }) {
  const [raw, setRaw] = useState(answer?.value == null ? '' : String(answer.value))
  const value = parseValue(c.value_type, raw)
  const status = answer?.status ?? 'unknown'
  const changed = raw !== (answer?.value == null ? '' : String(answer.value))
  return <article className="requirement-row">
    <div className="requirement-copy">
      <div className="requirement-heading"><strong>{c.name}</strong><Tag color={status === 'confirmed' ? 'green' : status === 'inferred' ? (answer?.source === 'llm' ? 'purple' : 'blue') : undefined}>{status === 'inferred' ? (answer?.source === 'template' ? 'Из шаблона' : 'Предположение ИИ') : statusNames[status]}</Tag></div>
      <div className="wizard-muted">{c.description || c.code}</div>
      {(question || c.question) && <div>{question || c.question}</div>}
      {c.example && <div className="wizard-muted">{c.example}</div>}
      {answer?.evidence && <div className="wizard-evidence">Основание: {answer.evidence}</div>}
      {status === 'confirmed' && <div className="wizard-muted">Сохранённое значение: {displayValue(answer?.value)}</div>}
    </div>
    <div className="requirement-controls">
      <label className="wizard-muted">{c.value_type === 'boolean' ? 'Требуемое значение' : `${c.direction === 'MIN' ? 'Максимум' : c.direction === 'MAX' ? 'Минимум' : 'Цель'}${c.unit ? ` (${c.unit})` : ''}`}
        {c.value_type === 'boolean' ? <select aria-label={c.name} disabled={busy} value={raw} onChange={e => setRaw(e.target.value)}><option value="">Выберите значение</option><option value="true">Да — наличие функции</option><option value="false">Нет — отсутствие функции</option></select> : <Input aria-label={c.name} type={c.value_type === 'numeric' ? 'number' : 'text'} min={c.value_type === 'numeric' ? 0 : undefined} step={c.value_type === 'numeric' ? 'any' : undefined} maxLength={500} value={raw} disabled={busy} onChange={e => setRaw(e.target.value)} />}
      </label>
      <Space wrap><Button type="primary" size="small" disabled={busy || value === undefined || (status === 'confirmed' && !changed)} onClick={() => { if (value !== undefined) void save(c.code, 'confirmed', value) }}>Подтвердить</Button>
        <Button size="small" disabled={busy || (status === 'unknown' && !changed)} onClick={async () => { if (await save(c.code, 'unknown', null)) setRaw('') }}>Не определено</Button>
        <Button size="small" disabled={busy || (status === 'not_applicable' && !changed)} onClick={async () => { if (await save(c.code, 'not_applicable', null)) setRaw('') }}>Не применимо</Button></Space>
      {changed && <Typography.Text type="warning">Значение ещё не сохранено</Typography.Text>}
    </div>
  </article>
}
function ContextEditor({ code, question, example, draft, busy, save }: { code: string; question: string; example: string; draft: Draft; busy: boolean; save: (code: string, value: Value | null) => Promise<boolean> }) {
  const previous = draft.context[code]
  const [raw, setRaw] = useState(previous?.value == null ? '' : String(previous.value))
  return <div className="context-row"><label>{question}<Input.TextArea rows={2} value={raw} disabled={busy} maxLength={2000} placeholder={example} onChange={e => setRaw(e.target.value)} /></label>
    {previous?.source === 'llm' && <Tag color="purple">Предположение ИИ · подтвердите или измените</Tag>}
    {previous?.source === 'user' && previous.value != null && <Typography.Text type="secondary">Сохранено: {displayValue(previous.value)}</Typography.Text>}
    <Space wrap><Button size="small" disabled={busy || !raw.trim() || (previous?.source === 'user' && String(previous.value) === raw.trim())} onClick={() => void save(code, raw.trim())}>Сохранить ответ</Button><Button size="small" disabled={busy || (previous?.value == null && !raw)} onClick={async () => { if (await save(code, null)) setRaw('') }}>Очистить</Button></Space>
  </div>
}
const answerKey = (c: string, a?: Answer) => `${c}:${JSON.stringify(a ?? null)}`
export function ClarificationStep({ draft, catalog, busy, analyze, saveAnswer, saveContext }: { draft: Draft; catalog: Catalog; busy: boolean; analyze: () => void; saveAnswer: AnswerSave; saveContext: (code: string, value: Value | null) => Promise<boolean> }) {
  const questions = new Map(draft.questions.map(q => [q.code, q.text]))
  const proposals = catalog.criteria.filter(c => draft.answers[c.code]?.status === 'inferred' || questions.has(c.code))
  const sortedContext = [...catalog.context_questions].sort((a,b) => Number(questions.has(b.code)) - Number(questions.has(a.code)))
  return <div className="page-stack">
    <Card className="ai-panel" title="Интеллектуальное уточнение GigaChat">
      <Typography.Paragraph>Модель предлагает значения и вопросы. Они не участвуют в математической оценке, пока вы их не подтвердите.</Typography.Paragraph>
      <Button type="primary" disabled={busy} onClick={analyze}>Анализировать описание с GigaChat</Button>
      <Typography.Paragraph type="secondary" style={{ marginTop: 12, marginBottom: 0 }}>Для ручного режима пропустите анализ и переходите к требованиям.</Typography.Paragraph>
    </Card>
    <Card title="Предложения и уточняющие вопросы">
      {!proposals.length && <Typography.Text type="secondary">Нет открытых предложений. Можно запустить анализ или заполнить требования самостоятельно.</Typography.Text>}
      {proposals.map(c => <RequirementEditor key={answerKey(c.code, draft.answers[c.code])} criterion={c} answer={draft.answers[c.code]} question={questions.get(c.code)} busy={busy} save={saveAnswer} />)}
    </Card>
    <Card title="Дополнительный контекст (не влияет на баллы)">
      {sortedContext.map(q => <ContextEditor key={`${q.code}:${JSON.stringify(draft.context[q.code] ?? null)}`} code={q.code} question={questions.get(q.code) || q.question} example={q.example} draft={draft} busy={busy} save={saveContext} />)}
    </Card>
  </div>
}
export function RequirementsStep({ draft, catalog, busy, save }: { draft: Draft; catalog: Catalog; busy: boolean; save: AnswerSave }) {
  const [search, setSearch] = useState('')
  const [activeOnly, setActiveOnly] = useState(false)
  const known = new Set(catalog.criteria.map(c => c.code))
  const obsolete = Object.keys(draft.answers).filter(code => !known.has(code) && draft.answers[code].status === 'confirmed')
  const filtered = catalog.criteria.filter(c => (!activeOnly || ['confirmed','inferred'].includes(draft.answers[c.code]?.status)) && `${c.name} ${c.code} ${c.description}`.toLowerCase().includes(search.trim().toLowerCase()))
  return <div className="page-stack">
    <Card><div className="wizard-fields"><Typography.Text strong>Подтверждено: {confirmedCodes(draft).length} из {catalog.criteria.length} критериев</Typography.Text><Typography.Text type="secondary">Подтверждайте только применимые требования. «Нет» означает требование отсутствия функции, а не отсутствие необходимости в ней. Изменения сохраняются отдельной кнопкой.</Typography.Text><Input.Search placeholder="Поиск по критериям" value={search} onChange={e => setSearch(e.target.value)} /><Checkbox checked={activeOnly} onChange={e => setActiveOnly(e.target.checked)}>Только подтверждённые и предложенные</Checkbox></div></Card>
    {obsolete.length > 0 && <Card title="Неактивные критерии"><Alert type="warning" title="Эти критерии нужно снять с расчёта" />{obsolete.map(code => <div className="draft-list-row" key={code}><span>{code}</span><Button disabled={busy} onClick={() => void save(code, 'unknown', null)}>Отменить подтверждение</Button></div>)}</Card>}
    {groups.map(group => { const items = filtered.filter(c => criterionGroup(c) === group); return items.length ? <Card key={group} title={`${group} (${items.length})`}>{items.map(c => <RequirementEditor key={answerKey(c.code, draft.answers[c.code])} criterion={c} answer={draft.answers[c.code]} busy={busy} save={save} />)}</Card> : null })}
    {!filtered.length && <Card>Критерии не найдены.</Card>}
  </div>
}
export function PolicyStep({ draft, catalog, busy, save }: { draft: Draft; catalog: Catalog; busy: boolean; save: (policy: Policy) => Promise<boolean> }) {
  const [policy, setPolicy] = useState(() => policyFor(draft))
  const codes = confirmedCodes(draft)
  const total = codes.reduce((sum, code) => sum + (policy[code]?.weight ?? 0), 0)
  function update(code: string, value: Partial<Policy[string]>) { setPolicy(old => ({ ...old, [code]: { ...old[code], ...value } })) }
  const legacy = codes.some(code => { const w = draft.decision_policy?.[code]?.weight; return w !== undefined && (!Number.isInteger(w) || w < 1 || w > 10) })
  return <Card title="Важность и обязательность"><div className="wizard-fields">
    <Typography.Paragraph>Шкала важности от 1 до 10. Обязательность — отдельное ограничение: невыполнение исключает СУБД. Начальные веса 5 и необязательность — предлагаемые настройки, сохраните их явно.</Typography.Paragraph>
    {legacy && <Alert type="warning" title="Предыдущие веса преобразованы для шкалы 1–10. Проверьте их перед сохранением." />}
    {!codes.length && <Alert type="warning" title="Сначала подтвердите хотя бы один критерий." />}
    {codes.map(code => { const item = policy[code] ?? { weight: 5, mandatory: false }; return <div className="policy-row" key={code}><div className="requirement-heading"><strong>{catalog.criteria.find(c => c.code === code)?.name || code}</strong><Tag color="blue">{item.weight}/10 · {total ? (item.weight / total * 100).toFixed(1) : 0}%</Tag></div><Slider min={1} max={10} step={1} value={item.weight} disabled={busy} onChange={v => update(code, { weight: Number(v) })} /><Checkbox checked={item.mandatory} disabled={busy} onChange={e => update(code, { mandatory: e.target.checked })}>Обязательный критерий</Checkbox></div> })}
    <div><Button type="primary" disabled={busy || !codes.length} onClick={() => void save(Object.fromEntries(codes.map(code => [code, policy[code] ?? { weight: 5, mandatory: false }])))}>Сохранить приоритеты и продолжить</Button></div>
  </div></Card>
}

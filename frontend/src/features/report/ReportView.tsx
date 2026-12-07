import { Alert, Card, Col, Collapse, Progress, Row, Space, Tabs, Tag, Typography } from 'antd'
import { Calculator, Database, Info, Sparkles } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Candidate, Criterion, Report, ReportFacts, ReportRequirement, CriterionDetail } from '../../api/workflow'
import { boundedPercent, contributionPoints, criterionName, displayRank, formatNumber, leaders, matchStatus, readableWarning, reportValue, weightShare } from './model'

const { Text, Paragraph, Title } = Typography
const nameFor = (code: string, catalog: readonly Criterion[]) => criterionName(code, catalog)
const namesFor = (codes: string[], catalog: readonly Criterion[]) => codes.map(code => nameFor(code, catalog)).join(', ') || '—'

function Status({ candidate }: { candidate: Candidate }) {
  return <Tag color={candidate.eligible ? 'green' : 'red'}>{candidate.eligible ? 'Допущена' : 'Исключена'}</Tag>
}
function Match({ detail }: { detail?: CriterionDetail }) {
  const state = matchStatus(detail)
  return state === 'missing' ? <Tag color="orange">Нет данных</Tag> : state === 'matched' ? <Tag color="green">Соответствует</Tag> : <Tag color="red">Не соответствует</Tag>
}
function Bar({ value, color = '#2563eb' }: { value: number; color?: string }) {
  return <div className="report-bar" aria-hidden="true"><span style={{ width: `${boundedPercent(value)}%`, background: color }} /></div>
}
function Stat({ label, value }: { label: string; value: ReactNode }) {
  return <Card size="small" className="report-stat"><Text type="secondary">{label}</Text><strong>{value}</strong></Card>
}

function Overview({ facts, catalog }: { facts: ReportFacts; catalog: readonly Criterion[] }) {
  const admitted = facts.candidates.filter(c => c.eligible)
  const top = leaders(facts)
  const excluded = facts.candidates.filter(c => !c.eligible)
  return <div className="page-stack">
    <Row gutter={[12,12]}>{[
      ['Кандидатов', facts.candidates.length], ['Допущено', admitted.length], ['Исключено', excluded.length], ['Критериев', facts.requirements.length],
    ].map(([label, value]) => <Col key={label} xs={12} md={6}><Stat label={String(label)} value={value} /></Col>)}</Row>
    {top.length === 0 ? <Alert showIcon type="warning" title="Нет допустимых кандидатов" description="Ни одна СУБД не удовлетворяет текущим обязательным требованиям." /> :
      <Card className="report-leader"><Text type="secondary">{top.length > 1 ? 'Равнозначные лидеры формального рейтинга' : 'Лидер формального рейтинга'}</Text><Title level={3}>{top.map(c => c.name).join(' · ')}</Title><Text strong>{formatNumber(top[0].score, 4)} из 100</Text><Paragraph type="secondary">{top.length > 1 ? 'Единственного победителя нет. Порядок вывода не означает преимущества.' : 'Результат относится только к подтверждённым требованиям и данным этого расчёта.'}</Paragraph></Card>}
    <Card title={<Space><Calculator size={18} />Математический рейтинг</Space>}>
      <div className="report-chart" role="group" aria-label="Баллы кандидатов от нуля до ста">
        <div className="report-axis"><span/><div><span>0</span><span>25</span><span>50</span><span>75</span><span>100</span></div><span/></div>
        {facts.candidates.map(c => <div key={c.key} className="report-chart-row"><Text strong>{c.name}</Text><Bar value={Number(c.score)} color={c.eligible ? '#2563eb' : '#b91c1c'}/><Text strong>{formatNumber(c.score, 4)}{!c.eligible && <Text type="secondary"> / искл.</Text>}</Text></div>)}
      </div>
      <div className="wizard-table-wrap"><table className="wizard-table report-table"><thead><tr><th>Место</th><th>СУБД</th><th>Балл / 100</th><th>Статус</th><th>Причины исключения</th><th>Нет данных</th></tr></thead><tbody>{facts.candidates.map(c => <tr key={c.key}><td>{displayRank(c, facts) ?? '—'}</td><th scope="row">{c.name}</th><td>{formatNumber(c.score, 4)}</td><td><Status candidate={c}/></td><td>{namesFor(c.failed_requirements, catalog)}</td><td>{namesFor(c.missing_criteria, catalog)}</td></tr>)}</tbody></table></div>
      {facts.ties.map(t => <Alert className="report-alert" key={t.candidate_keys.join(',')} showIcon type="info" title={`Равная оценка ${formatNumber(t.score, 4)}: ${t.candidate_keys.map(key => facts.candidates.find(c => c.key === key)?.name ?? key).join(', ')}`} description="Участники одной группы имеют одинаковое отображаемое место; порядок внутри группы не означает преимущества." />)}
      <Text type="secondary">Баллы округлены для отображения; равенство определено сервером по исходным значениям.</Text>
    </Card>
    {excluded.length > 0 && <Card title="Исключённые кандидаты">{excluded.map(c => <div className="report-excluded" key={c.key}><Text strong>{c.name}</Text><div><Text>Не выполнены обязательные требования: {namesFor(c.failed_requirements, catalog)}</Text>{c.missing_criteria.length > 0 && <div><Text type="secondary">Отсутствуют характеристики: {namesFor(c.missing_criteria, catalog)}</Text></div>}</div></div>)}</Card>}
  </div>
}

function Comparison({ facts, catalog }: { facts: ReportFacts; catalog: readonly Criterion[] }) {
  return <Card title="Матрица соответствия требованиям">
    <Paragraph type="secondary">Фактические значения и соответствие целевым требованиям на момент расчёта. Отсутствие данных не означает отсутствие функции.</Paragraph>
    <div className="wizard-table-wrap"><table className="wizard-table report-matrix"><thead><tr><th>Критерий / цель</th>{facts.candidates.map(c => <th key={c.key}>{c.name}<div><Status candidate={c}/></div></th>)}</tr></thead><tbody>{facts.requirements.map(r => <tr key={r.code}><th scope="row">{nameFor(r.code, catalog)}<div className="report-muted">Цель: {reportValue(r.target, r.value_type)}</div><Tag>{r.mandatory ? 'Обязательный' : 'Желательный'}</Tag></th>{facts.candidates.map(c => { const d = c.details?.[r.code]; return <td key={c.key}><div>{reportValue(d?.actual, r.value_type)}</div><Match detail={d}/></td> })}</tr>)}</tbody></table></div>
  </Card>
}

function RequirementTable({ facts, catalog }: { facts: ReportFacts; catalog: readonly Criterion[] }) {
  const direction = (r: ReportRequirement) => r.value_type !== 'numeric' ? 'Равенство' : ({MAX:'Не менее',MIN:'Не более',TARGET:'Точное значение'}[r.direction])
  return <Card title="Использованные критерии и веса"><Paragraph type="secondary">Веса из отчёта уже приведены сервером к допустимому масштабу. Доли ниже рассчитаны относительно их суммы и не изменяют рейтинг.</Paragraph>
    <div className="wizard-table-wrap"><table className="wizard-table"><thead><tr><th>Критерий</th><th>Цель</th><th>Условие</th><th>Обязательность</th><th>Вес в расчёте</th><th>Доля веса</th></tr></thead><tbody>{facts.requirements.map(r => <tr key={r.code}><th scope="row">{nameFor(r.code,catalog)}</th><td>{reportValue(r.target,r.value_type)}</td><td>{direction(r)}</td><td>{r.mandatory ? 'Да' : 'Нет'}</td><td>{formatNumber(r.weight,6)}</td><td>{formatNumber(weightShare(r,facts.requirements))}%<Bar value={weightShare(r,facts.requirements)} /></td></tr>)}</tbody></table></div>
  </Card>
}
function CandidateCalculation({ candidate: c, facts, catalog }: { candidate: Candidate; facts: ReportFacts; catalog: readonly Criterion[] }) {
  return <div className="page-stack">
    {!c.eligible && <Alert type="warning" showIcon title="Итоговый балл принудительно равен нулю" description="Вклады ниже рассчитаны до исключения по обязательным требованиям и не являются итоговой оценкой."/>}
    <div className="wizard-table-wrap"><table className="wizard-table report-table"><thead><tr><th>Критерий</th><th>Цель</th><th>Факт</th><th>Соответствие</th><th>Доля веса</th><th>Оценка (0–1)</th><th>Вклад (баллы)</th></tr></thead><tbody>{facts.requirements.map(r => { const d = c.details?.[r.code]; const contribution = contributionPoints(d); return <tr key={r.code}><th scope="row">{nameFor(r.code,catalog)}{r.mandatory && <div className="report-muted">Обязательный</div>}</th><td>{reportValue(r.target,r.value_type)}</td><td>{reportValue(d?.actual,r.value_type)}</td><td><Match detail={d}/></td><td>{formatNumber(weightShare(r,facts.requirements))}%</td><td>{formatNumber(d?.normalized_score,4)}</td><td>{formatNumber(contribution,4)}{contribution != null && <Bar value={contribution} color="#0d9488"/>}</td></tr> })}</tbody></table></div>
    <Text strong>Итоговый балл сервера: {formatNumber(c.score,4)} / 100</Text>
  </div>
}
function Calculation({ facts, catalog }: { facts: ReportFacts; catalog: readonly Criterion[] }) {
  return <div className="page-stack"><Card title="Методика расчёта"><div className="report-formula">S = 100 × Σ(wᵢ × rᵢ) / Σwᵢ</div><Paragraph>Для допущенной СУБД балл определяется взвешенной суммой нормализованных оценок. Вес задаёт относительную важность, а обязательность проверяется независимо.</Paragraph><Paragraph type="secondary">Отсутствующая необязательная характеристика даёт нулевую оценку без перераспределения весов. Отсутствующая или не соответствующая обязательная характеристика исключает кандидата. Вклад критерия отображается в баллах (серверная доля × 100), возможна погрешность округления.</Paragraph></Card>
    <RequirementTable facts={facts} catalog={catalog}/>
    <Card title="Детализация по СУБД"><Collapse defaultActiveKey={facts.candidates[0] ? [facts.candidates[0].key] : []} items={facts.candidates.map(c => ({key:c.key,label:<Space wrap><Text strong>{c.name}</Text><Status candidate={c}/><Text>{formatNumber(c.score,4)} / 100</Text></Space>,children:<CandidateCalculation candidate={c} facts={facts} catalog={catalog}/>}))}/></Card>
  </div>
}

function DataQuality({ facts, catalog }: { facts: ReportFacts; catalog: readonly Criterion[] }) {
  const rows = Object.entries(facts.coverage ?? {})
  const known = rows.reduce((sum,[,c]) => sum+c.known,0)
  const total = rows.reduce((sum,[,c]) => sum+c.total,0)
  return <div className="page-stack"><Card title="Полнота исходных характеристик"><Row gutter={[12,12]}><Col xs={12} md={8}><Stat label="Известно" value={`${known} / ${total}`}/></Col><Col xs={12} md={8}><Stat label="Отсутствует" value={total-known}/></Col><Col xs={24} md={8}><Stat label="Полнота" value={total ? `${formatNumber(known/total*100)}%` : '—'}/></Col></Row>
    <Paragraph className="report-alert" type="secondary">Полнота — доля известных значений по участвующим критериям, а не достоверность данных и не оценка качества СУБД.</Paragraph>
    <div className="wizard-table-wrap"><table className="wizard-table"><thead><tr><th>Критерий</th><th>Известно</th><th>Пропуски</th><th>Полнота</th></tr></thead><tbody>{rows.map(([code,c]) => <tr key={code}><th scope="row">{nameFor(code,catalog)}</th><td>{c.known}/{c.total}</td><td>{c.missing}</td><td><Progress percent={c.total ? Math.round(c.known/c.total*100) : 0} status={c.complete ? 'success' : 'normal'} strokeColor={c.complete ? '#15803d' : '#d97706'}/></td></tr>)}</tbody></table></div>
  </Card><Card title="Матрица наличия данных"><div className="wizard-table-wrap"><table className="wizard-table report-matrix"><thead><tr><th>Критерий</th>{facts.candidates.map(c => <th key={c.key}>{c.name}</th>)}</tr></thead><tbody>{facts.requirements.map(r => <tr key={r.code}><th scope="row">{nameFor(r.code,catalog)}</th>{facts.candidates.map(c => <td key={c.key}>{c.details?.[r.code]?.actual == null ? <Tag color="orange">Нет данных</Tag> : <Tag color="green">Известно</Tag>}</td>)}</tr>)}</tbody></table></div></Card>
    {facts.warnings.length > 0 && <Card title="Предупреждения">{facts.warnings.map((w,i) => <Alert className="report-alert" key={i} type="warning" showIcon title={readableWarning(w,catalog)}/>)}</Card>}
    <Alert type="info" showIcon title="Ограничения исходных данных" description="Экологические оценки, если использованы, основаны на доступных характеристиках и метаданных, а не на непосредственном измерении энергопотребления всех СУБД. Источники и условия измерений требуют отдельной проверки. Контекстные ответы не входят в математическую оценку."/>
  </div>
}

function TextList({ title, values }: { title: string; values?: string[] }) {
  return <div><Text strong>{title}</Text>{values?.length ? <ul className="report-list">{values.map((v,i) => <li key={i}>{v}</li>)}</ul> : <Paragraph type="secondary">Нет дополнительных замечаний.</Paragraph>}</div>
}
function AIAnalysis({ report }: { report: Report }) {
  const comment = report.commentary
  if (report.commentary_status !== 'generated' || !comment) return <Card className="ai-panel" title="Контекстный анализ GigaChat"><Alert showIcon type={report.commentary_status === 'not_requested' ? 'info' : 'warning'} title={report.commentary_status === 'not_requested' ? 'Интеллектуальный анализ не запрашивался' : 'ИИ-анализ недоступен'} description="Математический рейтинг остаётся доступным и не зависит от ответа языковой модели."/></Card>
  return <div className="page-stack"><Alert className="report-ai-notice" type="info" showIcon title="Качественный анализ, а не дополнительная оценка" description={comment.disclaimer || 'Рекомендации сформированы языковой моделью и требуют проверки. Они не меняют формальные баллы, места и обязательные требования.'}/>
    <Card title="Пояснение математического рейтинга" className="ai-panel"><Paragraph>{comment.summary}</Paragraph></Card>
    <Card title="Контекстная рекомендация" className="ai-panel"><Paragraph>{comment.contextual_recommendation || 'Дополнительная рекомендация отсутствует.'}</Paragraph></Card>
    <Card title="Анализ применимости каждой СУБД" className="ai-panel"><Collapse items={report.facts.candidates.map(c => { const analysis = comment.contextual_analysis?.[c.key]; return {key:c.key,label:<Space wrap><Text strong>{c.name}</Text><Status candidate={c}/></Space>,children:<div className="page-stack">{!c.eligible && <Alert type="warning" showIcon title="Кандидат исключён формальным алгоритмом" description="Любая возможная роль ниже относится только к иной области применения или изменённым требованиям."/>}{comment.notes?.[c.key] && <div><Text strong>Пояснение рейтинга</Text><Paragraph>{comment.notes[c.key]}</Paragraph></div>}{analysis ? <><div><Text strong>Применимость в данном сценарии</Text><Paragraph>{analysis.contextual_analysis}</Paragraph></div><div><Text strong>Возможная роль в архитектуре</Text><Paragraph>{analysis.recommended_role}</Paragraph></div><div className="report-two-columns"><TextList title="Преимущества" values={analysis.advantages}/><TextList title="Ограничения" values={analysis.limitations}/></div><TextList title="Дополнительные проверки" values={analysis.additional_checks}/></> : <Text type="secondary">Индивидуальный контекстный анализ отсутствует.</Text>}</div>} })}/></Card>
    <Card title="Что ещё стоит проверить" className="ai-panel"><TextList title="Дополнительные критерии" values={comment.suggested_criteria}/><Text type="secondary">Эти предложения не добавляются автоматически в подтверждённые требования.</Text></Card>
  </div>
}

export function ReportView({ report, catalog, historical = false }: { report: Report; catalog: readonly Criterion[]; historical?: boolean }) {
  const facts = report.facts
  return <div className="page-stack report-view">
    <Alert showIcon type={facts.status === 'ranked_with_gaps' ? 'warning' : 'success'} title={facts.status === 'ranked_with_gaps' ? 'Расчёт сохранён, но имеются пробелы в данных' : historical ? 'Сохранённый исторический расчёт' : 'Расчёт выполнен, отчёт сохранён в черновике'} description={facts.status === 'ranked_with_gaps' ? 'Проверьте вкладку «Данные» перед принятием решения.' : undefined}/>
    <Tabs defaultActiveKey="overview" items={[
      { key:'overview', label:'Обзор', children:<Overview facts={facts} catalog={catalog}/> },
      { key:'comparison', label:'Сравнение', children:<Comparison facts={facts} catalog={catalog}/> },
      { key:'calculation', label:<Space><Calculator size={15}/>Расчёт</Space>, children:<Calculation facts={facts} catalog={catalog}/> },
      { key:'data', label:<Space><Database size={15}/>Данные</Space>, children:<DataQuality facts={facts} catalog={catalog}/> },
      { key:'ai', label:<span className="report-ai-label"><Sparkles size={16}/>ИИ-анализ</span>, children:<AIAnalysis report={report}/> },
    ]}/>
    <div className="report-footer"><Info size={16}/><Text type="secondary">Отчёт отображает сохранённые результаты, а не пересчитывает рейтинг в браузере. {historical ? "Названия и значения взяты из исторического снимка; при отсутствии сохранённых названий показаны коды." : "Названия критериев загружаются из текущего каталога; числовые данные взяты из сохранённого отчёта."}</Text></div>
  </div>
}

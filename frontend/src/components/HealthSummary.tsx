import { Tag } from 'antd'
import type { Health } from '../api/health'

export function HealthSummary({ health }: { health: Health }) {
  const services = [
    { name: 'FastAPI', state: 'ok' },
    { name: 'PostgreSQL', state: health.database },
    { name: 'Redis', state: health.redis },
  ]
  return (
    <div className="service-list">
      {services.map(({ name, state }) => (
        <div className="service-row" key={name}>
          <span>{name}</span>
          <Tag color={state === 'ok' ? 'success' : 'error'}>
            {state === 'ok' ? 'Доступен' : 'Ошибка'}
          </Tag>
        </div>
      ))}
    </div>
  )
}

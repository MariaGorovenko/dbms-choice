import { useQuery } from '@tanstack/react-query'
import { Alert, Button, Card, Spin, Typography } from 'antd'
import { RefreshCw } from 'lucide-react'
import { getHealth } from '../api/health'
import { HealthSummary } from '../components/HealthSummary'

export function StatusPage() {
  const health = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => getHealth(signal),
    retry: false,
    refetchOnWindowFocus: false,
  })

  return (
    <section className="page-stack">
      <Typography.Title level={2}>Состояние системы</Typography.Title>
      <Typography.Paragraph type="secondary">
        Проверка подключения интерфейса к существующему API и его хранилищам.
      </Typography.Paragraph>
      <Card title="Компоненты системы" extra={
        <Button icon={<RefreshCw size={16} />} loading={health.isFetching}
          onClick={() => void health.refetch()}>Обновить</Button>
      }>
        {health.isPending ? <Spin tip="Проверяем подключение"><div className="loading-space" /></Spin> :
          health.isError ? <Alert type="error" showIcon title="API недоступен или вернул некорректный ответ"
            description="Проверьте контейнер api и настройки проксирования, затем повторите запрос." /> :
            <div className="page-stack">
              <Alert type={health.data.status === 'ok' ? 'success' : 'warning'} showIcon
                title={health.data.status === 'ok' ? 'Все сервисы доступны' : 'Некоторые сервисы недоступны'} />
              <HealthSummary health={health.data} />
            </div>}
      </Card>
    </section>
  )
}

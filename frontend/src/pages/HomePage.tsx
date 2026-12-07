import { Button, Card, Typography } from 'antd'
import { ArrowRight, Calculator, ListChecks, Sparkles } from 'lucide-react'
import { useNavigate } from 'react-router-dom'

const features = [
  { icon: ListChecks, title: 'Требования', description: 'Описание информационной системы и уточнение критериев.' },
  { icon: Calculator, title: 'Математическая оценка', description: 'Сравнение альтернатив с учётом приоритетов и ограничений.' },
  { icon: Sparkles, title: 'Контекстный анализ', description: 'Дополнительные пояснения GigaChat отдельно от формального рейтинга.' },
]

export function HomePage() {
  const navigate = useNavigate()
  return (
    <section className="page-stack">
      <div className="hero">
        <span className="eyebrow">Система поддержки принятия решений</span>
        <Typography.Title>Обоснованный выбор СУБД</Typography.Title>
        <Typography.Paragraph className="hero-copy">
          Комплексная оценка требований предприятия, прозрачное сравнение СУБД
          и интеллектуальная поддержка выбора.
        </Typography.Paragraph>
        <Button type="primary" size="large" icon={<ArrowRight size={18} />} onClick={() => navigate('/status')}>
          Проверить подключение
        </Button>
      </div>
      <div className="feature-grid">
        {features.map(({ icon: Icon, title, description }) => (
          <Card key={title}>
            <Icon size={24} className="feature-icon" />
            <Typography.Title level={4}>{title}</Typography.Title>
            <Typography.Paragraph type="secondary">{description}</Typography.Paragraph>
          </Card>
        ))}
      </div>
      <Typography.Text type="secondary">Инфраструктура приложения. Подбор СУБД и авторизация подключаются на следующих этапах.</Typography.Text>
    </section>
  )
}

import { Button, Card, Typography } from 'antd'
import { Database, FilePlus2, History, UserRound } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../features/auth/AuthProvider'

export function DashboardPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  return <section className="page-stack">
    <div className="hero">
      <span className="eyebrow">Рабочее пространство</span>
      <Typography.Title level={2}>Личный кабинет</Typography.Title>
      <Typography.Paragraph>Добро пожаловать, {user?.full_name}!</Typography.Paragraph>
      <Button type="primary" icon={<UserRound size={18} />} onClick={() => navigate('/profile')}>Мой профиль</Button>
    </div>
    <div className="feature-grid">
      {[
        { icon: FilePlus2, title: 'Новый подбор', description: 'Мастер формирования требований и выбора СУБД.' },
        { icon: History, title: 'Мои подборы', description: 'Черновики и сохранённые результаты расчётов.' },
        { icon: Database, title: 'Каталог СУБД', description: 'Характеристики и источники данных.' },
      ].map(({ icon: Icon, title, description }) => <Card key={title}>
        <Icon size={24} className="feature-icon" />
        <Typography.Title level={4}>{title}</Typography.Title>
        <Typography.Paragraph type="secondary">{description}</Typography.Paragraph>
        {title === 'Новый подбор' ? <Button type="primary" onClick={() => navigate('/selection/new')}>Начать подбор</Button> : title === 'Мои подборы' ? <Button onClick={() => navigate('/selection/new')}>Продолжить подбор</Button> : <Typography.Text type="secondary">В разработке</Typography.Text>}
      </Card>)}
    </div>
  </section>
}

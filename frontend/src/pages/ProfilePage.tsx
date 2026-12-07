import { Button, Card, Descriptions, Tag, Typography } from 'antd'
import { LogOut } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../features/auth/AuthProvider'

export function ProfilePage() {
  const { user, signOut } = useAuth()
  const navigate = useNavigate()
  if (!user) return null
  return <section className="page-stack">
    <Typography.Title level={2}>Мой профиль</Typography.Title>
    <Card title="Информация об аккаунте">
      <Descriptions column={1} items={[
        { key: 'name', label: 'Имя и фамилия', children: user.full_name },
        { key: 'email', label: 'Электронная почта', children: user.email },
        { key: 'role', label: 'Роль', children: user.role === 'admin' ? 'Администратор' : 'Аналитик' },
        { key: 'active', label: 'Статус', children: <Tag color="green">Активен</Tag> },
      ]} />
      <Button icon={<LogOut size={16} />} onClick={() => { signOut(); navigate('/', { replace: true }) }}>Выйти из аккаунта</Button>
    </Card>
  </section>
}

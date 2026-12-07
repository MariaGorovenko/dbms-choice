import { Alert, Button, Result, Space, Spin } from 'antd'
import { Navigate, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from './AuthProvider'

// Only internal paths are permitted as a post-login destination.
export function returnPath(value: unknown): string {
  if (typeof value !== 'string' || !value.startsWith('/') || value.startsWith('//') || value.includes('\\') ||
    /[\u0000-\u001f\u007f]/.test(value) || /^\/(login|register)(?:[/?#]|$)/i.test(value)) return '/dashboard'
  return value
}
export function RequireAuth() {
  const auth = useAuth()
  const location = useLocation()
  if (auth.status === 'guest') return <Navigate to="/login" replace state={{ from: location.pathname + location.search + location.hash }} />
  if (auth.status === 'loading') return <div className="auth-loading"><Spin size="large" /><span>Проверяем сессию...</span></div>
  if (auth.status === 'error') return <Alert type="error" showIcon title="Не удалось проверить сессию" description={
    <Space wrap><Button onClick={auth.retry}>Повторить</Button><Button onClick={auth.signOut}>Выйти</Button></Space>
  } />
  return <Outlet />
}
export function RequireAdmin() {
  const { user } = useAuth()
  const navigate = useNavigate()
  return user?.role === 'admin' ? <Outlet /> : <Result status="403" title="403" subTitle="У вас нет прав администратора"
    extra={<Button type="primary" onClick={() => navigate('/dashboard')}>В личный кабинет</Button>} />
}
export function GuestOnly() {
  const { status } = useAuth()
  const location = useLocation()
  if (status !== 'guest') return <Navigate to={returnPath(location.state?.from)} replace />
  return <Outlet />
}

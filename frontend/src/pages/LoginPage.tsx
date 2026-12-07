import { useState } from 'react'
import { Alert, Button, Card, Form, Input, Typography } from 'antd'
import { Link, useLocation } from 'react-router-dom'
import { authError, type Credentials } from '../api/auth'
import { useAuth } from '../features/auth/AuthProvider'

export function LoginPage() {
  const { signIn } = useAuth()
  const location = useLocation()
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  async function submit(values: Credentials) {
    setPending(true); setError('')
    try { await signIn(values) } catch (err) { setError(authError(err)) } finally { setPending(false) }
  }
  return <Card className="auth-card">
    <Typography.Title level={2}>Вход в систему</Typography.Title>
    <Typography.Paragraph type="secondary">Войдите, чтобы работать с подборами СУБД.</Typography.Paragraph>
    {location.state?.registered && <Alert className="form-alert" type="success" showIcon title="Регистрация завершена. Теперь войдите в аккаунт." />}
    {error && <Alert className="form-alert" type="error" showIcon title={error} />}
    <Form<Credentials> layout="vertical" onFinish={submit} disabled={pending} initialValues={{ email: location.state?.email ?? '' }}>
      <Form.Item name="email" label="Электронная почта" rules={[{ required: true, type: 'email', message: 'Введите корректную электронную почту' }]}>
        <Input autoComplete="email" type="email" placeholder="name@example.com" />
      </Form.Item>
      <Form.Item name="password" label="Пароль" rules={[{ required: true, message: 'Введите пароль' }]}>
        <Input.Password autoComplete="current-password" />
      </Form.Item>
      <Button type="primary" htmlType="submit" size="large" block loading={pending}>Войти</Button>
    </Form>
    <div className="auth-footer">Нет аккаунта? <Link to="/register" state={{ from: location.state?.from }}>Зарегистрироваться</Link></div>
  </Card>
}

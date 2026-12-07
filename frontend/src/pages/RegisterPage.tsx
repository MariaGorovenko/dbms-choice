import { useState } from 'react'
import { Alert, Button, Card, Form, Input, Typography } from 'antd'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { authError, register, type Registration } from '../api/auth'

type RegisterForm = Registration & { confirm_password: string }
export function RegisterPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  async function submit(values: RegisterForm) {
    setPending(true); setError('')
    try {
      const user = await register({ email: values.email, full_name: values.full_name, password: values.password })
      navigate('/login', { replace: true, state: { registered: true, email: user.email, from: location.state?.from } })
    } catch (err) { setError(authError(err)) } finally { setPending(false) }
  }
  return <Card className="auth-card">
    <Typography.Title level={2}>Регистрация</Typography.Title>
    <Typography.Paragraph type="secondary">Создайте аккаунт аналитика.</Typography.Paragraph>
    {error && <Alert className="form-alert" type="error" showIcon title={error} />}
    <Form<RegisterForm> layout="vertical" onFinish={submit} disabled={pending}>
      <Form.Item name="full_name" label="Имя и фамилия" rules={[{ required: true, whitespace: true, max: 255, message: 'Введите имя (до 255 символов)' }]}>
        <Input autoComplete="name" maxLength={255} />
      </Form.Item>
      <Form.Item name="email" label="Электронная почта" rules={[{ required: true, type: 'email', message: 'Введите корректную электронную почту' }]}>
        <Input type="email" autoComplete="email" placeholder="name@example.com" />
      </Form.Item>
      <Form.Item name="password" label="Пароль" rules={[{ required: true, min: 12, max: 128, message: 'Пароль должен содержать от 12 до 128 символов' }]}>
        <Input.Password autoComplete="new-password" maxLength={128} />
      </Form.Item>
      <Form.Item name="confirm_password" label="Повторите пароль" dependencies={['password']} rules={[{ required: true, message: 'Повторите пароль' },
        ({ getFieldValue }) => ({ validator(_, value) { return !value || getFieldValue('password') === value ? Promise.resolve() : Promise.reject(new Error('Пароли не совпадают')) } })]}>
        <Input.Password autoComplete="new-password" maxLength={128} />
      </Form.Item>
      <Button type="primary" htmlType="submit" size="large" block loading={pending}>Зарегистрироваться</Button>
    </Form>
    <div className="auth-footer">Уже есть аккаунт? <Link to="/login" state={{ from: location.state?.from }}>Войти</Link></div>
  </Card>
}

import { useState } from 'react'
import { Alert, Button, Card, Input, Modal, Space, Table, Tag, Typography } from 'antd'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { adminUsersApi, adminUsersError } from '../api/adminUsers'
import type { User } from '../api/auth'
import { useAuth } from '../features/auth/AuthProvider'
import { getSession } from '../features/auth/session'

const roleLabel = (role: User['role']) => role === 'admin' ? 'Администратор' : 'Аналитик'
const otherRole = (role: User['role']): User['role'] => role === 'admin' ? 'analyst' : 'admin'
const PAGE_SIZE = 25

export function AdminUsersPage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const [target, setTarget] = useState<User | null>(null)
  const [notice, setNotice] = useState('')
  const users = useQuery({
    queryKey: ['admin-users', user?.id, q, page],
    queryFn: ({ signal }) => adminUsersApi.list(q, PAGE_SIZE, (page - 1) * PAGE_SIZE, signal),
    retry: false,
  })
  const change = useMutation({
    mutationFn: ({ id, role }: { id: string; role: User['role'] }) => adminUsersApi.changeRole(id, role),
  })

  async function confirm() {
    if (!target || change.isPending) return
    const generation = getSession().generation
    try {
      await change.mutateAsync({ id: target.id, role: otherRole(target.role) })
      if (generation !== getSession().generation) return
      setTarget(null)
      setNotice('Роль пользователя изменена.')
      await qc.invalidateQueries({ queryKey: ['admin-users', user?.id] })
    } catch {
      if (generation === getSession().generation) void qc.invalidateQueries({ queryKey: ['admin-users', user?.id] })
    }
  }

  return <section className="page-stack">
    <div>
      <Typography.Title level={2}>Управление пользователями</Typography.Title>
      <Typography.Paragraph type="secondary">Просмотр учетных записей и изменение ролей. Собственную роль изменить нельзя.</Typography.Paragraph>
      <Link to="/admin">Вернуться к администрированию каталога</Link>
    </div>
    {notice && <Alert type="success" showIcon title={notice} closable onClose={() => setNotice('')} />}
    <Card title="Пользователи">
      <Space orientation="vertical" size="middle" style={{ width: '100%' }}>
        <Input.Search allowClear placeholder="Поиск по имени или почте" aria-label="Поиск пользователей" maxLength={255}
          onSearch={value => { setQ(value.trim()); setPage(1) }} />
        {users.isError ? <Alert type="error" title={adminUsersError(users.error)} showIcon action={<Button onClick={() => void users.refetch()}>Повторить</Button>} /> :
          <Table<User> rowKey="id" dataSource={users.data?.items ?? []} loading={users.isPending || users.isFetching}
            scroll={{ x: 700 }}
            pagination={{ current: page, pageSize: PAGE_SIZE, total: users.data?.total ?? 0, showSizeChanger: false, onChange: setPage }}
            columns={[
              { title: 'Имя', dataIndex: 'full_name' },
              { title: 'Электронная почта', dataIndex: 'email' },
              { title: 'Роль', dataIndex: 'role', render: (role: User['role']) => <Tag color={role === 'admin' ? 'blue' : 'default'}>{roleLabel(role)}</Tag> },
              { title: 'Статус', dataIndex: 'is_active', render: (active: boolean) => <Tag color={active ? 'green' : 'default'}>{active ? 'Активен' : 'Неактивен'}</Tag> },
              { title: 'Действия', key: 'action', render: (_, row) => <Button size="small" disabled={row.id === user?.id || change.isPending}
                onClick={() => { change.reset(); setNotice(''); setTarget(row) }}>Изменить роль</Button> },
            ]} />}
      </Space>
    </Card>
    {target && <Modal open title="Подтверждение изменения роли" okText="Подтвердить" cancelText="Отмена"
      confirmLoading={change.isPending} onOk={() => void confirm()} onCancel={() => { if (!change.isPending) setTarget(null) }}>
      <p>{target.full_name} ({target.email})</p>
      <p>{roleLabel(target.role)} → {roleLabel(otherRole(target.role))}</p>
      {change.isError && <Alert type="error" showIcon title={adminUsersError(change.error)} />}
    </Modal>}
  </section>
}

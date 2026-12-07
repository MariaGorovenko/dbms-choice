import { Card, Typography } from 'antd'

export function AdminPage() {
  return <section className="page-stack">
    <Typography.Title level={2}>Администрирование</Typography.Title>
    <Card title="Управление каталогом">
      <Typography.Paragraph>Раздел доступен только администратору.</Typography.Paragraph>
      <Typography.Text type="secondary">Управление СУБД, критериями и характеристиками будет подключено в задаче 7.</Typography.Text>
    </Card>
  </section>
}

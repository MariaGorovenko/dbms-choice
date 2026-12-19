import { Card, Descriptions, Typography } from 'antd'

export function AboutPage() {
  return <section className="page-stack">
    <div>
      <Typography.Title level={2}>Об авторе</Typography.Title>
      <Typography.Paragraph type="secondary">DBMS Choice — курсовой проект по дисциплине «Экология данных».</Typography.Paragraph>
    </div>
    <Card title="Сведения об авторе">
      <Descriptions column={1} bordered size="middle">
        <Descriptions.Item label="Автор">Горовенко Мария</Descriptions.Item>
        <Descriptions.Item label="Учебная группа">ИД23-2</Descriptions.Item>
        <Descriptions.Item label="Учебное заведение">Финансовый университет при Правительстве Российской Федерации</Descriptions.Item>
        <Descriptions.Item label="Контакты"><a href="mailto:236295@edu.fa.ru">236295@edu.fa.ru</a></Descriptions.Item>
        <Descriptions.Item label="Начало разработки">06.10.2026</Descriptions.Item>
        <Descriptions.Item label="Завершение разработки">18.10.2026</Descriptions.Item>
      </Descriptions>
    </Card>
    <Card title="О проекте">
      <Typography.Title level={4}>Система обоснованного выбора СУБД для информационной системы предприятия</Typography.Title>
      <Typography.Paragraph>Проект предназначен для сравнения СУБД по требованиям предприятия, формирования объяснимых рекомендаций и оценки экологичности хранения данных.</Typography.Paragraph>
      <Typography.Title level={5}>Опыт работы с технологиями</Typography.Title>
      <Typography.Paragraph>В ходе разработки использованы Python, FastAPI, SQLAlchemy и PostgreSQL для серверной логики и хранения данных; React, TypeScript и Ant Design для веб-интерфейса; GigaChat для анализа требований; Docker Compose, Git, Pytest, Vitest и Playwright для развертывания, разработки и проверки приложения.</Typography.Paragraph>
      <Typography.Link href="https://github.com/MariaGorovenko/dbms-choice" target="_blank" rel="noreferrer">Репозиторий проекта на GitHub</Typography.Link>
    </Card>
  </section>
}

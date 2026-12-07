import { Layout } from 'antd'
import { Activity, Database, House } from 'lucide-react'
import { NavLink, Outlet } from 'react-router-dom'

export function AppLayout() {
  return (
    <Layout className="app-layout">
      <aside className="sidebar">
        <NavLink to="/" className="brand"><Database size={26} /> DBMS Choice</NavLink>
        <nav aria-label="Основная навигация">
          <NavLink end to="/" className="nav-link"><House size={19} /> Главная</NavLink>
          <NavLink to="/status" className="nav-link"><Activity size={19} /> Состояние системы</NavLink>
        </nav>
      </aside>
      <Layout>
        <Layout.Header className="app-header">Система обоснованного выбора СУБД</Layout.Header>
        <Layout.Content className="app-content"><main className="content-inner"><Outlet /></main></Layout.Content>
      </Layout>
    </Layout>
  )
}

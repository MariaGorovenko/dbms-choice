import { Button, Layout } from 'antd'
import { Activity, Database, FilePlus2, FolderSearch, History, House, Info, LayoutDashboard, Archive, Leaf, LogIn, LogOut, ShieldCheck, UserRound, UserRoundPlus } from 'lucide-react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../features/auth/AuthProvider'

export function AppLayout() {
  const { user, status, signOut } = useAuth()
  const navigate = useNavigate()
  return (
    <Layout className="app-layout">
      <aside className="sidebar">
        <NavLink to="/" className="brand"><Database size={26} /> DBMS Choice</NavLink>
        <nav aria-label="Основная навигация">
          <NavLink end to="/" className="nav-link"><House size={19} /> Главная</NavLink>
          {user && <>
            <NavLink to="/dashboard" className="nav-link"><LayoutDashboard size={19} /> Личный кабинет</NavLink>
            <NavLink to="/selection/new" className="nav-link"><FilePlus2 size={19} /> Новый подбор</NavLink>
            <NavLink to="/history" className="nav-link"><History size={19} /> Мои подборы</NavLink>
            <NavLink to="/catalog" className="nav-link"><Database size={19} /> Каталог СУБД</NavLink>
            <NavLink to="/ecology" className="nav-link"><Leaf size={19} /> Экология данных</NavLink>
            <NavLink to="/inventory" className="nav-link"><FolderSearch size={19} /> Инвентаризация</NavLink>
            <NavLink to="/lifecycle" className="nav-link"><Archive size={19} /> Жизненный цикл</NavLink>
            <NavLink to="/profile" className="nav-link"><UserRound size={19} /> Мой профиль</NavLink>
            {user.role === 'admin' && <NavLink to="/admin" className="nav-link"><ShieldCheck size={19} /> Администрирование</NavLink>}
          </>}
          <NavLink to="/status" className="nav-link"><Activity size={19} /> Состояние системы</NavLink>
          <NavLink to="/about" className="nav-link"><Info size={19} /> Об авторе</NavLink>
          {status === 'guest' && <>
            <NavLink to="/login" className="nav-link"><LogIn size={19} /> Войти</NavLink>
            <NavLink to="/register" className="nav-link"><UserRoundPlus size={19} /> Регистрация</NavLink>
          </>}
        </nav>
      </aside>
      <Layout className="main-layout">
        <Layout.Header className="app-header">
          <span>Система обоснованного выбора СУБД</span>
          {user ? <div className="header-account">
            <NavLink className="account-link" to="/profile"><UserRound size={18} /><span>{user.full_name}</span></NavLink>
            <Button aria-label="Выйти" icon={<LogOut size={16} />} onClick={() => { signOut(); navigate('/', { replace: true }) }}>Выйти</Button>
          </div> : status === 'guest' ? <Button type="primary" onClick={() => navigate('/login')}>Войти</Button> : null}
        </Layout.Header>
        <Layout.Content className="app-content"><main className="content-inner"><Outlet /></main></Layout.Content>
      </Layout>
    </Layout>
  )
}

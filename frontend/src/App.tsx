import { ConfigProvider, Result, Button } from 'antd'
import ruRU from 'antd/locale/ru_RU'
import { Route, Routes, useNavigate } from 'react-router-dom'
import { AppLayout } from './layouts/AppLayout'
import { HomePage } from './pages/HomePage'
import { StatusPage } from './pages/StatusPage'
import { appTheme } from './styles/theme'

export default function App() {
  const navigate = useNavigate()
  return (
    <ConfigProvider locale={ruRU} theme={appTheme}>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<HomePage />} />
          <Route path="status" element={<StatusPage />} />
          <Route path="*" element={<Result status="404" title="404" subTitle="Страница не найдена"
            extra={<Button type="primary" onClick={() => navigate('/')}>На главную</Button>} />} />
        </Route>
      </Routes>
    </ConfigProvider>
  )
}

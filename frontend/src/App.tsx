import { ConfigProvider, Result, Button } from 'antd'
import ruRU from 'antd/locale/ru_RU'
import { Route, Routes, useNavigate } from 'react-router-dom'
import { AppLayout } from './layouts/AppLayout'
import { HomePage } from './pages/HomePage'
import { MetadataPage } from './pages/MetadataPage'
import { BackupPage } from './pages/BackupPage'
import { AuditPage } from './pages/AuditPage'
import { InventoryPage } from './pages/InventoryPage'
import { EcologyPage } from './pages/EcologyPage'
import { LifecyclePage } from './pages/LifecyclePage'
import { AboutPage } from './pages/AboutPage'
import { StatusPage } from './pages/StatusPage'
import { LoginPage } from './pages/LoginPage'
import { RegisterPage } from './pages/RegisterPage'
import { HistoryPage } from './pages/HistoryPage'
import { HistoryReportPage } from './pages/HistoryReportPage'
import { DashboardPage } from './pages/DashboardPage'
import { ProfilePage } from './pages/ProfilePage'
import { NewSelectionPage } from './pages/NewSelectionPage'
import { SelectionWizardPage } from './pages/SelectionWizardPage'
import { SelectionReportPage } from './pages/SelectionReportPage'
import { CatalogPage } from './pages/CatalogPage'
import { CatalogDetailPage } from './pages/CatalogDetailPage'
import { AdminUsersPage } from './pages/AdminUsersPage'
import { AdminPage } from './pages/AdminPage'
import { AuthProvider } from './features/auth/AuthProvider'
import { GuestOnly, RequireAdmin, RequireAuth } from './features/auth/guards'
import { appTheme } from './styles/theme'

export default function App() {
  const navigate = useNavigate()
  return (
    <ConfigProvider locale={ruRU} theme={appTheme}>
      <AuthProvider>
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={<HomePage />} />
            <Route path="status" element={<StatusPage />} />
            <Route path="about" element={<AboutPage />} />
            <Route element={<GuestOnly />}>
              <Route path="login" element={<LoginPage />} />
              <Route path="register" element={<RegisterPage />} />
            </Route>
            <Route element={<RequireAuth />}>
              <Route path="dashboard" element={<DashboardPage />} />
              <Route path="history" element={<HistoryPage />} />
              <Route path="history/:evaluationId" element={<HistoryReportPage />} />
              <Route path="selection/new" element={<NewSelectionPage />} />
              <Route path="selection/:id" element={<SelectionWizardPage />} />
              <Route path="selection/:id/report" element={<SelectionReportPage />} />
              <Route path="catalog" element={<CatalogPage />} />
              <Route path="ecology" element={<EcologyPage />} />
              <Route path="inventory" element={<InventoryPage />} />
              <Route path="metadata" element={<MetadataPage />} />
              <Route path="lifecycle" element={<LifecyclePage />} />
              <Route path="catalog/:id" element={<CatalogDetailPage />} />
              <Route path="profile" element={<ProfilePage />} />
              <Route element={<RequireAdmin />}>
                <Route path="admin" element={<AdminPage />} />
                <Route path="admin/dbms" element={<AdminPage />} />
                <Route path="admin/criteria" element={<AdminPage />} />
                <Route path="admin/values" element={<AdminPage />} />
                <Route path="admin/users" element={<AdminUsersPage />} />
                <Route path="admin/audit" element={<AuditPage />} />
                <Route path="admin/backups" element={<BackupPage />} />
              </Route>
            </Route>
            <Route path="*" element={<Result status="404" title="404" subTitle="Страница не найдена"
              extra={<Button type="primary" onClick={() => navigate('/')}>На главную</Button>} />} />
          </Route>
        </Routes>
      </AuthProvider>
    </ConfigProvider>
  )
}

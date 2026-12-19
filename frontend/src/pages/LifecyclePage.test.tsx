import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ConfigProvider } from 'antd'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LifecyclePage } from './LifecyclePage'
import { inventoryApi } from '../api/inventory'
import { retentionApi, type RetentionView } from '../api/retention'
import { useAuth } from '../features/auth/AuthProvider'

vi.mock('../api/inventory', () => ({ inventoryApi: { sources: vi.fn() }, inventoryError: () => 'Ошибка' }))
vi.mock('../api/retention', () => ({ retentionApi: { view: vi.fn(), save: vi.fn(), apply: vi.fn(), confirm: vi.fn(), delete: vi.fn() } }))
vi.mock('../features/auth/AuthProvider', () => ({ useAuth: vi.fn() }))
afterEach(() => { cleanup(); vi.resetAllMocks(); vi.restoreAllMocks(); vi.unstubAllGlobals() })
const timeout = { timeout: 10000 }
const policy = { id: 'p', name: 'Старые выгрузки', asset_type: 'export' as const, retention_days: 365, action: 'DELETE' as const, is_active: true, requires_confirmation: true }
const candidate = { asset_id: 'a', path: 'old_export.json', size_bytes: 40, modified_at: '2024-01-01T00:00:00Z', expires_at: '2025-01-01T00:00:00Z', content_hash: 'a'.repeat(64), policy, actionable: true }
const view: RetentionView = { ready: true, demo: true, editable: true, policies: [policy], candidates: [candidate], candidate_bytes: 40, archived_bytes: 0, deleted_bytes: 0, assets: [], activity: [] }

function setup(role: 'admin' | 'analyst') {
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  const getStyle = window.getComputedStyle.bind(window)
  vi.spyOn(window, 'getComputedStyle').mockImplementation(element => getStyle(element))
  vi.stubGlobal('matchMedia', vi.fn((media: string) => ({ matches: false, media, addListener: vi.fn(), removeListener: vi.fn(), addEventListener: vi.fn(), removeEventListener: vi.fn() })))
  vi.mocked(useAuth).mockReturnValue({ status: 'authenticated', user: { id: 'u', full_name: 'Test', email: 'u@example.com', role, is_active: true }, signIn: vi.fn(), signOut: vi.fn(), retry: vi.fn() })
  vi.mocked(inventoryApi.sources).mockResolvedValue([{ id: 's', name: 'Демо', source_type: 'filesystem', demo: true, is_active: true, inventory_directory: 'inventory-data/s', last_scanned_at: null }])
  vi.mocked(retentionApi.view).mockResolvedValue(view)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<ConfigProvider theme={{ token: { motion: false } }}><QueryClientProvider client={client}><LifecyclePage /></QueryClientProvider></ConfigProvider>)
}

describe('lifecycle page', () => {
  it('requires two explicit steps before requesting physical deletion', async () => {
    setup('admin')
    vi.mocked(retentionApi.confirm).mockResolvedValue({ confirmation_id: 'token', expires_in_seconds: 600 })
    vi.mocked(retentionApi.delete).mockImplementation(async () => {
      vi.mocked(retentionApi.view).mockResolvedValue({ ...view, candidates: [], candidate_bytes: 0, deleted_bytes: 40 })
      return { status: 'DELETED', deleted_bytes: 40 }
    })
    fireEvent.click(await screen.findByRole('button', { name: 'Подтвердить удаление' }, timeout))
    fireEvent.click(await screen.findByRole('button', { name: /^Подтвердить$/ }, timeout))
    await waitFor(() => expect(retentionApi.confirm).toHaveBeenCalledWith('s', candidate), timeout)
    expect(retentionApi.delete).not.toHaveBeenCalled()
    const execute = await screen.findByRole('button', { name: 'Фактически удалить' }, timeout)
    await waitFor(() => expect(execute).toBeEnabled(), timeout)
    fireEvent.click(execute)
    fireEvent.click(await screen.findByRole('button', { name: 'Удалить файл' }, timeout))
    await waitFor(() => expect(retentionApi.delete).toHaveBeenCalledWith('s', 'a', 'token'), timeout)
    expect(await screen.findByText('Файл удален. Логический объем: 40 Б.', {}, timeout)).toBeInTheDocument()
  }, 45000)
  it('shows an analyst policies and candidates without mutation controls', async () => {
    setup('analyst')
    expect(await screen.findByText('old_export.json', {}, timeout)).toBeInTheDocument()
    expect(screen.getByText('Старые выгрузки')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Создать политику' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Подтвердить удаление' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Применить архивирование' })).not.toBeInTheDocument()
  }, 45000)
})

import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ConfigProvider } from 'antd'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { EcologyPage } from './EcologyPage'
import { ecologyApi, type Assessment, type HistoryItem, type Overview } from '../api/ecology'
import { inventoryApi } from '../api/inventory'
import { useAuth } from '../features/auth/AuthProvider'

vi.mock('../api/ecology', () => ({ ecologyApi: { overview: vi.fn(), history: vi.fn(), detail: vi.fn(), assess: vi.fn() }, ecologyError: () => 'Ошибка оценки' }))
vi.mock('../api/inventory', () => ({ inventoryApi: { assets: vi.fn(), scan: vi.fn() }, inventoryError: () => 'Ошибка инвентаризации' }))
vi.mock('../features/auth/AuthProvider', () => ({ useAuth: vi.fn() }))
afterEach(() => { cleanup(); vi.resetAllMocks(); vi.restoreAllMocks(); vi.unstubAllGlobals() })
const timeout = { timeout: 10000 }
const overview: Overview = { sources: [{ id: 's', name: 'Demo', source_type: 'filesystem', is_active: true, demo: true, inventory_directory: 'inventory-data/s', last_scanned_at: '2026-12-19T00:00:00Z' }],
  sources_found: 1, active_sources: 1, assets_found: 2, total_size_bytes: 200,
  categories: [{ category: 'export', assets_found: 2, size_bytes: 200 }], registry_statuses: [], users: null }
const history: HistoryItem = { id: 'a', scan_id: 'm', created_at: '2026-12-19T00:00:00Z', assets_found: 2, total_size_bytes: 200,
  duplicate_size_bytes: 100, stale_size_bytes: 100, potential_optimization_bytes: 100, ecology_score: .5, quality_score: 1, stale_days: 365 }
const detail: Assessment = { ...history, source_id: 's', estimated_cost: null, estimated_energy_kwh: null, categories: overview.categories,
  effect: { remaining_bytes: 100, potential_monthly_savings: null, potential_annual_energy_savings_kwh: null },
  calculation_details: { methodology: { version: 'metadata-v1', stale_days: 365, gb_definition: 1e9 }, potential_optimization_bytes: 100, unknown_age_assets: 0,
    monthly_cost_per_gb: null, annual_kwh_per_gb: null }, recommendations: [{ type: 'REVIEW_DUPLICATE', description: 'Проверить demo.csv', asset_id: 'file', estimated_savings_bytes: 100 }] }

function setup(data = overview) {
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  const getStyle = window.getComputedStyle.bind(window)
  vi.spyOn(window, 'getComputedStyle').mockImplementation(element => getStyle(element))
  vi.stubGlobal('matchMedia', vi.fn((media: string) => ({ matches: false, media, addListener: vi.fn(), removeListener: vi.fn(), addEventListener: vi.fn(), removeEventListener: vi.fn() })))
  vi.mocked(useAuth).mockReturnValue({ status: 'authenticated', user: { id: 'u', full_name: 'Analyst', email: 'u@example.com', role: 'analyst', is_active: true }, signIn: vi.fn(), signOut: vi.fn(), retry: vi.fn() })
  vi.mocked(ecologyApi.overview).mockResolvedValue(data)
  vi.mocked(ecologyApi.history).mockResolvedValue([])
  vi.mocked(inventoryApi.assets).mockResolvedValue([])
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<MemoryRouter><ConfigProvider theme={{ token: { motion: false } }}><QueryClientProvider client={client}><EcologyPage /></QueryClientProvider></ConfigProvider></MemoryRouter>)
}
describe('ecology dashboard', () => {
  it('calculates through the API and renders saved values without inventing coefficients', async () => {
    setup()
    vi.mocked(ecologyApi.detail).mockResolvedValue(detail)
    vi.mocked(ecologyApi.assess).mockImplementation(async () => {
      vi.mocked(ecologyApi.history).mockResolvedValue([history])
      return { assessment_id: 'a' }
    })
    const button = await screen.findByRole('button', { name: 'Выполнить экологическую оценку' }, timeout)
    fireEvent.click(button)
    await waitFor(() => expect(ecologyApi.assess).toHaveBeenCalledWith('s', { stale_days: 365, monthly_cost_per_gb: null, annual_kwh_per_gb: null, volume_budget_gb: 1 }), timeout)
    expect(await screen.findByText('Экологическая оценка — сохраненный снимок', {}, timeout)).toBeInTheDocument()
    expect(screen.getByText('Проверить demo.csv')).toBeInTheDocument()
    expect(screen.getByText('Кандидаты без двойного учета')).toBeInTheDocument()
    expect(screen.getAllByText('Нет данных').length).toBeGreaterThanOrEqual(4)
    expect(screen.queryByText('Пользователи системы')).not.toBeInTheDocument()
    expect(ecologyApi.detail).toHaveBeenCalledWith('a', expect.anything())
  }, 45000)
  it('shows a real empty state without making an assessment or fake history', async () => {
    setup({ ...overview, sources: [], sources_found: 0, active_sources: 0, assets_found: 0, total_size_bytes: 0, categories: [] })
    expect(await screen.findByText('Нет зарегистрированных источников', {}, timeout)).toBeInTheDocument()
    expect(screen.queryByText('Экологическая оценка — сохраненный снимок')).not.toBeInTheDocument()
    expect(ecologyApi.history).not.toHaveBeenCalled()
    expect(ecologyApi.assess).not.toHaveBeenCalled()
  }, 45000)
})

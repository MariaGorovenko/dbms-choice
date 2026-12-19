import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ConfigProvider } from 'antd'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { InventoryPage } from './InventoryPage'
import { inventoryApi, type InventorySource, type ScanDetail } from '../api/inventory'
import { useAuth } from '../features/auth/AuthProvider'

vi.mock('../api/inventory', () => ({ inventoryApi: { sources: vi.fn(), create: vi.fn(), scan: vi.fn(), scans: vi.fn(), assets: vi.fn(), detail: vi.fn() }, inventoryError: () => 'Ошибка' }))
vi.mock('../features/auth/AuthProvider', () => ({ useAuth: vi.fn() }))
afterEach(() => { cleanup(); vi.resetAllMocks(); vi.restoreAllMocks(); vi.unstubAllGlobals() })
const timeout = { timeout: 10000 }

describe('inventory page', () => {
  it('registers a source, requests a scan and shows actual returned results', async () => {
    vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
    const getStyle = window.getComputedStyle.bind(window)
    vi.spyOn(window, 'getComputedStyle').mockImplementation(element => getStyle(element))
    vi.stubGlobal('matchMedia', vi.fn((media: string) => ({ matches: false, media, addListener: vi.fn(), removeListener: vi.fn(), addEventListener: vi.fn(), removeEventListener: vi.fn() })))
    vi.mocked(useAuth).mockReturnValue({ status: 'authenticated', user: { id: 'u', full_name: 'Аналитик', email: 'u@example.com', role: 'analyst', is_active: true }, signIn: vi.fn(), signOut: vi.fn(), retry: vi.fn() })
    const source: InventorySource = { id: 's', name: 'Test', source_type: 'filesystem', is_active: true, demo: true, inventory_directory: 'inventory-data/s', last_scanned_at: null }
    const result: ScanDetail = { id: 'scan', source_id: 's', status: 'completed', scan_type: 'FILESYSTEM', assets_found: 1, total_size_bytes: 1234, started_at: '2026-12-19T12:00:00Z', completed_at: '2026-12-19T12:00:01Z', details: {
      summary: { total_size_bytes: 1234, duplicate_size_bytes: 0, stale_size_bytes: 0, older_version_bytes: 0, combined_candidate_bytes: 0, potential_optimization_bytes: 0, quality_score: 1, ecology_score: 1, unknown_age_assets: 0, candidate_reasons: {}, version_groups: [], methodology: { stale_days: 365 } },
      snapshot: [], issues: [],
    } }
    let registered = false, scanned = false
    vi.mocked(inventoryApi.sources).mockImplementation(async () => registered ? [source] : [])
    vi.mocked(inventoryApi.create).mockImplementation(async () => { registered = true; return source })
    vi.mocked(inventoryApi.scans).mockImplementation(async () => scanned ? [result] : [])
    vi.mocked(inventoryApi.scan).mockImplementation(async () => { scanned = true; return result })
    vi.mocked(inventoryApi.detail).mockResolvedValue(result)
    vi.mocked(inventoryApi.assets).mockResolvedValue([])
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<ConfigProvider theme={{ token: { motion: false } }}><QueryClientProvider client={client}><MemoryRouter><InventoryPage /></MemoryRouter></QueryClientProvider></ConfigProvider>)
    fireEvent.change(screen.getByRole('textbox', { name: 'Название источника' }), { target: { value: 'Test' } })
    fireEvent.click(screen.getByRole('button', { name: 'Зарегистрировать источник' }))
    await waitFor(() => expect(inventoryApi.create).toHaveBeenCalledWith('Test', true), timeout)
    const run = await screen.findByRole('button', { name: 'Сканировать источник' }, timeout)
    await waitFor(() => expect(run).toBeEnabled(), timeout)
    fireEvent.click(run)
    await waitFor(() => expect(inventoryApi.scan).toHaveBeenCalledWith('s', 365), timeout)
    expect(await screen.findByText('Кандидаты без двойного учета', {}, timeout)).toBeInTheDocument()
    expect(screen.getAllByText('1,23 КБ').length).toBeGreaterThanOrEqual(2)
  }, 45000)
})

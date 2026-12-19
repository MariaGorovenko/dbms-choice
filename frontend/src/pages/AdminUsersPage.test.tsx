import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AdminUsersPage } from './AdminUsersPage'
import { adminUsersApi } from '../api/adminUsers'
import { useAuth } from '../features/auth/AuthProvider'
import type { User } from '../api/auth'

vi.mock('../api/adminUsers', () => ({ adminUsersApi: { list: vi.fn(), changeRole: vi.fn() }, adminUsersError: () => 'Ошибка' }))
vi.mock('../features/auth/AuthProvider', () => ({ useAuth: vi.fn() }))
afterEach(() => { cleanup(); vi.resetAllMocks(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

// Ant Design rendering and modal transitions take longer on constrained Docker hosts.
const asyncTimeout = { timeout: 5000 }

describe('administrative user interface', () => {
  it('confirms a role change, disables self-changes and reloads the list', async () => {
    vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
    const getStyle = window.getComputedStyle.bind(window)
    vi.spyOn(window, 'getComputedStyle').mockImplementation(element => getStyle(element))
    vi.stubGlobal('matchMedia', vi.fn((media: string) => ({ matches: false, media, addListener: vi.fn(), removeListener: vi.fn(), addEventListener: vi.fn(), removeEventListener: vi.fn() })))
    const admin: User = { id: 'admin', email: 'admin@example.com', full_name: 'Админ', role: 'admin', is_active: true }
    const analyst: User = { id: 'analyst', email: 'analyst@example.com', full_name: 'Аналитик Тест', role: 'analyst', is_active: true }
    vi.mocked(useAuth).mockReturnValue({ status: 'authenticated', user: admin, signIn: vi.fn(), signOut: vi.fn(), retry: vi.fn() })
    vi.mocked(adminUsersApi.list).mockResolvedValue({ items: [admin, analyst], total: 2 })
    vi.mocked(adminUsersApi.changeRole).mockResolvedValue({ ...analyst, role: 'admin' })
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<QueryClientProvider client={client}><MemoryRouter><AdminUsersPage /></MemoryRouter></QueryClientProvider>)
    await screen.findByText('Аналитик Тест', {}, asyncTimeout)
    const buttons = screen.getAllByRole('button', { name: 'Изменить роль' })
    expect(buttons[0]).toBeDisabled()
    fireEvent.click(buttons[1])
    expect(await screen.findByText('Аналитик → Администратор', {}, asyncTimeout)).toBeInTheDocument()
    expect(adminUsersApi.changeRole).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Подтвердить' }))
    await waitFor(() => expect(adminUsersApi.changeRole).toHaveBeenCalledWith('analyst', 'admin'), asyncTimeout)
    expect(await screen.findByText('Роль пользователя изменена.', {}, asyncTimeout)).toBeInTheDocument()
    await waitFor(() => expect(adminUsersApi.list).toHaveBeenCalledTimes(2), asyncTimeout)
  }, 20000)
})

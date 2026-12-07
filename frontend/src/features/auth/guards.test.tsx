import '@testing-library/jest-dom/vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { RequireAdmin, RequireAuth, returnPath } from './guards'
import { useAuth } from './AuthProvider'

vi.mock('./AuthProvider', () => ({ useAuth: vi.fn() }))
const user = { id: '1', email: 'user@example.com', full_name: 'Анна', role: 'analyst' as const, is_active: true }
function session(status: 'guest' | 'authenticated', role: 'analyst' | 'admin' = 'analyst') {
  vi.mocked(useAuth).mockReturnValue({ status, user: status === 'guest' ? null : { ...user, role },
    signIn: vi.fn(), signOut: vi.fn(), retry: vi.fn() })
}
function LoginStub() {
  const location = useLocation()
  return <div>Вход: {location.state?.from}</div>
}
function renderRoute(path: string) {
  return render(<MemoryRouter initialEntries={[path]}><Routes>
    <Route path="/login" element={<LoginStub />} />
    <Route element={<RequireAuth />}>
      <Route path="/profile" element={<div>Закрытый профиль</div>} />
      <Route element={<RequireAdmin />}><Route path="/admin" element={<div>Закрытая админка</div>} /></Route>
    </Route>
  </Routes></MemoryRouter>)
}
afterEach(() => { cleanup(); vi.resetAllMocks() })

describe('route guards', () => {
  it('redirects a guest and retains the original route', async () => {
    session('guest'); renderRoute('/profile?x=1')
    expect(await screen.findByText('Вход: /profile?x=1')).toBeInTheDocument()
    expect(screen.queryByText('Закрытый профиль')).not.toBeInTheDocument()
  })
  it('allows the authenticated analyst to view the profile', () => {
    session('authenticated'); renderRoute('/profile')
    expect(screen.getByText('Закрытый профиль')).toBeInTheDocument()
  })
  it('does not allow an analyst to view admin content', () => {
    session('authenticated'); renderRoute('/admin')
    expect(screen.getByText('У вас нет прав администратора')).toBeInTheDocument()
    expect(screen.queryByText('Закрытая админка')).not.toBeInTheDocument()
  })
  it('allows an administrator to view admin content', () => {
    session('authenticated', 'admin'); renderRoute('/admin')
    expect(screen.getByText('Закрытая админка')).toBeInTheDocument()
  })
  it('rejects external or authentication return URLs', () => {
    for (const path of ['https://example.com', '//example.com', '/\\example.com', '/login', '/register?x=1', undefined]) {
      expect(returnPath(path)).toBe('/dashboard')
    }
    expect(returnPath('/profile?x=1')).toBe('/profile?x=1')
  })
})

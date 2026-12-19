import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppLayout } from '../layouts/AppLayout'
import { useAuth } from '../features/auth/AuthProvider'
import { AboutPage } from './AboutPage'

vi.mock('../features/auth/AuthProvider', () => ({ useAuth: vi.fn() }))
afterEach(() => { cleanup(); vi.resetAllMocks(); vi.unstubAllGlobals() })

describe('About page', () => {
  it('is accessible through the main menu and shows the supplied author details', async () => {
    vi.stubGlobal('matchMedia', vi.fn((media: string) => ({ matches: false, media, addListener: vi.fn(), removeListener: vi.fn(), addEventListener: vi.fn(), removeEventListener: vi.fn() })))
    vi.mocked(useAuth).mockReturnValue({ status: 'guest', user: null, signIn: vi.fn(), signOut: vi.fn(), retry: vi.fn() })
    render(<MemoryRouter><Routes><Route element={<AppLayout />}><Route index element={<div>Главная страница</div>} /><Route path="about" element={<AboutPage />} /></Route></Routes></MemoryRouter>)
    fireEvent.click(screen.getByRole('link', { name: 'Об авторе' }))
    expect(await screen.findByRole('heading', { name: 'Об авторе' })).toBeInTheDocument()
    expect(screen.getByText('Горовенко Мария')).toBeInTheDocument()
    expect(screen.getByText('ИД23-2')).toBeInTheDocument()
    expect(screen.getByText('06.10.2026')).toBeInTheDocument()
    expect(screen.getByText('18.10.2026')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '236295@edu.fa.ru' })).toHaveAttribute('href', 'mailto:236295@edu.fa.ru')
    expect(screen.getByRole('link', { name: /Репозиторий проекта/ })).toHaveAttribute('href', 'https://github.com/MariaGorovenko/dbms-choice')
  })
})

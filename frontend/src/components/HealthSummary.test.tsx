import '@testing-library/jest-dom/vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { HealthSummary } from './HealthSummary'

afterEach(cleanup)

describe('HealthSummary', () => {
  it('shows the status of all three services', () => {
    render(<HealthSummary health={{ status: 'ok', database: 'ok', redis: 'ok' }} />)
    expect(screen.getByText('FastAPI')).toBeInTheDocument()
    expect(screen.getByText('PostgreSQL')).toBeInTheDocument()
    expect(screen.getByText('Redis')).toBeInTheDocument()
    expect(screen.getAllByText('Доступен')).toHaveLength(3)
  })

  it('shows a database error without hiding the other services', () => {
    render(<HealthSummary health={{ status: 'error', database: 'error', redis: 'ok' }} />)
    expect(screen.getByText('Ошибка')).toBeInTheDocument()
    expect(screen.getAllByText('Доступен')).toHaveLength(2)
  })
})

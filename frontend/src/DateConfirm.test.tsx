import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { Api, Ride } from './api'
import { DateConfirm, formulaDateRides, suggestedDay } from './DateConfirm'

const formulaIssues = [
  { code: 'source_cached_unverified', field: 'service_date', message: 'caché' },
  { code: 'source_volatile_formula', field: 'service_date', message: 'HOY()' },
]
const ride = (id: string, issues = formulaIssues, day = '2026-10-05', status = 'pending_review') =>
  ({ id, service_date: day, validation_status: status, issues }) as unknown as Ride
const valid = (id: string) => ride(id, [], '2026-10-04', 'valid')

afterEach(cleanup)

test('only rides held back by a computed date qualify', () => {
  const other = ride('b', [{ code: 'required', field: 'address', message: 'falta' }])
  expect(formulaDateRides([ride('a'), other]).map(r => r.id)).toEqual(['a'])
})

test('suggests the day the other roster agrees on', () => {
  expect(suggestedDay([ride('a'), valid('g1'), valid('g2')], [ride('a')])).toBe('2026-10-04')
  expect(suggestedDay([ride('a')], [ride('a')])).toBe('2026-10-05')
})

test('assigns the chosen day to every computed-date ride in one step', async () => {
  const json = vi.fn(async (path: string) => ({ id: path.split('/').pop() }))
  const saved = vi.fn()
  const day = vi.fn()
  render(<DateConfirm api={{ json } as unknown as Api} rides={[ride('a'), ride('b'), valid('g')]} onSaved={saved} onDay={day} />)
  expect(screen.getByLabelText('Día de la nómina')).toHaveProperty('value', '2026-10-04')
  fireEvent.click(screen.getByRole('button', { name: /Asignar día/ }))
  await waitFor(() => expect(day).toHaveBeenCalledWith('2026-10-04'))
  expect(saved).toHaveBeenCalledTimes(2)
  expect(json).toHaveBeenCalledWith('/v2/requests/a', 'PATCH', expect.objectContaining({ changes: { service_date: '2026-10-04' } }))
})

test('confirms the computed day when it is the right one', async () => {
  const json = vi.fn(async () => ({}))
  render(<DateConfirm api={{ json } as unknown as Api} rides={[ride('a')]} onSaved={vi.fn()} onDay={vi.fn()} />)
  fireEvent.click(screen.getByRole('button', { name: /Asignar día/ }))
  await waitFor(() => expect(json).toHaveBeenCalledWith('/v2/requests/a', 'PATCH', expect.objectContaining({ confirm_fields: ['service_date'] })))
})

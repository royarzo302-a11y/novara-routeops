import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { Driver, Plan, Ride, Van } from './api'
import { availableGroups, groupRows, GroupsTable } from './Groups'

const ride = (id: string, name: string, commune: string, work_time: string) => ({ id, name, commune, work_time }) as Ride
const stop = (request_id: string, sequence: number) => ({ request_id, sequence, pickup_at: '2026-08-08T04:30', onboard_seconds: 600 })
const trip = (vehicle_id: string, trip_number: number, dispatch_at: string, stops: ReturnType<typeof stop>[]) => ({
  vehicle_id, driver_id: 'd' + vehicle_id, customer_id: 'gran_america', terminal_id: 't', trip_number,
  dispatch_at, arrival_at: dispatch_at.replace('T04', 'T05'), duration_seconds: 1800, stops, empty_travel_seconds: 0, route_meters: 0,
})
const plan = { service_date: '2026-08-08', status: 'complete', simulation: true, matrix_mode: null, matrix_id: null, unassigned: [],
  trips: [trip('v2', 1, '2026-08-08T04:10', [stop('b', 1)]), trip('v1', 1, '2026-08-08T04:00', [stop('a', 1), stop('c', 2)])] } as Plan
const rides = [ride('a', 'Pasajero A', 'Renca', '05:00:00'), ride('b', 'Pasajero B', 'Maipú', '05:30:00'), ride('c', 'Pasajero C', 'Renca', '05:00:00')]
const vans = [{ id: 'v1', identifier: 'Van 1', capacity: 12 }, { id: 'v2', identifier: 'Van 2', capacity: 10 }] as Van[]

describe('groupRows', () => {
  it('numbers groups by departure time and lists their passengers', () => {
    const rows = groupRows(plan, rides, vans, () => 'El Sauce')
    expect(rows.map(r => [r.number, r.van])).toEqual([[1, 'Van 1'], [2, 'Van 2']])
    expect(rows[0].passengers.map(p => p.name)).toEqual(['Pasajero A', 'Pasajero C'])
    expect(rows[0].entry).toBe('05:00')
    expect(rows[1].capacity).toBe(10)
    expect(rows[0].color).not.toBe(rows[1].color)
  })
})

describe('availableGroups', () => {
  it('counts trips allowed by available drivers', () => {
    const drivers = [{ available: true, max_trips: 3 }, { available: true, max_trips: 2 }, { available: false, max_trips: 3 }] as Driver[]
    expect(availableGroups(drivers)).toBe(5)
  })
})

describe('GroupsTable', () => {
  it('shows used versus available groups', () => {
    render(<GroupsTable rows={groupRows(plan, rides, vans, () => 'El Sauce')} available={6} />)
    expect(screen.getByRole('heading', { name: 'Grupos · 2 usados de 6 disponibles' })).toBeTruthy()
    const first = screen.getByRole('article', { name: 'Grupo 1' })
    expect(within(first).getAllByRole('listitem').map(item => item.textContent)).toEqual(['PAPasajero A (Renca)', 'PCPasajero C (Renca)'])
    expect(within(first).getByText('Van 1 · viaje 1')).toBeTruthy()
  })
})

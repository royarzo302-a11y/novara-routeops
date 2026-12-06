import type { CSSProperties } from 'react'
import { ArrowRight } from 'lucide-react'
import { clock, type Driver, type Plan, type Ride, type Trip, type Van } from './api'

export const VAN_COLORS = ['#5b5bf6', '#10b981', '#f97316']
const DEFAULT_CAPACITY = 12

export type GroupRow = {
  key: string; number: number; van: string; trip: number; customer: string; color: string
  dispatch: string; arrival: string; entry: string; passengers: { id: string; name: string; commune: string }[]; capacity: number
}

const byDispatch = (a: Trip, b: Trip) => a.dispatch_at.localeCompare(b.dispatch_at) || a.vehicle_id.localeCompare(b.vehicle_id)

/** Numbers trips as groups in departure order, which is how operators read the day. */
export function groupRows(plan: Plan, rides: Ride[], vans: Van[], customerName: (id: string) => string): GroupRow[] {
  // Same colour order as the map, which assigns colours by first appearance in the plan.
  const tripVans = [...new Set(plan.trips.map(trip => trip.vehicle_id))]
  return [...plan.trips].sort(byDispatch).map((trip, index) => {
    const van = vans.find(item => item.id === trip.vehicle_id)
    const passengers = trip.stops.map(stop => {
      const ride = rides.find(item => item.id === stop.request_id)
      return { id: stop.request_id, name: ride?.name || stop.request_id.slice(0, 8), commune: ride?.commune || '—' }
    })
    const entries = [...new Set(trip.stops.map(stop => rides.find(r => r.id === stop.request_id)?.work_time?.slice(0, 5)).filter(Boolean))]
    return {
      key: trip.vehicle_id + ':' + trip.trip_number, number: index + 1, van: van?.identifier || trip.vehicle_id.slice(0, 8),
      trip: trip.trip_number, customer: customerName(trip.customer_id), dispatch: clock(trip.dispatch_at), arrival: clock(trip.arrival_at),
      entry: entries.join(' / ') || '—', passengers, capacity: van?.capacity ?? DEFAULT_CAPACITY,
      color: VAN_COLORS[tripVans.indexOf(trip.vehicle_id) % VAN_COLORS.length],
    }
  })
}

/** Group slots the fleet can offer: each available driver times their allowed trips. */
export function availableGroups(drivers: Driver[]): number {
  return drivers.filter(driver => driver.available).reduce((total, driver) => total + driver.max_trips, 0)
}

function initials(name: string): string {
  const words = name.split(/\s+/).filter(word => /\p{L}/u.test(word))
  return [words[0], words.length > 1 ? words[words.length - 1] : undefined].filter(Boolean).map(word => word![0].toUpperCase()).join('')
}

function GroupCard({ row, index }: { row: GroupRow; index: number }) {
  const fill = Math.min(100, Math.round(row.passengers.length / row.capacity * 100))
  const style = { '--van': row.color, animationDelay: Math.min(index, 8) * 40 + 'ms' } as CSSProperties
  return <article className="group-card" style={style} aria-label={'Grupo ' + row.number}>
    <div className="group-top">
      <span className="group-number">Grupo<strong>{row.number}</strong></span>
      <span className="van-chip">{row.van} · viaje {row.trip}</span>
    </div>
    <div className="group-times">
      <div><small>Sale</small><strong>{row.dispatch}</strong></div><ArrowRight size={16} className="arrow" />
      <div><small>Llega</small><strong>{row.arrival}</strong></div>
    </div>
    <div className="group-meta"><span className="badge">{row.customer}</span><span className="badge">Ingreso {row.entry}</span>
      <span className="badge">{row.passengers.length}/{row.capacity} asientos</span></div>
    <div className="capacity" aria-hidden="true"><span style={{ width: fill + '%' }} /></div>
    <ul className="people" aria-label="Integrantes">{row.passengers.map(p => <li key={p.id}>
      <span className="avatar" aria-hidden="true">{initials(p.name)}</span>
      <span>{p.name} <small>({p.commune})</small></span>
    </li>)}</ul>
  </article>
}

export function GroupsTable({ rows, available }: { rows: GroupRow[]; available: number }) {
  if (!rows.length) return null
  return <section className="stack" aria-label="Grupos de pasajeros">
    <h3>Grupos · {rows.length} usados{available ? ' de ' + available + ' disponibles' : ''}</h3>
    <div className="group-grid">{rows.map((row, index) => <GroupCard key={row.key} row={row} index={index} />)}</div>
  </section>
}

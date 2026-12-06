import { clock, type Driver, type Plan, type Ride, type Trip, type Van } from './api'

export type GroupRow = {
  key: string; number: number; van: string; trip: number; customer: string
  dispatch: string; arrival: string; entry: string; passengers: { id: string; name: string; commune: string }[]; capacity: number
}

const byDispatch = (a: Trip, b: Trip) => a.dispatch_at.localeCompare(b.dispatch_at) || a.vehicle_id.localeCompare(b.vehicle_id)

/** Numbers trips as groups in departure order, which is how operators read the day. */
export function groupRows(plan: Plan, rides: Ride[], vans: Van[], customerName: (id: string) => string): GroupRow[] {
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
      entry: entries.join(' / ') || '—', passengers, capacity: van?.capacity ?? 12,
    }
  })
}

/** Group slots the fleet can offer: each available driver times their allowed trips. */
export function availableGroups(drivers: Driver[]): number {
  return drivers.filter(driver => driver.available).reduce((total, driver) => total + driver.max_trips, 0)
}

export function GroupsTable({ rows, available }: { rows: GroupRow[]; available: number }) {
  if (!rows.length) return null
  return <section className="stack" aria-label="Grupos de pasajeros">
    <h3>Grupos · {rows.length} usados{available ? ' de ' + available + ' disponibles' : ''}</h3>
    <div className="table-wrap"><table>
      <thead><tr><th>Grupo</th><th>Van · viaje</th><th>Cliente</th><th>Ingreso</th><th>Salida</th><th>Llegada</th><th>Pasajeros</th><th>Integrantes</th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.key}>
        <td><strong>{row.number}</strong></td><td>{row.van} · {row.trip}</td><td>{row.customer}</td><td>{row.entry}</td>
        <td>{row.dispatch}</td><td>{row.arrival}</td><td>{row.passengers.length}/{row.capacity}</td>
        <td>{row.passengers.map(p => p.name + ' (' + p.commune + ')').join(', ')}</td>
      </tr>)}</tbody>
    </table></div>
  </section>
}

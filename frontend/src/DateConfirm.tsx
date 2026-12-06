import { useState, type FormEvent } from 'react'
import { CalendarCheck } from 'lucide-react'
import type { Api, Ride } from './api'
import { Busy, Field, Notice } from './ui'

const REASON = 'Fecha calculada por fórmula en la planilla; día asignado por el operador'

/** Rides held back only because the sheet computes their date with a formula such as HOY()+1. */
export function formulaDateRides(rides: Ride[]): Ride[] {
  return rides.filter(ride => ride.validation_status === 'pending_review' && ride.issues.length > 0 &&
    ride.issues.every(issue => issue.code.startsWith('source_') && issue.field === 'service_date'))
}

/** The day the rest of the rosters agree on; a formula date drifts with the day the file was saved. */
export function suggestedDay(rides: Ride[], pending: Ride[]): string {
  const counts = new Map<string, number>()
  for (const ride of rides) {
    if (ride.validation_status === 'valid' && ride.service_date) counts.set(ride.service_date, (counts.get(ride.service_date) ?? 0) + 1)
  }
  const [best] = [...counts.entries()].sort((a, b) => b[1] - a[1])
  return best?.[0] ?? pending.find(ride => ride.service_date)?.service_date ?? ''
}

function dayLabel(value: string): string {
  const [year, month, day] = value.split('-')
  return `${day}-${month}-${year}`
}

/** One form assigns the day to every such ride, instead of one review per person. */
export function DateConfirm({ api, rides, onSaved, onDay }: {
  api: Api; rides: Ride[]; onSaved: (ride: Ride) => void; onDay: (day: string) => void
}) {
  const [done, setDone] = useState<number | null>(null)
  const [error, setError] = useState('')
  const pending = formulaDateRides(rides)
  if (!pending.length && done === null) return null
  const computed = [...new Set(pending.map(ride => ride.service_date).filter(Boolean))].map(day => dayLabel(day!)).join(', ')
  async function assign(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const day = String(new FormData(event.currentTarget).get('day') ?? '')
    if (!day) return
    const queue = [...pending]
    setDone(0)
    setError('')
    try {
      for (const [index, ride] of queue.entries()) {
        const body = ride.service_date === day
          ? { changes: {}, confirm_fields: ['service_date'], reason: REASON }
          : { changes: { service_date: day }, reason: REASON }
        onSaved(await api.json<Ride>('/v2/requests/' + ride.id, 'PATCH', body))
        setDone(index + 1)
      }
      onDay(day)
    } catch (e) { setError((e as Error).message) }
    finally { setDone(null) }
  }
  return <form className="stack" onSubmit={e => void assign(e)}>
    {error && <Notice text={error} error />}
    <Notice text={`${pending.length} pasajeros tienen la fecha calculada con una fórmula de la planilla (${computed}), que cambia según el día en que se guardó el archivo. Indica qué día es esta nómina.`} />
    <div className="actions">
      <Field label="Día de la nómina" name="day" type="date" defaultValue={suggestedDay(rides, pending)} required />
      <button className="button" disabled={done !== null}>{done !== null ? <Busy>Asignando {done} de {done + pending.length}…</Busy> : <><CalendarCheck size={16} />Asignar día</>}</button>
    </div>
  </form>
}

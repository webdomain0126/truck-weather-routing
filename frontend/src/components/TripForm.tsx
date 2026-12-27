import { useState, type FormEvent } from 'react'
import type { TripInput } from '../types'

interface Props {
  loading: boolean
  onSubmit: (input: TripInput) => void
}

/** The next full hour, as the value a datetime-local input expects. */
function nextHour(): string {
  const d = new Date()
  d.setHours(d.getHours() + 1, 0, 0, 0)
  const pad = (n: number) => n.toString().padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00`
}

export function TripForm({ loading, onSubmit }: Props) {
  const [origin, setOrigin] = useState('')
  const [destination, setDestination] = useState('')
  const [departure, setDeparture] = useState(nextHour)
  const [load, setLoad] = useState('30000')
  const [every, setEvery] = useState('25')

  function submit(event: FormEvent) {
    event.preventDefault()
    onSubmit({
      origin,
      destination,
      // The browser reads datetime-local in the driver's own time zone;
      // the server gets the exact moment in UTC.
      departure: new Date(departure).toISOString(),
      load_lb: Number(load),
      every_mi: Number(every),
    })
  }

  function example() {
    setOrigin('Chicago, IL')
    setDestination('Denver, CO')
  }

  return (
    <form className="trip-form" onSubmit={submit}>
      <label>
        Origin
        <input value={origin} onChange={(e) => setOrigin(e.target.value)} placeholder="City, address or lat,lon" required />
      </label>
      <label>
        Destination
        <input
          value={destination}
          onChange={(e) => setDestination(e.target.value)}
          placeholder="City, address or lat,lon"
          required
        />
      </label>
      <div className="row">
        <label>
          Departure
          <input type="datetime-local" value={departure} onChange={(e) => setDeparture(e.target.value)} required />
        </label>
      </div>
      <div className="row">
        <label>
          Load weight (lb)
          <input
            type="number"
            min={0}
            max={80000}
            step={500}
            value={load}
            onChange={(e) => setLoad(e.target.value)}
            required
          />
        </label>
        <label>
          Weather every
          <select value={every} onChange={(e) => setEvery(e.target.value)}>
            <option value="10">10 miles</option>
            <option value="25">25 miles</option>
            <option value="50">50 miles</option>
          </select>
        </label>
      </div>
      <div className="actions">
        <button type="submit" disabled={loading}>
          {loading ? 'Planning…' : 'Find safest route'}
        </button>
        <button type="button" className="link" onClick={example} disabled={loading}>
          Try Chicago → Denver
        </button>
      </div>
    </form>
  )
}

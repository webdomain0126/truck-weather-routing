import { useCallback, useState } from 'react'
import { planTrip } from './api'
import { CheckpointTable } from './components/CheckpointTable'
import { ForecastSlider } from './components/ForecastSlider'
import { MapView } from './components/MapView'
import { RouteCards } from './components/RouteCards'
import { TripForm } from './components/TripForm'
import { LEVELS, UNKNOWN_COLOR } from './risk'
import type { Plan, TripInput } from './types'

export default function App() {
  const [plan, setPlan] = useState<Plan | null>(null)
  const [selected, setSelected] = useState(0)
  const [hour, setHour] = useState(0)
  const [showHeat, setShowHeat] = useState(true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [focus, setFocus] = useState<{ index: number; nonce: number } | null>(null)

  async function submit(input: TripInput) {
    setLoading(true)
    setError('')
    try {
      const result = await planTrip(input)
      setPlan(result)
      setSelected(result.recommended)
      setHour(0)
      setFocus(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Something went wrong.')
    } finally {
      setLoading(false)
    }
  }

  const select = useCallback((id: number) => {
    setSelected(id)
    setFocus(null)
  }, [])

  const route = plan?.routes.find((r) => r.id === selected)

  return (
    <div className="app">
      <aside className="panel">
        <header>
          <h1>Weather-Aware Truck Routing</h1>
          <p>The safest route for your load, using the forecast at the time you'll actually be there.</p>
        </header>
        <TripForm loading={loading} onSubmit={submit} />
        {loading && <p className="status">Finding truck routes and checking the forecast along each one…</p>}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {plan && !loading && (
          <>
            <p className="trip-line">
              {plan.origin.label} → {plan.destination.label}
            </p>
            <RouteCards plan={plan} selected={selected} onSelect={select} />
            {route && <CheckpointTable route={route} onFocus={(index) => setFocus({ index, nonce: Date.now() })} />}
          </>
        )}
        <footer className="legend">
          {LEVELS.map((l) => (
            <span key={l.key}>
              <i style={{ background: l.color }} /> {l.label}
            </span>
          ))}
          <span>
            <i style={{ background: UNKNOWN_COLOR }} /> No forecast
          </span>
        </footer>
      </aside>
      <main className="map-area">
        <MapView plan={plan} selected={selected} onSelect={select} hour={hour} showHeat={showHeat} focus={focus} />
        {plan && (
          <ForecastSlider
            hours={plan.heatmap.hours}
            hour={hour}
            onChange={setHour}
            showHeat={showHeat}
            onToggleHeat={setShowHeat}
          />
        )}
        {!plan && !loading && <div className="map-hint">Enter a trip to see routes, checkpoints and weather.</div>}
      </main>
    </div>
  )
}

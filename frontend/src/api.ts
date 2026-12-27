import type { Plan, TripInput, WeatherNeeded } from './types'
import { fetchForecast } from './weather'

/** Plans a trip in three steps:
 *  1. the server finds the routes and checkpoints, and says which places
 *     and hours need a forecast;
 *  2. this page fetches that forecast from Open-Meteo (see weather.ts for why);
 *  3. the server applies the risk rules and picks the safest route. */
export async function planTrip(input: TripInput, onStep: (step: string) => void): Promise<Plan> {
  onStep('Finding truck routes…')
  const trip = await post<{ trip_id: string; weather: WeatherNeeded }>('/api/trips', input)

  onStep('Checking the forecast along each route…')
  const [checkpoints, heatmap] = await Promise.all([
    fetchForecast(trip.weather.checkpoints),
    fetchForecast(trip.weather.heatmap),
  ])

  onStep('Comparing the routes…')
  return post<Plan>(`/api/trips/${trip.trip_id}/assess`, { checkpoints, heatmap })
}

async function post<T>(url: string, body: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  } catch {
    throw new Error("Couldn't reach the server. Check your connection and try again.")
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(data?.error ?? `The server had a problem (${response.status}). Please try again.`)
  }
  return data as T
}

// The hourly forecast, fetched by this page straight from Open-Meteo.
//
// Why here and not on the server: Open-Meteo's free limit counts requests
// per internet address, and free hosting shares one address between many
// apps, which use up the same limit. From the page, every viewer uses their
// own limit. The server still does all the risk logic with this data.

import type { WeatherRequest } from './types'

const URL = 'https://api.open-meteo.com/v1/forecast'
const BATCH = 100 // places per request
const PARALLEL = 3 // requests at a time

export interface HourlyForecast {
  time: string[]
  wind_speed_10m: (number | null)[]
  rain: (number | null)[]
  snowfall: (number | null)[]
}

/** One hourly forecast per place, in the same order as `need.points`. */
export async function fetchForecast(need: WeatherRequest): Promise<HourlyForecast[]> {
  const batches: [number, number][][] = []
  for (let i = 0; i < need.points.length; i += BATCH) batches.push(need.points.slice(i, i + BATCH))

  const results: HourlyForecast[][] = new Array(batches.length)
  let next = 0
  async function worker() {
    while (next < batches.length) {
      const i = next++
      results[i] = await fetchBatch(batches[i], need.start, need.end)
    }
  }
  await Promise.all(Array.from({ length: Math.min(PARALLEL, batches.length) }, worker))
  return results.flat()
}

async function fetchBatch(points: [number, number][], start: string, end: string): Promise<HourlyForecast[]> {
  const params = new URLSearchParams({
    latitude: points.map((p) => p[1].toFixed(4)).join(','),
    longitude: points.map((p) => p[0].toFixed(4)).join(','),
    hourly: 'wind_speed_10m,rain,snowfall',
    wind_speed_unit: 'mph',
    precipitation_unit: 'inch', // rain and snowfall in inches
    timezone: 'GMT',
    start_hour: start.slice(0, 13) + ':00', // "2026-12-28T08:00"
    end_hour: end.slice(0, 13) + ':00',
  })
  let response: Response
  try {
    response = await fetch(`${URL}?${params}`)
  } catch {
    throw new Error("Couldn't reach the weather service. Check your connection and try again.")
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const reason = data?.reason ?? `error ${response.status}`
    throw new Error(`The weather service refused the request: ${reason} Please wait a minute and try again.`)
  }
  const places = Array.isArray(data) ? data : [data] // one place → one object
  return places.map((place) => place.hourly as HourlyForecast)
}

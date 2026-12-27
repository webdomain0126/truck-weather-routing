// The shapes of the JSON that the Django API sends back.

export type LonLat = [number, number]

export interface Checkpoint {
  mile: number
  covers_mi: number
  point: LonLat
  eta: string
  weather: { wind_mph: number; rain_in_hr: number; snow_in_hr: number } | null
  risk: number | null // 0 Low … 4 No Travel, null = no forecast
  label: string
  reasons: string[]
}

export interface RiskMiles {
  low: number
  moderate: number
  high: number
  severe: number
  no_travel: number
  unknown: number
}

export interface Route {
  id: number
  name: string
  distance_mi: number
  duration_s: number
  arrival: string
  geometry: LonLat[]
  summary: { miles: RiskMiles; avg_risk: number; worst: number }
  checkpoints: Checkpoint[]
}

export interface Plan {
  origin: { label: string; point: LonLat }
  destination: { label: string; point: LonLat }
  departure: string
  load_lb: number
  every_mi: number
  recommended: number
  why: string
  routes: Route[]
  heatmap: { hours: string[]; points: LonLat[]; spacing_mi: number; scores: number[][] }
}

export interface TripInput {
  origin: string
  destination: string
  departure: string // ISO time with time zone
  load_lb: number
  every_mi: number
}

export interface WeatherRequest {
  points: LonLat[]
  start: string // first hour, ISO (UTC)
  end: string // last hour, ISO (UTC)
}

export interface WeatherNeeded {
  checkpoints: WeatherRequest
  heatmap: WeatherRequest
}

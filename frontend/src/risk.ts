// Risk levels: names, colours and formatting shared by the map and the lists.

export const LEVELS = [
  { key: 'low', label: 'Low', color: '#2e9e5b' },
  { key: 'moderate', label: 'Moderate', color: '#e3b505' },
  { key: 'high', label: 'High', color: '#f07c1b' },
  { key: 'severe', label: 'Severe', color: '#d62f2f' },
  { key: 'no_travel', label: 'No Travel', color: '#6b1f8a' },
] as const

export const UNKNOWN_COLOR = '#9aa0a6'

export function riskColor(risk: number | null): string {
  return risk === null ? UNKNOWN_COLOR : LEVELS[risk].color
}

export function riskLabel(risk: number | null): string {
  return risk === null ? 'No forecast' : LEVELS[risk].label
}

export function formatDuration(seconds: number): string {
  const minutes = Math.round(seconds / 60)
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  return h ? `${h} h ${m.toString().padStart(2, '0')} min` : `${m} min`
}

const timeFormat = new Intl.DateTimeFormat(undefined, {
  weekday: 'short',
  hour: '2-digit',
  minute: '2-digit',
  timeZoneName: 'short',
})

/** A time in the viewer's own time zone, like "Mon 14:30 GMT+6". */
export function formatTime(iso: string): string {
  return timeFormat.format(new Date(iso))
}

export function formatMiles(miles: number): string {
  return `${miles.toLocaleString(undefined, { maximumFractionDigits: 0 })} mi`
}

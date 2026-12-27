import type { Plan, TripInput } from './types'

/** Asks the server to plan the trip. Throws an Error with a readable message. */
export async function planTrip(input: TripInput): Promise<Plan> {
  let response: Response
  try {
    response = await fetch('/api/plan', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(input),
    })
  } catch {
    throw new Error("Couldn't reach the server. Check your connection and try again.")
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(data?.error ?? `The server had a problem (${response.status}). Please try again.`)
  }
  return data as Plan
}

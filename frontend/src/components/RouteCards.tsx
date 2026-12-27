import { LEVELS, formatDuration, formatMiles, formatTime, riskColor, riskLabel } from '../risk'
import type { Plan } from '../types'

interface Props {
  plan: Plan
  selected: number
  onSelect: (id: number) => void
}

/** One card per route: time, distance and how many miles of each risk. */
export function RouteCards({ plan, selected, onSelect }: Props) {
  return (
    <div className="route-cards">
      {plan.routes.map((route) => {
        const recommended = route.id === plan.recommended
        const { miles } = route.summary
        const total = route.distance_mi || 1
        return (
          <button
            key={route.id}
            className={`route-card${route.id === selected ? ' selected' : ''}`}
            onClick={() => onSelect(route.id)}
            aria-pressed={route.id === selected}
          >
            <div className="route-head">
              <strong>{route.name}</strong>
              {recommended && <span className="badge">★ Recommended</span>}
            </div>
            <div className="route-facts">
              <span>{formatDuration(route.duration_s)}</span>
              <span>{formatMiles(route.distance_mi)}</span>
              <span>Arrives {formatTime(route.arrival)}</span>
            </div>
            <div className="risk-bar" title="Miles at each risk level">
              {LEVELS.map((level) =>
                miles[level.key] > 0 ? (
                  <span
                    key={level.key}
                    style={{ width: `${(miles[level.key] / total) * 100}%`, background: level.color }}
                  />
                ) : null,
              )}
            </div>
            <div className="route-risk">
              <span className="chip" style={{ background: riskColor(route.summary.worst) }}>
                Worst: {riskLabel(route.summary.worst)}
              </span>
              <span>Avg risk {route.summary.avg_risk.toFixed(2)} / 4</span>
              {miles.severe > 0 && <span className="warn">{formatMiles(miles.severe)} Severe</span>}
              {miles.no_travel > 0 && <span className="warn">{formatMiles(miles.no_travel)} No Travel</span>}
            </div>
            {recommended && <p className="why">{plan.why}</p>}
          </button>
        )
      })}
    </div>
  )
}

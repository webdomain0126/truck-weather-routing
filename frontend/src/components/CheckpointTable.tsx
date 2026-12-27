import { formatTime, riskColor } from '../risk'
import type { Route } from '../types'

interface Props {
  route: Route
  onFocus: (index: number) => void
}

/** Every checkpoint of the selected route: where, when, and the weather then. */
export function CheckpointTable({ route, onFocus }: Props) {
  return (
    <div className="checkpoints">
      <h3>
        Checkpoints on {route.name} <span>({route.checkpoints.length})</span>
      </h3>
      <table>
        <thead>
          <tr>
            <th>Mile</th>
            <th>ETA</th>
            <th title="Wind speed">Wind</th>
            <th title="Rain per hour">Rain</th>
            <th title="Snow per hour">Snow</th>
            <th>Risk</th>
          </tr>
        </thead>
        <tbody>
          {route.checkpoints.map((c, i) => (
            <tr key={i} onClick={() => onFocus(i)} title={c.reasons.join(', ') || 'Click to show on the map'}>
              <td>{Math.round(c.mile)}</td>
              <td>{formatTime(c.eta)}</td>
              <td>{c.weather ? `${Math.round(c.weather.wind_mph)} mph` : '–'}</td>
              <td>{c.weather ? `${c.weather.rain_in_hr.toFixed(2)}"` : '–'}</td>
              <td>{c.weather ? `${c.weather.snow_in_hr.toFixed(2)}"` : '–'}</td>
              <td>
                <span className="dot" style={{ background: riskColor(c.risk) }} />
                {c.label}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

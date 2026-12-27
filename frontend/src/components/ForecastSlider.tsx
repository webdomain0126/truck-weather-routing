import { useEffect, useState } from 'react'
import { formatTime } from '../risk'

interface Props {
  hours: string[]
  hour: number
  onChange: (hour: number) => void
  showHeat: boolean
  onToggleHeat: (show: boolean) => void
}

/** The 0–48 hour forecast slider, with a play button that steps through time. */
export function ForecastSlider({ hours, hour, onChange, showHeat, onToggleHeat }: Props) {
  const [playing, setPlaying] = useState(false)
  const last = hours.length - 1

  useEffect(() => {
    if (!playing) return
    const timer = setInterval(() => onChange(hour >= last ? 0 : hour + 1), 500)
    return () => clearInterval(timer)
  }, [playing, hour, last, onChange])

  return (
    <div className="forecast-slider">
      <div className="slider-top">
        <label className="toggle">
          <input type="checkbox" checked={showHeat} onChange={(e) => onToggleHeat(e.target.checked)} />
          Weather heatmap
        </label>
        <span className="slider-time">
          +{hour} h · {formatTime(hours[hour])}
        </span>
      </div>
      <div className="slider-row">
        <button
          type="button"
          className="play"
          onClick={() => setPlaying(!playing)}
          aria-label={playing ? 'Pause' : 'Play the forecast'}
        >
          {playing ? '❚❚' : '▶'}
        </button>
        <input
          type="range"
          min={0}
          max={last}
          value={hour}
          onChange={(e) => onChange(Number(e.target.value))}
          aria-label="Forecast hour after departure"
        />
      </div>
      <div className="heat-legend">
        <span>Calm</span>
        <i />
        <span>No Travel</span>
      </div>
    </div>
  )
}

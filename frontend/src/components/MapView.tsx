import * as maplibregl from 'maplibre-gl'
import type { ExpressionSpecification, GeoJSONSource, MapLayerMouseEvent } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import type * as GeoJSON from 'geojson'
import { useEffect, useMemo, useRef } from 'react'
import { LEVELS, UNKNOWN_COLOR, formatDuration, formatMiles, formatTime, riskLabel } from '../risk'
import type { LonLat, Plan, Route } from '../types'

// MapLibre draws in a background worker. After bundling, it can't find the
// worker file next to itself, so tell it where Vite put it.
maplibregl.setWorkerUrl(workerUrl)

// Free vector map tiles, no key needed.
const MAP_STYLE = 'https://tiles.openfreemap.org/styles/positron'
const SELECTED = '#0f6e8c'
const OTHER = '#8a98a3'

interface Props {
  plan: Plan | null
  selected: number
  onSelect: (id: number) => void
  hour: number
  showHeat: boolean
  focus: { index: number; nonce: number } | null
}

const empty: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] }

export function MapView({ plan, selected, onSelect, hour, showHeat, focus }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  const readyRef = useRef(false)
  const markersRef = useRef<maplibregl.Marker[]>([])
  const truckRef = useRef<maplibregl.Marker | null>(null)
  const popupRef = useRef(new maplibregl.Popup({ closeButton: true, maxWidth: '280px' }))
  const onSelectRef = useRef(onSelect)
  useEffect(() => {
    onSelectRef.current = onSelect
  }, [onSelect])

  // The map data is built once per plan, not on every slider move.
  const data = useMemo(() => (plan ? buildGeoJSON(plan) : null), [plan])

  // Create the map once.
  useEffect(() => {
    const map = new maplibregl.Map({
      container: box.current!,
      style: MAP_STYLE,
      center: [-98.5, 39.5],
      zoom: 3.6,
      attributionControl: { compact: true },
    })
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    map.on('load', () => {
      addLayers(map)
      readyRef.current = true
      map.fire('app:ready' as never)
    })
    map.on('click', 'checkpoints', (e: MapLayerMouseEvent) => {
      const feature = e.features?.[0]
      if (!feature) return
      const p = feature.properties as Record<string, string | number>
      popupRef.current
        .setLngLat((feature.geometry as GeoJSON.Point).coordinates as LonLat)
        .setHTML(checkpointHTML(p))
        .addTo(map)
    })
    map.on('click', 'routes-hit', (e: MapLayerMouseEvent) => {
      const id = e.features?.[0]?.properties?.id
      if (typeof id === 'number') onSelectRef.current(id)
    })
    for (const layer of ['checkpoints', 'routes-hit']) {
      map.on('mouseenter', layer, () => (map.getCanvas().style.cursor = 'pointer'))
      map.on('mouseleave', layer, () => (map.getCanvas().style.cursor = ''))
    }
    mapRef.current = map
    return () => {
      readyRef.current = false
      map.remove()
      mapRef.current = null
    }
  }, [])

  // New plan: replace the data, add the summary labels and zoom to the trip.
  useEffect(() => {
    whenReady(mapRef.current, readyRef, (map) => {
      popupRef.current.remove()
      ;(map.getSource('routes') as GeoJSONSource).setData(data?.routes ?? empty)
      ;(map.getSource('checkpoints') as GeoJSONSource).setData(data?.checkpoints ?? empty)
      ;(map.getSource('heat') as GeoJSONSource).setData(data?.heat ?? empty)
      if (plan) {
        map.setPaintProperty('heat', 'heatmap-radius', heatRadius(plan))
        const bounds = new maplibregl.LngLatBounds()
        plan.routes.forEach((r) => r.geometry.forEach((c) => bounds.extend(c)))
        map.fitBounds(bounds, { padding: { top: 60, bottom: 160, left: 60, right: 60 }, duration: 800 })
      }
    })
  }, [data, plan])

  // Selected route: drawn on top, in colour, with bigger checkpoints. Only
  // paint properties change, so this is instant.
  useEffect(() => {
    whenReady(mapRef.current, readyRef, (map) => {
      const isSelected: ExpressionSpecification = ['==', ['get', 'id'], selected]
      map.setPaintProperty('routes', 'line-color', ['case', isSelected, SELECTED, OTHER])
      map.setPaintProperty('routes', 'line-width', ['case', isSelected, 6, 4])
      map.setPaintProperty('routes', 'line-opacity', ['case', isSelected, 1, 0.65])
      map.setLayoutProperty('routes', 'line-sort-key', ['case', isSelected, 10, 0])
      map.setLayoutProperty('routes-casing', 'line-sort-key', ['case', isSelected, 10, 0])
      const onSelected: ExpressionSpecification = ['==', ['get', 'route'], selected]
      map.setPaintProperty('checkpoints', 'circle-radius', ['case', onSelected, 6, 3.5])
      map.setPaintProperty('checkpoints', 'circle-opacity', ['case', onSelected, 1, 0.55])
      map.setPaintProperty('checkpoints', 'circle-stroke-width', ['case', onSelected, 1.5, 0.5])
      map.setLayoutProperty('checkpoints', 'circle-sort-key', ['case', onSelected, 10, 0])

      // Route summary labels on the map.
      markersRef.current.forEach((m) => m.remove())
      markersRef.current = plan ? plan.routes.map((r) => summaryMarker(r, plan, selected, onSelect).addTo(map)) : []
    })
  }, [plan, selected, onSelect])

  // Slider: only the heatmap weight expression changes; the data is already
  // in the map, so moving through 48 hours never waits for the network.
  useEffect(() => {
    whenReady(mapRef.current, readyRef, (map) => {
      map.setPaintProperty('heat', 'heatmap-weight', ['/', ['coalesce', ['get', `s${hour}`], 0], 4])
      map.setLayoutProperty('heat', 'visibility', showHeat ? 'visible' : 'none')

      // Where the truck is at that hour on the selected route.
      truckRef.current?.remove()
      truckRef.current = null
      const route = plan?.routes.find((r) => r.id === selected)
      if (plan && route) {
        const at = truckPosition(route, new Date(plan.heatmap.hours[hour]).getTime())
        if (at) {
          const el = document.createElement('div')
          el.className = 'truck-marker'
          el.textContent = '🚚'
          el.title = `Truck at +${hour} h`
          truckRef.current = new maplibregl.Marker({ element: el }).setLngLat(at).addTo(map)
        }
      }
    })
  }, [hour, showHeat, plan, selected])

  // A row clicked in the checkpoint table: fly there and open its details.
  useEffect(() => {
    if (!focus || !plan) return
    const route = plan.routes.find((r) => r.id === selected)
    const c = route?.checkpoints[focus.index]
    const map = mapRef.current
    if (!c || !map || !route) return
    map.flyTo({ center: c.point, zoom: Math.max(map.getZoom(), 8), duration: 700 })
    popupRef.current.setLngLat(c.point).setHTML(checkpointHTML(checkpointProps(route, c))).addTo(map)
  }, [focus, plan, selected])

  return <div ref={box} className="map" />
}

/**
 * The heatmap blob size, in pixels at each zoom, so that neighbouring grid
 * points always overlap into one smooth surface: about 1.3× the distance
 * between them on screen. Map pixels double with every zoom step; past
 * ~260 px the drawing gets slow, so the size stops growing there.
 */
function heatRadius(plan: Plan): ExpressionSpecification {
  const lats = plan.heatmap.points.map((p) => p[1])
  const lat = lats.length ? (Math.min(...lats) + Math.max(...lats)) / 2 : 40
  const metersPerPixelZ0 = (40075016.686 * Math.cos((lat * Math.PI) / 180)) / 512
  const r0 = (1.3 * plan.heatmap.spacing_mi * 1609.344) / metersPerPixelZ0
  const zMax = Math.log2(260 / r0)
  return ['interpolate', ['exponential', 2], ['zoom'], 0, r0, zMax, 260]
}

/** Runs `fn` now if the map has loaded, or as soon as it does. */
function whenReady(
  map: maplibregl.Map | null,
  ready: { current: boolean },
  fn: (map: maplibregl.Map) => void,
) {
  if (!map) return
  if (ready.current) fn(map)
  else map.once('app:ready' as never, () => fn(map))
}

function addLayers(map: maplibregl.Map) {
  map.addSource('heat', { type: 'geojson', data: empty })
  map.addSource('routes', { type: 'geojson', data: empty })
  map.addSource('checkpoints', { type: 'geojson', data: empty })

  map.addLayer({
    id: 'heat',
    type: 'heatmap',
    source: 'heat',
    paint: {
      'heatmap-weight': ['/', ['coalesce', ['get', 's0'], 0], 4],
      // Tuned by eye so a steady score shows its own colour on the ramp.
      'heatmap-intensity': 1,
      'heatmap-radius': 30,
      'heatmap-opacity': ['interpolate', ['linear'], ['zoom'], 7, 0.75, 10, 0.35],
      'heatmap-color': [
        'interpolate',
        ['linear'],
        ['heatmap-density'],
        0, 'rgba(46,158,91,0)',
        0.12, 'rgba(46,158,91,0.35)',
        0.3, LEVELS[1].color,
        0.5, LEVELS[2].color,
        0.72, LEVELS[3].color,
        1, LEVELS[4].color,
      ],
    },
  })
  map.addLayer({
    id: 'routes-casing',
    type: 'line',
    source: 'routes',
    layout: { 'line-join': 'round', 'line-cap': 'round' },
    paint: { 'line-color': '#ffffff', 'line-width': 9, 'line-opacity': 0.9 },
  })
  map.addLayer({
    id: 'routes',
    type: 'line',
    source: 'routes',
    layout: { 'line-join': 'round', 'line-cap': 'round' },
    paint: { 'line-color': OTHER, 'line-width': 4 },
  })
  // A wide invisible line, so routes are easy to click.
  map.addLayer({
    id: 'routes-hit',
    type: 'line',
    source: 'routes',
    paint: { 'line-color': '#000', 'line-width': 18, 'line-opacity': 0 },
  })
  map.addLayer({
    id: 'checkpoints',
    type: 'circle',
    source: 'checkpoints',
    paint: {
      'circle-color': [
        'match',
        ['get', 'risk'],
        0, LEVELS[0].color,
        1, LEVELS[1].color,
        2, LEVELS[2].color,
        3, LEVELS[3].color,
        4, LEVELS[4].color,
        UNKNOWN_COLOR,
      ],
      'circle-radius': 4,
      'circle-stroke-color': '#ffffff',
      'circle-stroke-width': 1,
    },
  })
}

function buildGeoJSON(plan: Plan) {
  const routes: GeoJSON.FeatureCollection = {
    type: 'FeatureCollection',
    features: plan.routes.map((r) => ({
      type: 'Feature',
      properties: { id: r.id },
      geometry: { type: 'LineString', coordinates: r.geometry },
    })),
  }
  const checkpoints: GeoJSON.FeatureCollection = {
    type: 'FeatureCollection',
    features: plan.routes.flatMap((r) =>
      r.checkpoints.map((c) => ({
        type: 'Feature' as const,
        properties: checkpointProps(r, c),
        geometry: { type: 'Point' as const, coordinates: c.point },
      })),
    ),
  }
  const heat: GeoJSON.FeatureCollection = {
    type: 'FeatureCollection',
    features: plan.heatmap.points.map((point, i) => ({
      type: 'Feature',
      // s0 … s48: the score at each hour, so the slider only switches which
      // property the heatmap reads.
      properties: Object.fromEntries(plan.heatmap.scores[i].map((s, h) => [`s${h}`, s])),
      geometry: { type: 'Point', coordinates: point },
    })),
  }
  return { routes, checkpoints, heat }
}

function checkpointProps(route: Route, c: Route['checkpoints'][number]) {
  return {
    route: route.id,
    routeName: route.name,
    mile: Math.round(c.mile),
    eta: c.eta,
    risk: c.risk ?? -1,
    label: c.label,
    wind: c.weather ? Math.round(c.weather.wind_mph) : -1,
    rain: c.weather ? c.weather.rain_in_hr.toFixed(2) : '',
    snow: c.weather ? c.weather.snow_in_hr.toFixed(2) : '',
    reasons: c.reasons.join(' · '),
  }
}

function checkpointHTML(p: Record<string, string | number>): string {
  const risk = Number(p.risk)
  const weather =
    Number(p.wind) < 0
      ? '<div>No forecast for this time.</div>'
      : `<div>Wind ${p.wind} mph · Rain ${p.rain}"/hr · Snow ${p.snow}"/hr</div>`
  return `
    <div class="popup">
      <div class="popup-title">${escapeHTML(String(p.routeName))} · mile ${p.mile}</div>
      <div>Arrives ${escapeHTML(formatTime(String(p.eta)))}</div>
      ${weather}
      <div class="popup-risk risk-${risk}">${escapeHTML(riskLabel(risk < 0 ? null : risk))}</div>
      ${p.reasons ? `<div class="popup-why">${escapeHTML(String(p.reasons))}</div>` : ''}
    </div>`
}

function summaryMarker(route: Route, plan: Plan, selected: number, onSelect: (id: number) => void) {
  const el = document.createElement('button')
  el.className = `route-label${route.id === selected ? ' selected' : ''}${route.id === plan.recommended ? ' best' : ''}`
  const severe = route.summary.miles.severe + route.summary.miles.no_travel
  el.innerHTML = `
    <b>${escapeHTML(route.name.replace(' (fastest)', ''))}${route.id === plan.recommended ? ' ★' : ''}</b>
    <span>${formatDuration(route.duration_s)} · ${formatMiles(route.distance_mi)}</span>
    <span>${severe > 0 ? `${formatMiles(severe)} Severe+` : `Worst: ${riskLabel(route.summary.worst)}`}</span>`
  el.addEventListener('click', () => onSelect(route.id))
  // Put the label a third of the way along, so the three labels rarely overlap.
  const at = route.geometry[Math.floor(route.geometry.length * (0.3 + 0.2 * route.id))] ?? route.geometry[0]
  return new maplibregl.Marker({ element: el, anchor: 'bottom' }).setLngLat(at)
}

/** Where the truck is at `time` (ms), between the two nearest checkpoints. */
function truckPosition(route: Route, time: number): LonLat | null {
  const points = route.checkpoints
  const times = points.map((c) => new Date(c.eta).getTime())
  if (time < times[0] || time > times[times.length - 1]) return null
  for (let i = 1; i < points.length; i++) {
    if (time <= times[i]) {
      const t = times[i] === times[i - 1] ? 0 : (time - times[i - 1]) / (times[i] - times[i - 1])
      const [x1, y1] = points[i - 1].point
      const [x2, y2] = points[i].point
      return [x1 + (x2 - x1) * t, y1 + (y2 - y1) * t]
    }
  }
  return null
}

function escapeHTML(text: string): string {
  return text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)
}

import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'
import L from 'leaflet'
import { CircleMarker, MapContainer, TileLayer, Tooltip as LeafletTooltip, useMap } from 'react-leaflet'
import { EmptyState } from './States'

export interface MapMarker {
  id: string
  lat: number
  lon: number
  label: string
  detail?: string
  reads?: number | null
  tone?: string
}

interface SampleMapProps {
  markers: MapMarker[]
  activeId?: string | null
  focusId?: string | null
  onHover?: (id: string | null) => void
  onSelect?: (id: string) => void
  height?: number
  ariaLabel: string
  legend?: ReactNode
  emptyMessage?: string
  emptyAction?: ReactNode
}

function MapEffects({ markers, focusId }: { markers: MapMarker[]; focusId: string | null }) {
  const map = useMap()
  const markersRef = useRef(markers)
  markersRef.current = markers

  const signature = markers.map((marker) => `${marker.id}:${marker.lat}:${marker.lon}`).join('|')

  useEffect(() => {
    if (markers.length === 0) return
    const points = markers.map((marker) => [marker.lat, marker.lon] as [number, number])
    if (points.length === 1) {
      map.setView(points[0], 7)
      return
    }
    map.fitBounds(L.latLngBounds(points), { padding: [36, 36], maxZoom: 9 })
    // Only re-fit when the set of locations changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature, map])

  useEffect(() => {
    if (!focusId) return
    const marker = markersRef.current.find((entry) => entry.id === focusId)
    if (!marker) return
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const center: [number, number] = [marker.lat, marker.lon]
    const zoom = Math.max(map.getZoom(), 8)
    if (reduceMotion) {
      map.setView(center, zoom)
    } else {
      map.flyTo(center, zoom, { duration: 0.8 })
    }
  }, [focusId, map])

  return null
}

export function SampleMap({
  markers,
  activeId = null,
  focusId = null,
  onHover,
  onSelect,
  height = 380,
  ariaLabel,
  legend,
  emptyMessage = 'No sample locations were uploaded. To see where samples were taken, upload a sample-locations sheet together with a read-counts table.',
  emptyAction,
}: SampleMapProps) {
  const valid = markers.filter((marker) => Number.isFinite(marker.lat) && Number.isFinite(marker.lon))

  if (valid.length === 0) {
    return <EmptyState description={emptyMessage}>{emptyAction}</EmptyState>
  }

  const maxReads = Math.max(1, ...valid.map((marker) => marker.reads ?? 0))
  const first = valid[0]

  return (
    <div
      role="region"
      aria-label={ariaLabel}
      className="relative isolate overflow-hidden rounded-card border border-line bg-sea-wash"
      style={{ height }}
    >
      <MapContainer
        center={[first.lat, first.lon]}
        zoom={5}
        scrollWheelZoom={false}
        style={{ height: '100%', width: '100%' }}
        attributionControl
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <MapEffects markers={valid} focusId={focusId} />
        {valid.map((marker) => {
          const active = activeId === marker.id
          const base = 5 + 8 * Math.sqrt((marker.reads ?? 0) / maxReads)
          const radius = active ? base + 2 : base
          return (
            <CircleMarker
              key={marker.id}
              center={[marker.lat, marker.lon]}
              radius={radius}
              pathOptions={{
                color: 'rgb(var(--c-deep))',
                weight: active ? 2 : 1,
                opacity: 0.85,
                fillColor: marker.tone ?? 'rgb(var(--c-sea))',
                fillOpacity: active ? 0.92 : 0.62,
                className: 'cursor-pointer',
              }}
              eventHandlers={{
                mouseover: () => onHover?.(marker.id),
                mouseout: () => onHover?.(null),
                click: () => onSelect?.(marker.id),
              }}
            >
              <LeafletTooltip className="edna-map-tooltip" direction="top" offset={[0, -2]} opacity={1}>
                <span style={{ fontWeight: 500 }}>{marker.label}</span>
                {marker.detail && (
                  <span style={{ display: 'block', color: 'rgb(var(--c-muted))', fontSize: 11, marginTop: 2 }}>{marker.detail}</span>
                )}
              </LeafletTooltip>
            </CircleMarker>
          )
        })}
      </MapContainer>

      {legend && (
        <div className="pointer-events-none absolute bottom-6 left-3 z-[500] rounded-control border border-line bg-surface px-3 py-2 text-caption text-ink">
          {legend}
        </div>
      )}

      <ul className="sr-only">
        {valid.map((marker) => (
          <li key={marker.id}>
            {marker.label}
            {marker.detail ? ` — ${marker.detail}` : ''}
          </li>
        ))}
      </ul>
    </div>
  )
}

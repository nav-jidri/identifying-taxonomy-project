export interface TooltipRow {
  label: string
  value: string
  color?: string
}

export function TooltipCard({ title, rows }: { title?: string; rows: TooltipRow[] }) {
  return (
    <div className="min-w-[160px] rounded-control border border-line bg-surface px-3 py-2.5 text-caption text-ink shadow-tile">
      {title && <p className="mb-1.5 max-w-[220px] font-medium text-deep">{title}</p>}
      <div className="space-y-1">
        {rows.map((row) => (
          <div key={row.label} className="flex items-baseline justify-between gap-4">
            <span className="flex items-center gap-1.5 text-muted">
              {row.color && (
                <span aria-hidden="true" className="inline-block h-2 w-2 rounded-[2px]" style={{ backgroundColor: row.color }} />
              )}
              {row.label}
            </span>
            <span className="tabular font-medium text-ink">{row.value}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

interface TooltipPayloadEntry {
  name?: string | number
  value?: string | number | ReadonlyArray<string | number>
  color?: string
  dataKey?: string | number | ((obj: unknown) => unknown)
  payload?: Record<string, unknown>
}

export interface ChartTooltipProps {
  active?: boolean
  label?: string | number
  payload?: ReadonlyArray<TooltipPayloadEntry>
  title?: string
  suffix?: string
  digits?: number
}

function numericValue(value: TooltipPayloadEntry['value']): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string') {
    const parsed = Number.parseFloat(value)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

/** Tooltip used by every Recharts chart, styled like the rest of the surface. */
export function ChartTooltip({ active, label, payload, title, suffix = '', digits }: ChartTooltipProps) {
  if (!active || payload === undefined || payload.length === 0) return null

  const rows: TooltipRow[] = payload
    .filter((entry) => entry.name !== undefined)
    .map((entry) => {
      const value = numericValue(entry.value)
      const formatted =
        value === null
          ? '—'
          : digits === undefined
            ? value.toLocaleString('en-US')
            : value.toFixed(digits)
      return {
        label: String(entry.name ?? ''),
        value: `${formatted}${suffix}`,
        color: entry.color,
      }
    })

  return <TooltipCard title={title ?? (label === undefined ? undefined : String(label))} rows={rows} />
}

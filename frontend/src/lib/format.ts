const integerFormat = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })

export function formatNumber(value: number): string {
  if (!Number.isFinite(value)) return '—'
  return integerFormat.format(Math.round(value))
}

export function formatDecimal(value: number, digits = 2): string {
  if (!Number.isFinite(value)) return '—'
  return value.toFixed(digits)
}

/** Some payloads express ratios as 0–1, others already as 0–100. */
export function asPercentValue(value: number): number {
  if (!Number.isFinite(value)) return Number.NaN
  return value <= 1 ? value * 100 : value
}

export function formatPercent(value: number, digits = 1): string {
  const percent = asPercentValue(value)
  if (!Number.isFinite(percent)) return '—'
  return `${percent.toFixed(digits)}%`
}

/** Convert a ratio (or an already-percentage value) into 0–100 for bars. */
export function percentWidth(value: number): number {
  const percent = asPercentValue(value)
  if (!Number.isFinite(percent)) return 0
  return Math.min(100, Math.max(0, percent))
}

export function formatDate(iso: string | null): string | null {
  if (iso === null || iso.trim().length === 0) return null
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) return null
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }).format(parsed)
}

export function hostName(url: string | null): string | null {
  if (url === null) return null
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return null
  }
}

export function pluralize(count: number, singular: string, plural?: string): string {
  return count === 1 ? singular : (plural ?? `${singular}s`)
}

/** Mix two hex colours; used for sequential map scales. */
export function mixHex(from: string, to: string, t: number): string {
  const clamp = Math.min(1, Math.max(0, t))
  const parse = (hex: string): [number, number, number] => {
    const clean = hex.replace('#', '')
    return [
      Number.parseInt(clean.slice(0, 2), 16),
      Number.parseInt(clean.slice(2, 4), 16),
      Number.parseInt(clean.slice(4, 6), 16),
    ]
  }
  const [r1, g1, b1] = parse(from)
  const [r2, g2, b2] = parse(to)
  const channel = (a: number, b: number): string => Math.round(a + (b - a) * clamp).toString(16).padStart(2, '0')
  return `#${channel(r1, r2)}${channel(g1, g2)}${channel(b1, b2)}`
}

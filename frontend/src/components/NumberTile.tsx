import { formatNumber } from '../lib/format'

/** One figure in a row of key numbers; the row draws the dividers. */
export function NumberTile({ label, value, hint }: { label: string; value: number; hint?: string }) {
  return (
    <div className="py-5 pr-4 lg:px-6 lg:first:pl-0">
      <p className="font-display text-[40px] font-medium leading-none text-deep tabular">{formatNumber(value)}</p>
      <p className="mt-2 text-caption text-muted">{label}</p>
      {hint && <p className="mt-1 text-caption text-muted">{hint}</p>}
    </div>
  )
}

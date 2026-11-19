import { Link } from 'react-router-dom'

/** Four bars of a DNA barcode, one per base, then the name. Links home.. */
export function Wordmark() {
  return (
    <Link to="/" aria-label="eDNA, home" className="flex shrink-0 items-center gap-2.5 rounded-control">
      <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
        <rect x="1" y="3" width="2.5" height="12" fill="rgb(var(--c-sea))" />
        <rect x="5.5" y="1" width="2.5" height="16" fill="rgb(var(--c-deep))" />
        <rect x="10" y="5" width="2.5" height="8" fill="rgb(var(--c-sea-soft))" />
        <rect x="14.5" y="2" width="2.5" height="14" fill="rgb(var(--c-mark))" />
      </svg>
      <span className="font-display text-[19px] font-semibold leading-none text-deep">eDNA</span>
    </Link>
  )
}

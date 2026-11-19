import type { SpeciesInfo } from '../types'
import { formatDate } from '../lib/format'

export function SourceLabel({ source, cachedAt }: { source: SpeciesInfo['data_source']; cachedAt: string | null }) {
  if (source === 'live') {
    return (
      <p className="inline-flex items-center gap-2 text-caption text-muted">
        <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-sea" />
        Live from GBIF, WoRMS and Wikipedia
      </p>
    )
  }

  if (source === 'cache') {
    const date = formatDate(cachedAt)
    return (
      <p className="inline-flex items-center gap-2 text-caption text-muted">
        <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-muted/60" />
        {date ? `Saved copy from ${date}` : 'Saved copy'}
      </p>
    )
  }

  return (
    <p className="inline-flex items-center gap-2 text-caption text-muted">
      <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-muted/40" />
      Species information unavailable
    </p>
  )
}

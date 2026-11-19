import { useMemo, useState } from 'react'
import { useParams } from 'react-router-dom'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { Search } from 'lucide-react'
import { Page } from '../components/Page'
import { SpeciesCard } from '../components/SpeciesCard'
import { EmptyState, ErrorState } from '../components/States'
import { SpeciesGridSkeleton } from '../components/Skeletons'
import { useApiQuery } from '../hooks/useApiQuery'
import { useDebouncedValue } from '../hooks/useDebouncedValue'
import { getSpecies } from '../api'
import { formatNumber } from '../lib/format'
import { staggerContainer, staggerItem } from '../motion'

type SortKey = 'reads' | 'alpha'

export default function Species() {
  const { id = '' } = useParams()
  const reduced = useReducedMotion() ?? false
  const { state, reload } = useApiQuery((signal) => getSpecies(id, signal), `species:${id}`)

  const [query, setQuery] = useState('')
  const debouncedQuery = useDebouncedValue(query, 150)
  const [family, setFamily] = useState('all')
  const [sort, setSort] = useState<SortKey>('reads')

  const species = state.status === 'success' ? state.data : []

  const families = useMemo(() => {
    const values = new Set<string>()
    species.forEach((entry) => {
      if (entry.family && entry.family.trim().length > 0) values.add(entry.family)
    })
    return Array.from(values).sort((a, b) => a.localeCompare(b))
  }, [species])

  const effectiveFamily = family !== 'all' && families.includes(family) ? family : 'all'

  const filtered = useMemo(() => {
    const needle = debouncedQuery.trim().toLowerCase()
    const list = species.filter((entry) => {
      if (effectiveFamily !== 'all' && entry.family !== effectiveFamily) return false
      if (needle.length === 0) return true
      const haystacks = [entry.name, entry.common_name ?? ''].map((value) => value.toLowerCase())
      return haystacks.some((value) => value.includes(needle))
    })

    return list.sort((a, b) => {
      // A–Z by the name people know; species without a common name sort by their scientific name.
      if (sort === 'alpha') return (a.common_name ?? a.name).localeCompare(b.common_name ?? b.name)
      if (b.reads !== a.reads) return b.reads - a.reads
      return a.name.localeCompare(b.name)
    })
  }, [species, effectiveFamily, debouncedQuery, sort])

  const filtersActive = debouncedQuery.trim().length > 0 || effectiveFamily !== 'all'

  const clearFilters = (): void => {
    setQuery('')
    setFamily('all')
  }

  return (
    <Page className="pb-24">
      <div className="content pt-8 md:pt-12">
        <header>
          <div className="mt-3 flex flex-wrap items-baseline gap-x-4 gap-y-1">
            <h1 className="font-display text-display text-deep">Species</h1>
            {state.status === 'success' && (
              <span className="text-subhead tabular text-muted">{formatNumber(species.length)}</span>
            )}
          </div>
          <p className="mt-3 text-body text-muted">
            Every species identified in this dataset, with the number of samples it was found in and the model's
            confidence.
          </p>
        </header>

        {state.status === 'loading' && (
          <div className="mt-10">
            <SpeciesGridSkeleton />
          </div>
        )}

        {state.status === 'error' && (
          <div className="mt-8">
            <ErrorState
              title="Species could not be loaded"
              message={state.error.message}
              onRetry={reload}
              action={{ label: 'Back to overview', to: `/d/${encodeURIComponent(id)}/overview` }}
            />
          </div>
        )}

        {state.status === 'success' && species.length === 0 && (
          <div className="mt-8">
            <EmptyState
              title="No species identified"
              description="No sequences in this dataset could be identified to a species in the reference library."
              action={{ label: 'Back to overview', to: `/d/${encodeURIComponent(id)}/overview` }}
            />
          </div>
        )}

        {state.status === 'success' && species.length > 0 && (
          <>
            <div className="mt-8 flex flex-wrap items-center gap-3 border-y border-line py-4">
              <div className="relative min-w-[240px] flex-1">
                <Search
                  size={17}
                  strokeWidth={1.5}
                  className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
                  aria-hidden="true"
                />
                <label htmlFor="species-search" className="sr-only">
                  Search species
                </label>
                <input
                  id="species-search"
                  type="search"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="Search common or scientific name"
                  className="input pl-10"
                  autoComplete="off"
                />
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <label htmlFor="family-filter" className="sr-only">
                  Filter by family
                </label>
                <select
                  id="family-filter"
                  value={effectiveFamily}
                  onChange={(event) => setFamily(event.target.value)}
                  className="input w-auto min-w-[160px]"
                >
                  <option value="all">All families</option>
                  {families.map((entry) => (
                    <option key={entry} value={entry}>
                      {entry}
                    </option>
                  ))}
                </select>

                <label htmlFor="species-sort" className="sr-only">
                  Sort species
                </label>
                <select
                  id="species-sort"
                  value={sort}
                  onChange={(event) => setSort(event.target.value === 'alpha' ? 'alpha' : 'reads')}
                  className="input w-auto min-w-[140px]"
                >
                  <option value="reads">Most DNA</option>
                  <option value="alpha">A–Z</option>
                </select>
              </div>
            </div>

            <div className="mt-4 flex items-center justify-between gap-4">
              <p className="text-caption text-muted" aria-live="polite">
                {filtersActive
                  ? `${formatNumber(filtered.length)} of ${formatNumber(species.length)} species`
                  : `${formatNumber(species.length)} species`}
              </p>
              {filtersActive && (
                <button type="button" onClick={clearFilters} className="btn-quiet text-caption">
                  Clear filters
                </button>
              )}
            </div>

            {filtered.length === 0 ? (
              <div className="mt-6">
                <EmptyState
                  title="No matching species"
                  description="No species match this search and family filter."
                  action={{ label: 'Clear filters', onClick: clearFilters }}
                />
              </div>
            ) : (
              <motion.div
                variants={staggerContainer(reduced)}
                initial="initial"
                animate="animate"
                className="mt-5 grid gap-5 sm:grid-cols-2 xl:grid-cols-3"
              >
                <AnimatePresence initial={false} mode="popLayout">
                  {filtered.map((entry) => (
                    <SpeciesCard
                      key={entry.name}
                      species={entry}
                      datasetId={id}
                      variants={staggerItem(reduced)}
                      staggerItem
                    />
                  ))}
                </AnimatePresence>
              </motion.div>
            )}
          </>
        )}
      </div>
    </Page>
  )
}

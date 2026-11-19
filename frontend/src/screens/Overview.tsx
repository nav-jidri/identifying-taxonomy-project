import { useEffect } from 'react'
import { Link, useParams } from 'react-router-dom'
import { MapPin } from 'lucide-react'
import { Page } from '../components/Page'
import { NumberTile } from '../components/NumberTile'
import { SampleMap, type MapMarker } from '../components/SampleMap'
import { DatasetBadge } from '../components/Badges'
import { EmptyState, ErrorState } from '../components/States'
import { PageSkeleton } from '../components/Skeletons'
import { useApiQuery } from '../hooks/useApiQuery'
import { getOverview, speciesPathName } from '../api'
import { formatNumber } from '../lib/format'
import { rememberDataset } from '../lib/datasets'

export default function Overview() {
  const { id = '' } = useParams()
  const { state, reload } = useApiQuery((signal) => getOverview(id, signal), `overview:${id}`)

  useEffect(() => {
    if (state.status === 'success') rememberDataset(state.data.dataset)
  }, [state])

  if (state.status === 'loading') {
    return (
      <Page>
        <PageSkeleton />
      </Page>
    )
  }

  if (state.status === 'error') {
    return (
      <Page className="pb-24">
        <div className="content py-12">
          <ErrorState
            title="Overview could not be loaded"
            message={state.error.message}
            onRetry={reload}
            action={{ label: 'Upload other data', to: '/datasets' }}
          />
        </div>
      </Page>
    )
  }

  const overview = state.data
  const { dataset, counts, samples, top_species: topSpecies, agreement } = overview

  const markers: MapMarker[] = samples
    .filter((sample) => sample.lat !== null && sample.lon !== null)
    .map((sample) => ({
      id: sample.sample_id,
      lat: sample.lat as number,
      lon: sample.lon as number,
      label: sample.site ?? sample.sample_id,
      detail: [
        sample.site ? sample.sample_id : null,
        sample.date,
        `${formatNumber(sample.reads)} reads`,
      ]
        .filter((part): part is string => part !== null && part.length > 0)
        .join(', '),
      reads: sample.reads,
    }))

  const maxReads = Math.max(1, ...topSpecies.map((species) => species.reads))

  return (
    <Page className="pb-24">
      <div className="content pt-8 md:pt-12">
        <header className="grid grid-cols-12 gap-6">
          <div className="col-span-12 lg:col-span-9">
            <DatasetBadge simulated={dataset.is_simulated} />
            <h1 className="mt-4 font-display text-display text-deep">{dataset.name}</h1>
            {dataset.location && (
              <p className="mt-3 flex items-center gap-2 text-lede text-muted">
                <MapPin size={18} strokeWidth={1.5} aria-hidden="true" />
                {dataset.location}
              </p>
            )}
          </div>
        </header>

        <section aria-label="Key figures" className="mt-10 grid grid-cols-2 border-y border-line lg:grid-cols-4 lg:divide-x lg:divide-line">
          <NumberTile label="Species identified" value={counts.species} />
          <NumberTile label="Identified to genus or family" value={counts.genus_or_family} />
          <NumberTile label="Unknown DNA groups" value={counts.unknown_groups} />
          <NumberTile label="Samples" value={counts.samples} />
        </section>

        <div className="mt-6 grid grid-cols-12 items-start gap-6">
          <section aria-labelledby="map-heading" className="card col-span-12 p-5 md:p-6 lg:col-span-7">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 id="map-heading" className="font-display text-subhead text-deep">
                  Sampling locations
                </h2>
                <p className="mt-1 text-caption text-muted">
                  {markers.length > 0
                    ? `${formatNumber(markers.length)} located samples, circle size shows reads`
                    : 'Samples with coordinates will appear here.'}
                </p>
              </div>
            </div>
            <div className="mt-4">
              <SampleMap
                markers={markers}
                ariaLabel="Map of sampling locations sized by reads"
                height={392}
                emptyMessage="This dataset has no location data"
              />
            </div>
          </section>

          <section aria-labelledby="top-species-heading" className="card col-span-12 p-5 md:p-6 lg:col-span-5">
            <h2 id="top-species-heading" className="font-display text-subhead text-deep">
              Most detected species
            </h2>
            <p className="mt-1 text-caption text-muted">By reads assigned to each species.</p>

            {topSpecies.length === 0 ? (
              <div className="mt-5">
                <EmptyState description="No species were identified in this dataset." />
              </div>
            ) : (
              <ul className="mt-5 space-y-1">
                {topSpecies.map((species) => {
                  const commonName = species.common_name ?? species.name
                  return (
                    <li key={species.name}>
                      <Link
                        to={`/d/${encodeURIComponent(id)}/species/${encodeURIComponent(speciesPathName(species.name))}`}
                        className="group block rounded-control px-2 py-2 transition-colors duration-150 hover:bg-sea-wash/70"
                      >
                        <div className="flex items-baseline justify-between gap-4">
                          <span className="min-w-0">
                            <span className="block truncate text-body font-medium text-deep">{commonName}</span>
                            {species.common_name && (
                              <span className="block truncate text-caption italic text-muted">{species.name}</span>
                            )}
                          </span>
                          <span className="shrink-0 text-caption tabular text-muted">
                            {formatNumber(species.reads)}
                          </span>
                        </div>
                        <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-track">
                          <div
                            className="h-full rounded-full bg-sea/80 transition-colors duration-150 group-hover:bg-sea"
                            style={{ width: `${Math.max(2, (species.reads / maxReads) * 100)}%` }}
                          />
                        </div>
                      </Link>
                    </li>
                  )
                })}
              </ul>
            )}
          </section>
        </div>

        {agreement && (
          <section
            aria-label="Method agreement"
            className="mt-10 border-l-2 border-l-mark pl-5"
          >
            <p className="max-w-3xl text-lede text-deep">
              Our model agrees with {agreement.compared_with} on{' '}
              <span className="tabular font-medium">{formatNumber(agreement.agree)}</span> of{' '}
              <span className="tabular font-medium">{formatNumber(agreement.shared_species_calls)}</span> species both
              identified.
            </p>
            <p className="mt-2 max-w-3xl text-caption text-muted">
              Both methods were applied to the same DNA sequences; this counts how often their species-level calls
              matched.
            </p>
          </section>
        )}
      </div>
    </Page>
  )
}

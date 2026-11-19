import { useParams, Link } from 'react-router-dom'
import { ArrowLeft, Download } from 'lucide-react'
import { Page } from '../components/Page'
import { RevealHeading } from '../components/RevealHeading'
import { NumberTile } from '../components/NumberTile'
import { DatasetBadge } from '../components/Badges'
import { EmptyState, ErrorState } from '../components/States'
import { PageSkeleton } from '../components/Skeletons'
import { useApiQuery } from '../hooks/useApiQuery'
import { getReportSummary, reportDownloadUrl } from '../api'
import { formatDecimal, formatNumber } from '../lib/format'

export default function Report() {
  const { id = '' } = useParams()
  const { state, reload } = useApiQuery((signal) => getReportSummary(id, signal), `report:${id}`)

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
        <div className="content py-10">
          <ErrorState
            title="Report could not be loaded"
            message={state.error.message}
            onRetry={reload}
            action={{ label: 'Back to overview', to: `/d/${encodeURIComponent(id)}/overview` }}
          />
        </div>
      </Page>
    )
  }

  const report = state.data
  const { dataset, counts, top_species: topSpecies, unknown_groups: unknownGroups, diversity } = report
  const hasDiversity = diversity.length > 0

  return (
    <Page className="pb-24">
      <div className="content pt-8 md:pt-10">
        <div className="no-print flex flex-wrap items-center justify-between gap-4">
          <Link to={`/d/${encodeURIComponent(id)}/overview`} className="btn-quiet text-caption">
            <ArrowLeft size={14} strokeWidth={1.75} aria-hidden="true" />
            Back to overview
          </Link>
          <div className="flex flex-wrap items-center gap-2">
            <a href={reportDownloadUrl(id, 'pdf')} className="btn-secondary" download>
              <Download size={16} strokeWidth={1.5} aria-hidden="true" />
              Download PDF
            </a>
            <a href={reportDownloadUrl(id, 'csv')} className="btn-secondary" download>
              <Download size={16} strokeWidth={1.5} aria-hidden="true" />
              Download CSV
            </a>
            <button type="button" onClick={() => window.print()} className="btn-primary">
              Print
            </button>
          </div>
        </div>

        <header className="mt-8 border-b border-line pb-8">
          <p className="eyebrow">eDNA biodiversity report</p>
          <h1 className="mt-3 max-w-3xl font-display text-display text-deep">
            {dataset.name}
          </h1>
          {dataset.location && <p className="mt-2 text-lede text-muted">{dataset.location}</p>}
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <DatasetBadge simulated={dataset.is_simulated} />
            <span className="text-caption text-muted">
              {formatNumber(dataset.n_samples)} samples, {formatNumber(dataset.n_asvs)} DNA sequences
            </span>
          </div>
        </header>

        <section aria-labelledby="report-figures" className="mt-8 print-block">
          <h2 id="report-figures" className="sr-only">
            Key figures
          </h2>
          <div className="grid grid-cols-2 border-y border-line lg:grid-cols-4 lg:divide-x lg:divide-line">
            <NumberTile label="Species identified" value={counts.species} />
            <NumberTile label="Identified to genus or family" value={counts.genus_or_family} />
            <NumberTile label="Unknown DNA groups" value={counts.unknown_groups} />
            <NumberTile label="Samples" value={counts.samples} />
          </div>
        </section>

        <section aria-labelledby="report-species" className="mt-10 print-block">
          <RevealHeading id="report-species" className="font-display text-section text-deep">
            Species detected
          </RevealHeading>
          {topSpecies.length === 0 ? (
            <div className="mt-4">
              <EmptyState description="No species were identified in this dataset." />
            </div>
          ) : (
            <div className="card mt-4 overflow-x-auto">
              <table className="w-full min-w-[560px] border-collapse text-body">
                <caption className="sr-only">Species detected, with samples and reads</caption>
                <thead>
                  <tr className="border-b border-line text-left text-caption text-muted">
                    <th scope="col" className="px-5 py-3 font-medium">
                      Species
                    </th>
                    <th scope="col" className="px-4 py-3 text-right font-medium">
                      Samples
                    </th>
                    <th scope="col" className="px-5 py-3 text-right font-medium">
                      Reads
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {topSpecies.map((species) => (
                    <tr key={species.name} className="border-b border-line last:border-b-0">
                      <th scope="row" className="px-5 py-3 text-left font-normal">
                        <span className="block text-ink">
                          {species.common_name ?? <span className="italic">{species.name}</span>}
                        </span>
                        {species.common_name && (
                          <span className="block text-caption italic text-muted">{species.name}</span>
                        )}
                      </th>
                      <td className="px-4 py-3 text-right tabular text-ink">{formatNumber(species.n_samples)}</td>
                      <td className="px-5 py-3 text-right tabular text-ink">{formatNumber(species.reads)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section aria-labelledby="report-unknown" className="mt-10 print-block">
          <RevealHeading id="report-unknown" className="font-display text-section text-deep">
            Unknown DNA groups
          </RevealHeading>
          {unknownGroups.length === 0 ? (
            <div className="mt-4">
              <EmptyState description="No unknown DNA groups were reported for this dataset." />
            </div>
          ) : (
            <div className="card mt-4 overflow-x-auto">
              <table className="w-full min-w-[520px] border-collapse text-body">
                <caption className="sr-only">Unknown DNA groups, with sequences and reads</caption>
                <thead>
                  <tr className="border-b border-line text-left text-caption text-muted">
                    <th scope="col" className="px-5 py-3 font-medium">
                      Group
                    </th>
                    <th scope="col" className="px-4 py-3 text-right font-medium">
                      Sequences
                    </th>
                    <th scope="col" className="px-5 py-3 text-right font-medium">
                      Reads
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {unknownGroups.map((group, index) => (
                    <tr key={`${group.label}-${index}`} className="border-b border-line last:border-b-0">
                      <th scope="row" className="px-5 py-3 text-left font-normal text-ink">
                        {group.label}
                      </th>
                      <td className="px-4 py-3 text-right tabular text-ink">{formatNumber(group.n_asvs)}</td>
                      <td className="px-5 py-3 text-right tabular text-ink">{formatNumber(group.reads)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section aria-labelledby="report-diversity" className="mt-10 print-block">
          <RevealHeading id="report-diversity" className="font-display text-section text-deep">
            Diversity by sample
          </RevealHeading>
          {!hasDiversity ? (
            <div className="mt-4">
              <EmptyState description="No diversity values were reported for this dataset." />
            </div>
          ) : (
            <div className="card mt-4 overflow-x-auto">
              <table className="w-full min-w-[760px] border-collapse text-body">
                <caption className="sr-only">
                  Diversity estimates by sample for our model and the probabilistic estimate
                </caption>
                <thead>
                  <tr className="border-b border-line text-caption text-muted">
                    <th scope="col" rowSpan={2} className="px-5 py-2.5 text-left align-bottom font-medium">
                      Sample
                    </th>
                    <th scope="colgroup" colSpan={3} className="border-l border-line px-4 py-2 text-center font-medium">
                      Our model
                    </th>
                    <th scope="colgroup" colSpan={3} className="border-l border-line px-4 py-2 text-center font-medium">
                      Probabilistic estimate
                    </th>
                  </tr>
                  <tr className="border-b border-line text-caption text-muted">
                    {['Species', 'Shannon', 'Simpson', 'Species', 'Shannon', 'Simpson'].map((label, index) => (
                      <th
                        key={`${label}-${index}`}
                        scope="col"
                        className={`px-3 py-2 text-right font-medium ${index === 0 || index === 3 ? 'border-l border-line' : ''}`}
                      >
                        {label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {diversity.map((sample) => (
                    <tr key={sample.sample_id} className="border-b border-line last:border-b-0">
                      <th scope="row" className="px-5 py-3 text-left font-normal text-ink">
                        {sample.sample_id}
                      </th>
                      <td className="border-l border-line px-3 py-3 text-right tabular">
                        {formatNumber(sample.our_model.richness)}
                      </td>
                      <td className="px-3 py-3 text-right tabular">{formatDecimal(sample.our_model.shannon)}</td>
                      <td className="px-3 py-3 text-right tabular">{formatDecimal(sample.our_model.simpson)}</td>
                      <td className="border-l border-line px-3 py-3 text-right tabular">
                        {formatNumber(sample.probabilistic.richness)}
                      </td>
                      <td className="px-3 py-3 text-right tabular">{formatDecimal(sample.probabilistic.shannon)}</td>
                      <td className="px-3 py-3 text-right tabular">{formatDecimal(sample.probabilistic.simpson)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <footer className="mt-12 border-t border-line pt-6 text-caption text-muted print-block">
          <p>Species information from GBIF, WoRMS and Wikipedia. Read counts are an approximate measure of abundance.</p>
        </footer>
      </div>
    </Page>
  )
}

import { useMemo, useState } from 'react'
import { useParams } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { Page } from '../components/Page'
import { SampleMap, type MapMarker } from '../components/SampleMap'
import { ChartTooltip } from '../components/ChartTooltip'
import { EmptyState, ErrorState } from '../components/States'
import { PageSkeleton } from '../components/Skeletons'
import { useApiQuery } from '../hooks/useApiQuery'
import { getBiodiversity } from '../api'
import { formatDecimal, formatNumber, mixHex } from '../lib/format'
import { easingState } from '../motion'

const METRICS = [
  {
    key: 'richness',
    label: 'Number of species',
    axis: 'Number of species',
    description: 'How many species each sample contains.',
  },
  {
    key: 'shannon',
    label: 'Shannon diversity',
    axis: 'Shannon index (H′)',
    description: 'Higher when many species are present and they are evenly represented.',
  },
  {
    key: 'simpson',
    label: 'Simpson diversity',
    axis: 'Simpson index (1 − D)',
    description: 'The chance that two sequences drawn at random belong to different species.',
  },
] as const

type MetricKey = (typeof METRICS)[number]['key']

const SERIES = [
  { key: 'our_model', label: 'Our model', color: 'rgb(var(--c-mark))' },
  { key: 'probabilistic', label: 'Probabilistic estimate', color: 'rgb(var(--c-deep))' },
  { key: 'mmseqs2', label: 'MMseqs2', color: 'rgb(var(--c-faint))' },
  { key: 'blast', label: 'BLAST', color: 'rgb(var(--c-slate))' },
] as const

type SeriesKey = (typeof SERIES)[number]['key']

const truthColor = 'rgb(var(--c-ink))'

/** Sequential sea scale for the sample map. */
function tealScale(t: number): string {
  return mixHex('#D3E4EC', '#163F55', t)
}

export default function Biodiversity() {
  const { id = '' } = useParams()
  const reduced = useReducedMotion() ?? false
  const { state, reload } = useApiQuery((signal) => getBiodiversity(id, signal), `biodiversity:${id}`)

  const [metric, setMetric] = useState<MetricKey>('richness')
  const [activeSeries, setActiveSeries] = useState<SeriesKey | null>(null)
  const [activeSample, setActiveSample] = useState<string | null>(null)
  const [focusSample, setFocusSample] = useState<string | null>(null)

  const selected = METRICS.find((entry) => entry.key === metric) ?? METRICS[0]

  const samples = state.status === 'success' ? state.data.samples : []

  const rows = useMemo(() => {
    return samples.map((sample) => ({
      sample_id: sample.sample_id,
      our_model: sample.values.our_model[metric],
      probabilistic: sample.values.probabilistic[metric],
      mmseqs2: sample.values.mmseqs2[metric],
      blast: sample.values.blast[metric],
      truth: sample.truth ? sample.truth[metric] : null,
    }))
  }, [samples, metric])

  const values = rows.map((row) => row.our_model)
  const min = values.length > 0 ? Math.min(...values) : 0
  const max = values.length > 0 ? Math.max(...values) : 0

  const markers: MapMarker[] = useMemo(() => {
    return samples
      .filter((sample) => sample.lat !== null && sample.lon !== null)
      .map((sample) => {
        const value = sample.values.our_model[metric]
        const t = max === min ? 0.55 : (value - min) / (max - min)
        return {
          id: sample.sample_id,
          lat: sample.lat as number,
          lon: sample.lon as number,
          label: sample.sample_id,
          detail: `${selected.label}: ${formatMetric(value, metric)}`,
          reads: null,
          tone: tealScale(t),
        }
      })
  }, [samples, metric, min, max, selected.label])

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
            title="Biodiversity could not be loaded"
            message={state.error.message}
            onRetry={reload}
            action={{ label: 'Back to overview', to: `/d/${encodeURIComponent(id)}/overview` }}
          />
        </div>
      </Page>
    )
  }

  const biodiversity = state.data
  const hasTruth = biodiversity.has_truth && samples.some((sample) => sample.truth !== null)

  return (
    <Page className="pb-24">
      <div className="content pt-8 md:pt-12">
        <header>
          <h1 className="mt-3 font-display text-display text-deep">Biodiversity</h1>
          <p className="mt-4 text-lede text-muted">
            Compare how diverse each sample is — and see how the answer changes when uncertain sequences are counted
            differently.
          </p>
        </header>

        {samples.length === 0 ? (
          <div className="mt-8">
            <EmptyState
              title="No diversity estimates"
              description="This dataset has no samples with diversity values."
              action={{ label: 'Back to overview', to: `/d/${encodeURIComponent(id)}/overview` }}
            />
          </div>
        ) : (
          <>
            <div className="mt-8 border-y border-line py-5">
              <div
                className="inline-flex flex-wrap rounded-control border border-line bg-track p-1"
                role="group"
                aria-label="Biodiversity metric"
              >
                {METRICS.map((entry) => {
                  const active = entry.key === metric
                  return (
                    <button
                      key={entry.key}
                      type="button"
                      onClick={() => setMetric(entry.key)}
                      aria-pressed={active}
                      title={entry.description}
                      className={`relative rounded-[6px] px-3.5 py-2 text-caption font-medium transition-colors duration-150 ${
                        active ? 'text-deep' : 'text-muted hover:text-deep'
                      }`}
                    >
                      {active && (
                        <motion.span
                          layoutId="metric-thumb"
                          className="absolute inset-0 rounded-[6px] border border-line bg-surface"
                          transition={{ duration: 0.2, ease: easingState }}
                          aria-hidden="true"
                        />
                      )}
                      <span className="relative z-10">{entry.label}</span>
                    </button>
                  )
                })}
              </div>
              <p className="mt-3 text-caption text-muted">{selected.description}</p>
            </div>

            <section aria-labelledby="diversity-chart-heading" className="card mt-6 p-5 md:p-6">
              <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                  <h2 id="diversity-chart-heading" className="font-display text-subhead text-deep">
                    {selected.label} by sample
                  </h2>
                  <p className="mt-1 text-caption text-muted">
                    Hover a sample to highlight it on the map.
                  </p>
                </div>
                {hasTruth && (
                  <p className="flex items-center gap-2 text-caption text-muted">
                    <span
                      aria-hidden="true"
                      className="h-2 w-2 rotate-45"
                      style={{ backgroundColor: truthColor }}
                    />
                    Simulated dataset: the true value is known
                  </p>
                )}
              </div>

              <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2">
                {SERIES.map((series) => (
                  <span key={series.key} className="flex items-center gap-1.5 text-caption text-muted">
                    <span
                      aria-hidden="true"
                      className="h-2.5 w-2.5 rounded-[2px]"
                      style={{ backgroundColor: series.color }}
                    />
                    {series.label}
                  </span>
                ))}
                {hasTruth && (
                  <span className="flex items-center gap-1.5 text-caption text-muted">
                    <span aria-hidden="true" className="h-2 w-2 rotate-45" style={{ backgroundColor: truthColor }} />
                    True value
                  </span>
                )}
              </div>

              <div className="mt-5 h-[360px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart
                    data={rows}
                    margin={{ top: 8, right: 12, bottom: 44, left: 8 }}
                    onMouseMove={(next: { activeLabel?: unknown }) => {
                      setActiveSample(
                        next.activeLabel !== undefined && next.activeLabel !== null
                          ? String(next.activeLabel)
                          : null,
                      )
                    }}
                    onMouseLeave={() => {
                      setActiveSample(null)
                      setActiveSeries(null)
                    }}
                  >
                    <CartesianGrid vertical={false} stroke="rgb(var(--c-line))" />
                    <XAxis
                      dataKey="sample_id"
                      tickLine={false}
                      axisLine={{ stroke: 'rgb(var(--c-line))' }}
                      tick={{ fill: 'rgb(var(--c-muted))', fontSize: 12 }}
                      interval={rows.length > 10 ? 'preserveStartEnd' : 0}
                      label={{
                        value: 'Sample',
                        position: 'insideBottom',
                        offset: -28,
                        fill: 'rgb(var(--c-muted))',
                        fontSize: 12,
                      }}
                    />
                    <YAxis
                      tickLine={false}
                      axisLine={false}
                      tick={{ fill: 'rgb(var(--c-muted))', fontSize: 12 }}
                      width={56}
                      label={{
                        value: selected.axis,
                        angle: -90,
                        position: 'insideLeft',
                        fill: 'rgb(var(--c-muted))',
                        fontSize: 12,
                        style: { textAnchor: 'middle' },
                      }}
                    />
                    <Tooltip
                      cursor={{ fill: 'rgb(var(--c-sea) / 0.1)' }}
                      content={<ChartTooltip digits={metric === 'richness' ? 0 : 2} />}
                    />
                    {SERIES.map((series) => (
                      <Bar
                        key={series.key}
                        dataKey={series.key}
                        name={series.label}
                        fill={series.color}
                        fillOpacity={activeSeries !== null && activeSeries !== series.key ? 0.3 : 1}
                        radius={[2, 2, 0, 0]}
                        maxBarSize={28}
                        isAnimationActive={!reduced}
                        animationDuration={450}
                        onMouseEnter={() => setActiveSeries(series.key)}
                      />
                    ))}
                    {hasTruth && (
                      <Scatter
                        data={rows}
                        dataKey="truth"
                        name="True value"
                        fill={truthColor}
                        shape="diamond"
                        isAnimationActive={false}
                      />
                    )}
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </section>

            <div className="mt-6 grid grid-cols-12 items-start gap-6">
              <section aria-labelledby="diversity-map-heading" className="card col-span-12 p-5 md:p-6 lg:col-span-7">
                <h2 id="diversity-map-heading" className="font-display text-subhead text-deep">
                  Samples coloured by {selected.label.toLowerCase()}
                </h2>
                <p className="mt-1 text-caption text-muted">Sequential scale from lower to higher values.</p>
                <div className="mt-4">
                  <SampleMap
                    markers={markers}
                    activeId={activeSample}
                    focusId={focusSample}
                    onHover={setActiveSample}
                    onSelect={(sampleId) => {
                      setActiveSample(sampleId)
                      setFocusSample(sampleId)
                    }}
                    ariaLabel={`Map of samples coloured by ${selected.label}`}
                    height={360}
                    emptyMessage="This dataset has no location data"
                    legend={
                      <div className="flex items-center gap-2">
                        <span className="tabular">{formatMetric(min, metric)}</span>
                        <span
                          aria-hidden="true"
                          className="h-2 w-24 rounded-full"
                          style={{ backgroundImage: 'linear-gradient(90deg, #D3E4EC 0%, #163F55 100%)' }}
                        />
                        <span className="tabular">{formatMetric(max, metric)}</span>
                      </div>
                    }
                  />
                </div>
              </section>

              <section aria-labelledby="why-estimates-heading" className="col-span-12 lg:col-span-5">
                <div className="card p-5 md:p-6">
                  <h2 id="why-estimates-heading" className="font-display text-subhead text-deep">
                    Why two estimates?
                  </h2>
                  <p className="mt-3 text-body text-muted">
                    The standard estimate counts only confident identifications, so one uncertain but very common
                    sequence can change it a lot. The probabilistic estimate includes every sequence in proportion to
                    how likely each species is.
                  </p>
                </div>
                <div className="card mt-4 p-5 md:p-6">
                  <h3 className="font-display text-subhead text-deep">How to read this</h3>
                  <dl className="mt-3 space-y-3 text-caption">
                    <div>
                      <dt className="font-medium text-deep">Species richness</dt>
                      <dd className="mt-0.5 text-muted">A simple count of distinct species per sample.</dd>
                    </div>
                    <div>
                      <dt className="font-medium text-deep">Shannon index</dt>
                      <dd className="mt-0.5 text-muted">Rises with species count and with evenness.</dd>
                    </div>
                    <div>
                      <dt className="font-medium text-deep">Simpson index</dt>
                      <dd className="mt-0.5 text-muted">
                        The probability two random sequences are different species.
                      </dd>
                    </div>
                  </dl>
                </div>
              </section>
            </div>
          </>
        )}
      </div>
    </Page>
  )
}

function formatMetric(value: number, metric: MetricKey): string {
  return metric === 'richness' ? formatNumber(value) : formatDecimal(value, 2)
}

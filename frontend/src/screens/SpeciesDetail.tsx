import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import { ArrowLeft, Check, ChevronRight, ExternalLink } from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { Page } from '../components/Page'
import { RevealHeading } from '../components/RevealHeading'
import { SpeciesPhoto } from '../components/SpeciesPhoto'
import { SourceLabel } from '../components/SourceLabel'
import { ChartTooltip } from '../components/ChartTooltip'
import { SampleMap, type MapMarker } from '../components/SampleMap'
import { EmptyState, ErrorState } from '../components/States'
import { DetailSkeleton } from '../components/Skeletons'
import { IucnBadge, Tag, VerifiedTag } from '../components/Badges'
import { useApiQuery } from '../hooks/useApiQuery'
import { getSpeciesDetail } from '../api'
import { formatNumber, formatPercent, hostName, percentWidth } from '../lib/format'
import { easingEntrance, seriesColor } from '../motion'
import type { SpeciesDetail as SpeciesDetailData } from '../types'

const SECTIONS = [
  { id: 'about', label: 'About' },
  { id: 'records', label: 'Worldwide records' },
  { id: 'dataset', label: 'In this dataset' },
  { id: 'confidence', label: 'Confidence' },
  { id: 'links', label: 'Links' },
]

const HABITATS = [
  { key: 'marine', label: 'Marine' },
  { key: 'brackish', label: 'Brackish' },
  { key: 'freshwater', label: 'Freshwater' },
] as const

function Breadcrumb({ info }: { info: SpeciesDetailData['info'] }) {
  const parts = [info.class, info.order, info.family].filter(
    (part): part is string => part !== null && part.trim().length > 0,
  )
  if (parts.length === 0) {
    return <p className="text-caption text-muted">Taxonomy not recorded</p>
  }
  return (
    <nav aria-label="Taxonomy" className="flex flex-wrap items-center gap-1.5 text-caption text-muted">
      {parts.map((part, index) => (
        <span key={`${part}-${index}`} className="flex items-center gap-1.5">
          {index > 0 && <ChevronRight size={12} strokeWidth={1.5} className="text-muted/50" aria-hidden="true" />}
          {part}
        </span>
      ))}
    </nav>
  )
}

export default function SpeciesDetail() {
  const { id = '', name = '' } = useParams()
  const reduced = useReducedMotion() ?? false
  const { state, reload } = useApiQuery(
    (signal) => getSpeciesDetail(id, name, signal),
    `species-detail:${id}:${name}`,
  )

  const [activeSection, setActiveSection] = useState('about')
  const [activeSample, setActiveSample] = useState<string | null>(null)
  const [focusSample, setFocusSample] = useState<string | null>(null)

  const detail = state.status === 'success' ? state.data : null

  useEffect(() => {
    if (!detail) return
    const ids = SECTIONS.map((section) => section.id)
    let frame = 0

    const update = (): void => {
      frame = 0
      const line = 170
      let current = ids[0]
      for (const id of ids) {
        const element = document.getElementById(id)
        if (element && element.getBoundingClientRect().top <= line) current = id
      }
      const atBottom =
        window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4
      if (atBottom) current = ids[ids.length - 1]
      setActiveSection(current)
    }

    const onScroll = (): void => {
      if (frame === 0) frame = window.requestAnimationFrame(update)
    }

    update()
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onScroll)
    return () => {
      if (frame !== 0) window.cancelAnimationFrame(frame)
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onScroll)
    }
  }, [detail])

  const chartData = useMemo(() => {
    if (!detail) return []
    return [...detail.in_dataset.samples]
      .sort((a, b) => b.reads - a.reads)
      .map((sample) => ({ sample_id: sample.sample_id, reads: sample.reads }))
  }, [detail])

  if (state.status === 'loading') {
    return (
      <Page>
        <DetailSkeleton />
      </Page>
    )
  }

  if (state.status === 'error') {
    return (
      <Page className="pb-24">
        <div className="content py-10">
          <Link to={`/d/${encodeURIComponent(id)}/species`} className="btn-quiet mb-6">
            <ArrowLeft size={16} strokeWidth={1.75} aria-hidden="true" />
            All species
          </Link>
          <ErrorState
            title="Species information could not be loaded"
            message={state.error.message}
            onRetry={reload}
          />
        </div>
      </Page>
    )
  }

  const { info, in_dataset: inDataset } = state.data
  const commonName = info.common_names[0] ?? null
  const displayName = commonName ?? info.name
  const creditHost = hostName(info.image_credit_url)
  const habitatTags = HABITATS.filter((habitat) => info.habitat[habitat.key] === true)
  const linkEntries = [
    { label: 'GBIF', url: info.links.gbif },
    { label: 'WoRMS', url: info.links.worms },
    { label: 'Wikipedia', url: info.links.wikipedia },
    { label: 'FishBase', url: info.links.fishbase },
  ].filter((entry): entry is { label: string; url: string } => entry.url !== null && entry.url.length > 0)

  const markers: MapMarker[] = inDataset.samples
    .filter((sample) => sample.lat !== null && sample.lon !== null)
    .map((sample) => ({
      id: sample.sample_id,
      lat: sample.lat as number,
      lon: sample.lon as number,
      label: sample.sample_id,
      detail: `${formatNumber(sample.reads)} reads`,
      reads: sample.reads,
    }))

  const maxCountryRecords = Math.max(1, ...info.top_countries.map((country) => country.records))

  return (
    <Page className="pb-24">
      <div className="content pt-6">
        <Link to={`/d/${encodeURIComponent(id)}/species`} className="btn-quiet no-print">
          <ArrowLeft size={16} strokeWidth={1.75} aria-hidden="true" />
          All species
        </Link>

        <div className="mt-6 grid grid-cols-12 gap-6 lg:gap-10">
          <div className="col-span-12 lg:col-span-5">
            <SpeciesPhoto
              src={info.image_url}
              alt={`${displayName} (${info.name})`}
              family={info.family}
              className="aspect-[4/3] w-full rounded-card border border-line"
              layoutId={`species-photo-${info.name}`}
            />
            {info.image_url && info.image_credit_url && (
              <a
                href={info.image_credit_url}
                target="_blank"
                rel="noreferrer noopener"
                className="mt-2.5 inline-flex items-center gap-1.5 text-caption text-muted underline decoration-line underline-offset-4 transition-colors hover:text-sea"
              >
                Photo: {creditHost ?? 'source'}
                <ExternalLink size={12} strokeWidth={1.5} aria-hidden="true" />
              </a>
            )}
          </div>

          <div className="col-span-12 lg:col-span-7">
            <Breadcrumb info={info} />

            <motion.h1
              layoutId={`species-name-${info.name}`}
              className="mt-4 max-w-[20ch] font-display text-display text-deep"
            >
              {displayName}
            </motion.h1>
            {commonName && <p className="mt-2 text-subhead italic text-muted">{info.name}</p>}
            {!commonName && <p className="mt-2 text-caption text-muted">No common name recorded</p>}
            {info.also_known_as && (
              <p className="mt-2 text-body text-muted">Also known as {info.also_known_as}</p>
            )}

            <div className="mt-5 flex flex-wrap items-center gap-2">
              {habitatTags.length > 0 ? (
                habitatTags.map((habitat) => <Tag key={habitat.key}>{habitat.label}</Tag>)
              ) : (
                <Tag>Habitat not recorded</Tag>
              )}
              <IucnBadge status={info.iucn} />
            </div>

            <div className="mt-5">
              <SourceLabel source={info.data_source} cachedAt={info.cached_at} />
            </div>

            <div className="mt-6 grid max-w-lg grid-cols-2 gap-4 border-t border-line pt-5">
              <div>
                <p className="text-caption text-muted">Reads in this dataset</p>
                <p className="mt-1 font-display text-subhead text-deep tabular">
                  {formatNumber(inDataset.total_reads)}
                </p>
              </div>
              <div>
                <p className="text-caption text-muted">Samples</p>
                <p className="mt-1 font-display text-subhead text-deep tabular">
                  {formatNumber(inDataset.samples.length)}
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>

      <nav aria-label="Species sections" className="no-print sticky top-16 z-30 mt-10 border-y border-line bg-page">
        <div className="content flex gap-6 overflow-x-auto py-3 [scrollbar-width:none]">
          {SECTIONS.map((section) => (
            <a
              key={section.id}
              href={`#${section.id}`}
              aria-current={activeSection === section.id ? 'location' : undefined}
              className={`shrink-0 border-b-2 pb-1 text-caption font-medium transition-colors duration-150 ${
                activeSection === section.id
                  ? 'border-sea text-deep'
                  : 'border-transparent text-muted hover:text-deep'
              }`}
            >
              {section.label}
            </a>
          ))}
        </div>
      </nav>

      <div className="content">
        <section id="about" aria-labelledby="about-heading" className="section-anchor pt-10">
          <RevealHeading id="about-heading" className="font-display text-section text-deep">
            About
          </RevealHeading>
          {info.description ? (
            <>
              <p className="mt-4 max-w-3xl whitespace-pre-line text-body leading-7 text-ink">{info.description}</p>
              {(info.links.wikipedia || info.description_source) && (
                <p className="mt-3 text-caption text-muted">
                  Source:{' '}
                  {info.links.wikipedia ? (
                    <a
                      href={info.links.wikipedia}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="link-quiet"
                    >
                      {info.description_source ?? 'Wikipedia'}
                    </a>
                  ) : (
                    (info.description_source ?? 'Wikipedia')
                  )}
                </p>
              )}
            </>
          ) : (
            <p className="mt-4 text-body text-muted">No description available</p>
          )}
        </section>

        <section id="records" aria-labelledby="records-heading" className="section-anchor pt-12">
          <RevealHeading id="records-heading" className="font-display text-section text-deep">
            Worldwide records
          </RevealHeading>
          <div className="card mt-5 p-5 md:p-6">
            <div className="flex flex-wrap items-baseline justify-between gap-3">
              <h3 className="font-display text-subhead text-deep">Countries with the most records (GBIF)</h3>
              {info.links.gbif && (
                <a
                  href={info.links.gbif}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="link-quiet text-caption"
                >
                  View on GBIF
                  <ExternalLink size={13} strokeWidth={1.5} aria-hidden="true" />
                </a>
              )}
            </div>

            {info.top_countries.length > 0 ? (
              <ul className="mt-5 space-y-3.5">
                {info.top_countries.map((country) => (
                  <li key={country.country}>
                    <div className="flex items-baseline justify-between gap-4">
                      <span className="truncate text-body text-ink">{country.country}</span>
                      <span className="shrink-0 text-caption tabular text-muted">{formatNumber(country.records)}</span>
                    </div>
                    <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-track">
                      <motion.div
                        className="h-full rounded-full bg-sea/70"
                        initial={{ width: 0 }}
                        whileInView={{ width: `${(country.records / maxCountryRecords) * 100}%` }}
                        viewport={{ once: true }}
                        transition={{ duration: 0.45, ease: easingEntrance }}
                      />
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-5 text-body text-muted">No country-level records are available for this species.</p>
            )}

            <div className="mt-6 flex flex-wrap items-baseline justify-between gap-3 border-t border-line pt-4 text-caption text-muted">
              <span>
                Total occurrence records:{' '}
                <span className="tabular font-medium text-deep">
                  {info.occurrence_count === null ? 'not recorded' : formatNumber(info.occurrence_count)}
                </span>
              </span>
              <span>Source: GBIF occurrence data</span>
            </div>
          </div>
        </section>

        <section id="dataset" aria-labelledby="dataset-heading" className="section-anchor pt-12">
          <RevealHeading id="dataset-heading" className="font-display text-section text-deep">
            In this dataset
          </RevealHeading>
          <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-2 text-caption text-muted">
            <span>
              <span className="tabular font-medium text-deep">{formatNumber(inDataset.total_reads)}</span> reads
            </span>
            <span>
              Found in <span className="tabular font-medium text-deep">{formatNumber(inDataset.samples.length)}</span>{' '}
              samples
            </span>
            {inDataset.verified && <VerifiedTag />}
          </div>

          {inDataset.samples.length === 0 ? (
            <div className="mt-5">
              <EmptyState description="This species was not recorded in any sample of this dataset." />
            </div>
          ) : (
            <div className="mt-5 grid grid-cols-12 items-start gap-6">
              <div className="card col-span-12 p-4 md:p-5 lg:col-span-6">
                <h3 className="font-display text-subhead text-deep">Where it was found</h3>
                <p className="mt-1 text-caption text-muted">Marker size shows reads at each sample.</p>
                <div className="mt-4">
                  <SampleMap
                    markers={markers}
                    activeId={activeSample}
                    focusId={focusSample}
                    onHover={setActiveSample}
                    onSelect={(sampleId) => {
                      setFocusSample(sampleId)
                      setActiveSample(sampleId)
                    }}
                    ariaLabel={`Sampling locations where ${info.name} was detected`}
                    height={320}
                    emptyMessage="This species has no located samples."
                  />
                </div>
              </div>

              <div className="card col-span-12 p-4 md:p-5 lg:col-span-6">
                <h3 className="font-display text-subhead text-deep">Reads per sample</h3>
                <p className="mt-1 text-caption text-muted">Hover to link with the map.</p>
                <div className="mt-4 h-[320px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={chartData}
                      layout="vertical"
                      margin={{ top: 4, right: 56, bottom: 28, left: 4 }}
                      onMouseMove={(next: { activeLabel?: unknown }) => {
                        setActiveSample(
                          next.activeLabel !== undefined && next.activeLabel !== null
                            ? String(next.activeLabel)
                            : null,
                        )
                      }}
                      onMouseLeave={() => setActiveSample(null)}
                    >
                      <CartesianGrid horizontal={false} stroke="rgb(var(--c-line))" />
                      <XAxis
                        type="number"
                        dataKey="reads"
                        tickLine={false}
                        axisLine={{ stroke: 'rgb(var(--c-line))' }}
                        tick={{ fill: 'rgb(var(--c-muted))', fontSize: 12 }}
                        label={{
                          value: 'Reads',
                          position: 'insideBottom',
                          offset: -14,
                          fill: 'rgb(var(--c-muted))',
                          fontSize: 12,
                        }}
                      />
                      <YAxis
                        type="category"
                        dataKey="sample_id"
                        width={104}
                        tickLine={false}
                        axisLine={false}
                        tick={{ fill: 'rgb(var(--c-ink))', fontSize: 12 }}
                      />
                      <Tooltip
                        cursor={{ fill: 'rgb(var(--c-sea) / 0.1)' }}
                        content={<ChartTooltip suffix=" reads" />}
                      />
                      <Bar
                        dataKey="reads"
                        name="Reads"
                        barSize={20}
                        radius={[0, 4, 4, 0]}
                        isAnimationActive={!reduced}
                        animationDuration={450}
                        onMouseLeave={() => setActiveSample(null)}
                      >
                        {chartData.map((sample) => (
                          <Cell
                            key={sample.sample_id}
                            fill={activeSample === sample.sample_id ? 'rgb(var(--c-deep))' : 'rgb(var(--c-sea))'}
                            cursor="pointer"
                            onClick={() => setFocusSample(sample.sample_id)}
                          />
                        ))}
                        <LabelList
                          dataKey="reads"
                          position="right"
                          formatter={(value: number | string) => formatNumber(Number(value))}
                          fill="rgb(var(--c-muted))"
                          fontSize={12}
                        />
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          )}
        </section>

        <section id="confidence" aria-labelledby="confidence-heading" className="section-anchor pt-12">
          <RevealHeading id="confidence-heading" className="font-display text-section text-deep">
            Confidence
          </RevealHeading>

          <div className="mt-5 grid grid-cols-12 gap-6">
            <div className="card col-span-12 flex flex-col p-5 md:p-6 lg:col-span-4">
              <p className="eyebrow">Our model</p>
              <p className="mt-4 font-display text-[60px] leading-none text-deep tabular">
                {formatPercent(inDataset.confidence)}
              </p>
              <div className="mt-4 h-1.5 w-full overflow-hidden rounded-full bg-track">
                <motion.div
                  className="h-full rounded-full bg-sea"
                  initial={{ width: 0 }}
                  whileInView={{ width: `${percentWidth(inDataset.confidence)}%` }}
                  viewport={{ once: true }}
                  transition={{ duration: 0.45, ease: easingEntrance }}
                />
              </div>
              <p className="mt-4 text-body text-muted">
                The model is {formatPercent(inDataset.confidence)} confident that this DNA came from{' '}
                <span className="italic text-ink">{info.name}</span>.
              </p>
              {inDataset.verified && (
                <p className="mt-4">
                  <VerifiedTag />
                </p>
              )}
            </div>

            <div className="card col-span-12 overflow-x-auto p-5 md:p-6 lg:col-span-8">
              <h3 className="font-display text-subhead text-deep">What other methods called</h3>
              {inDataset.other_methods.length === 0 ? (
                <p className="mt-4 text-body text-muted">No comparison calls are available for this DNA.</p>
              ) : (
                <table className="mt-4 w-full min-w-[520px] border-collapse text-body">
                  <caption className="sr-only">Comparison of methods for this DNA sequence</caption>
                  <thead>
                    <tr className="border-b border-line text-left text-caption text-muted">
                      <th scope="col" className="py-2.5 pr-4 font-medium">
                        Method
                      </th>
                      <th scope="col" className="px-4 py-2.5 font-medium">
                        Call
                      </th>
                      <th scope="col" className="px-4 py-2.5 font-medium">
                        Rank
                      </th>
                      <th scope="col" className="px-4 py-2.5 text-right font-medium">
                        Identity
                      </th>
                      <th scope="col" className="pl-4 py-2.5 text-right font-medium">
                        Agreement
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {inDataset.other_methods.map((entry, index) => (
                      <tr key={`${entry.method}-${index}`} className="border-b border-line last:border-b-0">
                        <th scope="row" className="py-3 pr-4 text-left font-medium text-ink">
                          <span className="flex items-center gap-2">
                            <span
                              aria-hidden="true"
                              className="h-2 w-2 rounded-[2px]"
                              style={{ backgroundColor: seriesColor[entry.method] ?? 'rgb(var(--c-faint))' }}
                            />
                            {entry.method}
                          </span>
                        </th>
                        <td className="px-4 py-3">
                          {entry.call === null ? (
                            <span className="text-muted">Unidentified</span>
                          ) : (
                            <span className={entry.call.includes(' ') ? 'italic' : ''}>{entry.call}</span>
                          )}
                        </td>
                        <td className="px-4 py-3 capitalize text-muted">{entry.rank}</td>
                        <td className="px-4 py-3 text-right tabular">
                          {entry.identity === null ? '—' : formatPercent(entry.identity)}
                        </td>
                        <td className="pl-4 py-3 text-right">
                          {entry.agrees ? (
                            <span className="inline-flex items-center justify-end gap-1 text-sea">
                              <Check size={16} strokeWidth={2} aria-hidden="true" />
                              <span className="sr-only">Agrees with our model</span>
                            </span>
                          ) : (
                            <span className="text-muted">—</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        </section>

        <section id="links" aria-labelledby="links-heading" className="section-anchor pt-12">
          <RevealHeading id="links-heading" className="font-display text-section text-deep">
            Links
          </RevealHeading>
          {linkEntries.length === 0 ? (
            <p className="mt-4 text-body text-muted">No external links are available for this species.</p>
          ) : (
            <div className="mt-5 grid gap-3 sm:grid-cols-2">
              {linkEntries.map((entry) => (
                <a
                  key={entry.label}
                  href={entry.url}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="card flex items-center justify-between gap-3 px-4 py-3.5 text-body text-deep transition-colors duration-150 hover:border-sea/40"
                >
                  {entry.label}
                  <ExternalLink size={16} strokeWidth={1.5} className="text-muted" aria-hidden="true" />
                </a>
              ))}
            </div>
          )}
        </section>

        <div className="mt-14 border-t border-line pt-6 no-print">
          <Link to={`/d/${encodeURIComponent(id)}/species`} className="btn-quiet text-caption">
            <ArrowLeft size={14} strokeWidth={1.75} aria-hidden="true" />
            All species
          </Link>
        </div>
      </div>
    </Page>
  )
}

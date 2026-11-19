import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, ExternalLink } from 'lucide-react'
import {
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useReducedMotion } from 'framer-motion'
import { Page } from '../components/Page'
import { SpeciesPhoto } from '../components/SpeciesPhoto'
import { Tag } from '../components/Badges'
import { EmptyState, ErrorState } from '../components/States'
import { PageSkeleton } from '../components/Skeletons'
import { useApiQuery } from '../hooks/useApiQuery'
import { getUnknowns } from '../api'
import { formatNumber, formatPercent, hostName, percentWidth } from '../lib/format'
import { groupTones } from '../motion'
import type { UnknownGroup, Unknowns as UnknownsData } from '../types'

function TaxonLine({ group }: { group: UnknownGroup }) {
  if (group.rank === 'unresolved' || !group.taxon) {
    return <p className="mt-2 text-caption text-muted">Unidentified fish DNA</p>
  }
  const rows: [string, string, boolean][] = [[group.rank === 'genus' ? 'Genus' : 'Family', group.taxon, group.rank === 'genus']]
  if (group.family && group.family !== group.taxon) rows.push(['Family', group.family, false])
  return (
    <dl className="mt-2 space-y-1 text-caption">
      {rows.map(([label, value, italic]) => (
        <div key={label} className="flex gap-2">
          <dt className="w-16 shrink-0 text-muted">{label}</dt>
          <dd className={italic ? 'italic text-ink' : 'text-ink'}>{value}</dd>
        </div>
      ))}
    </dl>
  )
}

function ScatterTooltip({
  active,
  payload,
  labels,
}: {
  active?: boolean
  payload?: ReadonlyArray<{ payload?: unknown }>
  labels: Map<string, string>
}) {
  if (!active || !payload || payload.length === 0) return null
  const raw = payload[0]?.payload
  if (raw === null || raw === undefined || typeof raw !== 'object') return null
  const groupId = 'group_id' in raw ? (raw as { group_id?: unknown }).group_id : undefined
  if (typeof groupId !== 'string') return null
  const label = labels.get(groupId) ?? 'Unknown DNA group'
  return (
    <div className="rounded-control border border-line bg-surface px-3 py-2 text-caption shadow-tile">
      <p className="max-w-[220px] font-medium text-deep">{label}</p>
      <p className="mt-0.5 text-muted">Unknown DNA sequence</p>
    </div>
  )
}

export default function Unknowns() {
  const { id = '' } = useParams()
  const reduced = useReducedMotion() ?? false
  const { state, reload } = useApiQuery((signal) => getUnknowns(id, signal), `unknowns:${id}`)
  const [hoverGroup, setHoverGroup] = useState<string | null>(null)

  const data: UnknownsData | null = state.status === 'success' ? state.data : null

  const tones = useMemo(() => {
    const map = new Map<string, string>()
    data?.groups.forEach((group, index) => {
      map.set(group.group_id, groupTones[index % groupTones.length])
    })
    return map
  }, [data])

  const labels = useMemo(() => {
    const map = new Map<string, string>()
    data?.groups.forEach((group) => map.set(group.group_id, group.label))
    return map
  }, [data])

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
            title="Unknown DNA could not be loaded"
            message={state.error.message}
            onRetry={reload}
            action={{ label: 'Back to overview', to: `/d/${encodeURIComponent(id)}/overview` }}
          />
        </div>
      </Page>
    )
  }

  const groups = state.data.groups
  const points = state.data.points

  return (
    <Page className="pb-24">
      <div className="content pt-8 md:pt-12">
        <header>
          <h1 className="mt-3 font-display text-display text-deep">Unknown DNA</h1>
          <p className="mt-4 text-lede text-muted">
            Some DNA could not be matched to a species in our reference library. This is our best placement for each
            group.
          </p>
          {groups.length > 0 && (
            <p className="mt-3 text-caption text-muted tabular">
              {formatNumber(groups.length)} groups
            </p>
          )}
        </header>

        {groups.length === 0 ? (
          <div className="mt-8">
            <EmptyState
              title="Nothing unidentified"
              description="Every sequence in this dataset could be placed within the reference library."
              action={{ label: 'Back to overview', to: `/d/${encodeURIComponent(id)}/overview` }}
            />
          </div>
        ) : (
          <div className="mt-8 grid grid-cols-12 gap-6">
            <div className="col-span-12 space-y-5 lg:col-span-7">
              {groups.map((group) => {
                const tone = tones.get(group.group_id) ?? groupTones[0]
                const creditHost = group.info ? hostName(group.info.image_credit_url) : null
                const active = hoverGroup === group.group_id
                return (
                  <article
                    key={group.group_id}
                    onMouseEnter={() => setHoverGroup(group.group_id)}
                    onMouseLeave={() => setHoverGroup(null)}
                    className={`card overflow-hidden transition-colors duration-200 ${
                      active ? 'border-sea/40' : ''
                    }`}
                  >
                    <div className="grid sm:grid-cols-[190px_minmax(0,1fr)]">
                      <div className="flex flex-col border-b border-line sm:border-b-0 sm:border-r">
                        <SpeciesPhoto
                          src={group.info?.image_url ?? null}
                          alt={
                            group.info
                              ? `${group.label} (${group.info.name})`
                              : `No photo available for ${group.label}`
                          }
                          family={group.family ?? group.taxon}
                          className="h-36 w-full sm:h-full sm:min-h-[168px] sm:flex-1"
                        />
                        {group.info?.image_url && group.info.image_credit_url && (
                          <a
                            href={group.info.image_credit_url}
                            target="_blank"
                            rel="noreferrer noopener"
                            className="flex items-center gap-1 px-3 py-1.5 text-[11px] text-muted transition-colors hover:text-sea"
                          >
                            Photo: {creditHost ?? 'source'}
                            <ExternalLink size={10} strokeWidth={1.5} aria-hidden="true" />
                          </a>
                        )}
                      </div>

                      <div className="min-w-0 p-5">
                        <h2 className="font-display text-subhead leading-snug text-deep">{group.label}</h2>
                        {group.possibly_novel && (
                          <p className="mt-2">
                            <Tag tone="amber">Possibly a species not in the reference library</Tag>
                          </p>
                        )}
                        <TaxonLine group={group} />

                        {group.info?.description && (
                          <p className="mt-3 line-clamp-3 text-caption text-muted">{group.info.description}</p>
                        )}

                        <dl className="mt-4 grid grid-cols-3 gap-3 border-t border-line pt-3 text-caption">
                          <div>
                            <dt className="text-muted">Sequences</dt>
                            <dd className="mt-0.5 tabular font-medium text-deep">{formatNumber(group.n_asvs)}</dd>
                          </div>
                          <div>
                            <dt className="text-muted">Reads</dt>
                            <dd className="mt-0.5 tabular font-medium text-deep">{formatNumber(group.reads)}</dd>
                          </div>
                          <div>
                            <dt className="text-muted">Samples</dt>
                            <dd className="mt-0.5 tabular font-medium text-deep">{formatNumber(group.samples.length)}</dd>
                          </div>
                        </dl>

                        <div className="mt-4">
                          <div className="flex items-baseline justify-between text-caption">
                            <span className="text-muted">Confidence</span>
                            <span className="tabular font-medium text-deep">{formatPercent(group.confidence)}</span>
                          </div>
                          <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-track">
                            <div
                              className="h-full rounded-full"
                              style={{ width: `${percentWidth(group.confidence)}%`, backgroundColor: tone }}
                            />
                          </div>
                        </div>

                        <p className="mt-3 text-caption text-muted">
                          {group.best_identity === null
                            ? 'Closest known match not available'
                            : `Closest known match: ${formatPercent(group.best_identity)} identical`}
                        </p>
                      </div>
                    </div>
                  </article>
                )
              })}
            </div>

            <div className="col-span-12 lg:col-span-5">
              <div className="card p-5 lg:sticky lg:top-24">
                <h2 className="font-display text-subhead text-deep">Similarity map of unknown DNA</h2>
                <p className="mt-1 text-caption text-muted">Hover a group to find its sequences.</p>

                <div className="mt-4 h-[320px] w-full">
                  {points.length === 0 ? (
                    <div className="flex h-full items-center justify-center rounded-control border border-dashed border-line px-4 text-center text-caption text-muted">
                      No similarity coordinates are available for these groups.
                    </div>
                  ) : (
                    <ResponsiveContainer width="100%" height="100%">
                      <ScatterChart
                        margin={{ top: 8, right: 8, bottom: 8, left: 8 }}
                        onMouseMove={(next: { activePayload?: ReadonlyArray<{ payload?: unknown }> }) => {
                          const raw = next.activePayload?.[0]?.payload
                          if (raw && typeof raw === 'object' && 'group_id' in raw) {
                            const value = (raw as { group_id?: unknown }).group_id
                            setHoverGroup(typeof value === 'string' ? value : null)
                          } else {
                            setHoverGroup(null)
                          }
                        }}
                        onMouseLeave={() => setHoverGroup(null)}
                      >
                        <CartesianGrid stroke="rgb(var(--c-line))" strokeDasharray="2 6" />
                        <XAxis type="number" dataKey="x" tick={false} axisLine={false} tickLine={false} height={8} />
                        <YAxis
                          type="number"
                          dataKey="y"
                          tick={false}
                          axisLine={false}
                          tickLine={false}
                          width={8}
                        />
                        <Tooltip
                          cursor={{ stroke: 'rgb(var(--c-faint))', strokeDasharray: '3 3' }}
                          content={<ScatterTooltip labels={labels} />}
                        />
                        <Scatter
                          data={points}
                          isAnimationActive={!reduced}
                          animationDuration={450}
                          shape={(props: { cx?: number; cy?: number; fill?: string; fillOpacity?: number }) => {
                            const { cx, cy, fill, fillOpacity } = props
                            if (typeof cx !== 'number' || typeof cy !== 'number') return <g />
                            return (
                              <circle
                                cx={cx}
                                cy={cy}
                                r={4}
                                fill={fill ?? 'rgb(var(--c-sea))'}
                                fillOpacity={fillOpacity ?? 0.85}
                              />
                            )
                          }}
                        >
                          {points.map((point, index) => (
                            <Cell
                              key={`${point.group_id}-${index}`}
                              fill={tones.get(point.group_id) ?? 'rgb(var(--c-slate))'}
                              fillOpacity={hoverGroup === null || hoverGroup === point.group_id ? 0.85 : 0.15}
                            />
                          ))}
                        </Scatter>
                      </ScatterChart>
                    </ResponsiveContainer>
                  )}
                </div>

                <p className="mt-4 border-t border-line pt-3 text-caption text-muted">
                  Each dot is one unknown DNA sequence; nearby dots are similar. A group suggests related organisms, not
                  proof of a new species.
                </p>

                <ul className="mt-4 flex flex-wrap gap-x-4 gap-y-2">
                  {groups.map((group) => (
                    <li key={group.group_id} className="flex items-center gap-1.5 text-caption text-muted">
                      <span
                        aria-hidden="true"
                        className="h-2 w-2 rounded-full"
                        style={{ backgroundColor: tones.get(group.group_id) }}
                      />
                      {group.label}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        )}

        <div className="mt-12 border-t border-line pt-6 no-print">
          <Link to={`/d/${encodeURIComponent(id)}/overview`} className="btn-quiet text-caption">
            <ArrowLeft size={14} strokeWidth={1.75} aria-hidden="true" />
            Back to overview
          </Link>
        </div>
      </div>
    </Page>
  )
}

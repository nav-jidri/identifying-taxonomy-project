import { Fragment, useMemo, useRef } from 'react'
import type { ReactNode } from 'react'
import { useInView, useReducedMotion } from 'framer-motion'
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { Page } from '../components/Page'
import { RevealHeading } from '../components/RevealHeading'
import { ErrorState, EmptyState } from '../components/States'
import { PageSkeleton } from '../components/Skeletons'
import { ChartTooltip } from '../components/ChartTooltip'
import { useApiQuery } from '../hooks/useApiQuery'
import { getPerformance } from '../api'
import { formatPercent } from '../lib/format'
import { groupTones, seriesColor } from '../motion'
import type { Performance as PerformanceData } from '../types'

type ComparisonKey = 'species' | 'genus' | 'family' | 'unknown_named_as_known'

const COLUMNS: { key: ComparisonKey; label: string; lowerIsBetter: boolean }[] = [
  { key: 'species', label: 'Species', lowerIsBetter: false },
  { key: 'genus', label: 'Genus', lowerIsBetter: false },
  { key: 'family', label: 'Family', lowerIsBetter: false },
  { key: 'unknown_named_as_known', label: 'Unknown fish named as a known species', lowerIsBetter: true },
]

function RevealChart({ children, height = 300 }: { children: ReactNode; height?: number }) {
  const ref = useRef<HTMLDivElement>(null)
  const inView = useInView(ref, { once: true, margin: '-80px' })

  return (
    <div ref={ref} className="mt-4 w-full" style={{ height }}>
      {inView ? (
        children
      ) : (
        <div className="skeleton h-full w-full" aria-hidden="true" />
      )}
    </div>
  )
}

// Display names only; the API's method keys stay as they are.
const METHOD_LABELS: Record<string, string> = {
  'Our model': 'Our model (CNN + DNA check)',
  'CNN only': 'CNN alone (no DNA check)',
}

function methodLabel(method: string): string {
  return METHOD_LABELS[method] ?? method
}

function percentAxis(values: number[]): { domain: [number, number]; format: (value: number) => string } {
  const max = values.length > 0 ? Math.max(...values) : 1
  if (max <= 1) return { domain: [0, 1], format: (value) => `${Math.round(value * 100)}%` }
  return { domain: [0, Math.ceil(max / 10) * 10], format: (value) => `${Math.round(value)}%` }
}

export default function Performance() {
  const reduced = useReducedMotion() ?? false
  const { state, reload } = useApiQuery((signal) => getPerformance(signal), 'performance')
  const performance: PerformanceData | null = state.status === 'success' ? state.data : null

  const accuracy = useMemo(() => {
    if (!performance) return { data: [] as Record<string, number | null>[], methods: [] as string[], completions: [] as number[] }
    const completions = Array.from(new Set(performance.completeness.map((row) => row.completeness))).sort(
      (a, b) => b - a,
    )
    const methods = Array.from(new Set(performance.completeness.map((row) => row.method)))
    const data = completions.map((completeness) => {
      const entry: Record<string, number | null> = { completeness }
      methods.forEach((method) => {
        const row = performance.completeness.find(
          (candidate) => candidate.completeness === completeness && candidate.method === method,
        )
        entry[`${method}|species`] = row ? row.species : null
        entry[`${method}|genus`] = row ? row.genus : null
      })
      return entry
    })
    return { data, methods, completions }
  }, [performance])

  const diversityError = useMemo(() => {
    if (!performance) return { data: [] as Record<string, number | null>[], estimates: [] as string[] }
    const completions = Array.from(new Set(performance.diversity_error.map((row) => row.completeness))).sort(
      (a, b) => b - a,
    )
    const estimates = Array.from(new Set(performance.diversity_error.map((row) => row.estimate)))
    const data = completions.map((completeness) => {
      const entry: Record<string, number | null> = { completeness }
      estimates.forEach((estimate) => {
        const row = performance.diversity_error.find(
          (candidate) => candidate.completeness === completeness && candidate.estimate === estimate,
        )
        entry[estimate] = row ? row.shannon_error : null
      })
      return entry
    })
    return { data, estimates }
  }, [performance])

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
          <ErrorState title="Validation results could not be loaded" message={state.error.message} onRetry={reload} />
        </div>
      </Page>
    )
  }

  const data = state.data
  const accuracyScale = percentAxis(
    accuracy.data.flatMap((row) =>
      Object.entries(row)
        .filter(([key]) => key !== 'completeness')
        .map(([, value]) => value)
        .filter((value): value is number => typeof value === 'number'),
    ),
  )
  const best: Record<ComparisonKey, number | null> = {
    species: data.comparison.length > 0 ? Math.max(...data.comparison.map((row) => row.species)) : null,
    genus: data.comparison.length > 0 ? Math.max(...data.comparison.map((row) => row.genus)) : null,
    family: data.comparison.length > 0 ? Math.max(...data.comparison.map((row) => row.family)) : null,
    unknown_named_as_known:
      data.comparison.length > 0 ? Math.min(...data.comparison.map((row) => row.unknown_named_as_known)) : null,
  }

  return (
    <Page className="pb-24">
      <div className="content pt-8 md:pt-12">
        <header>
          <h1 className="mt-3 font-display text-display text-deep">How well it works</h1>
          <p className="mt-4 text-lede text-muted">
            Accuracy measured on simulated samples, where the true answer is known — and what happens as the reference
            library becomes less complete.
          </p>
        </header>

        <section aria-labelledby="accuracy-heading" className="mt-12">
          <RevealHeading id="accuracy-heading" className="font-display text-section text-deep">
            Accuracy on simulated samples
          </RevealHeading>

          {data.comparison.length === 0 ? (
            <div className="mt-5">
              <EmptyState description="No comparison results are available yet." />
            </div>
          ) : (
            <div className="card mt-5 overflow-x-auto">
              <table className="w-full min-w-[760px] border-collapse text-body">
                <caption className="sr-only">Accuracy of each method on simulated samples</caption>
                <thead>
                  <tr className="border-b border-line text-left text-caption text-muted">
                    <th scope="col" className="px-5 py-3 font-medium">
                      Method
                    </th>
                    {COLUMNS.map((column) => (
                      <th key={column.key} scope="col" className="px-4 py-3 text-right font-medium">
                        {column.label}
                        <span className="block text-[11px] font-normal normal-case text-muted/80">
                          {column.lowerIsBetter ? 'lower is better' : 'higher is better'}
                        </span>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.comparison.map((row) => {
                    const ours = row.method === 'Our model'
                    return (
                      <tr
                        key={row.method}
                        className={`border-b border-line last:border-b-0 ${ours ? 'bg-mark-wash/50' : ''}`}
                      >
                        <th scope="row" className="px-5 py-3.5 text-left font-medium text-ink">
                          <span className="flex items-center gap-2">
                            <span
                              aria-hidden="true"
                              className="h-2 w-2 rounded-[2px]"
                              style={{ backgroundColor: seriesColor[row.method] ?? 'rgb(var(--c-faint))' }}
                            />
                            {methodLabel(row.method)}
                          </span>
                        </th>
                        {COLUMNS.map((column) => {
                          const value = row[column.key]
                          const isBest = best[column.key] !== null && value === best[column.key]
                          return (
                            <td
                              key={column.key}
                              className={`px-4 py-3.5 text-right tabular ${
                                isBest ? 'font-semibold text-deep' : 'text-ink'
                              }`}
                            >
                              {formatPercent(value)}
                            </td>
                          )
                        })}
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
          <p className="mt-3 max-w-3xl text-caption text-muted">
            Values are the share of simulated sequences assigned correctly. The last column counts unknown fish that
            were confidently named as a species, so lower is better.
          </p>
        </section>

        <section aria-labelledby="completeness-heading" className="mt-14">
          <RevealHeading id="completeness-heading" className="font-display text-section text-deep">
            When the reference library is incomplete
          </RevealHeading>
          <p className="mt-2 text-body text-muted">
            As species are removed from the reference library, identifications become harder and diversity estimates
            drift.
          </p>

          <div className="mt-6 grid gap-6 lg:grid-cols-2">
            <div className="card p-5 md:p-6">
              <h3 className="font-display text-subhead text-deep">Identification accuracy</h3>
              <p className="mt-1 text-caption text-muted">Solid lines show species, dashed lines genus.</p>

              {accuracy.data.length === 0 ? (
                <div className="mt-4 rounded-control border border-dashed border-line px-4 py-10 text-center text-caption text-muted">
                  No completeness results are available.
                </div>
              ) : (
                <>
                  <div className="mt-3 flex flex-wrap gap-x-5 gap-y-2">
                    {accuracy.methods.map((method) => (
                      <span key={method} className="flex items-center gap-1.5 text-caption text-muted">
                        <span
                          aria-hidden="true"
                          className="h-2.5 w-2.5 rounded-[2px]"
                          style={{ backgroundColor: seriesColor[method] ?? 'rgb(var(--c-faint))' }}
                        />
                        {methodLabel(method)}
                      </span>
                    ))}
                  </div>
                  <RevealChart height={300}>
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={accuracy.data} margin={{ top: 12, right: 16, bottom: 40, left: 4 }}>
                        <CartesianGrid vertical={false} stroke="rgb(var(--c-line))" />
                        <XAxis
                          dataKey="completeness"
                          tickLine={false}
                          axisLine={{ stroke: 'rgb(var(--c-line))' }}
                          tick={{ fill: 'rgb(var(--c-muted))', fontSize: 12 }}
                          tickFormatter={(value: number) => `${Math.round(value <= 1 ? value * 100 : value)}%`}
                          label={{
                            value: 'Reference library completeness',
                            position: 'insideBottom',
                            offset: -26,
                            fill: 'rgb(var(--c-muted))',
                            fontSize: 12,
                          }}
                        />
                        <YAxis
                          domain={accuracyScale.domain}
                          tickLine={false}
                          axisLine={false}
                          tick={{ fill: 'rgb(var(--c-muted))', fontSize: 12 }}
                          tickFormatter={accuracyScale.format}
                          width={48}
                          label={{
                            value: 'Accuracy',
                            angle: -90,
                            position: 'insideLeft',
                            fill: 'rgb(var(--c-muted))',
                            fontSize: 12,
                            style: { textAnchor: 'middle' },
                          }}
                        />
                        <Tooltip content={<ChartTooltip digits={1} />} cursor={{ stroke: 'rgb(var(--c-faint))', strokeDasharray: '3 3' }} />
                        {accuracy.methods.map((method) => {
                          const color = seriesColor[method] ?? 'rgb(var(--c-slate))'
                          return (
                            <Fragment key={method}>
                              <Line
                                type="linear"
                                dataKey={`${method}|species`}
                                name={`${methodLabel(method)}, species`}
                                stroke={color}
                                strokeWidth={2}
                                dot={{ r: 2.5, fill: color, strokeWidth: 0 }}
                                activeDot={{ r: 4 }}
                                connectNulls={false}
                                isAnimationActive={!reduced}
                                animationDuration={800}
                              />
                              <Line
                                type="linear"
                                dataKey={`${method}|genus`}
                                name={`${methodLabel(method)}, genus`}
                                stroke={color}
                                strokeWidth={1.5}
                                strokeDasharray="5 4"
                                dot={false}
                                connectNulls={false}
                                isAnimationActive={!reduced}
                                animationDuration={800}
                              />
                            </Fragment>
                          )
                        })}
                      </LineChart>
                    </ResponsiveContainer>
                  </RevealChart>
                </>
              )}
            </div>

            <div className="card p-5 md:p-6">
              <h3 className="font-display text-subhead text-deep">Shannon diversity error</h3>
              <p className="mt-1 text-caption text-muted">Lower is better.</p>

              {diversityError.data.length === 0 ? (
                <div className="mt-4 rounded-control border border-dashed border-line px-4 py-10 text-center text-caption text-muted">
                  No diversity-error results are available.
                </div>
              ) : (
                <>
                  <div className="mt-3 flex flex-wrap gap-x-5 gap-y-2">
                    {diversityError.estimates.map((estimate, index) => (
                      <span key={estimate} className="flex items-center gap-1.5 text-caption text-muted">
                        <span
                          aria-hidden="true"
                          className="h-2.5 w-2.5 rounded-[2px]"
                          style={{
                            backgroundColor: seriesColor[estimate] ?? groupTones[index % groupTones.length],
                          }}
                        />
                        {methodLabel(estimate)}
                      </span>
                    ))}
                  </div>
                  <RevealChart height={300}>
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={diversityError.data} margin={{ top: 12, right: 16, bottom: 40, left: 4 }}>
                        <CartesianGrid vertical={false} stroke="rgb(var(--c-line))" />
                        <XAxis
                          dataKey="completeness"
                          tickLine={false}
                          axisLine={{ stroke: 'rgb(var(--c-line))' }}
                          tick={{ fill: 'rgb(var(--c-muted))', fontSize: 12 }}
                          tickFormatter={(value: number) => `${Math.round(value <= 1 ? value * 100 : value)}%`}
                          label={{
                            value: 'Reference library completeness',
                            position: 'insideBottom',
                            offset: -26,
                            fill: 'rgb(var(--c-muted))',
                            fontSize: 12,
                          }}
                        />
                        <YAxis
                          tickLine={false}
                          axisLine={false}
                          tick={{ fill: 'rgb(var(--c-muted))', fontSize: 12 }}
                          tickFormatter={(value: number) => value.toFixed(2)}
                          width={48}
                          label={{
                            value: 'Shannon error',
                            angle: -90,
                            position: 'insideLeft',
                            fill: 'rgb(var(--c-muted))',
                            fontSize: 12,
                            style: { textAnchor: 'middle' },
                          }}
                        />
                        <Tooltip content={<ChartTooltip digits={2} />} cursor={{ stroke: 'rgb(var(--c-faint))', strokeDasharray: '3 3' }} />
                        {diversityError.estimates.map((estimate, index) => (
                          <Line
                            key={estimate}
                            type="linear"
                            dataKey={estimate}
                            name={methodLabel(estimate)}
                            stroke={seriesColor[estimate] ?? groupTones[index % groupTones.length]}
                            strokeWidth={2}
                            dot={{ r: 2.5, strokeWidth: 0, fill: seriesColor[estimate] ?? groupTones[index % groupTones.length] }}
                            connectNulls={false}
                            isAnimationActive={!reduced}
                            animationDuration={800}
                          />
                        ))}
                      </LineChart>
                    </ResponsiveContainer>
                  </RevealChart>
                </>
              )}
            </div>
          </div>
        </section>

      </div>
    </Page>
  )
}

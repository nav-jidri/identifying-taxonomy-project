import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { motion } from 'framer-motion'
import { AlertCircle, ArrowLeft } from 'lucide-react'
import { Page } from '../components/Page'
import { Spinner } from '../components/Spinner'
import { ApiError, getStatus } from '../api'
import { useDatasetMeta } from '../lib/datasets'
import { easingState } from '../motion'
import type { JobStatus } from '../types'

// Must match the step names and order the backend reports (src/api/upload.py STEPS).
const STEPS = [
  'Reading DNA sequences',
  'Identifying species',
  'Grouping unknown DNA',
  'Checking confidence with alignment',
  'Measuring biodiversity',
]

function progressFraction(status: JobStatus): number {
  const raw = status.state === 'done' ? 1 : status.progress
  const fraction = raw > 1 ? raw / 100 : raw
  return Math.min(1, Math.max(0, Number.isFinite(fraction) ? fraction : 0))
}

function activeStepIndex(status: JobStatus | null): number {
  if (!status || status.state === 'queued' || status.state === 'done' || status.state === 'error') return -1
  const reported = status.step?.trim().toLowerCase()
  if (reported) {
    const exact = STEPS.findIndex((label) => label.toLowerCase() === reported)
    if (exact >= 0) return exact
    const loose = STEPS.findIndex(
      (label) => reported.includes(label.toLowerCase()) || label.toLowerCase().includes(reported),
    )
    if (loose >= 0) return loose
  }
  return Math.min(STEPS.length - 1, Math.max(0, Math.floor(progressFraction(status) * STEPS.length)))
}

function StepMark({ state }: { state: 'done' | 'active' | 'pending' }) {
  if (state === 'done') {
    return (
      <span className="relative flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-sea/30 bg-sea-wash">
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            className="check-path"
            d="M6.5 12.4l3.6 3.6L17.5 8.4"
            stroke="rgb(var(--c-sea))"
            strokeWidth="1.75"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </span>
    )
  }

  if (state === 'active') {
    return (
      <span className="flex h-6 w-6 shrink-0 items-center justify-center">
        <Spinner className="h-5 w-5" label="Step in progress" />
      </span>
    )
  }

  return <span aria-hidden="true" className="mt-1 block h-4 w-4 shrink-0 rounded-full border border-line" />
}

export default function Analysis() {
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const dataset = useDatasetMeta(id)

  const [status, setStatus] = useState<JobStatus | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [stopped, setStopped] = useState(false)
  const timer = useRef<number | null>(null)
  const controller = useRef<AbortController | null>(null)
  const navigated = useRef(false)

  useEffect(() => {
    let cancelled = false

    const clearTimer = (): void => {
      if (timer.current !== null) {
        window.clearTimeout(timer.current)
        timer.current = null
      }
    }

    const poll = async (): Promise<void> => {
      controller.current?.abort()
      const next = new AbortController()
      controller.current = next

      try {
        const result = await getStatus(id, next.signal)
        if (cancelled) return
        setStatus(result)
        setFailure(null)

        if (result.state === 'done') {
          if (!navigated.current) {
            navigated.current = true
            timer.current = window.setTimeout(() => {
              if (!cancelled) navigate(`/d/${encodeURIComponent(id)}/overview`, { replace: true })
            }, 400)
          }
          return
        }

        if (result.state === 'error') {
          setStopped(true)
          return
        }

        timer.current = window.setTimeout(() => void poll(), 1000)
      } catch (error) {
        if (cancelled || next.signal.aborted) return
        const message = error instanceof Error ? error.message : 'The analysis status could not be read.'
        setFailure(message)
        if (
          error instanceof ApiError &&
          !error.fromSnapshot &&
          error.status !== null &&
          error.status >= 400 &&
          error.status < 500
        ) {
          setStopped(true)
          return
        }
        timer.current = window.setTimeout(() => void poll(), 2500)
      }
    }

    void poll()

    return () => {
      cancelled = true
      clearTimer()
      controller.current?.abort()
    }
  }, [id, navigate])

  const percent = status ? progressFraction(status) * 100 : 0
  const currentIndex = activeStepIndex(status)
  const failed = failure !== null || status?.state === 'error'

  const stepState = (index: number): 'done' | 'active' | 'pending' => {
    if (status?.state === 'done') return 'done'
    if (failed) return 'pending'
    if (currentIndex === -1) return 'pending'
    if (index < currentIndex) return 'done'
    if (index === currentIndex) return 'active'
    return 'pending'
  }

  return (
    <Page className="min-h-[70vh] pb-24 pt-10 md:pt-16">
      <div className="content">
        <div className="mx-auto max-w-[560px]">
          <Link to="/datasets" className="btn-quiet no-print on-scene">
            <ArrowLeft size={16} strokeWidth={1.75} aria-hidden="true" />
            Back to upload
          </Link>

          <div className="card mt-6 p-7 md:p-10">
            {failed ? (
              <div role="alert">
                <AlertCircle size={22} strokeWidth={1.5} className="text-amber" aria-hidden="true" />
                <h1 className="mt-4 font-display text-section text-deep">Analysis stopped</h1>
                <p className="mt-3 text-body text-muted">
                  {status?.state === 'error' && status.message ? status.message : failure}
                </p>
                <Link to="/datasets" className="btn-secondary mt-6">
                  Back to upload
                </Link>
              </div>
            ) : (
              <>
                <h1 className="mt-3 font-display text-section text-deep">
                  {dataset?.name ?? 'Reading your sample'}
                </h1>
                <p className="mt-3 text-body text-muted">
                  {status?.message ??
                    (status?.state === 'queued'
                      ? 'Your dataset is queued. The analysis starts in a moment.'
                      : 'This usually takes a few minutes. You can leave this page open.')}
                </p>

                <div className="mt-8">
                  <div className="flex items-baseline justify-between text-caption">
                    <span className="text-muted">{status?.state === 'queued' ? 'Queued' : 'Progress'}</span>
                    <span className="tabular font-medium text-deep">{Math.round(percent)}%</span>
                  </div>
                  <div
                    className="mt-2 h-1 w-full overflow-hidden rounded-full bg-track"
                    role="progressbar"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={Math.round(percent)}
                    aria-label="Analysis progress"
                  >
                    <motion.div
                      className="h-full rounded-full bg-sea"
                      initial={false}
                      animate={{ width: `${percent}%` }}
                      transition={{ duration: 0.4, ease: easingState }}
                    />
                  </div>
                </div>

                <ol className="mt-8 space-y-0">
                  {STEPS.map((label, index) => {
                    const state = stepState(index)
                    return (
                      <li key={label} className="relative flex gap-4 pb-6 last:pb-0">
                        {index < STEPS.length - 1 && (
                          <span
                            aria-hidden="true"
                            className="absolute left-[11px] top-7 h-[calc(100%-24px)] w-px bg-line"
                          />
                        )}
                        <StepMark state={state} />
                        <div className="min-w-0 pt-0.5">
                          <p
                            className={`text-body ${
                              state === 'pending'
                                ? 'text-muted/70'
                                : state === 'active'
                                  ? 'font-medium text-deep'
                                  : 'text-deep'
                            }`}
                          >
                            {label}
                          </p>
                          {state === 'active' && <p className="mt-0.5 text-caption text-muted">In progress</p>}
                          {state === 'done' && <p className="mt-0.5 text-caption text-muted">Complete</p>}
                        </div>
                      </li>
                    )
                  })}
                </ol>

                {failure && !stopped && (
                  <p className="mt-6 text-caption text-amber" role="status">
                    Connection interrupted — retrying. {failure}
                  </p>
                )}
              </>
            )}
          </div>
        </div>
      </div>
    </Page>
  )
}

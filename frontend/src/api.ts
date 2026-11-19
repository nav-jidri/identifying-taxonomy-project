import type {
  Biodiversity,
  Dataset,
  JobStatus,
  Overview,
  Performance,
  ReportSummary,
  SpeciesCard,
  SpeciesDetail,
  Summary,
  Unknowns,
  UploadResponse,
} from './types'

/**
 * The single data-access module for the app.
 *
 * Every read first calls the live backend at VITE_API_URL. If that request fails
 * (network error, timeout or a 5xx response) the same path is loaded from the
 * static snapshot directory. A module-level flag records that saved results are
 * in use, so the shell can show the "Showing saved results" notice.
 */

const API_URL = (import.meta.env.VITE_API_URL ?? 'http://localhost:8000').replace(/\/+$/, '')
const SNAPSHOT_ROOT = `${import.meta.env.BASE_URL.replace(/\/+$/, '')}/snapshot`
const REQUEST_TIMEOUT_MS = 12_000
const UPLOAD_TIMEOUT_MS = 180_000

export class ApiError extends Error {
  readonly status: number | null
  /** True when the error came from the saved copy rather than the live backend. */
  readonly fromSnapshot: boolean

  constructor(message: string, status: number | null = null, fromSnapshot = false) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.fromSnapshot = fromSnapshot
  }
}

/* ------------------------------------------------------------------ */
/* Saved-results flag                                                  */
/* ------------------------------------------------------------------ */

let servedFromSnapshot = false
const snapshotListeners = new Set<() => void>()

function setServedFromSnapshot(next: boolean): void {
  if (servedFromSnapshot === next) return
  servedFromSnapshot = next
  snapshotListeners.forEach((listener) => listener())
}

export function subscribeSnapshotFlag(listener: () => void): () => void {
  snapshotListeners.add(listener)
  return () => {
    snapshotListeners.delete(listener)
  }
}

export function getServedFromSnapshot(): boolean {
  return servedFromSnapshot
}

/* ------------------------------------------------------------------ */
/* Request plumbing                                                    */
/* ------------------------------------------------------------------ */

interface RequestOptions {
  signal?: AbortSignal
  timeoutMs?: number
}

function withTimeout(init: RequestInit, options: RequestOptions): {
  init: RequestInit
  dispose: () => void
} {
  const controller = new AbortController()
  const external = options.signal
  const onAbort = (): void => controller.abort()
  const timer = window.setTimeout(() => controller.abort(), options.timeoutMs ?? REQUEST_TIMEOUT_MS)

  if (external) {
    if (external.aborted) controller.abort()
    else external.addEventListener('abort', onAbort)
  }

  return {
    init: { ...init, signal: controller.signal },
    dispose: () => {
      window.clearTimeout(timer)
      external?.removeEventListener('abort', onAbort)
    },
  }
}

async function request(path: string, init: RequestInit, options: RequestOptions): Promise<Response> {
  const wrapped = withTimeout(init, options)
  try {
    return await fetch(`${API_URL}${path}`, wrapped.init)
  } finally {
    wrapped.dispose()
  }
}

function messageFromBody(body: string, status: number): string {
  if (body.trim().length > 0) {
    try {
      const parsed: unknown = JSON.parse(body)
      if (parsed !== null && typeof parsed === 'object') {
        const record = parsed as Record<string, unknown>
        const detail = record.detail ?? record.message ?? record.error
        if (typeof detail === 'string' && detail.trim().length > 0) return detail
        if (Array.isArray(detail)) {
          const parts = detail
            .map((entry) => {
              if (entry !== null && typeof entry === 'object' && 'msg' in entry) {
                const msg = (entry as Record<string, unknown>).msg
                return typeof msg === 'string' ? msg : null
              }
              return null
            })
            .filter((part): part is string => part !== null)
          if (parts.length > 0) return parts.join(' ')
        }
      }
    } catch {
      const trimmed = body.trim()
      if (trimmed.length > 0 && !trimmed.startsWith('<')) return trimmed.slice(0, 300)
    }
  }
  return `The server responded with status ${status}.`
}

async function readJson<T>(response: Response): Promise<T> {
  return (await response.json()) as T
}

async function fetchLiveJson<T>(path: string, options: RequestOptions): Promise<T> {
  const response = await request(path, { headers: { Accept: 'application/json' } }, options)
  if (!response.ok) {
    const body = await response.text().catch(() => '')
    throw new ApiError(messageFromBody(body, response.status), response.status)
  }
  try {
    return await readJson<T>(response)
  } catch {
    throw new ApiError('The server returned a response that could not be read.', response.status)
  }
}

async function loadSnapshotJson<T>(relativePath: string, options: RequestOptions): Promise<T> {
  const url = `${SNAPSHOT_ROOT}${relativePath}`
  const wrapped = withTimeout({ headers: { Accept: 'application/json' } }, options)
  try {
    const response = await fetch(url, wrapped.init)
    if (!response.ok) {
      throw new ApiError('No saved results are available for this view.', response.status, true)
    }
    return await readJson<T>(response)
  } catch (error) {
    if (error instanceof ApiError) throw error
    throw new ApiError('The saved results for this view could not be read.', null, true)
  } finally {
    wrapped.dispose()
  }
}

/**
 * Read a live endpoint with snapshot fallback. 4xx responses are real answers
 * from the backend (for example a dataset that does not exist) and are surfaced
 * as errors rather than masked by saved results.
 */
async function getJson<T>(path: string, snapshotPath: string | null, options: RequestOptions = {}): Promise<T> {
  try {
    const live = await fetchLiveJson<T>(path, options)
    setServedFromSnapshot(false)
    return live
  } catch (error) {
    if (options.signal?.aborted) throw error
    const isLiveClientError =
      error instanceof ApiError &&
      !error.fromSnapshot &&
      error.status !== null &&
      error.status >= 400 &&
      error.status < 500
    if (isLiveClientError || snapshotPath === null) throw error
    try {
      const saved = await loadSnapshotJson<T>(snapshotPath, options)
      setServedFromSnapshot(true)
      return saved
    } catch (savedError) {
      throw new ApiError(
        'The live service could not be reached, and no saved results are available for this view.',
        savedError instanceof ApiError ? savedError.status : null,
        true,
      )
    }
  }
}

export function speciesPathName(name: string): string {
  return name.trim().replace(/\s+/g, '_')
}

function datasetSegment(datasetId: string): string {
  return encodeURIComponent(datasetId)
}

/* ------------------------------------------------------------------ */
/* Reads                                                               */
/* ------------------------------------------------------------------ */

export function getSummary(signal?: AbortSignal): Promise<Summary> {
  return getJson<Summary>('/api/summary', '/summary.json', { signal })
}

export function getDatasets(signal?: AbortSignal): Promise<Dataset[]> {
  return getJson<Dataset[]>('/api/datasets', '/datasets.json', { signal })
}

export function getStatus(datasetId: string, signal?: AbortSignal): Promise<JobStatus> {
  const path = `/api/datasets/${datasetSegment(datasetId)}/status`
  return getJson<JobStatus>(path, `/datasets/${datasetSegment(datasetId)}/status.json`, {
    signal,
    timeoutMs: 8_000,
  }).catch((error: unknown) => {
    if (signal?.aborted) throw error
    const liveRejection =
      error instanceof ApiError &&
      !error.fromSnapshot &&
      error.status !== null &&
      error.status >= 400 &&
      error.status < 500
    if (liveRejection) throw error
    // The live service is unreachable and no saved status exists: the job is
    // over from this screen's point of view, so the results can be attempted.
    const settled: JobStatus = { state: 'done', step: null, progress: 100, message: null }
    return settled
  })
}

export function getOverview(datasetId: string, signal?: AbortSignal): Promise<Overview> {
  return getJson<Overview>(
    `/api/datasets/${datasetSegment(datasetId)}/overview`,
    `/datasets/${datasetSegment(datasetId)}/overview.json`,
    { signal },
  )
}

export function getSpecies(datasetId: string, signal?: AbortSignal): Promise<SpeciesCard[]> {
  return getJson<SpeciesCard[]>(
    `/api/datasets/${datasetSegment(datasetId)}/species`,
    `/datasets/${datasetSegment(datasetId)}/species.json`,
    { signal },
  )
}

export function getSpeciesDetail(datasetId: string, name: string, signal?: AbortSignal): Promise<SpeciesDetail> {
  const segment = encodeURIComponent(speciesPathName(name))
  return getJson<SpeciesDetail>(
    `/api/species/${segment}?dataset=${datasetSegment(datasetId)}`,
    `/datasets/${datasetSegment(datasetId)}/species/${segment}.json`,
    { signal },
  )
}

export function getUnknowns(datasetId: string, signal?: AbortSignal): Promise<Unknowns> {
  return getJson<Unknowns>(
    `/api/datasets/${datasetSegment(datasetId)}/unknowns`,
    `/datasets/${datasetSegment(datasetId)}/unknowns.json`,
    { signal },
  )
}

export function getBiodiversity(datasetId: string, signal?: AbortSignal): Promise<Biodiversity> {
  return getJson<Biodiversity>(
    `/api/datasets/${datasetSegment(datasetId)}/biodiversity`,
    `/datasets/${datasetSegment(datasetId)}/biodiversity.json`,
    { signal },
  )
}

export function getPerformance(signal?: AbortSignal): Promise<Performance> {
  return getJson<Performance>('/api/performance', '/performance.json', { signal })
}

export function getReportSummary(datasetId: string, signal?: AbortSignal): Promise<ReportSummary> {
  return getJson<ReportSummary>(
    `/api/datasets/${datasetSegment(datasetId)}/report-summary`,
    `/datasets/${datasetSegment(datasetId)}/report-summary.json`,
    { signal },
  )
}

/* ------------------------------------------------------------------ */
/* Upload and downloads                                                */
/* ------------------------------------------------------------------ */

export interface UploadFiles {
  fasta: File
  counts: File | null
  samples: File | null
}

export async function uploadDataset(files: UploadFiles): Promise<UploadResponse> {
  const form = new FormData()
  form.append('fasta', files.fasta)
  if (files.counts) form.append('counts', files.counts)
  if (files.samples) form.append('samples', files.samples)

  let response: Response
  try {
    response = await request('/api/datasets', { method: 'POST', body: form }, { timeoutMs: UPLOAD_TIMEOUT_MS })
  } catch {
    throw new ApiError('The server could not be reached. Check the connection and try again.')
  }

  if (!response.ok) {
    const body = await response.text().catch(() => '')
    throw new ApiError(messageFromBody(body, response.status), response.status)
  }

  let parsed: unknown
  try {
    parsed = await response.json()
  } catch {
    throw new ApiError('The server accepted the upload but did not return a dataset id.')
  }

  if (parsed === null || typeof parsed !== 'object' || !('id' in parsed)) {
    throw new ApiError('The server accepted the upload but did not return a dataset id.')
  }
  const id = (parsed as Record<string, unknown>).id
  if (typeof id !== 'string' || id.length === 0) {
    throw new ApiError('The server accepted the upload but did not return a dataset id.')
  }
  return { id }
}

export function reportDownloadUrl(datasetId: string, format: 'pdf' | 'csv'): string {
  return `${API_URL}/api/datasets/${datasetSegment(datasetId)}/report.${format}`
}

export function apiBaseUrl(): string {
  return API_URL
}

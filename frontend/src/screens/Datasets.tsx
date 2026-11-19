import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useReducedMotion } from 'framer-motion'
import { ArrowLeft, FileCheck2, FileUp, UploadCloud, X } from 'lucide-react'
import { Page } from '../components/Page'
import { Wordmark } from '../components/Wordmark'
import { Spinner } from '../components/Spinner'
import { useToast } from '../components/Toast'
import { uploadDataset } from '../api'
import { formatNumber } from '../lib/format'
import { rememberLastDataset } from '../lib/datasets'

const FASTA_EXTENSIONS = ['.fasta', '.fa', '.fas']
const TABLE_EXTENSIONS = ['.tsv', '.csv']
const SHEET_EXTENSIONS = ['.csv']
const MAX_SEQUENCES = 2000

function extensionOf(filename: string): string {
  const dot = filename.lastIndexOf('.')
  return dot >= 0 ? filename.slice(dot).toLowerCase() : ''
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function validateFile(file: File, kind: 'fasta' | 'counts' | 'samples'): string | null {
  const extension = extensionOf(file.name)
  if (kind === 'fasta') {
    return FASTA_EXTENSIONS.includes(extension) ? null : 'Choose a FASTA file (.fasta, .fa or .fas).'
  }
  if (kind === 'counts') {
    return TABLE_EXTENSIONS.includes(extension) ? null : 'Choose a read-counts table (.tsv or .csv).'
  }
  return SHEET_EXTENSIONS.includes(extension) ? null : 'Choose a sample-locations sheet (.csv).'
}

export default function Datasets() {
  const navigate = useNavigate()
  const toast = useToast()
  const reduced = useReducedMotion() ?? false

  const fastaInput = useRef<HTMLInputElement>(null)
  const countsInput = useRef<HTMLInputElement>(null)
  const samplesInput = useRef<HTMLInputElement>(null)
  const dragDepth = useRef(0)
  const fastaCheck = useRef(0)

  const [fasta, setFasta] = useState<File | null>(null)
  const [fastaError, setFastaError] = useState<string | null>(null)
  const [fastaCount, setFastaCount] = useState<number | null>(null)
  const [fastaChecking, setFastaChecking] = useState(false)

  const [counts, setCounts] = useState<File | null>(null)
  const [countsError, setCountsError] = useState<string | null>(null)
  const [samples, setSamples] = useState<File | null>(null)
  const [samplesError, setSamplesError] = useState<string | null>(null)

  const [dragging, setDragging] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)

  async function acceptFasta(file: File): Promise<void> {
    const token = fastaCheck.current + 1
    fastaCheck.current = token

    const formatError = validateFile(file, 'fasta')
    if (formatError) {
      setFasta(null)
      setFastaCount(null)
      setFastaError(formatError)
      return
    }

    setFasta(file)
    setFastaError(null)
    setFastaCount(null)
    setFastaChecking(true)
    setSubmitError(null)

    try {
      const text = await file.text()
      if (fastaCheck.current !== token) return
      const headers = text.match(/^>/gm)
      const count = headers ? headers.length : 0
      if (count === 0) {
        setFasta(null)
        setFastaError('No FASTA headers were found. A sequence starts with a line beginning with ">".')
      } else if (count > MAX_SEQUENCES) {
        setFastaCount(count)
        setFastaError(
          `This file contains ${formatNumber(count)} sequences. The limit is ${formatNumber(MAX_SEQUENCES)}.`,
        )
      } else {
        setFastaCount(count)
      }
    } catch {
      if (fastaCheck.current !== token) return
      setFasta(null)
      setFastaError('This file could not be read.')
    } finally {
      if (fastaCheck.current === token) setFastaChecking(false)
    }
  }

  function acceptOptional(file: File, kind: 'counts' | 'samples'): void {
    const formatError = validateFile(file, kind)
    if (kind === 'counts') {
      setCountsError(formatError)
      setCounts(formatError ? null : file)
    } else {
      setSamplesError(formatError)
      setSamples(formatError ? null : file)
    }
  }

  function clearFasta(): void {
    fastaCheck.current += 1
    setFasta(null)
    setFastaCount(null)
    setFastaError(null)
    setFastaChecking(false)
    if (fastaInput.current) fastaInput.current.value = ''
  }

  function clearOptional(kind: 'counts' | 'samples'): void {
    if (kind === 'counts') {
      setCounts(null)
      setCountsError(null)
      if (countsInput.current) countsInput.current.value = ''
    } else {
      setSamples(null)
      setSamplesError(null)
      if (samplesInput.current) samplesInput.current.value = ''
    }
  }

  function handleDrop(event: React.DragEvent<HTMLDivElement>): void {
    event.preventDefault()
    dragDepth.current = 0
    setDragging(false)
    const file = event.dataTransfer.files.item(0)
    if (file) void acceptFasta(file)
  }

  // Locations are matched to samples through the counts table, so a sheet on its own would be ignored.
  const locationsNeedCounts = samples !== null && counts === null
  const canSubmit = fasta !== null && fastaCount !== null && !fastaChecking && !submitting && !locationsNeedCounts
  const totalSequences = fastaCount

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    if (!canSubmit || fasta === null) return

    setSubmitting(true)
    setSubmitError(null)
    try {
      const result = await uploadDataset({
        fasta,
        counts: countsError ? null : counts,
        samples: samplesError ? null : samples,
      })
      rememberLastDataset(result.id)
      toast.push('Upload received. Analysis started.', 'success')
      navigate(`/analysis/${encodeURIComponent(result.id)}`)
    } catch (error) {
      const message = error instanceof Error ? error.message : 'The upload could not be completed.'
      setSubmitError(message)
      toast.push(`Upload failed. ${message}`, 'error')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Page className="min-h-[70vh] pb-24">
      <header className="on-scene flex h-16 items-center justify-between px-5 md:px-8">
        <Wordmark />
        <Link to="/" className="btn-quiet text-caption">
          <ArrowLeft size={14} strokeWidth={1.75} aria-hidden="true" />
          Home
        </Link>
      </header>
      <div className="content">

        <section id="upload" className="pt-10" aria-labelledby="upload-heading">
          <div className="on-scene">
          <h1 id="upload-heading" className="font-display text-display text-deep">
            Upload your own data
          </h1>
          <p className="mt-4 text-body text-muted">
            A FASTA file is required. A read-counts table and a sample-locations sheet are optional but make the
            abundance and map views richer.
          </p>
          </div>

          <form onSubmit={handleSubmit} className="card mt-6 p-6 md:p-8">
            <div
              onDragEnter={(event) => {
                event.preventDefault()
                dragDepth.current += 1
                setDragging(true)
              }}
              onDragOver={(event) => event.preventDefault()}
              onDragLeave={() => {
                dragDepth.current = Math.max(0, dragDepth.current - 1)
                if (dragDepth.current === 0) setDragging(false)
              }}
              onDrop={handleDrop}
              className={`rounded-control border border-dashed px-5 py-7 transition-colors duration-200 md:px-7 ${
                dragging ? 'border-sea bg-sea-wash/60' : 'border-line bg-page/50'
              } ${dragging && !reduced ? 'scale-[1.01]' : 'scale-100'}`}
              style={{ transitionProperty: 'border-color, background-color, transform' }}
            >
              <input
                ref={fastaInput}
                type="file"
                accept=".fasta,.fa,.fas"
                className="sr-only"
                aria-label="FASTA file"
                onChange={(event) => {
                  const file = event.target.files?.item(0)
                  if (file) void acceptFasta(file)
                }}
              />

              {fasta === null ? (
                <div className="flex flex-col items-start gap-4">
                  <UploadCloud size={28} strokeWidth={1.25} className="text-sea" aria-hidden="true" />
                  <div>
                    <p className="text-body text-ink">
                      Drop a FASTA file here, or{' '}
                      <button type="button" onClick={() => fastaInput.current?.click()} className="link-quiet">
                        browse files
                      </button>
                      . <span className="text-muted">(required)</span>
                    </p>
                    <p className="mt-1.5 text-caption text-muted">
                      .fasta, .fa or .fas, up to {formatNumber(MAX_SEQUENCES)} sequences
                    </p>
                  </div>
                </div>
              ) : (
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="flex min-w-0 items-start gap-3">
                    <FileCheck2 size={22} strokeWidth={1.5} className="mt-0.5 shrink-0 text-sea" aria-hidden="true" />
                    <div className="min-w-0">
                      <p className="truncate text-body font-medium text-deep">{fasta.name}</p>
                      <p className="mt-0.5 text-caption text-muted">
                        {formatFileSize(fasta.size)}
                        {fastaChecking && ', checking sequences…'}
                        {!fastaChecking && totalSequences !== null && `, ${formatNumber(totalSequences)} sequences`}
                      </p>
                      {fastaError && (
                        <p className="mt-2 text-caption text-amber" role="alert">
                          {fastaError}
                        </p>
                      )}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={clearFasta}
                    className="inline-flex items-center gap-1 rounded-control px-2 py-1 text-caption font-medium text-muted transition-colors hover:text-deep"
                  >
                    <X size={14} strokeWidth={1.75} aria-hidden="true" />
                    Remove
                  </button>
                </div>
              )}

              {fasta === null && fastaError && (
                <p className="mt-4 text-caption text-amber" role="alert">
                  {fastaError}
                </p>
              )}
            </div>

            <div className="mt-4 grid gap-4 md:grid-cols-2">
              <div className="rounded-control border border-line bg-surface p-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="text-caption font-medium text-deep">
                      Read counts <span className="font-normal text-muted">(optional)</span>
                    </p>
                    <p className="mt-0.5 text-caption text-muted">.tsv or .csv: asv_id, sample_id, read_count</p>
                  </div>
                  {counts === null ? (
                    <button
                      type="button"
                      onClick={() => countsInput.current?.click()}
                      className="shrink-0 rounded-control border border-line px-2.5 py-1.5 text-caption font-medium text-deep transition-colors hover:border-sea/40"
                    >
                      Choose file
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => clearOptional('counts')}
                      aria-label="Remove read-counts table"
                      className="shrink-0 rounded-control p-1 text-muted transition-colors hover:text-deep"
                    >
                      <X size={15} strokeWidth={1.75} aria-hidden="true" />
                    </button>
                  )}
                </div>
                {counts && <p className="mt-2 truncate text-caption text-ink">{counts.name}</p>}
                {countsError && (
                  <p className="mt-2 text-caption text-amber" role="alert">
                    {countsError}
                  </p>
                )}
                <input
                  ref={countsInput}
                  type="file"
                  accept=".tsv,.csv"
                  className="sr-only"
                  aria-label="Read-counts table"
                  onChange={(event) => {
                    const file = event.target.files?.item(0)
                    if (file) acceptOptional(file, 'counts')
                  }}
                />
              </div>

              <div className="rounded-control border border-line bg-surface p-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="text-caption font-medium text-deep">
                      Sample locations <span className="font-normal text-muted">(optional)</span>
                    </p>
                    <p className="mt-0.5 text-caption text-muted">.csv: sample_id, latitude, longitude, date</p>
                  </div>
                  {samples === null ? (
                    <button
                      type="button"
                      onClick={() => samplesInput.current?.click()}
                      className="shrink-0 rounded-control border border-line px-2.5 py-1.5 text-caption font-medium text-deep transition-colors hover:border-sea/40"
                    >
                      Choose file
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => clearOptional('samples')}
                      aria-label="Remove sample-locations sheet"
                      className="shrink-0 rounded-control p-1 text-muted transition-colors hover:text-deep"
                    >
                      <X size={15} strokeWidth={1.75} aria-hidden="true" />
                    </button>
                  )}
                </div>
                {samples && <p className="mt-2 truncate text-caption text-ink">{samples.name}</p>}
                {samplesError && (
                  <p className="mt-2 text-caption text-amber" role="alert">
                    {samplesError}
                  </p>
                )}
                {locationsNeedCounts && (
                  <p className="mt-2 text-caption text-amber" role="alert">
                    Add the read-counts table too: it says which sequences come from which sample, so the locations
                    can be placed.
                  </p>
                )}
                <input
                  ref={samplesInput}
                  type="file"
                  accept=".csv"
                  className="sr-only"
                  aria-label="Sample-locations sheet"
                  onChange={(event) => {
                    const file = event.target.files?.item(0)
                    if (file) acceptOptional(file, 'samples')
                  }}
                />
              </div>
            </div>

            <div className="mt-6 flex flex-wrap items-center justify-between gap-4 border-t border-line pt-6">
              <p className="text-caption text-muted">
                FASTA (.fasta, .fa, .fas) plus optional counts (.tsv, .csv) and sample locations (.csv). Limit:{' '}
                {formatNumber(MAX_SEQUENCES)} sequences.
              </p>
              <button type="submit" className="btn-primary min-w-[152px]" disabled={!canSubmit}>
                {submitting ? (
                  <>
                    <Spinner tone="white" label="Uploading" />
                    Run analysis
                  </>
                ) : (
                  <>
                    <FileUp size={16} strokeWidth={1.75} aria-hidden="true" />
                    Run analysis
                  </>
                )}
              </button>
            </div>

            {submitError && (
              <p className="mt-4 text-caption text-amber" role="alert">
                {submitError}
              </p>
            )}
          </form>
        </section>
      </div>
    </Page>
  )
}

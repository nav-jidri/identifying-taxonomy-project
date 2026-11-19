import type { ReactNode } from 'react'

export function DatasetBadge({ simulated }: { simulated: boolean }) {
  return simulated ? (
    <span className="pill border-line bg-page text-muted">Simulated</span>
  ) : (
    <span className="pill border-sea/40 bg-sea-wash text-sea">Real eDNA</span>
  )
}

export function Tag({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'neutral' | 'sea' | 'amber' }) {
  const tones: Record<'neutral' | 'sea' | 'amber', string> = {
    neutral: 'border-line bg-page text-muted',
    sea: 'border-sea/40 bg-sea-wash text-sea',
    amber: 'border-amber/40 bg-amber-wash text-amber',
  }
  return <span className={`pill ${tones[tone]}`}>{children}</span>
}

const THREATENED = new Set(['CR', 'EN', 'VU', 'NT'])

export function IucnBadge({ status }: { status: string | null }) {
  if (status === null || status.trim().length === 0) return null
  const vulnerable = THREATENED.has(status.toUpperCase())
  return (
    <span className={`pill ${vulnerable ? 'border-amber/40 bg-amber-wash text-amber' : 'border-line bg-page text-muted'}`}>
      IUCN {status}
    </span>
  )
}

export function VerifiedTag() {
  return (
    <span className="pill border-sea/40 bg-sea-wash text-sea">
      Its DNA closely matches this species' reference sequence
    </span>
  )
}

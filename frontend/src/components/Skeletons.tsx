import type { ReactNode } from 'react'

export function Skeleton({ className = '' }: { className?: string }) {
  return <div aria-hidden="true" className={`skeleton ${className}`} />
}

export function TextLines({ lines = 3, className = '' }: { lines?: number; className?: string }) {
  return (
    <div className={`space-y-2.5 ${className}`} aria-hidden="true">
      {Array.from({ length: lines }).map((_, index) => (
        <Skeleton key={index} className={`h-3.5 ${index === lines - 1 ? 'w-2/3' : 'w-full'}`} />
      ))}
    </div>
  )
}

export function PageSkeleton() {
  return (
    <div className="content py-12" role="status" aria-label="Loading">
      <Skeleton className="h-3 w-24" />
      <Skeleton className="mt-5 h-10 w-2/3 max-w-md" />
      <Skeleton className="mt-4 h-4 w-1/2 max-w-sm" />
      <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, index) => (
          <div key={index} className="card p-6">
            <Skeleton className="h-3 w-20" />
            <Skeleton className="mt-4 h-9 w-16" />
          </div>
        ))}
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-12">
        <div className="card p-6 lg:col-span-7">
          <Skeleton className="h-4 w-28" />
          <Skeleton className="mt-4 h-64 w-full" />
        </div>
        <div className="card p-6 lg:col-span-5">
          <Skeleton className="h-4 w-36" />
          <div className="mt-6 space-y-5">
            {Array.from({ length: 6 }).map((_, index) => (
              <div key={index}>
                <Skeleton className="h-3.5 w-40" />
                <Skeleton className="mt-2.5 h-2 w-full" />
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}


export function SpeciesGridSkeleton({ count = 6 }: { count?: number }) {
  return (
    <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3" role="status" aria-label="Loading species">
      {Array.from({ length: count }).map((_, index) => (
        <div key={index} className="card overflow-hidden">
          <Skeleton className="aspect-[4/3] w-full rounded-none" />
          <div className="p-5">
            <Skeleton className="h-5 w-3/4" />
            <Skeleton className="mt-3 h-3.5 w-1/2" />
            <Skeleton className="mt-5 h-3 w-1/3" />
            <Skeleton className="mt-3 h-1.5 w-full" />
          </div>
        </div>
      ))}
    </div>
  )
}

export function DetailSkeleton() {
  return (
    <div className="content py-10" role="status" aria-label="Loading species">
      <Skeleton className="h-3.5 w-28" />
      <div className="mt-8 grid gap-8 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <Skeleton className="aspect-[4/3] w-full rounded-card" />
          <Skeleton className="mt-3 h-3 w-40" />
        </div>
        <div className="lg:col-span-7">
          <Skeleton className="h-3 w-48" />
          <Skeleton className="mt-5 h-12 w-3/4" />
          <Skeleton className="mt-3 h-5 w-1/2" />
          <div className="mt-6 flex gap-2">
            <Skeleton className="h-6 w-20 rounded-full" />
            <Skeleton className="h-6 w-20 rounded-full" />
          </div>
          <TextLines lines={4} className="mt-8" />
        </div>
      </div>
      <div className="mt-12 grid gap-6 lg:grid-cols-12">
        <div className="card p-6 lg:col-span-7">
          <Skeleton className="h-5 w-32" />
          <Skeleton className="mt-5 h-72 w-full" />
        </div>
        <div className="card p-6 lg:col-span-5">
          <Skeleton className="h-5 w-40" />
          <div className="mt-6 space-y-5">
            {Array.from({ length: 5 }).map((_, index) => (
              <Skeleton key={index} className="h-3.5 w-full" />
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

export function ChartSkeleton({ className = '' }: { className?: string }) {
  return (
    <div className={`card p-6 ${className}`} role="status" aria-label="Loading chart">
      <Skeleton className="h-3 w-24" />
      <Skeleton className="mt-4 h-4 w-40" />
      <div className="mt-8 flex h-56 items-end gap-4">
        {[62, 84, 48, 72, 56, 88, 44].map((height, index) => (
          <div
            key={index}
            className="skeleton flex-1"
            style={{ height: `${height}%` }}
            aria-hidden="true"
          />
        ))}
      </div>
    </div>
  )
}

export function TableSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div className="card overflow-hidden" role="status" aria-label="Loading table">
      <div className="border-b border-line px-5 py-4">
        <Skeleton className="h-3 w-32" />
      </div>
      {Array.from({ length: rows }).map((_, index) => (
        <div key={index} className="flex items-center gap-6 border-b border-line px-5 py-4 last:border-b-0">
          <Skeleton className="h-4 w-40" />
          <Skeleton className="h-4 w-20" />
          <Skeleton className="h-4 w-20" />
          <Skeleton className="ml-auto h-4 w-16" />
        </div>
      ))}
    </div>
  )
}

export function CardBlockSkeleton({ children }: { children?: ReactNode }) {
  return (
    <div className="card p-6">
      <Skeleton className="h-4 w-32" />
      <div className="mt-5">{children ?? <TextLines lines={4} />}</div>
    </div>
  )
}

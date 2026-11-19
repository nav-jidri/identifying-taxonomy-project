import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { AlertCircle } from 'lucide-react'

export interface StateAction {
  label: string
  to?: string
  onClick?: () => void
}

function Action({ action, variant }: { action: StateAction; variant: 'primary' | 'secondary' }) {
  const className = variant === 'primary' ? 'btn-primary' : 'btn-secondary'
  const content = (
    <>
      {action.label}
    </>
  )

  if (action.to) {
    return (
      <Link to={action.to} className={className}>
        {content}
      </Link>
    )
  }

  return (
    <button type="button" onClick={action.onClick} className={className}>
      {content}
    </button>
  )
}

export function EmptyState({
  title,
  description,
  action,
  children,
}: {
  title?: string
  description: string
  action?: StateAction
  children?: ReactNode
}) {
  return (
    <div className="rounded-card border border-dashed border-line bg-surface/70 px-6 py-10 md:px-8">
      {title && <h3 className="font-display text-subhead text-deep">{title}</h3>}
      <p className={`max-w-xl text-body text-muted ${title ? 'mt-2' : ''}`}>{description}</p>
      {action && (
        <div className="mt-6">
          <Action action={action} variant="secondary" />
        </div>
      )}
      {children}
    </div>
  )
}

export function ErrorState({
  title = 'Something went wrong',
  message,
  onRetry,
  action,
}: {
  title?: string
  message: string
  onRetry?: () => void
  action?: StateAction
}) {
  return (
    <div className="rounded-card border border-line bg-surface px-6 py-8 md:px-8">
      <div className="flex items-start gap-3">
        <AlertCircle size={20} strokeWidth={1.5} className="mt-0.5 shrink-0 text-amber" aria-hidden="true" />
        <div className="min-w-0">
          <h3 className="font-display text-subhead text-deep">{title}</h3>
          <p className="mt-1 max-w-xl text-body text-muted">{message}</p>
          <div className="mt-5 flex flex-wrap items-center gap-4">
            {onRetry && (
              <button type="button" onClick={onRetry} className="btn-secondary">
                Try again
              </button>
            )}
            {action && <Action action={action} variant="secondary" />}
          </div>
        </div>
      </div>
    </div>
  )
}

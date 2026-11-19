import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Database } from 'lucide-react'
import { duration, easingState } from '../motion'
import { useDatasetMeta } from '../lib/datasets'
import { Wordmark } from './Wordmark'

interface NavItem {
  label: string
  to: string
}

export function TopBar({ datasetId }: { datasetId: string | null }) {
  const location = useLocation()
  const [scrolled, setScrolled] = useState(false)
  const dataset = useDatasetMeta(datasetId)

  useEffect(() => {
    const onScroll = (): void => setScrolled(window.scrollY > 8)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  const datasetLinks: NavItem[] = datasetId
    ? [
        { label: 'Overview', to: `/d/${datasetId}/overview` },
        { label: 'Species', to: `/d/${datasetId}/species` },
        { label: 'Unknown DNA', to: `/d/${datasetId}/unknown` },
        { label: 'Biodiversity', to: `/d/${datasetId}/biodiversity` },
      ]
    : []

  const links: NavItem[] = [
    ...datasetLinks,
    { label: 'How well it works', to: '/performance' },
    ...(datasetId ? [{ label: 'Report', to: `/d/${datasetId}/report` }] : []),
  ]

  const isActive = (to: string): boolean => {
    if (to === '/performance') return location.pathname === '/performance'
    return location.pathname === to || location.pathname.startsWith(`${to}/`)
  }

  return (
    <>
      <header
        className={`no-print sticky top-0 z-40 bg-page/85 backdrop-blur-md transition-colors duration-200 ${
          scrolled ? 'border-b border-line' : 'border-b border-transparent'
        }`}
      >
        <div className="flex h-16 items-center gap-6 px-5 md:px-8">
          <Wordmark />

          <nav
            aria-label="Sections"
            className="flex min-w-0 flex-1 items-stretch gap-5 self-stretch overflow-x-auto [scrollbar-width:none] md:justify-end md:gap-7"
          >
            {links.map((link) => {
              const active = isActive(link.to)
              return (
                <Link
                  key={link.to}
                  to={link.to}
                  aria-current={active ? 'page' : undefined}
                  className={`relative flex shrink-0 items-center whitespace-nowrap text-caption font-medium transition-colors duration-150 ${
                    active ? 'text-deep' : 'text-muted hover:text-deep'
                  }`}
                >
                  {link.label}
                  {active && (
                    <motion.span
                      layoutId="nav-underline"
                      className="absolute inset-x-0 bottom-0 h-[2px] bg-mark"
                      transition={{ duration: duration.small, ease: easingState }}
                      aria-hidden="true"
                    />
                  )}
                </Link>
              )
            })}
          </nav>
        </div>
      </header>

      <div className="no-print flex justify-end px-5 pt-3 md:px-8">
        {datasetId ? (
          <div className="flex items-center gap-1 rounded-full border border-line bg-surface/80 py-1 pl-3 pr-1.5">
            <Database size={14} strokeWidth={1.5} className="shrink-0 text-muted" aria-hidden="true" />
            <span className="max-w-[220px] truncate text-caption font-medium text-deep">
              {dataset?.name ?? 'Selected dataset'}
            </span>
            <Link
              to="/datasets"
              className="shrink-0 rounded-full px-2 py-1 text-caption font-medium text-sea transition-colors duration-150 hover:bg-sea-wash"
            >
              Change
            </Link>
          </div>
        ) : (
          <Link
            to="/datasets"
            className="rounded-control border border-line bg-surface/80 px-3 py-1.5 text-caption font-medium text-deep transition-colors duration-150 hover:border-sea/40"
          >
            Upload data
          </Link>
        )}
      </div>
    </>
  )
}

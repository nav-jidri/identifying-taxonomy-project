import { lazy, Suspense, useEffect, useLayoutEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { BrowserRouter, Link, Route, Routes, useLocation } from 'react-router-dom'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { TopBar } from './components/TopBar'
import { Footer } from './components/Footer'
import { DIVE_SECONDS, Ocean, depthFor } from './components/Ocean'
import { ToastProvider } from './components/Toast'
import { PageSkeleton } from './components/Skeletons'
import { EmptyState } from './components/States'
import { ensureCatalogue, readLastDataset, rememberLastDataset } from './lib/datasets'

const Landing = lazy(() => import('./screens/Landing'))
const Datasets = lazy(() => import('./screens/Datasets'))
const Analysis = lazy(() => import('./screens/Analysis'))
const Overview = lazy(() => import('./screens/Overview'))
const Species = lazy(() => import('./screens/Species'))
const SpeciesDetail = lazy(() => import('./screens/SpeciesDetail'))
const Unknowns = lazy(() => import('./screens/Unknowns'))
const Biodiversity = lazy(() => import('./screens/Biodiversity'))
const Performance = lazy(() => import('./screens/Performance'))
const Report = lazy(() => import('./screens/Report'))

function datasetIdFromPath(pathname: string): string | null {
  const match = /^\/d\/([^/]+)\//.exec(pathname)
  if (!match) return null
  try {
    return decodeURIComponent(match[1])
  } catch {
    return match[1]
  }
}

function withSkeleton(element: ReactNode): ReactNode {
  return <Suspense fallback={<PageSkeleton />}>{element}</Suspense>
}

function NotFound() {
  return (
    <div className="content py-16">
      <EmptyState
        title="Page not found"
        description="This page does not exist. Start again from the home screen."
        action={{ label: 'Go home', to: '/' }}
      />
      <p className="mt-6 text-caption text-muted">
        Or{' '}
        <Link to="/datasets" className="link-quiet">
          upload your data
        </Link>
        .
      </p>
    </div>
  )
}

function Shell() {
  const location = useLocation()
  const pathDatasetId = datasetIdFromPath(location.pathname)
  const datasetId = pathDatasetId ?? readLastDataset()
  const hideTopBar = location.pathname === '/' || location.pathname === '/datasets'
  const isReport = /^\/d\/[^/]+\/report\/?$/.test(location.pathname)
  const reduced = useReducedMotion() ?? false

  // Dive when going from above the water to below it, rise on the way back. Decided during render
  // so the new page is hidden before its first paint.
  const depth = depthFor(location.pathname)
  const [lastDepth, setLastDepth] = useState(depth)
  const [moving, setMoving] = useState(false)
  if (depth !== lastDepth) {
    setLastDepth(depth)
    setMoving(!reduced && ((lastDepth === 'surface' && depth === 'under') || (lastDepth === 'under' && depth === 'surface')))
  }

  useLayoutEffect(() => {
    document.documentElement.dataset.depth = depth
  }, [depth])

  useEffect(() => {
    if (!moving) return
    const timer = window.setTimeout(() => setMoving(false), DIVE_SECONDS * 1000 * 0.8)
    return () => window.clearTimeout(timer)
  }, [moving])

  useEffect(() => {
    if (pathDatasetId) rememberLastDataset(pathDatasetId)
  }, [pathDatasetId])

  useEffect(() => {
    if (datasetId) ensureCatalogue()
  }, [datasetId])

  useEffect(() => {
    window.scrollTo({ top: 0, left: 0, behavior: 'auto' })
  }, [location.pathname])

  return (
    <>
    <Ocean depth={depth} moving={moving} />
    <motion.div
      className="flex min-h-screen flex-col"
      initial={false}
      animate={{ opacity: moving ? 0 : 1 }}
      transition={{ duration: moving ? 0 : 0.6, ease: 'easeOut' }}
    >
      <a
        href="#main"
        className="no-print sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-[90] focus:rounded-control focus:bg-deep focus:px-4 focus:py-2 focus:text-body focus:text-page"
      >
        Skip to content
      </a>

      {!hideTopBar && <TopBar datasetId={datasetId} />}

      <main id="main" className="flex-1">
        <AnimatePresence mode="wait" initial={false}>
          <Routes location={location} key={location.pathname}>
            <Route path="/" element={withSkeleton(<Landing />)} />
            <Route path="/datasets" element={withSkeleton(<Datasets />)} />
            <Route path="/analysis/:id" element={withSkeleton(<Analysis />)} />
            <Route path="/d/:id/overview" element={withSkeleton(<Overview />)} />
            <Route path="/d/:id/species" element={withSkeleton(<Species />)} />
            <Route path="/d/:id/species/:name" element={withSkeleton(<SpeciesDetail />)} />
            <Route path="/d/:id/unknown" element={withSkeleton(<Unknowns />)} />
            <Route path="/d/:id/biodiversity" element={withSkeleton(<Biodiversity />)} />
            <Route path="/d/:id/report" element={withSkeleton(<Report />)} />
            <Route path="/performance" element={withSkeleton(<Performance />)} />
            <Route path="*" element={withSkeleton(<NotFound />)} />
          </Routes>
        </AnimatePresence>
      </main>

      {!isReport && <Footer />}
    </motion.div>
    </>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <Shell />
      </ToastProvider>
    </BrowserRouter>
  )
}

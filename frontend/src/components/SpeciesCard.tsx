import { forwardRef } from 'react'
import { Link } from 'react-router-dom'
import { motion, type Variants } from 'framer-motion'
import type { SpeciesCard as SpeciesCardData } from '../types'
import { speciesPathName } from '../api'
import { formatPercent, percentWidth, pluralize } from '../lib/format'
import { easingEntrance, hoverTransition } from '../motion'
import { SpeciesPhoto } from './SpeciesPhoto'

interface SpeciesCardProps {
  species: SpeciesCardData
  datasetId: string
  variants?: Variants
  staggerItem?: boolean
}

// forwardRef: the species grid's AnimatePresence (popLayout) measures each card through its ref.
export const SpeciesCard = forwardRef<HTMLDivElement, SpeciesCardProps>(function SpeciesCard(
  { species, datasetId, variants, staggerItem = false },
  ref,
) {
  const commonName = species.common_name ?? species.name
  const confidenceLabel = formatPercent(species.confidence)
  const detailPath = `/d/${datasetId}/species/${encodeURIComponent(speciesPathName(species.name))}`

  return (
    <motion.div
      ref={ref}
      layout
      variants={variants}
      initial={staggerItem ? 'initial' : false}
      animate={staggerItem ? 'animate' : undefined}
      exit={{ opacity: 0, transition: { duration: 0.16 } }}
      whileHover={{ y: -2 }}
      whileTap={{ scale: 0.99 }}
      transition={hoverTransition}
      className="h-full"
    >
      <Link to={detailPath} className="group block h-full rounded-card focus-visible:outline-none">
        <motion.article
          layout
          className="card flex h-full flex-col overflow-hidden transition-colors duration-200 group-hover:border-sea/40 group-focus-visible:border-sea"
        >
          <SpeciesPhoto
            src={species.image_url}
            alt={`${commonName} (${species.name})`}
            family={species.family}
            className="aspect-[4/3] w-full"
            layoutId={`species-photo-${species.name}`}
            zoomOnHover
          />
          <div className="flex flex-1 flex-col p-5">
            <dl className="space-y-2">
              <div>
                <dt className="text-caption text-muted">Name</dt>
                <motion.dd layoutId={`species-name-${species.name}`} className="font-display text-subhead leading-snug text-deep">
                  {species.common_name ?? <span className="italic">{species.name}</span>}
                </motion.dd>
              </div>
              <div>
                <dt className="text-caption text-muted">Scientific name</dt>
                <dd className="italic text-body text-ink">{species.name}</dd>
              </div>
              <div>
                <dt className="text-caption text-muted">Family</dt>
                <dd className="text-body text-ink">{species.family ?? 'Not recorded'}</dd>
              </div>
            </dl>
            <p className="mt-3 text-caption text-muted">
              Found in {species.n_samples} {pluralize(species.n_samples, 'sample')}
            </p>

            <div className="mt-auto pt-5">
              <div className="flex items-center justify-between text-caption">
                <span className="text-muted">Confidence</span>
                <span className="tabular font-medium text-deep">{confidenceLabel}</span>
              </div>
              <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-track">
                <motion.div
                  className="h-full rounded-full bg-sea"
                  initial={{ width: 0 }}
                  animate={{ width: `${percentWidth(species.confidence)}%` }}
                  transition={{ duration: 0.45, ease: easingEntrance }}
                />
              </div>
              <p className="mt-4">
                <span className="pill border-sea/40 bg-sea-wash text-sea group-hover:border-sea">More information</span>
              </p>
            </div>
          </div>
        </motion.article>
      </Link>
    </motion.div>
  )
})

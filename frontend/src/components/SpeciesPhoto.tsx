import { useState } from 'react'
import { motion } from 'framer-motion'

export function SpeciesPhoto({
  src,
  alt,
  family,
  className = '',
  layoutId,
  zoomOnHover = false,
}: {
  src: string | null
  alt: string
  family: string | null
  className?: string
  layoutId?: string
  zoomOnHover?: boolean
}) {
  const [failed, setFailed] = useState(false)
  const showImage = src !== null && src.length > 0 && !failed

  return (
    <motion.div layoutId={layoutId} className={`relative overflow-hidden bg-track ${className}`}>
      {showImage ? (
        <>
          {/* Whole fish, never cropped; a blurred copy of the same photo fills the spare space. */}
          <img src={src} alt="" aria-hidden="true" className="absolute inset-0 h-full w-full scale-110 object-cover opacity-60 blur-xl" />
          <img
            src={src}
            alt={alt}
            loading="lazy"
            decoding="async"
            onError={() => setFailed(true)}
            className={`relative h-full w-full object-contain ${
              zoomOnHover ? 'transition-transform duration-200 ease-state group-hover:scale-[1.03]' : ''
            }`}
          />
        </>
      ) : (
        <div className="flex h-full w-full flex-col items-center justify-center gap-3 bg-sea-wash px-4 py-6 text-center">
          <svg width="56" height="32" viewBox="6 10 46 34" fill="none" aria-hidden="true">
            <path
              d="M11 30c7-8 15.6-11.7 24.4-10.8 6 .6 10.3 4.3 13.1 10.8-2.8 6.5-7.1 10.2-13.1 10.8C26.6 41.7 18 38 11 30Z M11.5 30 6 23.5l1 13 4.5-6.5Z"
              stroke="rgb(var(--c-sea-soft))"
              strokeWidth="1.25"
              strokeLinejoin="round"
            />
          </svg>
          <span className="text-caption text-muted">{family ? `No photo, family ${family}` : 'No photo'}</span>
        </div>
      )}
    </motion.div>
  )
}

import { motion, useReducedMotion } from 'framer-motion'
import type { ReactNode } from 'react'
import { revealOnView } from '../motion'

export function SectionHeading({
  id,
  eyebrow,
  title,
  description,
  action,
  className = '',
}: {
  id?: string
  eyebrow?: string
  title: string
  description?: string
  action?: ReactNode
  className?: string
}) {
  const reduced = useReducedMotion() ?? false

  return (
    <motion.div
      variants={revealOnView(reduced)}
      initial="hidden"
      whileInView="visible"
      viewport={{ once: true, margin: '-60px' }}
      className={`flex flex-wrap items-end justify-between gap-4 ${className}`}
    >
      <div className="max-w-2xl">
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h2 id={id} className={`font-display text-section text-deep ${eyebrow ? 'mt-2' : ''} ${id ? 'section-anchor' : ''}`}>
          {title}
        </h2>
        {description && <p className="mt-2 text-body text-muted">{description}</p>}
      </div>
      {action}
    </motion.div>
  )
}

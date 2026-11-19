import { motion, useReducedMotion } from 'framer-motion'
import type { ReactNode } from 'react'
import { revealOnView } from '../motion'

/** Section heading that fades in once when it enters the viewport. */
export function RevealHeading({
  id,
  children,
  className = '',
}: {
  id?: string
  children: ReactNode
  className?: string
}) {
  const reduced = useReducedMotion() ?? false

  return (
    <motion.h2
      id={id}
      variants={revealOnView(reduced)}
      initial="hidden"
      whileInView="visible"
      viewport={{ once: true, margin: '-60px' }}
      className={className}
    >
      {children}
    </motion.h2>
  )
}

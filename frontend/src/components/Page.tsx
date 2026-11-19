import { motion, useReducedMotion } from 'framer-motion'
import type { ReactNode } from 'react'
import { pageVariants } from '../motion'

/** Shared page frame: fades out, then fades in and rises 12px. */
export function Page({ children, className = '' }: { children: ReactNode; className?: string }) {
  const reduced = useReducedMotion() ?? false
  return (
    <motion.div
      variants={pageVariants(reduced)}
      initial="initial"
      animate="animate"
      exit="exit"
      className={className}
    >
      {children}
    </motion.div>
  )
}

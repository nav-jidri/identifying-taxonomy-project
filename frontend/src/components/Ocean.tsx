import { useEffect, useRef } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import { SeaCanvas } from './SeaCanvas'

export type Depth = 'surface' | 'under' | 'none'

/** Where each route sits: above the water, under it, or (the printable report) with no ocean at all. */
export function depthFor(pathname: string): Depth {
  if (pathname === '/' || pathname === '/datasets' || pathname.startsWith('/analysis/')) return 'surface'
  if (/^\/d\/[^/]+\/report\/?$/.test(pathname)) return 'none'
  if (pathname.startsWith('/d/') || pathname === '/performance') return 'under'
  return 'surface'
}

// Seconds for the camera to travel between the surface and the deep.
export const DIVE_SECONDS = 1.9

// Shafts of light from the surface. k is how far each one drifts sideways per pixel scrolled,
// so nearer and farther shafts move at different speeds, like parallax in real water.
const RAYS = [
  { left: 6, width: 9, rotate: 14, duration: 17, delay: 0, k: -0.06 },
  { left: 20, width: 5, rotate: 9, duration: 13, delay: -4, k: 0.035 },
  { left: 35, width: 12, rotate: 6, duration: 21, delay: -9, k: -0.025 },
  { left: 52, width: 6, rotate: 2, duration: 15, delay: -2, k: 0.05 },
  { left: 66, width: 10, rotate: -4, duration: 19, delay: -12, k: -0.04 },
  { left: 82, width: 7, rotate: -9, duration: 16, delay: -6, k: 0.06 },
]

/**
 * The ocean behind every page: one scene 300vh tall (sky and sea, the water column, the deep).
 * Diving and rising move the camera through it. Under water, scrolling sways the light shafts.
 */
export function Ocean({ depth, moving }: { depth: Depth; moving: boolean }) {
  const reduced = useReducedMotion() ?? false
  const deepRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (depth !== 'under' || reduced) return
    let frame = 0
    const update = (): void => {
      frame = 0
      deepRef.current?.style.setProperty('--scroll', String(window.scrollY))
    }
    const onScroll = (): void => {
      if (!frame) frame = requestAnimationFrame(update)
    }
    update()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      window.removeEventListener('scroll', onScroll)
      cancelAnimationFrame(frame)
    }
  }, [depth, reduced])

  if (depth === 'none') return null

  return (
    <div aria-hidden="true" className="ocean no-print">
      <motion.div
        className="ocean-scene"
        initial={false}
        animate={{ y: depth === 'under' ? '-200vh' : '0vh' }}
        transition={moving ? { duration: DIVE_SECONDS, ease: [0.65, 0, 0.35, 1] } : { duration: 0 }}
      >
        <div className="ocean-surface">
          <SeaCanvas active={depth === 'surface' || moving} reduced={reduced} />
          <div className="ocean-scrim" />
        </div>
        <div className="ocean-deep" ref={deepRef}>
          <div className="ocean-rays">
            {RAYS.map((ray) => (
              <span
                key={ray.left}
                className="ocean-ray-track"
                style={{ left: `${ray.left}vw`, width: `${ray.width}vw`, ['--k' as string]: ray.k }}
              >
                <span
                  className="ocean-ray"
                  style={{
                    ['--ray-rotate' as string]: `${ray.rotate}deg`,
                    animationDuration: `${ray.duration}s`,
                    animationDelay: `${ray.delay}s`,
                  }}
                />
              </span>
            ))}
          </div>
          <div className="ocean-depth-shade" />
        </div>
      </motion.div>
    </div>
  )
}

import type { Transition, Variants } from 'framer-motion'

export type EasingTuple = [number, number, number, number]

/** Entrance easing: confident, decelerating. */
export const easingEntrance: EasingTuple = [0.22, 1, 0.36, 1]
/** UI state easing: symmetric and quick. */
export const easingState: EasingTuple = [0.4, 0, 0.2, 1]

export const duration = {
  hover: 0.15,
  small: 0.2,
  pageOut: 0.16,
  pageIn: 0.32,
  reveal: 0.45,
  stagger: 0.04,
  count: 0.7,
} as const

export const uiTransition: Transition = { duration: duration.small, ease: easingState }
export const hoverTransition: Transition = { duration: duration.hover, ease: easingState }

/** Page enter / leave, reduced to opacity when motion is reduced. */
export function pageVariants(reduced: boolean): Variants {
  return {
    initial: reduced ? { opacity: 0 } : { opacity: 0, y: 12 },
    animate: {
      opacity: 1,
      y: 0,
      transition: {
        duration: reduced ? duration.small : duration.pageIn,
        ease: easingEntrance,
      },
    },
    exit: {
      opacity: 0,
      transition: { duration: reduced ? duration.small : duration.pageOut, ease: easingState },
    },
  }
}

/** Container that staggers its children once, on first mount. */
export function staggerContainer(reduced: boolean, delayChildren = 0): Variants {
  return {
    initial: {},
    animate: {
      transition: {
        staggerChildren: reduced ? 0 : duration.stagger,
        delayChildren: reduced ? 0 : delayChildren,
      },
    },
  }
}

/** Child of a stagger container: fade plus 8px rise. */
export function staggerItem(reduced: boolean): Variants {
  return {
    initial: reduced ? { opacity: 0 } : { opacity: 0, y: 8 },
    animate: {
      opacity: 1,
      y: 0,
      transition: { duration: reduced ? duration.small : duration.reveal, ease: easingEntrance },
    },
  }
}

/** Section heading reveal, triggered once when scrolled into view. */
export function revealOnView(reduced: boolean): Variants {
  return {
    hidden: reduced ? { opacity: 0 } : { opacity: 0, y: 8 },
    visible: {
      opacity: 1,
      y: 0,
      transition: { duration: reduced ? duration.small : duration.reveal, ease: easingEntrance },
    },
  }
}

export const cardHover = {
  rest: { y: 0 },
  hover: { y: -2, transition: { duration: duration.small, ease: easingState } },
} satisfies Variants

export const cardTap = { scale: 0.99 }

/** Colour tokens used by charts, kept in one place. */
export const seriesColor: Record<string, string> = {
  'Our model': 'rgb(var(--c-mark))',
  'CNN only': 'rgb(var(--c-sea-soft))',
  MMseqs2: 'rgb(var(--c-faint))',
  BLAST: 'rgb(var(--c-slate))',
  'Probabilistic estimate': 'rgb(var(--c-deep))',
}

/** Restrained categorical tones for unknown DNA groups (no rainbow). */
export const groupTones = ['rgb(var(--c-sea))', 'rgb(var(--c-deep))', 'rgb(var(--c-slate))', 'rgb(var(--c-sea-soft))', 'rgb(var(--c-faint))', '#A8834A']

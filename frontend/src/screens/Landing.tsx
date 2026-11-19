import { Link } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import { Page } from '../components/Page'
import { Wordmark } from '../components/Wordmark'
import { getSummary } from '../api'
import { useApiQuery } from '../hooks/useApiQuery'
import { formatNumber } from '../lib/format'
import { staggerContainer, staggerItem } from '../motion'

const STEPS = [
  {
    number: '1',
    title: 'Collect water',
    text: 'A litre of seawater holds the shed cells and mucus of the fish that swam through it.',
  },
  {
    number: '2',
    title: 'Sequence one marker',
    text: 'About 170 bases of the mitochondrial 12S gene are copied and read, from every species in the sample at once.',
  },
  {
    number: '3',
    title: 'Name the species',
    text: 'A neural network names the species. When it is not sure enough, it falls back to the genus or family.',
  },
]

export default function Landing() {
  const reduced = useReducedMotion() ?? false
  const { state, reload } = useApiQuery((signal) => getSummary(signal), 'summary')

  const comparisonMethods =
    state.status === 'success'
      ? state.data.methods.filter((method) => method !== 'Our model' && method !== 'CNN only')
      : []

  return (
    <Page className="min-h-[70vh]">
      <header className="on-scene flex h-16 items-center justify-between px-5 md:px-8">
        <Wordmark />
        <Link to="/performance" className="text-caption font-medium text-muted hover:text-deep">
          How well it works
        </Link>
      </header>
      <div className="content">

        <section className="on-scene flex min-h-[calc(100vh-4rem)] flex-col justify-center pb-24 pt-10">
          <h1 className="max-w-[14ch] font-display text-display font-medium tracking-[-0.01em] text-deep md:text-hero">
            Which fish live in this water?
          </h1>

          <p className="mt-6 max-w-[38rem] text-lede text-muted">
            Upload the 12S DNA sequenced from a seawater sample. We name the fish it came from, say how sure we are,
            and set aside DNA that matches nothing in the reference library.
          </p>

          <div className="mt-9 flex flex-wrap items-center gap-x-6 gap-y-4">
            <Link to="/datasets" className="btn-primary px-5">
              Upload your data
            </Link>
            <div className="min-h-[22px] text-[15px] leading-6 text-muted">
              {state.status === 'loading' && <div className="skeleton h-4 w-[18rem] max-w-full" aria-hidden="true" />}
              {state.status === 'success' && (
                <p>
                  Matched against <span className="tabular font-medium text-ink">{formatNumber(state.data.reference_species)}</span>{' '}
                  fish, shark and ray species
                  {comparisonMethods.length > 0 && <>, and checked against {comparisonMethods.join(' and ')}</>}.
                </p>
              )}
              {state.status === 'error' && (
                <p>
                  Reference library details are unavailable.{' '}
                  <button type="button" onClick={reload} className="link-quiet">
                    Try again
                  </button>
                </p>
              )}
            </div>
          </div>
        </section>

        <div className="flex min-h-screen items-center py-16">
        <div className="card w-full p-6 md:p-10">

        <motion.section
          variants={staggerContainer(reduced, 0.05)}
          initial="initial"
          animate="animate"
          aria-label="How it works"
          className="grid gap-10 md:grid-cols-3 md:gap-10"
        >
          {STEPS.map((step) => (
            <motion.div key={step.number} variants={staggerItem(reduced)} className="border-t border-line pt-5">
              <h2 className="flex items-baseline gap-3 font-display text-subhead text-deep">
                <span className="font-display text-lede text-sea">{step.number}</span>
                {step.title}
              </h2>
              <p className="mt-2 max-w-xs text-body text-muted">{step.text}</p>
            </motion.div>
          ))}
        </motion.section>
        </div>
        </div>
      </div>
    </Page>
  )
}

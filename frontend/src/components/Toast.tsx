import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { AlertTriangle, CheckCircle2, X } from 'lucide-react'
import { duration, easingEntrance } from '../motion'

type ToastTone = 'success' | 'error'

interface ToastItem {
  id: number
  message: string
  tone: ToastTone
}

interface ToastApi {
  push: (message: string, tone?: ToastTone) => void
}

const ToastContext = createContext<ToastApi | null>(null)

let nextToastId = 1

export function useToast(): ToastApi {
  const api = useContext(ToastContext)
  if (api === null) throw new Error('useToast must be used inside ToastProvider')
  return api
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const timers = useRef<number[]>([])
  const reduced = useReducedMotion() ?? false

  const dismiss = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id))
  }, [])

  const push = useCallback(
    (message: string, tone: ToastTone = 'success') => {
      const id = nextToastId++
      setToasts((current) => [...current.filter((toast) => toast.message !== message), { id, message, tone }])
      const timer = window.setTimeout(() => {
        setToasts((current) => current.filter((toast) => toast.id !== id))
      }, 6000)
      timers.current.push(timer)
    },
    [],
  )

  useEffect(() => {
    const stored = timers.current
    return () => {
      stored.forEach((timer) => window.clearTimeout(timer))
    }
  }, [])

  return (
    <ToastContext.Provider value={{ push }}>
      {children}
      <div
        aria-live="polite"
        aria-atomic="false"
        className="no-print pointer-events-none fixed bottom-6 right-6 z-[80] flex w-[min(360px,calc(100vw-2rem))] flex-col gap-2"
      >
        <AnimatePresence initial={false}>
          {toasts.map((toast) => (
            <motion.button
              key={toast.id}
              type="button"
              onClick={() => dismiss(toast.id)}
              initial={reduced ? { opacity: 0 } : { opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0, transition: { duration: duration.pageIn, ease: easingEntrance } }}
              exit={{ opacity: 0, transition: { duration: duration.pageOut } }}
              className={`pointer-events-auto flex w-full items-start gap-3 rounded-card border border-line border-l-2 bg-surface px-4 py-3 text-left text-body text-ink shadow-toast ${
                toast.tone === 'success' ? 'border-l-sea' : 'border-l-amber'
              }`}
            >
              {toast.tone === 'success' ? (
                <CheckCircle2 size={18} strokeWidth={1.5} className="mt-0.5 shrink-0 text-sea" aria-hidden="true" />
              ) : (
                <AlertTriangle size={18} strokeWidth={1.5} className="mt-0.5 shrink-0 text-amber" aria-hidden="true" />
              )}
              <span className="flex-1">{toast.message}</span>
              <X size={16} strokeWidth={1.5} className="mt-1 shrink-0 text-muted" aria-hidden="true" />
            </motion.button>
          ))}
        </AnimatePresence>
      </div>
    </ToastContext.Provider>
  )
}

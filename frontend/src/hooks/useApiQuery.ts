import { useCallback, useEffect, useRef, useState } from 'react'

export type AsyncState<T> =
  | { status: 'loading' }
  | { status: 'success'; data: T }
  | { status: 'error'; error: Error }

export interface ApiQuery<T> {
  state: AsyncState<T>
  reload: () => void
}

function toError(value: unknown): Error {
  if (value instanceof Error) return value
  return new Error(typeof value === 'string' ? value : 'The request could not be completed.')
}

/**
 * Runs a typed API read, aborting the request when the screen unmounts. The
 * loader is read through a ref so callers can build it inline while the effect
 * only re-runs when `key` changes.
 */
export function useApiQuery<T>(loader: (signal: AbortSignal) => Promise<T>, key: string): ApiQuery<T> {
  const loaderRef = useRef(loader)
  loaderRef.current = loader

  const [state, setState] = useState<AsyncState<T>>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let active = true
    setState({ status: 'loading' })

    loaderRef
      .current(controller.signal)
      .then((data) => {
        if (active) setState({ status: 'success', data })
      })
      .catch((error: unknown) => {
        if (!active || controller.signal.aborted) return
        setState({ status: 'error', error: toError(error) })
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [key, attempt])

  const reload = useCallback(() => {
    setAttempt((value) => value + 1)
  }, [])

  return { state, reload }
}

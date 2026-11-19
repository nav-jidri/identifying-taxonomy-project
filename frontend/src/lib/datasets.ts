import { useSyncExternalStore } from 'react'
import { getDatasets } from '../api'
import type { Dataset } from '../types'

/**
 * A small in-memory catalogue so the top bar and footer can show the selected
 * dataset's name and citation without adding requests to every screen.
 * Everything here originates from API responses.
 */

const catalogue = new Map<string, Dataset>()
const listeners = new Set<() => void>()

function emit(): void {
  listeners.forEach((listener) => listener())
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function rememberDataset(dataset: Dataset): void {
  catalogue.set(dataset.id, dataset)
  emit()
}

export function rememberDatasets(datasets: Dataset[]): void {
  datasets.forEach((dataset) => catalogue.set(dataset.id, dataset))
  emit()
}

export function useDatasetMeta(id: string | null): Dataset | null {
  return useSyncExternalStore(
    subscribe,
    () => (id ? (catalogue.get(id) ?? null) : null),
    () => null,
  )
}

let catalogueRequest: Promise<void> | null = null

/** Fetch the dataset list once and remember it for the shell. */
export function ensureCatalogue(): void {
  if (catalogueRequest) return
  catalogueRequest = getDatasets()
    .then((datasets) => {
      rememberDatasets(datasets)
    })
    .catch(() => {
      catalogueRequest = null
    })
}

const LAST_DATASET_KEY = 'edna:last-dataset'

export function rememberLastDataset(id: string): void {
  try {
    sessionStorage.setItem(LAST_DATASET_KEY, id)
  } catch {
    /* storage is optional; the path still carries the id */
  }
}

export function readLastDataset(): string | null {
  try {
    return sessionStorage.getItem(LAST_DATASET_KEY)
  } catch {
    return null
  }
}

export function clearLastDataset(): void {
  try {
    sessionStorage.removeItem(LAST_DATASET_KEY)
  } catch {
    /* ignore */
  }
}

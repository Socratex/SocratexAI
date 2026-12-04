// Pure render decision: what to draw from rows + collapsed state. Unit-tested directly.
import type { Row } from '../types'

export type View = 'none' | 'full' | 'collapsed'

// Null or undefined (atom not set yet, failed read) count as: no rows, expanded.
export const planView = (rows: readonly Row[] | null | undefined, collapsed: unknown): View => {
  if (!Array.isArray(rows) || rows.length === 0) return 'none'
  return collapsed === true ? 'collapsed' : 'full'
}

// Flag file content: only an existing file with a non-"0" body means on. Missing or empty = off.
export const flagOn = (content: unknown): boolean => {
  if (content === null || content === undefined) return false
  const v = String(content).trim()
  return v !== '' && v !== '0'
}

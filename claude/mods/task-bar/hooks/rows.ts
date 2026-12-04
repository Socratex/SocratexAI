// Pure logic: progress files in, row models out. No engine calls, so it is unit-tested directly.
import type { Row, Task } from '../types'

export const TTL_S = 30 * 60
export const PALETTE_SIZE = 4

// Parses one state file; undefined for anything that is not a usable task.
export const parseTask = (text: string): Task | undefined => {
  let j: unknown
  try {
    j = JSON.parse(text)
  } catch {
    return undefined
  }
  if (typeof j !== 'object' || j === null) return undefined
  const o = j as Record<string, unknown>
  if (typeof o.id !== 'string' || !o.id || typeof o.updated !== 'number' || !Array.isArray(o.steps)) return undefined
  return {
    id: o.id,
    title: typeof o.title === 'string' ? o.title : o.id,
    project: typeof o.project === 'string' ? o.project : '',
    steps: o.steps.map(String),
    done: typeof o.done === 'number' && Number.isFinite(o.done) ? o.done : 0,
    current: typeof o.current === 'string' ? o.current : '',
    status: o.status === 'failed' ? 'failed' : 'running',
    updated: o.updated,
  }
}

// Fraction filled, 0-100; a task without steps shows an empty bar.
export const percent = (done: number, total: number): number =>
  total <= 0 ? 0 : Math.round((Math.min(Math.max(done, 0), total) / total) * 100)

// Filled cells of a bar: any progress shows at least one cell, 100% fills all.
export const fillCells = (pct: number, cells: number): number =>
  pct <= 0 ? 0 : Math.max(1, Math.min(cells, Math.round((pct / 100) * cells)))

export const isStale = (t: Task, nowMs: number, ttlS = TTL_S): boolean => nowMs / 1000 - t.updated > ttlS

// Keeps live tasks, oldest first (id breaks ties), and gives each a palette index by position.
export const buildRows = (tasks: readonly Task[], nowMs: number, ttlS = TTL_S): Row[] =>
  tasks
    .filter(t => !isStale(t, nowMs, ttlS))
    .sort((a, b) => a.updated - b.updated || a.id.localeCompare(b.id))
    .map((t, i) => {
      const total = t.steps.length
      const done = Math.min(Math.max(t.done, 0), total)
      return {
        id: t.id,
        title: t.title,
        done,
        total,
        current: t.current,
        isFailed: t.status === 'failed',
        pct: percent(done, total),
        hue: i % PALETTE_SIZE,
      }
    })

// Rows hold no clock, so equal keys mean an identical picture.
export const rowsKey = (rows: readonly Row[]): string => JSON.stringify(rows)

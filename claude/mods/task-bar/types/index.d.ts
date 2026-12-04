export type Task = {
  id: string
  title: string
  project: string
  steps: string[]
  done: number
  current: string
  status: 'running' | 'failed'
  updated: number // seconds since the epoch, as progress.py writes it
}

export type Row = {
  id: string
  title: string
  done: number
  total: number
  current: string
  isFailed: boolean
  pct: number // 0-100, rounded
  hue: number // index into the palette
}

declare module 'claude-code' {
  interface PluginState {
    'task-bar': {
      rows: Row[]
      collapsed: boolean
    }
  }
}

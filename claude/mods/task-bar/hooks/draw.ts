// Drawing helpers: the desktop SVG (one image for all rows) and the terminal text spans.
import type { Row } from '../types'
import { fillCells } from './rows'

// Same hues as usage-band; RED takes over for a failed task.
const HUES = ['#5cc4d6', '#e8a25f', '#9aa5f5', '#72cf9f']
const RED = '#e5685f'
const TRACK = '#4a4f5c'

const ROW_H = 24
const BAR = { w: 120, h: 6 }
const INNER = 10
const GAP = 6
const FONT = 13
const MAX_TITLE = 28
const MAX_CURRENT = 48

export const esc = (v: string): string => v.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

export const clip = (v: string, max: number): string => ([...v].length > max ? `${[...v].slice(0, max - 1).join('')}…` : v)

export const hueOf = (r: Row): string => (r.isFailed ? RED : (HUES[r.hue % HUES.length] as string))

export const figure = (r: Row): string => `${r.done}/${r.total}`

export const detail = (r: Row): string => (r.current ? `${figure(r)} · ${clip(r.current, MAX_CURRENT)}` : figure(r))

// Text width estimate in px; textLength pins the real width to it so fonts never overlap.
export const textW = (v: string, size: number): number => [...v].length * size * 0.58

export type Layout = { titleChars: number; titleW: number; barX: number; figureX: number; stepX: number; stepW: number; width: number }

// Shared column positions for all rows: title (capped), bar + counter, step (left-aligned at one x).
export const layoutOf = (rows: readonly Row[]): Layout => {
  const titleChars = Math.min(MAX_TITLE, Math.max(0, ...rows.map(r => [...r.title].length)))
  const titleW = titleChars * FONT * 0.58
  const barX = titleW + INNER
  const figureX = barX + BAR.w + GAP
  const figureW = Math.max(0, ...rows.map(r => textW(figure(r), FONT - 1)))
  const stepX = figureX + figureW + INNER * 2
  const stepW = Math.max(0, ...rows.map(r => textW(clip(r.current, MAX_CURRENT), FONT - 1)))
  return { titleChars, titleW, barX, figureX, stepX, stepW, width: Math.ceil(stepX + stepW + 2) }
}

export const describe = (rows: readonly Row[]): string =>
  rows.map(r => `${r.title}: ${figure(r)}${r.isFailed ? ' failed' : ''}${r.current ? `, ${r.current}` : ''}`).join('; ')

const SVG_HEAD =
  `<style>:root{color-scheme:light dark;background:transparent}` +
  `text{font-family:Inter,"SF Pro Text",system-ui,-apple-system,"Segoe UI",sans-serif;font-weight:500;font-feature-settings:"tnum"}` +
  `.track{fill:var(--h);fill-opacity:.22}.ink{fill:var(--l)}.mute{fill:#8b8f97;font-weight:400}` +
  `@media (prefers-color-scheme:dark){.ink{fill:var(--d)}.mute{fill:#9aa0a8}}</style>`

// Blend a #rrggbb color toward white (t > 0) or black (t < 0) by |t|.
export const shade = (hex: string, t: number): string => {
  const n = parseInt(hex.slice(1), 16)
  const target = t >= 0 ? 255 : 0
  const ch = (v: number) => Math.round(v + (target - v) * Math.abs(t)).toString(16).padStart(2, '0')
  return `#${ch((n >> 16) & 255)}${ch((n >> 8) & 255)}${ch(n & 255)}`
}

export const barFillWidth = (pct: number): number => (pct <= 0 ? 0 : Math.max(BAR.h, (BAR.w * pct) / 100))

const svgRow = (r: Row, y: number, L: Layout): string => {
  const hue = hueOf(r)
  const style = `--h:${hue};--l:${shade(hue, -0.38)};--d:${shade(hue, 0.25)}`
  const title = clip(r.title, L.titleChars)
  const fillW = barFillWidth(r.pct)
  const by = y + (ROW_H - BAR.h) / 2
  const base = y + 16.5
  const fig = figure(r)
  const step = clip(r.current, MAX_CURRENT)
  const small = FONT - 1
  const cls = r.isFailed ? 'ink' : 'mute'
  return (
    `<text x="0" y="${base}" font-size="${FONT}" class="ink" style="${style}" textLength="${textW(title, FONT).toFixed(1)}" lengthAdjust="spacingAndGlyphs">${esc(title)}</text>` +
    `<rect x="${L.barX}" y="${by}" width="${BAR.w}" height="${BAR.h}" rx="${BAR.h / 2}" class="track" style="${style}"/>` +
    (fillW > 0 ? `<rect x="${L.barX}" y="${by}" width="${fillW}" height="${BAR.h}" rx="${BAR.h / 2}" fill="${shade(hue, -0.12)}"/>` : '') +
    `<text x="${L.figureX}" y="${base}" font-size="${small}" class="${cls}" style="${style}" textLength="${textW(fig, small).toFixed(1)}" lengthAdjust="spacingAndGlyphs">${esc(fig)}</text>` +
    (step
      ? `<text x="${L.stepX}" y="${base}" font-size="${small}" class="${cls}" style="${style}" textLength="${textW(step, small).toFixed(1)}" lengthAdjust="spacingAndGlyphs">${esc(step)}</text>`
      : '')
  )
}

// One SVG for all rows, stacked top to bottom in the given order; columns line up across rows.
export const desktopSvg = (rows: readonly Row[]): { svg: string; width: number; height: number } => {
  const L = layoutOf(rows)
  const { width } = L
  const height = rows.length * ROW_H
  const body = rows.map((r, i) => svgRow(r, i * ROW_H, L)).join('')
  return {
    svg: `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" style="color-scheme:light dark;background:transparent">${SVG_HEAD}${body}</svg>`,
    width,
    height,
  }
}

// Collapsed bar content: only the task count ("1 task", "N tasks") and whether any task failed.
export const summaryOf = (rows: readonly Row[]): { text: string; failed: boolean } => ({
  text: rows.length === 0 ? '' : rows.length === 1 ? '1 task' : `${rows.length} tasks`,
  failed: rows.some(r => r.isFailed),
})

export const summaryText = (rows: readonly Row[]): string => summaryOf(rows).text

// One-row SVG for the collapsed bar: the count in the title style, red when any task failed.
export const collapsedSvg = (rows: readonly Row[]): { svg: string; width: number; height: number } => {
  const { text, failed } = summaryOf(rows)
  if (!text) return { svg: '', width: 0, height: 0 }
  const hue = failed ? RED : (HUES[0] as string)
  const style = `--h:${hue};--l:${shade(hue, -0.38)};--d:${shade(hue, 0.25)}`
  const w = textW(text, FONT)
  const width = Math.ceil(w + 2)
  const body = `<text x="0" y="16.5" font-size="${FONT}" class="ink" style="${style}" textLength="${w.toFixed(1)}" lengthAdjust="spacingAndGlyphs">${esc(text)}</text>`
  return {
    svg: `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${ROW_H}" viewBox="0 0 ${width} ${ROW_H}" style="color-scheme:light dark;background:transparent">${SVG_HEAD}${body}</svg>`,
    width,
    height: ROW_H,
  }
}

export type Span = { text: string; color?: string; dim?: boolean }

// Terminal row: title padded to the shared column width, bar, figure and step as colored spans.
export const textSpans = (r: Row, cells = 10, titleCols = Math.min(MAX_TITLE, [...r.title].length)): Span[] => {
  const hue = hueOf(r)
  const filled = fillCells(r.pct, cells)
  return [
    { text: `${clip(r.title, titleCols).padEnd(titleCols)}  `, color: hue },
    { text: '■'.repeat(filled), color: hue },
    { text: '■'.repeat(cells - filled), color: TRACK },
    { text: `  ${detail(r)}`, dim: !r.isFailed, color: r.isFailed ? RED : undefined },
  ]
}

// Shared title column width (chars) for the terminal rows.
export const titleChars = (rows: readonly Row[]): number => layoutOf(rows).titleChars

// Terminal collapsed line: the count only, red when any task failed.
export const collapsedSpans = (rows: readonly Row[]): Span[] => {
  const { text, failed } = summaryOf(rows)
  return text ? [{ text, color: failed ? RED : HUES[0] }] : []
}

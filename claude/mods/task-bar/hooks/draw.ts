// Drawing helpers: the desktop SVG (one image for all rows) and the terminal text spans.
import type { Row } from '../types'
import { fillCells } from './rows'

// Same hues as usage-band; RED takes over for a failed task.
const HUES = ['#5cc4d6', '#e8a25f', '#9aa5f5', '#72cf9f']
const RED = '#e5685f'
const TRACK = '#4a4f5c'

const ROW_H = 24
const BAR = { w: 120, h: 6 }
const TITLE_W = 150
const INNER = 10
const FONT = 13
const MAX_TITLE = 22
const MAX_CURRENT = 48

export const esc = (v: string): string => v.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

export const clip = (v: string, max: number): string => ([...v].length > max ? `${[...v].slice(0, max - 1).join('')}…` : v)

export const hueOf = (r: Row): string => (r.isFailed ? RED : (HUES[r.hue % HUES.length] as string))

export const figure = (r: Row): string => `${r.done}/${r.total}`

export const detail = (r: Row): string => (r.current ? `${figure(r)} · ${clip(r.current, MAX_CURRENT)}` : figure(r))

export const describe = (rows: readonly Row[]): string =>
  rows.map(r => `${r.title}: ${figure(r)}${r.isFailed ? ' failed' : ''}${r.current ? `, ${r.current}` : ''}`).join('; ')

// Text width estimate in px; textLength pins the real width to it so fonts never overlap.
const textW = (v: string, size: number): number => [...v].length * size * 0.58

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

const svgRow = (r: Row, y: number): string => {
  const hue = hueOf(r)
  const style = `--h:${hue};--l:${shade(hue, -0.38)};--d:${shade(hue, 0.25)}`
  const title = clip(r.title, MAX_TITLE)
  const bx = TITLE_W + INNER
  const fillW = barFillWidth(r.pct)
  const by = y + (ROW_H - BAR.h) / 2
  const dx = bx + BAR.w + INNER
  const text = detail(r)
  const base = y + 16.5
  return (
    `<text x="0" y="${base}" font-size="${FONT}" class="ink" style="${style}" textLength="${Math.min(TITLE_W, textW(title, FONT)).toFixed(1)}" lengthAdjust="spacingAndGlyphs">${esc(title)}</text>` +
    `<rect x="${bx}" y="${by}" width="${BAR.w}" height="${BAR.h}" rx="${BAR.h / 2}" class="track" style="${style}"/>` +
    (fillW > 0 ? `<rect x="${bx}" y="${by}" width="${fillW}" height="${BAR.h}" rx="${BAR.h / 2}" fill="${shade(hue, -0.12)}"/>` : '') +
    `<text x="${dx}" y="${base}" font-size="${FONT - 1}" class="${r.isFailed ? 'ink' : 'mute'}" style="${style}" textLength="${textW(text, FONT - 1).toFixed(1)}" lengthAdjust="spacingAndGlyphs">${esc(text)}</text>`
  )
}

// One SVG for all rows, stacked top to bottom in the given order.
export const desktopSvg = (rows: readonly Row[]): { svg: string; width: number; height: number } => {
  const widest = Math.max(...rows.map(r => textW(detail(r), FONT - 1)))
  const width = Math.ceil(TITLE_W + INNER + BAR.w + INNER + widest + 2)
  const height = rows.length * ROW_H
  const body = rows.map((r, i) => svgRow(r, i * ROW_H)).join('')
  return {
    svg: `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" style="color-scheme:light dark;background:transparent">${SVG_HEAD}${body}</svg>`,
    width,
    height,
  }
}

export type Span = { text: string; color?: string; dim?: boolean }

// Terminal row: title, bar, figure and step as colored spans.
export const textSpans = (r: Row, cells = 10): Span[] => {
  const hue = hueOf(r)
  const filled = fillCells(r.pct, cells)
  return [
    { text: `${clip(r.title, MAX_TITLE)}  `, color: hue },
    { text: '■'.repeat(filled), color: hue },
    { text: '■'.repeat(cells - filled), color: TRACK },
    { text: `  ${detail(r)}`, dim: !r.isFailed, color: r.isFailed ? RED : undefined },
  ]
}

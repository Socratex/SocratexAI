import { expect, test } from 'claude-code/testing'

import { desktopSvg, hueOf, textSpans } from '../hooks/draw'
import { buildRows, fillCells, parseTask, percent, rowsKey } from '../hooks/rows'

const NOW = 1_000_000_000_000 // ms
const task = (over: Record<string, unknown> = {}) =>
  JSON.stringify({ id: 'a1', title: 'Build', project: 'p', steps: ['x', 'y', 'z', 'w'], done: 1, current: 'y', status: 'running', updated: NOW / 1000 - 5, ...over })

test('parses a state file and rejects junk', async () => {
  expect(parseTask(task())?.title).toBe('Build')
  expect(parseTask('not json')).toBeUndefined()
  expect(parseTask('[]')).toBeUndefined()
  expect(parseTask(JSON.stringify({ id: 'x', steps: [] }))).toBeUndefined() // no updated
  expect(parseTask(task({ status: 'weird' }))?.status).toBe('running')
})

test('bar fill math', async () => {
  expect(percent(1, 4)).toBe(25)
  expect(percent(9, 4)).toBe(100)
  expect(percent(0, 0)).toBe(0)
  expect(fillCells(0, 10)).toBe(0)
  expect(fillCells(3, 10)).toBe(1) // any progress shows a cell
  expect(fillCells(50, 10)).toBe(5)
  expect(fillCells(100, 10)).toBe(10)
})

test('drops stale tasks and orders oldest first', async () => {
  const mk = (id: string, ago: number) => parseTask(task({ id, updated: NOW / 1000 - ago }))!
  const rows = buildRows([mk('new', 10), mk('old', 600), mk('dead', 31 * 60)], NOW)
  expect(rows.map(r => r.id)).toEqual(['old', 'new'])
  expect(rows.map(r => r.hue)).toEqual([0, 1])
})

test('failed state is red, running uses the palette', async () => {
  const [fail] = buildRows([parseTask(task({ status: 'failed' }))!], NOW)
  const [ok] = buildRows([parseTask(task())!], NOW)
  expect(fail!.isFailed).toBe(true)
  expect(hueOf(fail!)).toBe('#e5685f')
  expect(hueOf(ok!)).not.toBe('#e5685f')
  expect(textSpans(fail!).some(s => s.color === '#e5685f')).toBe(true)
})

test('no files means no rows, and equal rows have equal keys', async () => {
  expect(buildRows([], NOW)).toEqual([])
  expect(rowsKey(buildRows([], NOW))).toBe('[]')
  const a = buildRows([parseTask(task())!], NOW)
  const b = buildRows([parseTask(task({ updated: NOW / 1000 - 1 }))!], NOW + 1000)
  expect(rowsKey(a)).toBe(rowsKey(b)) // only `updated` moved: no redraw
})

test('row shows figure and current step, svg height grows per row', async () => {
  const rows = buildRows([parseTask(task())!, parseTask(task({ id: 'b2', updated: NOW / 1000 - 1 }))!], NOW)
  expect(textSpans(rows[0]!).map(s => s.text).join('')).toContain('1/4 · y')
  const one = desktopSvg(rows.slice(0, 1))
  const two = desktopSvg(rows)
  expect(two.height).toBe(one.height * 2)
})

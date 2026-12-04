import { expect, test } from 'claude-code/testing'

import { clip, collapsedSpans, collapsedSvg, desktopSvg, summaryOf, summaryText, hueOf, layoutOf, textSpans, titleChars } from '../hooks/draw'
import { flagOn, planView } from '../hooks/plan'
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

test('columns line up across rows with different titles', async () => {
  const rows = buildRows(
    [parseTask(task({ title: 'A' }))!, parseTask(task({ id: 'b2', title: 'A much longer title here', current: 'a long step name', updated: NOW / 1000 - 1 }))!],
    NOW,
  )
  const L = layoutOf(rows)
  expect(L.titleChars).toBe(24)
  expect(L.barX).toBeGreaterThan(L.titleW)
  expect(L.stepX).toBeGreaterThan(L.figureX)
  const { svg } = desktopSvg(rows)
  expect((svg.match(new RegExp(`<rect x="${L.barX}" `, 'g')) ?? []).length).toBeGreaterThanOrEqual(2) // both bars at one x
  expect((svg.match(new RegExp(`<text x="${L.stepX}" `, 'g')) ?? []).length).toBe(2) // both steps at one x
  expect(svg).not.toContain(' · ')
})

test('long titles are capped with an ellipsis, terminal titles are padded', async () => {
  expect(clip('x'.repeat(40), 28)).toHaveLength(28)
  const rows = buildRows([parseTask(task({ title: 'x'.repeat(40) }))!, parseTask(task({ id: 'b2', title: 'ab', updated: NOW / 1000 - 1 }))!], NOW)
  expect(titleChars(rows)).toBe(28)
  const texts = rows.map(r => textSpans(r, 10, titleChars(rows))[0]!.text)
  expect(texts[0]!.length).toBe(texts[1]!.length) // same column width
  expect(texts[0]!.endsWith('…  ')).toBe(true)
  expect(rows.every(r => textSpans(r, 10, 28).map(s => s.text).join('').includes(' · y'))).toBe(true)
})

test('collapsed summary: only the count and a failed flag', async () => {
  const mk = (id: string, over: Record<string, unknown> = {}) => parseTask(task({ id, title: id, ...over }))!
  expect(summaryOf([])).toEqual({ text: '', failed: false })
  expect(summaryText(buildRows([mk('Build')], NOW))).toBe('1 task')
  expect(summaryOf(buildRows([mk('a'), mk('b')], NOW))).toEqual({ text: '2 tasks', failed: false })
  expect(summaryOf(buildRows([mk('a'), mk('b', { status: 'failed' })], NOW))).toEqual({ text: '2 tasks', failed: true })
})

test('collapsed drawing: count only, red when failed, empty without rows', async () => {
  expect(collapsedSvg([]).svg).toBe('')
  expect(collapsedSpans([])).toEqual([])
  const rows = buildRows([parseTask(task({ status: 'failed' }))!], NOW)
  const d = collapsedSvg(rows)
  expect(d.height).toBe(24)
  expect(d.svg).toContain('#e5685f')
  expect(d.svg).toContain('1 task')
  expect(d.svg).not.toContain('Build')
  expect(d.svg).not.toContain('<rect')
  expect(collapsedSpans(rows)).toEqual([{ text: '1 task', color: '#e5685f' }])
  const ok = buildRows([parseTask(task())!], NOW)
  expect(collapsedSvg(ok).svg).not.toContain('#e5685f')
})

test('planView decides what to draw, including unset states', async () => {
  const rows = buildRows([parseTask(task())!], NOW)
  expect(planView(rows, false)).toBe('full')
  expect(planView(rows, true)).toBe('collapsed')
  expect(planView(rows, undefined)).toBe('full')
  expect(planView(rows, null)).toBe('full')
  expect(planView([], true)).toBe('none')
  expect(planView(null, false)).toBe('none')
  expect(planView(undefined, undefined)).toBe('none')
})

test('flagOn: missing or empty file content means off', async () => {
  expect(flagOn(undefined)).toBe(false)
  expect(flagOn(null)).toBe(false)
  expect(flagOn('')).toBe(false)
  expect(flagOn('0\n')).toBe(false)
  expect(flagOn('1')).toBe(true)
})

import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Row } from '../types'
import { collapsedSpans, collapsedSvg, desktopSvg, describe, summaryText, textSpans, titleChars } from './draw'
import { flagOn, planView } from './plan'
import { buildRows, parseTask, rowsKey } from './rows'

const rowsAtom = atom({ plugin: 'task-bar', key: 'rows' } as const, [] as Row[])

const collapsedAtom = atom({ plugin: 'task-bar', key: 'collapsed' } as const, false)

const POLL_MS = 1000

const slash = (v: unknown): string => String(v ?? '').replace(/\\/g, '/')

// SOCRATEX_PROGRESS_DIR, else ~/.socratex/progress (the same default as progress.py).
const progressDir = async ($: EngineInterface): Promise<string> => {
  const override = slash(await $.env.get('SOCRATEX_PROGRESS_DIR'))
  if (override) return override
  const home = slash(await $.env.get('USERPROFILE')) || slash(await $.env.get('HOME'))
  return home ? `${home}/.socratex/progress` : ''
}

// Reads every <id>.json in the dir; unreadable or half-written files are skipped until the next poll.
const readRows = async ($: EngineInterface): Promise<Row[]> => {
  const dir = await progressDir($)
  if (!dir) return []
  let names: string[]
  try {
    const entries = (await $.fs.list(dir)) as { name: string; kind: string }[]
    names = entries.filter(e => e.kind === 'file' && e.name.endsWith('.json')).map(e => e.name)
  } catch {
    return [] // no dir yet = no tasks
  }
  const tasks = []
  for (const name of names) {
    try {
      const task = parseTask(String(await $.fs.read(`${dir}/${name}`)))
      if (task) tasks.push(task)
    } catch {
      // removed between list and read (a finished task): its row is gone
    }
  }
  return buildRows(tasks, await $.clock.now())
}

// Collapsed = <progress dir>/.collapsed exists (shared by all sessions). Content "0" counts as expanded:
// the fallback when the runtime cannot delete a file.
const readCollapsed = async ($: EngineInterface): Promise<boolean> => {
  const dir = await progressDir($)
  if (!dir) return false
  try {
    return flagOn(await $.fs.read(`${dir}/.collapsed`))
  } catch {
    return false
  }
}

const writeCollapsed = async ($: EngineInterface, collapsed: boolean): Promise<void> => {
  const dir = await progressDir($)
  if (!dir) return
  if (collapsed) {
    await $.fs.write(`${dir}/.collapsed`, '1')
    return
  }
  await $.fs.write(`${dir}/.collapsed`, '0') // the runtime has no fs.remove: "0" means expanded
}

// Every atom write redraws the frame (the desktop app blinks), so write only a changed picture.
const refresh = async ($: EngineInterface): Promise<void> => {
  const next = await readRows($)
  const was = await read($, rowsAtom)
  if (rowsKey(was) !== rowsKey(next)) await update($, rowsAtom, () => next)
  try {
    const collapsed = await readCollapsed($)
    if ((await read($, collapsedAtom)) !== collapsed) await update($, collapsedAtom, () => collapsed)
  } catch {
    // the collapse flag is optional: rows are already written
  }
}

const toggle = async ($: EngineInterface): Promise<void> => {
  const collapsed = !(await read($, collapsedAtom))
  await writeCollapsed($, collapsed)
  await update($, collapsedAtom, () => collapsed)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const result = await next(e)
    await refresh($).catch(() => {})
    $.clock.every(POLL_MS, () => {
      void refresh($).catch(() => {})
    })
    return result
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    // Run the rest of the chain first (usage-band answers here without calling next on desktop),
    // then stack our rows below whatever it returned (usage-band on top, rows right above the prompt).
    const original = await next(e)
    const rows = (await read($, rowsAtom)) ?? []
    // Optional parts never block the rows: any failure here means "not collapsed".
    let collapsed = false
    try {
      collapsed = (await read($, collapsedAtom)) === true
    } catch {}
    const press = () => {
      void toggle($).catch(() => {})
    }
    const view = planView(rows, collapsed)
    if (view === 'none') return original

    if (e.surface === 'desktop' || e.surface === 'mobile') {
      const { Box, Svg, Button } = $.ui.resolve(e)
      const { svg, width, height } = view === 'collapsed' ? collapsedSvg(rows) : desktopSvg(rows)
      return (
        <Box flexDirection="column">
          {original}
          <Box flexDirection="row" alignItems="flex-start" width="100%" paddingX={1}>
            <Svg source={svg} alt={view === 'collapsed' ? summaryText(rows) : describe(rows)} width={width} height={height} />
            <Box flexGrow={1} />
            {Button ? <Button label={view === 'collapsed' ? '▼' : '▲'} onPress={press} /> : null}
          </Box>
        </Box>
      )
    }
    const { Box, Text, Button } = $.ui.resolve(e)
    const titleCols = titleChars(rows)
    const lines = view === 'collapsed' ? rows.slice(0, 1) : rows
    return (
      <Box flexDirection="column">
        {original}
        {lines.map((r, i) => (
          <Box key={r.id} flexDirection="row" justifyContent="space-between" paddingX={1}>
            <Box flexDirection="row">
              {(view === 'collapsed' ? collapsedSpans(rows) : textSpans(r, 10, titleCols)).map((s, j) => (
                <Text key={`s${j}`} color={s.color} dimColor={s.dim}>
                  {s.text}
                </Text>
              ))}
            </Box>
            {i === 0 && Button ? <Button label={view === 'collapsed' ? '▼' : '▲'} onPress={press} /> : null}
          </Box>
        ))}
      </Box>
    )
  })
}

import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Row } from '../types'
import { desktopSvg, describe, textSpans, titleChars } from './draw'
import { buildRows, parseTask, rowsKey } from './rows'

const rowsAtom = atom({ plugin: 'task-bar', key: 'rows' } as const, [] as Row[])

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

// Every atom write redraws the frame (the desktop app blinks), so write only a changed picture.
const refresh = async ($: EngineInterface): Promise<void> => {
  const next = await readRows($)
  const was = await read($, rowsAtom)
  if (rowsKey(was) === rowsKey(next)) return
  await update($, rowsAtom, () => next)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const result = await next(e)
    await refresh($)
    $.clock.every(POLL_MS, () => {
      void refresh($)
    })
    return result
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    // Run the rest of the chain first (usage-band answers here without calling next on desktop),
    // then stack our rows above whatever it returned.
    const original = await next(e)
    const rows = await read($, rowsAtom)
    if (rows.length === 0) return original

    if (e.surface === 'desktop' || e.surface === 'mobile') {
      const { Box, Svg } = $.ui.resolve(e)
      const { svg, width, height } = desktopSvg(rows)
      return (
        <Box flexDirection="column">
          <Box flexDirection="row" justifyContent="flex-start" alignItems="flex-start" flexGrow={1} paddingX={1}>
            <Svg source={svg} alt={describe(rows)} width={width} height={height} />
          </Box>
          {original}
        </Box>
      )
    }
    const { Box, Text } = $.ui.resolve(e)
    const titleCols = titleChars(rows)
    return (
      <Box flexDirection="column">
        {rows.map(r => (
          <Box key={r.id} flexDirection="row" paddingX={1}>
            {textSpans(r, 10, titleCols).map((s, i) => (
              <Text key={`s${i}`} color={s.color} dimColor={s.dim}>
                {s.text}
              </Text>
            ))}
          </Box>
        ))}
        {original}
      </Box>
    )
  })
}

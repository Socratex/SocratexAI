// EXPERIMENT: remove after the click-to-session decision.
// Active only when <progress dir>/.probe exists. Dumps the mod runtime API surface and tries session-switch candidates.
import type { EngineInterface } from 'claude-code'

type Any = any // the runtime surface is unknown on purpose: everything is probed dynamically

function members(x: Any): Record<string, string> {
  const out: Record<string, string> = {}
  if (x === null || x === undefined) return out
  const names = new Set<string>()
  try {
    Object.keys(x).forEach(k => names.add(k))
  } catch {}
  try {
    Object.getOwnPropertyNames(Object.getPrototypeOf(x) ?? {}).forEach(k => names.add(k))
  } catch {}
  for (const k of names) {
    try {
      out[k] = typeof x[k]
    } catch (err) {
      out[k] = `throws: ${String(err)}`
    }
  }
  return out
}

const safe = async <T,>(fn: () => T | Promise<T>): Promise<T | string> => {
  try {
    return await fn()
  } catch (err) {
    return `throws: ${String(err)}`
  }
}

const show = (v: unknown): string => {
  try {
    return JSON.stringify(v)?.slice(0, 200) ?? String(v)
  } catch {
    return String(v)
  }
}

export async function probeActive($: EngineInterface, dir: string): Promise<boolean> {
  if (!dir) return false
  try {
    await $.fs.read(`${dir}/.probe`)
    return true
  } catch {
    return false
  }
}

async function toast($: Any, text: string): Promise<void> {
  // Literal calls only (validator rule); if it throws, the dump files are the only output.
  try {
    await $.ui.toast(text)
    return
  } catch {}
}

export async function dumpApi($: Any, e: Any, dir: string): Promise<void> {
  // The mod validator forbids reading $ or its members as values, so only call results are introspected.
  const ui = await safe(() => $.ui.resolve(e))
  const info = await safe(() => $.session.info())
  const dump = {
    at: new Date().toISOString(),
    resolveMembers: typeof ui === "object" ? members(ui) : ui,
    sessionId: await safe(() => $.session.id()),
    sessionInfoKeys: info && typeof info === "object" ? members(info) : show(info),
  }
  await $.fs.write(`${dir}/probe-api.json`, JSON.stringify(dump, null, 2))
  await toast($, `probe: API dump written (resolve keys: ${Object.keys(dump.resolveMembers as object).length})`)
}

// Candidates are called literally (validator rule); a missing one throws a TypeError, recorded as not existing.
export async function tryOpen($: Any, dir: string): Promise<void> {
  const id = await safe(() => $.session.id())
  const attempt = async (call: () => unknown) => {
    try {
      return { returned: show(await call()) }
    } catch (err) {
      return { threw: String(err) }
    }
  }
  const results = {
    sessionId: id,
    "$.session.open": await attempt(() => $.session.open(id)),
    "$.session.switch": await attempt(() => $.session.switch(id)),
    "$.session.focus": await attempt(() => $.session.focus(id)),
    "$.ui.navigate": await attempt(() => $.ui.navigate(id)),
    "$.ui.open": await attempt(() => $.ui.open(id)),
  }
  await $.fs.write(`${dir}/probe-result.json`, JSON.stringify(results, null, 2))
  const hit = Object.entries(results).filter(([k, v]) => k.startsWith("$") && !String((v as Any).threw).includes("not a function")).map(([k]) => k)
  await toast($, `probe: open candidates that ran: ${hit.length ? hit.join(", ") : "none"}`)
}

// The extra row. Link is rendered only if the runtime offers one.
export function probeRow($: Any, e: Any, dir: string, desktop: boolean): Any {
  const ui = $.ui.resolve(e)
  const { Box, Text, Button, Link } = ui
  const quiet = (fn: () => Promise<void>) => () => {
    void fn().catch(() => {})
  }
  if (!Button) return <Text dimColor>probe: no Button on this surface</Text>
  return (
    <Box flexDirection="row" gap="md" paddingX={1}>
      <Button label="probe: dump API" onPress={quiet(() => dumpApi($, e, dir))} />
      <Button label="probe: try open" onPress={quiet(() => tryOpen($, dir))} />
      {Link ? <Link href="#local_probe">{desktop ? 'probe link' : 'probe link (tui)'}</Link> : null}
    </Box>
  )
}

import { spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = fileURLToPath(new URL('.', import.meta.url))
const RPC_PATH = '/api/solidworks-mcp/call'
const RPC_ENDPOINT = 'solidworks-mcp/call'
const SERVER_NAME = 'solidworks'

const TEXT = {
  zh: {
    commandDescription: '提醒会话调用 SolidWorks MCP 能力，或执行 status / check / upgrade',
    commandHint: '[status|check|upgrade|<需求>]',
    reminderWithRequest: (text) => `请优先使用 SolidWorks MCP 能力完成本轮任务：先调用 mcp__solidworks__load_tools 加载所需工具，再用 mcp__solidworks__get_status 确认已连接到运行中的 SOLIDWORKS，然后处理：${text}`,
    reminderBare: '请使用 SolidWorks MCP 能力：先调用 mcp__solidworks__load_tools 查看并加载所需工具，再调用 mcp__solidworks__get_status 检查连接与当前文档，并简述可执行的操作。',
    reminded: '已向会话发送 SolidWorks MCP 使用提醒。',
    versions: (info) => `插件版本：${info.pluginVersion || '未知'}；MCP 版本：${info.mcpVersion || '未知'}`,
    commit: (info) => `上游提交：${info.commit ? info.commit.slice(0, 12) : '未记录'}；仓库：${info.repoUrl}`,
    server: (name, state) => `MCP 服务器 (${name})：${state}`,
    python: (python) => `运行时 Python：${python}`,
    current: (info) => `当前：插件 ${info.current?.pluginVersion || '未知'} / MCP ${info.current?.mcpVersion || '未知'}`,
    latest: (info) => `最新：插件 ${info.latest?.pluginVersion || '未知'} / MCP ${info.latest?.mcpVersion || '未知'}（${String(info.latest?.commit || '').slice(0, 12)}）`,
    updateYes: '发现更新，可运行 /solidworks upgrade 一键升级（含 MCP 服务）。',
    updateNo: '已是最新版本。',
    noCheckInfo: '无法读取更新信息。',
    upgradeDone: '升级完成：',
    upgradeRestartWarn: '注意：MCP 连接重启失败，可能需要在 插件 → 连接器 中重新启动服务器。',
    error: (err) => `执行失败：${err?.message || String(err)}`,
    catalogMissing: 'capabilities.json unavailable',
  },
  en: {
    commandDescription: 'Remind the session to use SolidWorks MCP, or run status / check / upgrade',
    commandHint: '[status|check|upgrade|<request>]',
    reminderWithRequest: (text) => `Please use the SolidWorks MCP capabilities for this task: call mcp__solidworks__load_tools to load the needed tools, then mcp__solidworks__get_status to confirm the running SOLIDWORKS connection, and handle: ${text}`,
    reminderBare: 'Please use the SolidWorks MCP capabilities: call mcp__solidworks__load_tools first, then mcp__solidworks__get_status to inspect the connection and active document, and summarize what you can do.',
    reminded: 'Sent a SolidWorks MCP usage reminder to the session.',
    versions: (info) => `Plugin: ${info.pluginVersion || 'unknown'}; MCP: ${info.mcpVersion || 'unknown'}`,
    commit: (info) => `Upstream commit: ${info.commit ? info.commit.slice(0, 12) : 'none'}; repo: ${info.repoUrl}`,
    server: (name, state) => `MCP server (${name}): ${state}`,
    python: (python) => `Runtime Python: ${python}`,
    current: (info) => `Current: plugin ${info.current?.pluginVersion || 'unknown'} / MCP ${info.current?.mcpVersion || 'unknown'}`,
    latest: (info) => `Latest: plugin ${info.latest?.pluginVersion || 'unknown'} / MCP ${info.latest?.mcpVersion || 'unknown'} (${String(info.latest?.commit || '').slice(0, 12)})`,
    updateYes: 'Update available. Run /solidworks upgrade to upgrade the plugin and MCP service.',
    updateNo: 'Already up to date.',
    noCheckInfo: 'Update information is unavailable.',
    upgradeDone: 'Upgrade complete:',
    upgradeRestartWarn: 'Note: restarting the MCP connection failed; you may need to restart it from Plugins → Connectors.',
    error: (err) => `Failed: ${err?.message || String(err)}`,
    catalogMissing: 'capabilities.json unavailable',
  },
}

function zhMode(ctx) {
  const locale = ctx.get('locale')
  let fallback = 'zh'
  try {
    fallback = Intl.DateTimeFormat().resolvedOptions().locale || 'zh'
  } catch {
    // Keep zh fallback.
  }
  const active = locale?.getLocale?.()?.active || locale?.getSnapshot?.()?.active || fallback
  return String(active).toLowerCase().startsWith('zh')
}

function loadRuntime() {
  try {
    return JSON.parse(readFileSync(new URL('./runtime.json', import.meta.url), 'utf8'))
  } catch {
    return {
      python: '',
      installer: '',
      source: '',
      runtimeDir: HERE,
      serverName: SERVER_NAME,
      bundlePackage: '@local/solidworks-mcp-2019',
      repo: 'summerwindow741/SolidWorks-MCP',
      branch: 'main',
      repoUrl: 'https://atomgit.com/summerwindow741/SolidWorks-MCP',
    }
  }
}

function runProcess(command, args, options = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, {
      cwd: options.cwd || HERE,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8', ...(options.env || {}) },
      windowsHide: true,
      stdio: ['ignore', 'pipe', 'pipe'],
    })
    let stdout = ''
    let stderr = ''
    let settled = false
    const finish = (fn, value) => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      options.signal?.removeEventListener('abort', onAbort)
      fn(value)
    }
    const onAbort = () => {
      child.kill('SIGTERM')
      finish(reject, new Error('installer cancelled'))
    }
    const timer = setTimeout(() => {
      child.kill('SIGTERM')
      finish(reject, new Error(`installer timed out after ${options.timeoutMs || 240000} ms`))
    }, options.timeoutMs || 240000)
    if (options.signal?.aborted) {
      onAbort()
      return
    }
    options.signal?.addEventListener('abort', onAbort, { once: true })
    child.stdout.on('data', (chunk) => { stdout += chunk.toString('utf8') })
    child.stderr.on('data', (chunk) => { stderr += chunk.toString('utf8') })
    child.on('error', (error) => finish(reject, error))
    child.on('close', (code) => finish(resolve, { code, stdout, stderr }))
  })
}

function parseLastJson(text) {
  const marker = text.lastIndexOf('\n{')
  const start = marker >= 0 ? marker + 1 : (text.trimStart().startsWith('{') ? 0 : -1)
  if (start < 0) return null
  try {
    return JSON.parse(text.slice(start).trim())
  } catch {
    return null
  }
}

function createManager(ctx, runtime) {
  let queue = Promise.resolve()

  function serialize(operation) {
    const next = queue.then(operation, operation)
    queue = next.catch(() => undefined)
    return next
  }

  function readState() {
    try {
      return JSON.parse(readFileSync(join(runtime.runtimeDir, 'update-state.json'), 'utf8'))
    } catch {
      return {}
    }
  }

  function serverStatus() {
    const manager = ctx.get('mcpManager')
    const list = manager ? manager.list() : []
    const server = list.find((item) => item.name === runtime.serverName)
    const state = { ...runtime, ...readState() }
    return {
      ...state,
      serverStatus: server ? server.status : { state: 'unavailable' },
      configured: Boolean(server && server.configured),
    }
  }

  async function installer(args, timeoutMs, signal) {
    const state = readState()
    const python = state.python || runtime.python
    const script = state.installer || runtime.installer
    if (!python || !script) throw new Error('Installer runtime is not configured; run install.py install --client dsh first.')
    const result = await runProcess(python, [script, ...args], {
      cwd: runtime.runtimeDir,
      timeoutMs,
      signal,
    })
    const output = `${result.stdout}${result.stderr}`.trim()
    if (result.code !== 0) {
      throw new Error(output.split(/\r?\n/).slice(-12).join('\n') || `installer exited with ${result.code}`)
    }
    return { output, json: parseLastJson(result.stdout) }
  }

  async function status() {
    return { ok: true, ...serverStatus() }
  }

  async function checkUpdate() {
    return serialize(async () => {
      const source = serverStatus().source || runtime.source
      const args = ['check-update', '--json', '--client', 'dsh']
      if (source) args.push('--source', source)
      const result = await installer(args, 60000)
      return { ok: true, ...(result.json || {}), output: result.output }
    })
  }

  async function upgrade(signal) {
    return serialize(async () => {
      const state = serverStatus()
      // Only refresh the DSH bundle/runtime here. Other clients (for example
      // WorkBuddy with its own pre-existing solidworks entry) must not make a
      // DSH slash command fail with a conflict warning.
      const args = ['upgrade', '--client', 'dsh']
      if (state.source) args.push('--source', state.source)
      const result = await installer(args, 600000, signal)
      let restartError = null
      const manager = ctx.get('mcpManager')
      if (manager) {
        try {
          await manager.restart(runtime.serverName)
        } catch (error) {
          restartError = error?.message || String(error)
        }
      }
      return {
        ok: true,
        restartError,
        output: result.output,
        summary: result.output.split(/\r?\n/).filter((line) => /Upgrade complete|Upstream commit|Managed source|DSH bundle generated|Runtime Python/.test(line)).slice(-8),
      }
    })
  }

  async function capabilities() {
    try {
      const catalog = JSON.parse(readFileSync(new URL('./capabilities.json', import.meta.url), 'utf8'))
      return { ok: true, ...catalog }
    } catch (error) {
      return { ok: false, error: `capabilities.json unavailable: ${error.message}` }
    }
  }

  return {
    async dispatch(action, signal) {
      switch (action) {
        case 'status': return status()
        case 'check-update': return checkUpdate()
        case 'upgrade': return upgrade(signal)
        case 'capabilities': return capabilities()
        default: throw new Error(`Unknown action: ${action}`)
      }
    },
  }
}

function formatCheck(info, t) {
  if (!info || !info.latest) return t.noCheckInfo
  return [
    t.current(info),
    t.latest(info),
    info.updateAvailable ? t.updateYes : t.updateNo,
  ].join('\n')
}

function formatStatus(info, t) {
  const status = info.serverStatus || {}
  return [
    t.versions(info),
    t.commit(info),
    t.server(info.serverName, status.state || 'unknown'),
    t.python(info.python),
  ].join('\n')
}

function formatUpgrade(result, t) {
  const lines = [t.upgradeDone, ...(result.summary || [])]
  if (result.restartError) lines.push(t.upgradeRestartWarn, result.restartError)
  return lines.join('\n')
}

export function apply(ctx) {
  const runtime = loadRuntime()
  const manager = createManager(ctx, runtime)
  const locale = ctx.get('locale')
  if (locale?.register) {
    try {
      locale.register('solidworks-mcp', 'zh', { command: TEXT.zh.commandDescription })
      locale.register('solidworks-mcp', 'en', { command: TEXT.en.commandDescription })
    } catch {
      // Dictionary already registered in this process.
    }
  }

  ctx.inject(['connection'], (connCtx) => {
    connCtx.effect(() => connCtx.connection.fetch.register({
      path: RPC_PATH,
      methods: ['POST'],
      requestBody: 'buffered',
      fetch: async (request) => {
        let envelope
        try {
          envelope = await request.json()
        } catch (error) {
          return new Response(JSON.stringify({ type: 'server-response', rpcId: '', result: { ok: false, error: { code: 'invalid-request', message: String(error), details: {} } } }), {
            status: 400,
            headers: { 'content-type': 'application/json' },
          })
        }
        const rpcId = envelope?.rpcId || ''
        try {
          const action = envelope?.payload?.action || ''
          const value = await manager.dispatch(action, request.signal)
          return new Response(JSON.stringify({ type: 'server-response', rpcId, result: { ok: true, value } }), {
            headers: { 'content-type': 'application/json' },
          })
        } catch (error) {
          return new Response(JSON.stringify({
            type: 'server-response',
            rpcId,
            result: { ok: false, error: { code: 'solidworks/error', message: error?.message || String(error), details: {} } },
          }), {
            headers: { 'content-type': 'application/json' },
          })
        }
      },
    }), `solidworks-mcp: ${RPC_ENDPOINT}`)
  })

  ctx.inject(['commands'], (commandCtx) => {
    // The Host composition does not always provide a locale service; it is
    // optional here so command registration never waits on it.
    const hostLocale = commandCtx.get?.('locale')
    const localizedDescription = () => {
      try {
        const bound = hostLocale?.bind?.('solidworks-mcp')?.('command')
        if (bound) return bound
      } catch {
        // Fall back to the built-in description below.
      }
      return zhMode(commandCtx)
        ? TEXT.zh.commandDescription
        : TEXT.en.commandDescription
    }
    const command = () => ({
      definitionId: '@local/solidworks-mcp-2019:solidworks',
      name: 'solidworks',
      description: localizedDescription(),
      input: { hint: zhMode(commandCtx) ? TEXT.zh.commandHint : TEXT.en.commandHint, attachments: true },
      handler: async ({ agent, rawInput, attachments }) => {
        const t = zhMode(commandCtx) ? TEXT.zh : TEXT.en
        const text = rawInput.trim()
        const lower = text.toLowerCase()
        try {
          if (lower === 'status') {
            return { kind: 'success', text: formatStatus(await manager.dispatch('status'), t) }
          }
          if (lower === 'check' || lower === 'update' || lower === 'check-update') {
            return { kind: 'success', text: formatCheck(await manager.dispatch('check-update'), t) }
          }
          if (lower === 'upgrade' || lower === 'update-now') {
            return { kind: 'success', text: formatUpgrade(await manager.dispatch('upgrade'), t) }
          }
          const reminder = text
            ? t.reminderWithRequest(text)
            : t.reminderBare
          agent.steer({
            id: randomUUID(),
            role: 'user',
            content: [
              ...attachments,
              { type: 'text', text: reminder },
            ],
            source: { kind: 'user' },
          })
          return { kind: 'success', text: t.reminded }
        } catch (error) {
          return { kind: 'error', text: t.error(error) }
        }
      },
    })
    let disposer = null
    const refresh = () => {
      disposer?.()
      disposer = commandCtx.commands.register(command())
    }
    refresh()
    if (hostLocale?.subscribe) {
      commandCtx.effect(() => hostLocale.subscribe(refresh), 'solidworks-mcp: /solidworks locale')
    }
    commandCtx.effect(() => () => disposer?.(), 'solidworks-mcp: /solidworks')
  })
}

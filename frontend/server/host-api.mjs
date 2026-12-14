/**
 * SkillHub Host API —— 本机管理动作（扫描 conda、读写 config/、脚手架 plugin/、打开文件夹/IDE）
 *
 * 只依赖 Node 内置能力 + hono 路由。浏览器页面通过 HTTP 调用。
 * 约定：config/ 的唯一写者是本文件；data/ 归 Python 后端。
 */
import { Hono } from 'hono'
import { exportAdapters, importAdapters } from './adapter-package.mjs'
import { execFile } from 'node:child_process'
import { existsSync, promises as fsp } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { promisify } from 'node:util'

const execFileAsync = promisify(execFile)

/** 工作区根目录（含 config/ plugin/ data/ 的那一级） */
const WORKSPACE_ROOT = process.env.SKILLHUB_ROOT ?? path.resolve(import.meta.dirname, '../..')

const dirs = {
  config: path.join(WORKSPACE_ROOT, 'config'),
  plugin: path.join(WORKSPACE_ROOT, 'plugin'),
  data: path.join(WORKSPACE_ROOT, 'data'),
}

const CONFIG_KINDS = new Set(['environments', 'adapters', 'skills'])

export const app = new Hono().basePath('/api/host')

/* ───────────────────────── 工具 ───────────────────────── */

/** 白名单校验：只允许读写 config/<kind>/ 下的 *.json */
function safeConfigPath(kind, id) {
  if (!CONFIG_KINDS.has(kind)) throw new Error(`未知配置类型：${kind}`)
  if (!/^[A-Za-z0-9._-]+$/.test(id)) throw new Error(`非法 id：${id}`)
  return path.join(dirs.config, kind, `${id}.json`)
}

/** 原子写：先写 .tmp 再 rename，避免读到半个文件 */
async function writeJsonAtomic(file, data) {
  await fsp.mkdir(path.dirname(file), { recursive: true })
  const tmp = `${file}.${process.pid}.tmp`
  await fsp.writeFile(tmp, JSON.stringify(data, null, 2), 'utf8')
  await fsp.rename(tmp, file)
}

async function readJson(file, fallback = null) {
  try {
    return JSON.parse(await fsp.readFile(file, 'utf8'))
  } catch {
    return fallback
  }
}

/** 读 Python 版本（子进程；沙箱内可能被拒绝，失败返回 null） */
async function pythonVersion(pythonExe) {
  try {
    const { stdout } = await execFileAsync(pythonExe, ['-c', 'import sys;print(sys.version.split()[0])'], {
      timeout: 5000,
      windowsHide: true,
    })
    return stdout.trim() || null
  } catch {
    return null
  }
}

/** conda 环境扫描：优先 `conda env list --json`，失败退化为扫描常见安装目录 */
async function scanCondaEnvs() {
  const found = []

  // 1) 官方命令
  try {
    const { stdout } = await execFileAsync('conda', ['env', 'list', '--json'], {
      timeout: 8000,
      windowsHide: true,
    })
    const json = JSON.parse(stdout)
    for (const p of json.envs ?? []) {
      // conda 的 base 环境目录名通常是安装目录（Anaconda/miniconda3），这里统一显示为 base
      const base = path.basename(p)
      const isRoot = !/[\\/]envs[\\/]/i.test(p)
      const name = isRoot && /anaconda|miniconda|miniforge|conda/i.test(base) ? 'base' : base
      found.push({ name, path: p, pythonExecutable: joinPython(p), source: 'conda-env-list' })
    }
  } catch {
    /* 忽略，走目录扫描 */
  }

  // 2) 目录扫描兜底（不依赖 conda 命令）
  if (!found.length) {
    const home = os.homedir()
    const roots = [
      ...condaRootsFromPath(),
      path.join(home, 'miniconda3', 'envs'),
      path.join(home, 'anaconda3', 'envs'),
      path.join(home, 'miniforge3', 'envs'),
      'C:/ProgramData/miniconda3/envs',
      'C:/ProgramData/anaconda3/envs',
    ]
    for (const root of roots) {
      if (!existsSync(root)) continue
      for (const entry of await fsp.readdir(root, { withFileTypes: true }).catch(() => [])) {
        if (!entry.isDirectory()) continue
        const envPath = path.join(root, entry.name)
        found.push({ name: entry.name, path: envPath, pythonExecutable: joinPython(envPath), source: 'dir-scan' })
      }
    }
  }

  // 补版本号（并发 4 个，失败留 null）
  const queue = [...found]
  const workers = Array.from({ length: 4 }, async () => {
    for (;;) {
      const item = queue.shift()
      if (!item) return
      item.pythonVersion = await pythonVersion(item.pythonExecutable)
    }
  })
  await Promise.all(workers)

  return found
}

function joinPython(envPath) {
  return path.join(envPath, process.platform === 'win32' ? 'python.exe' : 'bin/python')
}

/**
 * 从 PATH / CONDA_* 环境变量反推 conda 安装根目录，得到 <root>/envs 候选。
 * 例如 PATH 里的 `E:\Anaconda\Library\bin` → 根目录 `E:\Anaconda`。
 */
function condaRootsFromPath() {
  const roots = new Set()

  const addRoot = (envPath) => {
    if (!envPath) return
    const m = envPath.match(/^(.*?)[\\/](envs|Library|Scripts|condabin)([\\/]|$)/i)
    if (m) roots.add(path.join(m[1], 'envs'))
  }

  for (const segment of (process.env.PATH ?? '').split(path.delimiter)) {
    if (/conda|miniforge/i.test(segment)) addRoot(segment)
  }
  addRoot(process.env.CONDA_PREFIX)
  if (process.env.CONDA_EXE) {
    // <root>/Scripts/conda.exe 或 <root>/condabin/conda.bat
    const m = process.env.CONDA_EXE.match(/^(.*?)[\\/](Scripts|condabin|bin)[\\/]/i)
    if (m) roots.add(path.join(m[1], 'envs'))
  }

  return [...roots]
}

/* ───────────────────────── 路由 ───────────────────────── */

app.get('/health', (c) => c.json({ ok: true, workspace: WORKSPACE_ROOT, platform: process.platform }))

/** 扫描本机 conda 环境 */
app.get('/conda-envs', async (c) => {
  const envs = await scanCondaEnvs()
  return c.json({ envs })
})

/**
 * 真实环境检测：读取 Python 版本、解释器路径、sys.prefix、pip/标准库可用性与已安装包清单。
 * body: { pythonExecutable: string }
 */
app.post('/env/detect', async (c) => {
  let payload
  try {
    payload = await c.req.json()
  } catch {
    return c.json({ ok: false, error: '请求体需要 JSON：{ pythonExecutable }' }, 400)
  }

  const pythonExecutable = String(payload?.pythonExecutable ?? '').trim()
  if (!pythonExecutable) return c.json({ ok: false, error: 'pythonExecutable 不能为空' }, 400)
  if (!existsSync(pythonExecutable)) {
    return c.json({ ok: false, error: `解释器不存在：${pythonExecutable}` }, 200)
  }

  const started = Date.now()
  try {
    const { stdout } = await execFileAsync(pythonExecutable, ['-c', DETECT_SCRIPT], {
      timeout: 20000,
      windowsHide: true,
      maxBuffer: 8 * 1024 * 1024,
    })
    const probe = JSON.parse(stdout.trim())

    const packages = (probe.packages ?? [])
      .filter((p) => p && p.name)
      .map((p) => ({ name: String(p.name), version: String(p.version ?? ''), installed: true }))
      .sort((a, b) => a.name.localeCompare(b.name))

    return c.json({
      ok: true,
      pythonVersion: probe.version,
      pythonExecutable: probe.executable || pythonExecutable,
      path: probe.prefix,
      hasStdLib: !!probe.hasStdLib,
      hasPip: !!probe.hasPip,
      packages,
      packageCount: packages.length,
      durationMs: Date.now() - started,
    })
  } catch (e) {
    const code = e?.code ?? 'ERROR'
    const reason =
      code === 'EPERM'
        ? '当前进程无权启动子进程（沙箱限制），请在正常终端运行 npm run dev'
        : code === 'ENOENT'
          ? '解释器不可执行'
          : `检测失败：${e?.message ?? code}`
    return c.json({ ok: false, error: reason, code, durationMs: Date.now() - started }, 200)
  }
})

/** 在目标解释器里执行的探测脚本（只输出一行 JSON） */
const DETECT_SCRIPT = `
import json, os, sys
out = {"version": sys.version.split()[0], "executable": sys.executable, "prefix": sys.prefix, "packages": []}
try:
    import pip  # noqa: F401
    out["hasPip"] = True
except Exception:
    out["hasPip"] = False
out["hasStdLib"] = os.path.isdir(os.path.join(sys.prefix, "Lib")) or os.path.isdir(os.path.join(sys.prefix, "lib"))
try:
    import importlib.metadata as md
    for d in md.distributions():
        try:
            name = d.metadata["Name"]
            if name:
                out["packages"].append({"name": name, "version": d.version})
        except Exception:
            pass
except Exception:
    pass
print(json.dumps(out))
`

/** 列出某类配置 */
app.get('/config/:kind', async (c) => {
  const kind = c.req.param('kind')
  if (!CONFIG_KINDS.has(kind)) return c.json({ error: 'unknown kind' }, 400)
  const dir = path.join(dirs.config, kind)
  const files = await fsp.readdir(dir).catch(() => [])
  const items = []
  for (const f of files) {
    if (!f.endsWith('.json')) continue
    items.push(await readJson(path.join(dir, f)))
  }
  return c.json({ items })
})

/* ───────────────────────── 系统指标（真实采集） ───────────────────────── */

let systemCache = { at: 0, data: null }

function cpuTimesSnapshot() {
  return os.cpus().map((cpu) => ({ ...cpu.times }))
}

function cpuUsageBetween(prev, cur) {
  let idleDelta = 0
  let totalDelta = 0
  for (let i = 0; i < cur.length; i++) {
    const a = prev[i]
    const b = cur[i]
    if (!a || !b) continue
    const idle = b.idle - a.idle
    const total =
      b.user - a.user + (b.nice - a.nice) + (b.sys - a.sys) + idle + (b.irq - a.irq)
    idleDelta += idle
    totalDelta += total
  }
  if (totalDelta <= 0) return 0
  return Math.round((1 - idleDelta / totalDelta) * 1000) / 10
}

/** 尝试通过 nvidia-smi 读取 GPU 占用；不可用时返回 null */
async function readGpu() {
  try {
    const { stdout } = await execFileAsync(
      'nvidia-smi',
      ['--query-gpu=name,utilization.gpu,memory.used,memory.total', '--format=csv,noheader,nounits'],
      { timeout: 4000, windowsHide: true },
    )
    const first = String(stdout).trim().split('\n')[0]
    if (!first) return { gpu: null, gpuError: 'nvidia-smi 无输出' }
    const [name, util, used, total] = first.split(',').map((s) => s.trim())
    return {
      gpu: {
        name,
        usagePct: Number(util) || 0,
        memUsedMb: Number(used) || 0,
        memTotalMb: Number(total) || 0,
      },
    }
  } catch (e) {
    return { gpu: null, gpuError: e?.code === 'EPERM' ? '无权启动 nvidia-smi（沙箱限制）' : '未检测到 NVIDIA GPU' }
  }
}

/**
 * 系统指标：CPU（双采样 200ms）、内存、GPU（nvidia-smi，不可用为 null）。
 * 结果缓存 2 秒，避免频繁采样拖慢接口。
 */
app.get('/system', async (c) => {
  const now = Date.now()
  if (systemCache.data && now - systemCache.at < 2000) {
    return c.json({ ...systemCache.data, cached: true })
  }

  const first = cpuTimesSnapshot()
  await new Promise((r) => setTimeout(r, 200))
  const second = cpuTimesSnapshot()

  const totalMem = os.totalmem()
  const freeMem = os.freemem()
  const usedMem = totalMem - freeMem

  const { gpu, gpuError } = await readGpu()

  const data = {
    ok: true,
    platform: process.platform,
    arch: process.arch,
    nodeVersion: process.version,
    uptimeSec: Math.round(process.uptime()),
    cpu: {
      usagePct: cpuUsageBetween(first, second),
      cores: os.cpus().length,
      model: os.cpus()[0]?.model?.trim() ?? 'unknown',
    },
    memory: {
      totalBytes: totalMem,
      usedBytes: usedMem,
      usagePct: Math.round((usedMem / totalMem) * 1000) / 10,
    },
    gpu,
    gpuError: gpu ? undefined : gpuError,
    collectedAt: new Date().toISOString(),
  }

  systemCache = { at: now, data }
  return c.json(data)
})

/** 读单个配置 */
app.get('/config/:kind/:id', async (c) => {
  try {
    const file = safeConfigPath(c.req.param('kind'), c.req.param('id'))
    const data = await readJson(file)
    return data ? c.json(data) : c.json({ error: 'not found' }, 404)
  } catch (e) {
    return c.json({ error: String(e.message) }, 400)
  }
})

/** 写单个配置（唯一写者） */
app.put('/config/:kind/:id', async (c) => {
  try {
    const file = safeConfigPath(c.req.param('kind'), c.req.param('id'))
    const body = await c.req.json()
    await writeJsonAtomic(file, { schema_version: 1, ...body })
    return c.json({ ok: true, file: path.relative(WORKSPACE_ROOT, file) })
  } catch (e) {
    return c.json({ error: String(e.message) }, 400)
  }
})

/** 删除配置（environments 有引用保护） */
app.delete('/config/:kind/:id', async (c) => {
  try {
    const kind = c.req.param('kind')
    const id = c.req.param('id')
    const file = safeConfigPath(kind, id)

    if (kind === 'environments') {
      const data = await readJson(file)
      if (!data) return c.json({ ok: true })
      if (data.isBuiltin) {
        return c.json({ ok: false, error: '该 Environment 为平台内置环境，不允许删除' }, 409)
      }
      const usedBy = await adaptersUsingEnvironment(id)
      if (usedBy.length) {
        return c.json(
          {
            ok: false,
            error: `该 Environment 当前被 ${usedBy.length} 个 Adapter 使用，请先解除关联。`,
            usedBy,
          },
          409,
        )
      }
    }

    await fsp.rm(file, { force: true })
    return c.json({ ok: true })
  } catch (e) {
    return c.json({ error: String(e.message) }, 400)
  }
})

/** 哪些 adapter 记录引用了这个环境 */
async function adaptersUsingEnvironment(envId) {
  const dir = path.join(dirs.config, 'adapters')
  const files = await fsp.readdir(dir).catch(() => [])
  const used = []
  for (const f of files) {
    if (!f.endsWith('.json')) continue
    const data = await readJson(path.join(dir, f))
    if (data && data.environmentId === envId) used.push(data.id || f.replace(/\.json$/, ''))
  }
  return used
}

/** 扫描 plugin/ 下已有的 adapter 项目 */
app.get('/plugins', async (c) => {
  const list = await fsp.readdir(dirs.plugin, { withFileTypes: true }).catch(() => [])
  const plugins = []
  for (const entry of list) {
    if (!entry.isDirectory()) continue
    // `.` 开头的隐藏目录不参与扫描；`_` 开头的是存放运行数据的共享目录（如 _composite）
    if (entry.name.startsWith('.') || entry.name.startsWith('_')) continue
    const dir = path.join(dirs.plugin, entry.name)
    const manifest = await readJson(path.join(dir, 'manifest.json'))
    plugins.push({
      id: entry.name,
      dir,
      hasAdapterPy: existsSync(path.join(dir, 'adapter.py')),
      hasManifest: !!manifest,
      manifest,
      updatedAt: await mtimeIso(dir),
    })
  }
  return c.json({ plugins })
})

async function mtimeIso(target) {
  try {
    const stat = await fsp.stat(target)
    return stat.mtime.toISOString()
  } catch {
    return null
  }
}

/** 收集某个 adapter 的所有平台记录（兼容旧 id/name/projectPath 三种匹配） */
async function adapterRecords(id) {
  const dir = path.join(dirs.config, 'adapters')
  const files = await fsp.readdir(dir).catch(() => [])
  const out = []
  for (const file of files) {
    if (!file.endsWith('.json')) continue
    const data = await readJson(path.join(dir, file))
    if (!data) continue
    const base = data.projectPath ? path.basename(String(data.projectPath)) : ''
    if (data.id === id || data.name === id || base === id) {
      out.push({ file, data })
    }
  }
  return out
}

async function deleteRecords(records) {
  for (const rec of records) {
    await fsp.rm(path.join(dirs.config, 'adapters', rec.file), { force: true })
  }
}

async function restoreRecords(records) {
  for (const rec of records) {
    const file = path.join(dirs.config, 'adapters', rec.file)
    await fsp.mkdir(path.dirname(file), { recursive: true })
    await fsp.writeFile(file, JSON.stringify(rec.data, null, 2), 'utf8')
  }
}

function trashRoot() {
  return path.join(dirs.plugin, '.trash')
}

/**
 * 移除 Adapter。
 * body: { mode: 'trash' | 'delete' }
 * - trash：目录移入 plugin/.trash/<id>-<ts>/，记录一起存进 <entry>.json
 * - delete：直接删目录 + 匹配的平台记录
 */
app.post('/plugins/:id/remove', async (c) => {
  const id = c.req.param('id')
  if (!/^[A-Za-z0-9._-]+$/.test(id)) return c.json({ ok: false, error: '非法名称' }, 400)

  const body = await c.req.json().catch(() => ({}))
  const mode = body.mode === 'delete' ? 'delete' : 'trash'

  const dir = path.join(dirs.plugin, id)
  const records = await adapterRecords(id)

  if (!existsSync(dir)) {
    await deleteRecords(records)
    return c.json({ ok: true, moved: false, deleted: mode === 'delete', records: records.length })
  }

  if (mode === 'delete') {
    try {
      await fsp.rm(dir, { recursive: true, force: true })
      await deleteRecords(records)
      return c.json({ ok: true, deleted: true, records: records.length })
    } catch (e) {
      return c.json({ ok: false, error: `删除目录失败：${e.message}（目录可能被 IDE 占用）` }, 200)
    }
  }

  const entry = `${id}-${Date.now()}`
  const target = path.join(trashRoot(), entry)
  const metaFile = path.join(trashRoot(), `${entry}.json`)
  try {
    await fsp.mkdir(trashRoot(), { recursive: true })
    await fsp.rename(dir, target)
    await fsp.writeFile(
      metaFile,
      JSON.stringify(
        {
          adapterId: id,
          name: records[0]?.data?.name || id,
          movedAt: new Date().toISOString(),
          records,
        },
        null,
        2,
      ),
      'utf8',
    )
    await deleteRecords(records)
    return c.json({ ok: true, moved: true, trashed: true, entry, trash: `plugin/.trash/${entry}` })
  } catch (e) {
    return c.json({ ok: false, error: `移入垃圾站失败：${e.message}（目录可能被 IDE 占用）` }, 200)
  }
})

/** 垃圾站列表 */
app.get('/plugins/trash', async (c) => {
  const entries = []
  for (const file of await fsp.readdir(trashRoot()).catch(() => [])) {
    if (!file.endsWith('.json')) continue
    const meta = await readJson(path.join(trashRoot(), file))
    if (!meta) continue
    const entry = file.replace(/\.json$/, '')
    const dir = path.join(trashRoot(), entry)
    entries.push({
      entry,
      adapterId: meta.adapterId,
      name: meta.name || meta.adapterId,
      movedAt: meta.movedAt,
      exists: existsSync(dir),
      hasAdapterPy: existsSync(path.join(dir, 'adapter.py')),
      records: (meta.records || []).length,
    })
  }
  entries.sort((a, b) => String(b.movedAt).localeCompare(String(a.movedAt)))
  return c.json({ ok: true, entries })
})

/** 从垃圾站恢复：目录回 plugin/<id>，平台记录一并还原 */
app.post('/plugins/trash/:entry/restore', async (c) => {
  const entry = c.req.param('entry')
  if (!/^[A-Za-z0-9._-]+$/.test(entry)) return c.json({ ok: false, error: '非法条目' }, 400)

  const metaFile = path.join(trashRoot(), `${entry}.json`)
  const meta = await readJson(metaFile)
  if (!meta) return c.json({ ok: false, error: '垃圾站里没有这个条目' }, 404)

  const src = path.join(trashRoot(), entry)
  const dest = path.join(dirs.plugin, meta.adapterId)
  if (existsSync(dest)) {
    return c.json({ ok: false, error: `plugin/${meta.adapterId} 已存在，请先处理同名目录` }, 409)
  }

  try {
    await fsp.rename(src, dest)
    await restoreRecords(meta.records || [])
    await fsp.rm(metaFile, { force: true })
    return c.json({ ok: true, restored: true, adapterId: meta.adapterId })
  } catch (e) {
    return c.json({ ok: false, error: `恢复失败：${e.message}` }, 500)
  }
})

/** 彻底删除垃圾站条目 */
app.post('/plugins/trash/:entry/purge', async (c) => {
  const entry = c.req.param('entry')
  if (!/^[A-Za-z0-9._-]+$/.test(entry)) return c.json({ ok: false, error: '非法条目' }, 400)
  try {
    await fsp.rm(path.join(trashRoot(), entry), { recursive: true, force: true })
    await fsp.rm(path.join(trashRoot(), `${entry}.json`), { force: true })
    return c.json({ ok: true, purged: true })
  } catch (e) {
    return c.json({ ok: false, error: `彻底删除失败：${e.message}` }, 500)
  }
})

/** 生成 IDE 提示副本（plugin/<id>/skillhub_sdk/），失败不阻塞 */
async function generateSdkHint(id) {
  const script = path.join(WORKSPACE_ROOT, 'backend', 'tools', 'gen_sdk_hint.py')
  if (!existsSync(script)) return { ok: false, error: 'gen_sdk_hint.py 不存在' }
  const python =
    process.env.SKILLHUB_PYTHON || (process.platform === 'win32' ? 'python' : 'python3')
  try {
    const { stdout } = await execFileAsync(
      python,
      [script, '--target', path.join(dirs.plugin, id)],
      { cwd: WORKSPACE_ROOT, timeout: 30000 },
    )
    return { ok: true, output: String(stdout).trim() }
  } catch (e) {
    return { ok: false, error: String(e.stderr || e.message).slice(0, 300) }
  }
}

/** 导出选中的 Adapter（不含密钥与本机路径） */
app.post('/adapters/export', async (c) => {
  const body = await c.req.json().catch(() => ({}))
  const ids = Array.isArray(body.ids) ? body.ids.filter((x) => typeof x === 'string') : []
  if (!ids.length) return c.json({ error: '请选择至少一个 Adapter' }, 400)

  try {
    const { buffer, filename, count } = await exportAdapters({
      configDir: dirs.config,
      pluginDir: dirs.plugin,
      ids,
    })
    if (!count) return c.json({ error: '选中的 Adapter 没有可导出的内容' }, 400)
    return new Response(buffer, {
      headers: {
        'Content-Type': 'application/zip',
        'Content-Disposition': `attachment; filename="${filename}"`,
        'X-Adapter-Count': String(count),
      },
    })
  } catch (e) {
    return c.json({ error: String(e.message || e).slice(0, 300) }, 500)
  }
})

/** 导入 Adapter 包（重名自动加 -xxx 后缀，不阻断） */
app.post('/adapters/import', async (c) => {
  let buffer
  try {
    buffer = Buffer.from(await c.req.arrayBuffer())
  } catch {
    return c.json({ error: '读取上传内容失败' }, 400)
  }
  if (!buffer.length) return c.json({ error: '请选择 zip 文件' }, 400)

  try {
    const { imported, skipped } = await importAdapters({
      configDir: dirs.config,
      pluginDir: dirs.plugin,
      buffer,
    })
    // 给新导入的目录生成 IDE 提示副本（失败不影响导入）
    for (const item of imported) {
      await generateSdkHint(item.id)
    }
    return c.json({ ok: true, imported, skipped })
  } catch (e) {
    return c.json({ error: String(e.message || e).slice(0, 300) }, 400)
  }
})

/** 生成 plugin 骨架：只有一个 adapter.py（已存在则跳过写入） */
app.post('/plugins/:id/scaffold', async (c) => {
  const id = c.req.param('id')
  if (!/^[A-Za-z0-9._-]+$/.test(id)) return c.json({ error: '非法名称' }, 400)

  const body = await c.req.json().catch(() => ({}))
  const profile = {
    name: body.profile?.name || id,
    description: body.profile?.description || '',
    version: body.profile?.version || '1.0.0',
    runtime: body.profile?.runtime || 'embedded',
    python: body.profile?.python || '',
  }

  const dir = path.join(dirs.plugin, id)
  const existed = existsSync(path.join(dir, 'adapter.py'))
  const created = []

  async function ensure(rel, content) {
    const file = path.join(dir, rel)
    if (existsSync(file)) return
    await fsp.mkdir(path.dirname(file), { recursive: true })
    await fsp.writeFile(file, content, 'utf8')
    created.push(rel)
  }

  await ensure('adapter.py', ADAPTER_TEMPLATE(profile))

  // IDE 提示副本（失败不影响创建）
  const hint = await generateSdkHint(id)

  return c.json({
    ok: true,
    dir: path.relative(WORKSPACE_ROOT, dir),
    created,
    existed,
    hint,
  })
})

function pyStr(value) {
  return JSON.stringify(String(value ?? ''))
}

/** 用户只需要编辑这一个文件：写 @profile + @skill 函数即可 */
function ADAPTER_TEMPLATE(profile) {
  const head = `"""${profile.name} —— SkillHub Adapter。

只写能力：给函数加 @skill，平台负责进程、端口、并发与日志。
依赖装在这个 Adapter 绑定的 Environment 里；保存后回平台点「更新 Adapter」。
"""
from skillhub_sdk import ImagePath, profile, skill, health, startup, on_complete


@profile(
    name=${pyStr(profile.name)},
    description=${pyStr(profile.description)},
    version=${pyStr(profile.version)},
    runtime=${pyStr(profile.runtime)},
    python=${pyStr(profile.python)},
)
def _profile():
    """由 SkillHub 写入，请勿删除。"""
    pass


# @startup 在进程启动时执行一次：加载模型、检查依赖、注入临时环境变量
# @startup
# def load():
#     global engine
#     ...


# @health 可选：返回 bool 或 dict，用来反映模型是否就绪（不要跑推理）
# @health
# def check():
#     return {"ok": True}
`

  const runtime = String(profile.runtime || 'embedded')

  // ① 本地脚本：用 script.run 调命令行
  if (runtime === 'local_script') {
    return `${head}

# ───────────────────── 调用本地命令行（Local Script）─────────────────────
# script.run 负责：占位符替换、UTF-8/GBK 解码、超时、退出码检查。
# 默认工作目录是 workspace 根目录；默认按 JSON 解析 stdout。

@skill(
    name="运行本地脚本",
    description="调用本机的命令行脚本，并返回它的输出",
    params={"input_file": "file"},
    returns=[{"name": "output", "type": "string", "desc": "脚本输出"}],
)
def run_script(input_file: ImagePath) -> dict:
    """执行命令行并返回结果。

    :param input_file: 传给脚本的文件路径
    """
    from skillhub_sdk import script

    result = script.run(
        ["python", "your_script.py", "--input", "{input_file}"],
        params={"input_file": input_file},
        timeout=60,
        parse="text",     # json（默认）| text | lines
    )
    return {"output": result["stdout"].strip()}
`
  }

  // ② Web 接入（代理）：用 http= 让平台代发请求
  if (runtime === 'web_service' || runtime === 'external_api') {
    return `${head}

# ───────────────────── 调用 Web 服务（@skill(http=...)）─────────────────────
# 请求由平台代发，不用写 urllib / requests。
# 凭据用 \${env:变量名} 引用，变量放在 Adapter 绑定的 Environment 里。
# 两种产出方式二选一：
#   ① 纯声明：用 result 按路径取字段
#   ② 声明 response 参数：平台把原始响应传给函数（此时 result 被忽略）

@skill(
    name="调用 Web 接口",
    description="调用已启动的 Web 服务并返回结果",
    params={"text": "string"},
    returns=[{"name": "echo", "type": "string", "desc": "服务返回"}],
    http={
        "method": "POST",
        "url": "http://127.0.0.1:9000/echo",
        "in": "json",
        "headers": {"Authorization": "Bearer \${env:WEB_TOKEN}"},
        # ① 简单映射：
        # "result": {"echo": "text"},
    },
)
def call_web(text: str, response: dict) -> dict:
    """② 需要加工时声明 response：它拿到的是上游解析后的响应。

    :param text: 传给服务的文本
    """
    return {"echo": str(response.get("text", text))}


# 附件上传：files={"image": "base64"} 或 files={"image": "multipart"}
#   参数类型为 image/file 时，值是工作区里的文件路径
`
  }

  // ③ 默认（Embedded）：进程内实现
  // 推荐写法：可能耗时较长的能力写成异步，并声明 cancellable，
  // 长循环里调用 ctx.check_cancelled() 以响应平台取消。
  return `${head}

@skill(
    name="示例技能",
    description="把这里换成你的能力说明。入参来自函数签名，返回值必须是 dict。",
    returns=[{"name": "message", "type": "string", "desc": "示例返回"}],
    mode="async",
    cancellable=True,
)
def hello(name: str = "world", ctx=None) -> dict:
    """示例技能。

    :param name: 名字
    """
    ctx.check_cancelled()      # 长循环里每轮调用一次
    return {"message": f"hello {name}"}


# 可选：生命周期回调。同一个 Skill 可挂多个，按定义顺序串行执行。
@on_complete("hello")
def after_hello(ctx):
    # ctx.res 是本次执行的返回，ctx.is_composite() 区分是否由组合触发
    print("完成：", ctx.request_id, ctx.res)
`
}
/** 打开文件夹（资源管理器） */
app.post('/open-folder', async (c) => {
  const { target } = await c.req.json()
  const dir = resolveInsideWorkspace(target)
  if (!dir) return c.json({ error: '路径不在工作区内' }, 400)
  await fsp.mkdir(dir, { recursive: true })
  return runDetached(process.platform === 'win32' ? 'explorer.exe' : 'xdg-open', [dir])
})

/** 用 IDE 打开项目（找不到 IDE 时退化为打开文件夹） */
app.post('/open-ide', async (c) => {
  const { target } = await c.req.json()
  const dir = resolveInsideWorkspace(target)
  if (!dir) return c.json({ error: '路径不在工作区内' }, 400)

  const ide = await findIde()
  if (!ide) {
    await runDetached(process.platform === 'win32' ? 'explorer.exe' : 'xdg-open', [dir])
    return c.json({ ok: true, opened: 'folder', reason: '未检测到 PyCharm / VS Code' })
  }
  await runDetached(ide.cmd, [...ide.args, dir])
  return c.json({ ok: true, opened: 'ide', ide: ide.name })
})

/** 校验目标路径必须落在工作区内（防路径穿越） */
function resolveInsideWorkspace(target) {
  if (!target || typeof target !== 'string') return null
  const resolved = path.resolve(WORKSPACE_ROOT, target)
  const rel = path.relative(WORKSPACE_ROOT, resolved)
  if (rel.startsWith('..') || path.isAbsolute(rel)) return null
  return resolved
}

async function runDetached(cmd, args) {
  try {
    const { spawn } = await import('node:child_process')
    const child = spawn(cmd, args, { detached: true, stdio: 'ignore', windowsHide: false })
    child.unref()
    return Response.json({ ok: true })
  } catch (e) {
    return Response.json({ ok: false, error: String(e.message) }, { status: 500 })
  }
}

/** 探测本机 IDE（只查常见安装位置，不保证命中） */
async function findIde() {
  const home = os.homedir()
  const candidates = [
    { name: 'PyCharm', cmd: path.join(home, 'AppData/Local/Programs/PyCharm/bin/pycharm64.exe'), args: [] },
    { name: 'PyCharm', cmd: 'C:/Program Files/JetBrains/PyCharm/bin/pycharm64.exe', args: [] },
    { name: 'VS Code', cmd: path.join(home, 'AppData/Local/Programs/Microsoft VS Code/Code.exe'), args: [] },
    { name: 'VS Code', cmd: 'C:/Program Files/Microsoft VS Code/Code.exe', args: [] },
  ]
  for (const c of candidates) {
    if (existsSync(c.cmd)) return c
  }
  return null
}

export default app

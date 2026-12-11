/**
 * Adapter 打包：导出 / 导入 zip。
 *
 * 约定：
 * - zip 内不含任何密钥（authToken / apiKey）、环境 ID、本机路径
 * - 排除 workspace/ logs/ __pycache__/ skillhub_sdk/ .git/
 * - 导入遇到重名不阻断：id 与 name 追加 `-` + 3 位 base36
 */
import AdmZip from 'adm-zip'
import { existsSync, promises as fsp, readFileSync } from 'node:fs'
import path from 'node:path'

export const EXPORT_FORMAT = 1
export const MAX_IMPORT_BYTES = 100 * 1024 * 1024

/** 打包时跳过这些目录 */
const SKIP_DIRS = new Set([
  'workspace',
  'logs',
  '__pycache__',
  'skillhub_sdk',
  '.git',
  'node_modules',
  'dist',
  '.idea',
])

/** 打包时从 config 里剔除的字段（密钥 / 本机相关） */
const DROP_CONFIG_KEYS = [
  'authToken',
  'apiKey',
  'previousKey',
  'environmentId',
  'projectPath',
  'skills',
  'syncedAt',
  'skillOverrides',
  'startupSkills',
]

function safeId(value) {
  return /^[A-Za-z0-9._-]+$/.test(String(value ?? ''))
}

/** 统一成合法 adapter id：小写字母开头，仅小写字母数字连字符 */
export function normalizeId(value) {
  let id = String(value ?? '').trim().toLowerCase()
  id = id.replace(/[^a-z0-9-]+/g, '-').replace(/-{2,}/g, '-').replace(/^-|-$/g, '')
  if (!id) id = 'adapter'
  if (!/^[a-z]/.test(id)) id = `a-${id}`
  return id.slice(0, 48)
}

/** 3 位 base36 随机后缀 */
export function randomSuffix() {
  return Math.random().toString(36).slice(2, 5).padEnd(3, '0')
}

/** 读取一个 adapter 目录下的所有文件（相对路径 → Buffer） */
async function collectFiles(root) {
  const files = []
  async function walk(dir, rel) {
    let entries
    try {
      entries = await fsp.readdir(dir, { withFileTypes: true })
    } catch {
      return
    }
    for (const entry of entries) {
      const full = path.join(dir, entry.name)
      const relPath = rel ? `${rel}/${entry.name}` : entry.name
      if (entry.isDirectory()) {
        if (SKIP_DIRS.has(entry.name)) continue
        await walk(full, relPath)
      } else if (entry.isFile()) {
        if (entry.name.endsWith('.pyc')) continue
        files.push({ rel: relPath, full })
      }
    }
  }
  await walk(root, '')
  return files
}

export function cleanConfig(config, id) {
  const next = { ...config }
  for (const key of DROP_CONFIG_KEYS) delete next[key]
  next.schema_version = 2
  next.id = id
  next.version = String(next.version || '1.0.0')
  next.projectPath = `plugin/${id}`
  next.skills = []
  next.syncedAt = ''
  next.environmentId = ''
  next.createdAt = new Date().toISOString()
  next.updatedAt = next.createdAt
  return next
}

/**
 * 导出选中的 adapter。
 * @returns {{ buffer: Buffer, filename: string, count: number }}
 */
export async function exportAdapters({ configDir, pluginDir, ids }) {
  const zip = new AdmZip()
  const manifest = {
    format: EXPORT_FORMAT,
    exportedAt: new Date().toISOString(),
    adapters: [],
  }

  for (const id of ids) {
    if (!safeId(id)) continue
    const cfgPath = path.join(configDir, 'adapters', `${id}.json`)
    const srcDir = path.join(pluginDir, id)
    let config = {}
    if (existsSync(cfgPath)) {
      try {
        config = JSON.parse(await fsp.readFile(cfgPath, 'utf8'))
      } catch {
        config = {}
      }
    }
    if (!existsSync(srcDir) && !Object.keys(config).length) continue

    // 导出前清洗：剔除密钥 / 环境 ID / 本机路径 / 快照
    const cleaned = cleanConfig(config, id)
    zip.addFile(
      `adapters/${id}/config.json`,
      Buffer.from(JSON.stringify(cleaned, null, 2), 'utf8'),
    )

    const files = existsSync(srcDir) ? await collectFiles(srcDir) : []
    for (const file of files) {
      zip.addFile(`adapters/${id}/plugin/${file.rel}`, readFileSync(file.full))
    }

    manifest.adapters.push({
      id,
      name: config.name || id,
      runtimeType: config.runtimeType || 'embedded',
      files: files.length,
    })
  }

  zip.addFile('manifest.json', Buffer.from(JSON.stringify(manifest, null, 2), 'utf8'))

  const stamp = new Date()
    .toISOString()
    .replace(/[-:]/g, '')
    .replace('T', '-')
    .slice(0, 15)
  return {
    buffer: zip.toBuffer(),
    filename: `skillhub-adapters-${stamp}.zip`,
    count: manifest.adapters.length,
  }
}

/** 拒绝 zip-slip 与绝对路径 */
function unsafeEntry(entryName) {
  const p = entryName.replace(/\\/g, '/')
  return p.startsWith('/') || p.includes('../') || /^[A-Za-z]:/.test(p)
}

/**
 * 导入 zip。
 * @returns {{ imported: object[], skipped: object[] }}
 */
export async function importAdapters({ configDir, pluginDir, buffer }) {
  if (buffer.length > MAX_IMPORT_BYTES) {
    throw new Error(`压缩包过大（上限 ${Math.round(MAX_IMPORT_BYTES / 1024 / 1024)} MB）`)
  }

  const zip = new AdmZip(buffer)
  const entries = zip.getEntries()
  for (const entry of entries) {
    if (unsafeEntry(entry.entryName)) {
      throw new Error(`压缩包包含非法路径：${entry.entryName}`)
    }
  }

  const manifestEntry = zip.getEntry('manifest.json')
  if (!manifestEntry) throw new Error('缺少 manifest.json，不是 SkillHub 导出的包')
  let manifest
  try {
    manifest = JSON.parse(manifestEntry.getData().toString('utf8'))
  } catch {
    throw new Error('manifest.json 解析失败')
  }
  if (manifest.format !== EXPORT_FORMAT) {
    throw new Error(`不支持的包格式：${manifest.format}（当前支持 ${EXPORT_FORMAT}）`)
  }
  const list = Array.isArray(manifest.adapters) ? manifest.adapters : []

  const imported = []
  const skipped = []

  for (const item of list) {
    const originalId = String(item?.id ?? '')
    if (!safeId(originalId)) {
      skipped.push({ id: originalId, reason: '非法 id' })
      continue
    }

    const baseId = normalizeId(originalId)
    let id = baseId
    let renamed = false
    for (let attempt = 0; attempt < 20; attempt++) {
      const cfgExists = existsSync(path.join(configDir, 'adapters', `${id}.json`))
      const dirExists = existsSync(path.join(pluginDir, id))
      if (!cfgExists && !dirExists) break
      id = `${baseId}-${randomSuffix()}`
      renamed = true
    }

    // 读取 config
    let config = {}
    const cfgEntry = zip.getEntry(`adapters/${originalId}/config.json`)
    if (cfgEntry) {
      try {
        config = JSON.parse(cfgEntry.getData().toString('utf8'))
      } catch {
        config = {}
      }
    }

    // 写 plugin 文件
    const prefix = `adapters/${originalId}/plugin/`
    const target = path.join(pluginDir, id)
    let fileCount = 0
    for (const entry of entries) {
      if (entry.isDirectory || !entry.entryName.startsWith(prefix)) continue
      const rel = entry.entryName.slice(prefix.length)
      if (!rel || unsafeEntry(rel)) continue
      const dest = path.join(target, rel)
      await fsp.mkdir(path.dirname(dest), { recursive: true })
      await fsp.writeFile(dest, entry.getData())
      fileCount += 1
    }

    // 写 config（清洗 + 改名）
    const next = cleanConfig(config, id)
    if (renamed) {
      const originalName = String(config.name || item.name || originalId)
      next.name = `${originalName}-${id.slice(baseId.length + 1)}`
    } else {
      next.name = String(config.name || item.name || id)
    }
    const cfgPath = path.join(configDir, 'adapters', `${id}.json`)
    await fsp.mkdir(path.dirname(cfgPath), { recursive: true })
    const tmp = `${cfgPath}.${process.pid}.tmp`
    await fsp.writeFile(tmp, JSON.stringify(next, null, 2), 'utf8')
    await fsp.rename(tmp, cfgPath)

    imported.push({
      id,
      originalId,
      name: next.name,
      renamed,
      files: fileCount,
      skills: 0,
    })
  }

  return { imported, skipped }
}
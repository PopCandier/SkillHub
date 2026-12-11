/**
 * Host API 客户端 —— 调用 server/host-api.mjs 提供的本机管理能力。
 *
 * 设计要点：
 * - 所有调用失败都不抛异常，返回 null / false，调用方自行降级（保持页面可用）
 * - 开发期由 vite 中间件提供，生产期由 server/index.mjs 提供，同一个 base path
 */

const BASE = '/api/host'

async function request<T>(path: string, init?: RequestInit): Promise<T | null> {
  try {
    const res = await fetch(`${BASE}${path}`, {
      headers: { 'Content-Type': 'application/json' },
      ...init,
    })
    if (!res.ok) return null
    return (await res.json()) as T
  } catch {
    return null
  }
}

/* ───────────────────────── 健康检查 ───────────────────────── */

export interface HostHealth {
  ok: boolean
  workspace: string
  platform: string
}

export const hostHealth = () => request<HostHealth>('/health')

/** Host API 是否可用（不可用时页面自动退回纯前端模式） */
export async function hostAvailable(): Promise<boolean> {
  const res = await request<HostHealth>('/health')
  return !!res?.ok
}

/* ───────────────────────── conda 环境扫描 ───────────────────────── */

export interface CondaEnv {
  name: string
  path: string
  pythonExecutable: string
  pythonVersion: string | null
  source: 'conda-env-list' | 'dir-scan'
}

export async function scanCondaEnvs(): Promise<CondaEnv[] | null> {
  const res = await request<{ envs: CondaEnv[] }>('/conda-envs')
  return res?.envs ?? null
}

/* ───────────────────────── 系统指标 ───────────────────────── */

export interface SystemMetrics {
  ok: boolean
  platform: string
  arch: string
  nodeVersion: string
  uptimeSec: number
  cpu: { usagePct: number; cores: number; model: string }
  memory: { totalBytes: number; usedBytes: number; usagePct: number }
  gpu: { name: string; usagePct: number; memUsedMb: number; memTotalMb: number } | null
  gpuError?: string
  collectedAt: string
  cached?: boolean
}

/** 真实采集本机 CPU / 内存 / GPU 指标 */
export function fetchSystemMetrics(): Promise<SystemMetrics | null> {
  return request<SystemMetrics>('/system')
}

/* ───────────────────────── 环境检测 ───────────────────────── */

export interface DetectResult {
  ok: boolean
  error?: string
  code?: string
  pythonVersion?: string
  pythonExecutable?: string
  path?: string
  hasStdLib?: boolean
  hasPip?: boolean
  packages?: { name: string; version: string; installed: boolean }[]
  packageCount?: number
  durationMs?: number
}

/** 真实执行目标解释器，读取版本、路径与已安装包清单 */
export function detectEnvironment(pythonExecutable: string): Promise<DetectResult | null> {
  return request<DetectResult>('/env/detect', {
    method: 'POST',
    body: JSON.stringify({ pythonExecutable }),
  })
}

/* ───────────────────────── config 读写 ───────────────────────── */

export type ConfigKind = 'environments' | 'adapters' | 'skills'

export async function readConfig<T>(kind: ConfigKind, id: string): Promise<T | null> {
  return request<T>(`/config/${kind}/${encodeURIComponent(id)}`)
}

export async function writeConfig(kind: ConfigKind, id: string, data: unknown): Promise<boolean> {
  const res = await request<{ ok: boolean }>(`/config/${kind}/${encodeURIComponent(id)}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
  return !!res?.ok
}

export async function listConfig<T>(kind: ConfigKind): Promise<T[] | null> {
  const res = await request<{ items: T[] }>(`/config/${kind}`)
  return res?.items ?? null
}

export async function deleteConfig(kind: ConfigKind, id: string): Promise<boolean> {
  const res = await request<{ ok: boolean }>(`/config/${kind}/${encodeURIComponent(id)}`, { method: 'DELETE' })
  return !!res?.ok
}

/* ───────────────────────── plugin 脚手架 ───────────────────────── */

export interface PluginInfo {
  id: string
  dir: string
  hasAdapterPy: boolean
  hasManifest: boolean
  manifest: Record<string, unknown> | null
  updatedAt: string | null
}

export async function listPlugins(): Promise<PluginInfo[] | null> {
  const res = await request<{ plugins: PluginInfo[] }>('/plugins')
  return res?.plugins ?? null
}

export interface ScaffoldResult {
  ok: boolean
  dir: string
  created: string[]
  existed?: boolean
  /** IDE 提示副本生成结果（失败不影响创建） */
  hint?: { ok: boolean; output?: string; error?: string }
}

/** 导出选中的 Adapter：返回 zip Blob 与建议文件名 */
export async function exportAdapters(ids: string[]): Promise<{ blob: Blob; filename: string; count: number } | null> {
  const res = await fetch(`${BASE}/adapters/export`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids }),
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new Error(data.error || `HTTP ${res.status}`)
  }
  const blob = await res.blob()
  const match = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') || '')
  return {
    blob,
    filename: match?.[1] || 'skillhub-adapters.zip',
    count: Number(res.headers.get('X-Adapter-Count') || 0),
  }
}

export interface ImportedAdapter {
  id: string
  originalId: string
  name: string
  renamed: boolean
  files: number
}

export interface ImportResult {
  ok: boolean
  imported: ImportedAdapter[]
  skipped: { id: string; reason: string }[]
}

/** 导入 Adapter 包（zip） */
export async function importAdapters(file: File): Promise<ImportResult> {
  const res = await fetch(`${BASE}/adapters/import`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/zip' },
    body: file,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data as ImportResult
}

export interface AdapterProfile {
  name?: string
  description?: string
  version?: string
  runtime?: string
  python?: string
}

/** 在 plugin/ 下生成 adapter.py 骨架；已存在的文件不会覆盖 */
export function scaffoldPlugin(
  id: string,
  profile?: AdapterProfile,
): Promise<ScaffoldResult | null> {
  return request<ScaffoldResult>(`/plugins/${encodeURIComponent(id)}/scaffold`, {
    method: 'POST',
    body: JSON.stringify({ profile: profile ?? {} }),
  })
}

/* ───────────────────────── 垃圾站 ───────────────────────── */

export interface TrashEntry {
  entry: string
  adapterId: string
  name: string
  movedAt: string
  exists: boolean
  hasAdapterPy: boolean
  records: number
}

export async function listTrash(): Promise<TrashEntry[] | null> {
  const res = await request<{ ok: boolean; entries: TrashEntry[] }>('/plugins/trash')
  return res?.entries ?? null
}

export async function removePlugin(
  id: string,
  mode: 'trash' | 'delete',
): Promise<{ ok: boolean; error?: string; trash?: string; entry?: string; deleted?: boolean }> {
  const res = await fetch(`/api/host/plugins/${encodeURIComponent(id)}/remove`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode }),
  })
  try {
    return (await res.json()) as { ok: boolean; error?: string; trash?: string }
  } catch {
    return { ok: false, error: `HTTP ${res.status}` }
  }
}

export async function restoreTrash(entry: string): Promise<{ ok: boolean; error?: string }> {
  return request<{ ok: boolean; error?: string }>(
    `/plugins/trash/${encodeURIComponent(entry)}/restore`,
    { method: 'POST', body: '{}' },
  ).then((res) => res ?? { ok: false, error: 'Host API 不可用' })
}

export async function purgeTrash(entry: string): Promise<{ ok: boolean; error?: string }> {
  return request<{ ok: boolean; error?: string }>(
    `/plugins/trash/${encodeURIComponent(entry)}/purge`,
    { method: 'POST', body: '{}' },
  ).then((res) => res ?? { ok: false, error: 'Host API 不可用' })
}

/* ───────────────────────── 打开本机资源 ───────────────────────── */

export async function openFolder(target: string): Promise<{ ok: boolean } | null> {
  return request<{ ok: boolean }>('/open-folder', {
    method: 'POST',
    body: JSON.stringify({ target }),
  })
}

export function openInIde(target: string): Promise<{ ok: boolean; opened?: string; ide?: string; reason?: string } | null> {
  return request('/open-ide', { method: 'POST', body: JSON.stringify({ target }) })
}

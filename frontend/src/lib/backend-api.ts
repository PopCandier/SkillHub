/**
 * Python Controller 客户端（/api/backend）。
 *
 * 与 host-api 不同：这里的失败会抛错 —— 启停/刷新需要让用户看到原因。
 * 开发期由 Vite 代理到 http://127.0.0.1:8300。
 */
const BASE = '/api/backend'

export interface SkillMeta {
  id: string
  name: string
  description: string
  category: string
  version: string
  enabled: boolean
  parameters: {
    name: string
    type: string
    required: boolean
    default: unknown
    description: string
  }[]
  returns: { name: string; type: string; description: string }[]
  execution: { mode: string; timeout_seconds: number; max_concurrency: number; queue_enabled: boolean }
  examples: { title: string; params: Record<string, unknown> }[]
}

export interface LiveAdapter {
  id: string
  name: string
  version: string
  description: string
  runtime: string
  lifecycle: string
  environmentId: string
  status: 'stopped' | 'starting' | 'ready' | 'stopping' | 'error' | 'degraded'
  pid: number | null
  port: number | null
  python: string
  pythonSource: string
  skills: SkillMeta[]
  syncedAt: string
  limits: Record<string, number>
  pluginPath: string
  startedAt: string | null
  lastError: string
  uptimeSeconds: number | null
  bound?: boolean
  profile?: Record<string, unknown>
  pythonHint?: string
  baseUrl?: string
  prefix?: string
  sdkVersion?: string
  integration?: string
}

export interface SkillDiff {
  added: string[]
  removed: string[]
  changed: string[]
}

export interface RefreshResult {
  ok: boolean
  adapter: LiveAdapter
  skills: SkillMeta[]
  diff: SkillDiff
  restarted: boolean
  syncedAt: string
}

export interface TaskRecord {
  id: string
  adapterId: string
  skillId: string
  status: 'success' | 'failed'
  params: Record<string, unknown>
  durationMs: number | null
  createdAt: string
  finishedAt?: string
  elapsedMs: number
  error: string | null
  data?: unknown
  source?: string
}

async function request<T>(
  path: string,
  init?: RequestInit,
  timeoutMs = 20000,
): Promise<T> {
  // 后端没起时避免请求无限挂起（Vite 代理可能等待很久）
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), timeoutMs)
  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, {
      headers: { 'Content-Type': 'application/json' },
      signal: ctrl.signal,
      ...init,
    })
  } finally {
    clearTimeout(timer)
  }
  const text = await res.text()
  let data: any = {}
  try {
    data = text ? JSON.parse(text) : {}
  } catch {
    throw new Error(`HTTP ${res.status}: ${text.slice(0, 120)}`)
  }
  if (!res.ok) throw new Error(data?.error || `HTTP ${res.status}`)
  return data as T
}

export const backendHealth = () => request<{ ok: boolean; root: string; sampleImage?: string }>('/health')

export interface SystemInfo {
  ok: boolean
  os: {
    system: string
    release: string
    version?: string
    machine: string
    hostname: string
    processor?: string
    python: string
    cpuCount: number
  }
  cpu: { usagePct: number | null; loadAvg: number[] | null }
  memory: {
    totalBytes: number
    usedBytes: number | null
    availableBytes?: number | null
    usagePct: number | null
  } | null
  disk: { path: string; totalBytes: number; usedBytes: number; freeBytes?: number; usagePct: number }
  gpu: { name: string; usagePct: number; memUsedMb: number; memTotalMb: number } | null
  controller: { pid: number; uptimeSeconds: number; version: string; startedAt?: string }
  tasks: { running: number; total: number; failed: number; success: number }
}

/** 本机信息 + 资源占用 + 任务概览 */
export const systemInfo = () => request<SystemInfo>('/system')

/** 正在执行的任务 */
export const runningTasks = () =>
  request<{ ok: boolean; count: number; tasks: Record<string, unknown>[] }>('/tasks/running')

export const listAdapters = () =>
  request<{ ok: boolean; adapters: LiveAdapter[] }>('/adapters')

export const getAdapter = (id: string) =>
  request<{ ok: boolean; adapter: LiveAdapter }>(`/adapters/${encodeURIComponent(id)}`)

export const startAdapter = (id: string) =>
  request<{ ok: boolean; adapter: LiveAdapter }>(`/adapters/${encodeURIComponent(id)}/start`, {
    method: 'POST',
    body: '{}',
  })

export const stopAdapter = (id: string) =>
  request<{ ok: boolean; adapter: LiveAdapter }>(`/adapters/${encodeURIComponent(id)}/stop`, {
    method: 'POST',
    body: '{}',
  })

export const adapterHealth = (id: string) =>
  request<{ ok: boolean; online: boolean; adapter: LiveAdapter; health: Record<string, unknown> }>(
    `/adapters/${encodeURIComponent(id)}/health`,
  )

export const refreshAdapter = (id: string) =>
  request<RefreshResult>(`/adapters/${encodeURIComponent(id)}/refresh`, {
    method: 'POST',
    body: '{}',
  })

export const adapterSkills = (id: string) =>
  request<{ ok: boolean; skills: SkillMeta[] }>(`/adapters/${encodeURIComponent(id)}/skills`)

export const adapterSkillMd = (id: string) =>
  request<{ ok: boolean; markdown: string; count: number }>(
    `/adapters/${encodeURIComponent(id)}/skill-md`,
  )

export const adapterLogs = (id: string) =>
  request<{ ok: boolean; logs: { time: string; channel: string; message: string }[] }>(
    `/adapters/${encodeURIComponent(id)}/logs`,
  )

export const invokeSkill = (skillId: string, adapterId: string, params: Record<string, unknown>) =>
  request<{ ok: boolean; envelope: any; task: TaskRecord }>(
    `/skills/${encodeURIComponent(skillId)}/invoke`,
    { method: 'POST', body: JSON.stringify({ adapter_id: adapterId, params }) },
  )

export const listTasks = (limit = 100) =>
  request<{ ok: boolean; tasks: TaskRecord[] }>(`/tasks?limit=${limit}`)

/** 组合 Skill：按 steps 顺序执行（skillMap 用于把画布里的 skill.id 映射成 skill.key） */
export const invokeComposite = (
  skillId: string,
  params: Record<string, unknown>,
  skillMap: Record<string, string>,
) =>
  request<{ ok: boolean; envelope: any; task: TaskRecord }>(
    `/skills/${encodeURIComponent(skillId)}/composite`,
    { method: 'POST', body: JSON.stringify({ params, skillMap }) },
  )

/** 后端没起时返回 false，不抛异常（带短超时，避免代理挂起） */
export async function backendAvailable(): Promise<boolean> {
  try {
    const ctrl = new AbortController()
    // 首次请求经过 Vite 代理可能较慢，放宽到 4s；失败后心跳会 1s 重试
    const timer = setTimeout(() => ctrl.abort(), 4000)
    const res = await fetch(`${BASE}/health`, { signal: ctrl.signal })
    clearTimeout(timer)
    return !!res?.ok
  } catch {
    return false
  }
}
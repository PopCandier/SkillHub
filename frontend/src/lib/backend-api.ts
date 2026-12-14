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

export interface TaskLogRow {
  time: string
  level: 'INFO' | 'WARN' | 'ERROR'
  source?: string
  message: string
}

export interface TaskStepTrace {
  id: string
  skillId: string
  taskId: string
  status: 'pending' | 'running' | 'success' | 'failed' | 'cancelled'
  startedAt?: string
  finishedAt?: string | null
  durationMs?: number | null
  error?: string | null
}

export interface TaskRecord {
  id: string
  adapterId: string
  skillId: string
  /** pending 排队中 / running 执行中 / success / failed / cancelled */
  status: 'pending' | 'running' | 'success' | 'failed' | 'cancelled'
  params: Record<string, unknown>
  durationMs: number | null
  createdAt: string
  finishedAt?: string
  elapsedMs: number
  error: string | null
  data?: unknown
  source?: string
  /** 本次调用在队列中等待的毫秒数 */
  queueMs?: number
  /** 是否异步任务 */
  async?: boolean
  /** Controller 重启导致的中断 */
  interrupted?: boolean
  /** 调用窗口内抓到的进程输出（Web direct 接入时为业务错误行） */
  logs?: TaskLogRow[]
  /** composite = 组合任务，steps 为各步骤轨迹（子任务按 taskId 关联） */
  type?: string
  steps?: TaskStepTrace[]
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
  platform?: {
    host: string
    port: number
    logLevel: string
    requestTimeoutSeconds: number
    idleTimeoutSeconds: number
    attachmentMaxMb: number
    previewMaxMb: number
    taskRetentionDays: number
    workspaceQuotaMb: number
    requireAgentToken: boolean
  }
}

/** 本机信息 + 资源占用 + 任务概览 */
export const systemInfo = () => request<SystemInfo>('/system')

/** 保存 config/platform.json（只接受已知字段） */
export const savePlatformConfig = (patch: Record<string, unknown>) =>
  request<{ ok: boolean; platform: NonNullable<SystemInfo['platform']> }>('/platform', {
    method: 'POST',
    body: JSON.stringify(patch),
  })

export interface DeviceInfo {
  ok: boolean
  deviceId: string
  licensed: boolean
  createdAt?: string
  tokenMasked: string
  requireAgentToken: boolean
}

export interface DeviceTokenResult {
  ok: boolean
  deviceId: string
  token: string
  tokenMasked: string
  rotatedAt: string
}

/** 设备身份与授权状态 */
export const deviceInfo = () => request<DeviceInfo>('/device')

/** 完整 Agent 令牌（用于复制） */
export const deviceToken = () => request<{ ok: boolean; token: string }>('/device/token')

/** 轮换主密钥：旧令牌立即失效 */
export const rotateDeviceToken = () =>
  request<DeviceTokenResult>('/device/rotate', { method: 'POST', body: '{}' })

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

export const invokeSkill = (skillId: string, adapterId: string, params: Record<string, unknown>) =>
  request<{
    ok: boolean
    async?: boolean
    task_id?: string
    envelope?: any
    task: TaskRecord
  }>(`/skills/${encodeURIComponent(skillId)}/invoke`, {
    method: 'POST',
    body: JSON.stringify({ adapter_id: adapterId, params }),
  })

export interface WorkspaceItem {
  name: string
  path: string
  dir: boolean
  size: number
  mtime: string
}

export interface WorkspaceListing {
  ok: boolean
  root: string
  path: string
  parent: string
  items: WorkspaceItem[]
  usageBytes: number
  quotaMb: number
  defaultQuotaMb: number
  previewMaxMb: number
}

/** 工作区归属：Adapter 走 plugin/<id>/workspace，组合走 plugin/composite/<id>/workspace */
export type WorkspaceTarget = 'adapter' | 'composite'

function workspacePath(kind: WorkspaceTarget, id: string): string {
  return `${kind === 'composite' ? 'composites' : 'adapters'}/${encodeURIComponent(id)}`
}

/** 列出某个工作区目录（进入页面时后端会强制重新统计大小） */
export const workspaceList = (id: string, path = '', kind: WorkspaceTarget = 'adapter') =>
  request<WorkspaceListing>(
    `/${workspacePath(kind, id)}/workspace?path=${encodeURIComponent(path)}`,
  )

/** 删除工作区内的文件或目录 */
export const workspaceDelete = (id: string, paths: string[], kind: WorkspaceTarget = 'adapter') =>
  request<{ ok: boolean; removed: string[]; errors: string[]; usageBytes: number }>(
    `/${workspacePath(kind, id)}/workspace-delete`,
    { method: 'POST', body: JSON.stringify({ paths }) },
  )

/** 文件原始地址（预览 / 下载） */
export const workspaceFileUrl = (id: string, path: string, kind: WorkspaceTarget = 'adapter') =>
  `/api/backend/${workspacePath(kind, id)}/workspace-file?path=${encodeURIComponent(path)}`

/** 组合 Skill 被删除时清空它的工作区 */
export const compositeWorkspacePurge = (id: string) =>
  request<{ ok: boolean; removedFiles: number; root: string }>(
    `/${workspacePath('composite', id)}/workspace-purge`,
    { method: 'POST', body: '{}' },
  )

export interface UploadResult {
  ok: boolean
  name: string
  /** 工作区相对路径，界面显示用 */
  path: string
  /** 绝对路径，直接作为 Skill 参数使用 */
  absPath: string
  size: number
  usageBytes: number
}

/** 把浏览器选中的文件写进工作区，返回工作区相对路径（重名会自动加序号） */
export const workspaceUpload = (
  id: string,
  filename: string,
  dataBase64: string,
  path = '',
  kind: WorkspaceTarget = 'adapter',
) =>
  request<UploadResult>(`/${workspacePath(kind, id)}/upload`, {
    method: 'POST',
    body: JSON.stringify({ filename, data_base64: dataBase64, path }),
  })

/** 某一天的任务记录（后端按天一个文件，day 为空取今天） */
export const listTasks = (day = '') =>
  request<{ ok: boolean; day: string; count: number; tasks: TaskRecord[] }>(
    `/tasks?day=${encodeURIComponent(day)}`,
  )

/** 单个任务：组合步骤可能跨天，按 id 兜底查找 */
export const taskById = (id: string) =>
  request<{ ok: boolean; task: TaskRecord }>(`/tasks/${encodeURIComponent(id)}`)

/** 取消任务：force=true 会终止该 Adapter 进程（连同其上所有请求） */
export const cancelTask = (id: string, force = false) =>
  request<{ ok: boolean; mode?: string; error?: string }>(
    `/tasks/${encodeURIComponent(id)}/cancel`,
    { method: 'POST', body: JSON.stringify({ force }) },
  )

/** 用原参数重跑一次，返回新任务 */
export const retryTask = (id: string) =>
  request<{ ok: boolean; task?: TaskRecord; error?: string }>(
    `/tasks/${encodeURIComponent(id)}/retry`,
    { method: 'POST', body: '{}' },
  )

/** 上次进程中断的任务 id 列表（启动时标记为失败） */
export const interruptedTasks = () =>
  request<{ ok: boolean; tasks: string[] }>('/tasks-interrupted')

/** 组合 Skill：按 steps 顺序执行（skillMap 用于把画布里的 skill.id 映射成 skill.key） */
export const invokeComposite = (
  skillId: string,
  params: Record<string, unknown>,
  skillMap: Record<string, string>,
  wait = true,
) =>
  request<{
    ok: boolean
    async?: boolean
    task_id?: string
    task: TaskRecord
    envelope?: any
  }>(`/skills/${encodeURIComponent(skillId)}/composite`, {
    method: 'POST',
    body: JSON.stringify({ params, skillMap, wait }),
  })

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
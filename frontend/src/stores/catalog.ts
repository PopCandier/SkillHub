import { defineStore } from 'pinia'
import type {
  Adapter,
  AdapterStatus,
  Environment,
  Runtime,
  RuntimeType,
  Skill,
  Task,
  TaskLogEntry,
  TaskStatus,
  TaskStepTrace,
  TaskTimelineEntry,
} from '@/types'
import {
  deleteConfig,
  detectEnvironment as detectHostEnvironment,
  listConfig,
  listPlugins,
  listTrash,
  purgeTrash as hostPurgeTrash,
  readConfig,
  removePlugin,
  restoreTrash as hostRestoreTrash,
  writeConfig,
  type TrashEntry,
} from '@/lib/host-api'
import {
  adapterHealth,
  backendAvailable,
  listAdapters as listLiveAdapters,
  listTasks as listBackendTasks,
  refreshAdapter as refreshLiveAdapter,
  startAdapter as startLiveAdapter,
  stopAdapter as stopLiveAdapter,
  type LiveAdapter,
  type TaskRecord,
} from '@/lib/backend-api'
import { uid } from '@/lib/utils'

const nowIso = () => new Date().toISOString()

interface AdapterRecord {
  id: string
  name?: string
  description?: string
  projectPath?: string
  environmentId?: string
  runtimeType?: string
  version?: string
  skills?: unknown[]
  syncedAt?: string
  createdAt?: string
  updatedAt?: string
  [key: string]: unknown
}

interface CatalogState {
  adapters: Adapter[]
  skills: Skill[]
  environments: Environment[]
  runtimes: Runtime[]
  tasks: Task[]
  transitioning: string[]
  loaded: boolean
  loading: boolean
  hostOnline: boolean
  backendOnline: boolean
  /** 是否至少完成过一次健康检查（避免首屏误报“未启动”） */
  backendChecked: boolean
  lastError: string
  /** pluginId → config/adapters 文件名（删除/更新时用） */
  adapterRecordIds: Record<string, string>
}

function mapStatus(status: string | undefined): AdapterStatus {
  if (status === 'ready' || status === 'starting' || status === 'stopping' || status === 'error') {
    return status
  }
  if (status === 'degraded') return 'degraded'
  return 'stopped'
}

function basename(value: string | undefined): string {
  if (!value) return ''
  return value.replace(/\\/g, '/').split('/').filter(Boolean).pop() ?? ''
}

function findRecord(records: AdapterRecord[], pluginId: string): AdapterRecord | undefined {
  return (
    records.find((r) => r.id === pluginId) ??
    records.find((r) => r.name === pluginId) ??
    records.find((r) => basename(r.projectPath) === pluginId)
  )
}

/** 单点 Skill 元数据（来自 adapter 代码）→ 前端 Skill 实体 */
function metaToSkill(adapter: Adapter, meta: Record<string, any>): Skill {
  // adapter 未运行时，skill 即使元数据 enabled=true 也视为不可用
  const adapterReady = adapter.status === 'ready'
  return {
    id: `${adapter.id}__${meta.id}`,
    key: String(meta.id),
    name: String(meta.name || meta.id),
    description: String(meta.description || ''),
    type: 'single',
    adapterId: adapter.id,
    category: String(meta.category || ''),
    version: String(meta.version || '1.0.0'),
    enabled: meta.enabled !== false && adapterReady,
    parameters: (meta.parameters || []).map((p: any, i: number) => ({
      id: `${meta.id}_p${i}`,
      name: String(p.name),
      type: p.type,
      required: !!p.required,
      defaultValue: p.default ?? null,
      description: String(p.description || ''),
    })),
    outputs: (meta.returns || []).map((r: any, i: number) => ({
      id: `${meta.id}_o${i}`,
      name: String(r.name),
      type: r.type,
      description: String(r.description || ''),
      example: '',
    })),
    execution: {
      mode: (meta.execution?.mode as 'sync' | 'async') || 'sync',
      timeoutSeconds: Number(meta.execution?.timeout_seconds ?? 120),
      maxConcurrency: Number(meta.execution?.max_concurrency ?? 1),
      queueEnabled: meta.execution?.queue_enabled !== false,
    },
    examples: (meta.examples || []) as Skill['examples'],
    // 该 skill 已实现的生命周期回调（由 adapter 运行时上报）
    lifecycle: Array.isArray(meta.callbacks) ? meta.callbacks : [],
    createdAt: adapter.createdAt,
    updatedAt: adapter.updatedAt,
  }
}

function recordToTask(record: TaskRecord): Task {
  const isComposite = record.type === 'composite' || (record.steps?.length ?? 0) > 0
  const success = record.status === 'success'
  const status: TaskStatus =
    record.status === 'pending'
      ? 'pending'
      : record.status === 'running'
        ? 'running'
        : record.status === 'cancelled'
          ? 'cancelled'
          : success
            ? 'success'
            : 'failed'
  const startedAt = record.createdAt
  const finishedAt = record.finishedAt ?? record.createdAt
  const duration = record.durationMs ?? record.elapsedMs ?? 0

  const steps: TaskStepTrace[] | undefined = isComposite
    ? (record.steps ?? []).map((step) => ({
        id: step.id,
        skillId: step.skillId,
        taskId: step.taskId,
        status:
          step.status === 'pending'
            ? 'pending'
            : step.status === 'running'
              ? 'running'
              : step.status === 'cancelled'
                ? 'cancelled'
                : step.status === 'success'
                  ? 'success'
                  : 'failed',
        startedAt: step.startedAt,
        finishedAt: step.finishedAt ?? null,
        durationMs: step.durationMs ?? null,
        error: step.error ?? null,
      }))
    : undefined

  // 后端记录了调用窗口内的真实进程输出；没有时（Web direct / 老数据）回落到两行摘要
  const logs: TaskLogEntry[] = isComposite
    ? [
        {
          time: startedAt,
          level: 'INFO',
          message: `组合任务：${steps?.length ?? 0} 个步骤，共耗时 ${duration} ms`,
        },
        ...(record.error
          ? [{ time: finishedAt, level: 'ERROR' as const, message: record.error }]
          : []),
      ]
    : record.logs && record.logs.length
      ? record.logs.map((row) => ({
          time: row.time,
          level: row.level,
          message: row.message,
        }))
      : [
          {
            time: startedAt,
            level: 'INFO',
            message: `调用 ${record.adapterId || '平台'} / ${record.skillId}`,
          },
          ...(success
            ? [{ time: finishedAt, level: 'INFO' as const, message: `执行成功，耗时 ${duration} ms` }]
            : record.error
              ? [{ time: finishedAt, level: 'ERROR' as const, message: record.error }]
              : []),
        ]

  // 组合任务的时间线来自真实步骤，不再是前端拼的两条
  const timeline: TaskTimelineEntry[] = steps?.length
    ? [
        { time: startedAt, title: '组合开始', status: 'running' },
        ...steps.map((step, i) => ({
          time: step.finishedAt ?? step.startedAt ?? finishedAt,
          title: `第 ${i + 1} 步 · ${step.skillId}${step.error ? `：${step.error}` : ''}`,
          status: step.status,
        })),
        {
          time: finishedAt,
          title: success ? '组合完成' : '组合失败',
          status: success ? 'success' : 'failed',
        },
      ]
    : [
        { time: startedAt, title: '任务开始', status: 'running' },
        {
          time: finishedAt,
          title: success ? '执行完成' : '执行失败',
          status: success ? 'success' : 'failed',
        },
      ]

  const data = record.data
  const responsePayload =
    data && typeof data === 'object' && !Array.isArray(data)
      ? (data as Record<string, unknown>)
      : data !== undefined && data !== null
        ? { data }
        : undefined

  return {
    id: record.id,
    name: isComposite ? `组合 ${record.skillId}` : `调用 ${record.skillId}`,
    type: isComposite ? 'composite' : 'skill_call',
    adapterId: record.adapterId,
    skillId: record.skillId,
    status,
    startedAt,
    finishedAt,
    durationMs: duration,
    requestPayload: record.params,
    responsePayload,
    error: record.error ?? undefined,
    logs,
    timeline,
    steps,
    async: record.async ?? false,
    queueMs: record.queueMs ?? null,
    interrupted: record.interrupted ?? false,
  }
}

function mapTaskRecords(records: TaskRecord[], skills: Skill[]): Task[] {
  return records.map((record) => {
    const task = recordToTask(record)
    const skill = skills.find((s) => s.key === record.skillId || s.id === record.skillId)
    // 组合任务的名称已带"组合"前缀，不再被 Skill 名覆盖
    if (skill && task.type !== 'composite') task.name = skill.name
    return task
  })
}

/* ───────────────────── 心跳 ───────────────────── */

/** 后端存活轮询间隔（毫秒） */
const HEARTBEAT_MS = 3000

let heartbeatTimer: ReturnType<typeof setInterval> | null = null

export const useCatalogStore = defineStore('catalog', {
  state: (): CatalogState => ({
    adapters: [],
    skills: [],
    environments: [],
    runtimes: [],
    tasks: [],
    transitioning: [],
    loaded: false,
    loading: false,
    hostOnline: false,
    backendOnline: false,
    backendChecked: false,
    lastError: '',
    adapterRecordIds: {},
  }),

  getters: {
    adapterById: (s) => (id: string) => s.adapters.find((a) => a.id === id),
    skillById: (s) => (id: string) => s.skills.find((k) => k.id === id || k.key === id),
    environmentById: (s) => (id: string) => s.environments.find((e) => e.id === id),
    runtimeById: (s) => (id: string) => s.runtimes.find((r) => r.id === id),
    taskById: (s) => (id: string) => s.tasks.find((t) => t.id === id),

    skillsOfAdapter: (s) => (adapterId: string) =>
      s.skills.filter((k) => k.type === 'single' && k.adapterId === adapterId),
    enabledSkillCountOfAdapter: (s) => (adapterId: string) =>
      s.skills.filter(
        (k) => k.type === 'single' && k.adapterId === adapterId && k.enabled,
      ).length,
    adaptersOfEnvironment: (s) => (envId: string) =>
      s.adapters.filter((a) => a.environmentId === envId),
    adaptersOfRuntime: (s) => (runtimeId: string) =>
      s.adapters.filter((a) => a.runtimeId === runtimeId),
    environmentUsageCount: (s) => (envId: string) =>
      s.adapters.filter((a) => a.environmentId === envId).length,
    runtimeUsageCount: (s) => (runtimeId: string) =>
      s.adapters.filter((a) => a.runtimeId === runtimeId).length,
    tasksOfSkill: (s) => (skillId: string) =>
      s.tasks.filter((t) => t.skillId === skillId),

    adapterStats: (s) => ({
      total: s.adapters.length,
      running: s.adapters.filter((a) => a.status === 'ready').length,
      stopped: s.adapters.filter((a) => a.status === 'stopped').length,
      error: s.adapters.filter((a) => a.status === 'error' || a.status === 'degraded').length,
    }),
    skillStats: (s) => ({
      total: s.skills.length,
      enabled: s.skills.filter((k) => k.enabled).length,
      disabled: s.skills.filter((k) => !k.enabled).length,
      adapterCount: new Set(s.skills.map((k) => k.adapterId).filter(Boolean)).size,
    }),
    environmentStats: (s) => ({
      total: s.environments.length,
      ok: s.environments.filter((e) => e.status === 'ok').length,
      abnormal: s.environments.filter((e) => e.status !== 'ok').length,
      inUse: new Set(s.adapters.map((a) => a.environmentId).filter(Boolean)).size,
    }),
    runtimeStats: (s) => ({
      total: s.runtimes.length,
      available: s.runtimes.filter((r) => r.status === 'available').length,
      abnormal: s.runtimes.filter((r) => r.status === 'unavailable').length,
      inUse: new Set(s.adapters.map((a) => a.runtimeId)).size,
    }),
    taskStats: (s) => ({
      total: s.tasks.length,
      running: s.tasks.filter((t) => t.status === 'running' || t.status === 'pending').length,
      failed: s.tasks.filter((t) => t.status === 'failed').length,
    }),
    recentTasks: (s) =>
      [...s.tasks]
        .sort((a, b) => new Date(b.startedAt).getTime() - new Date(a.startedAt).getTime())
        .slice(0, 6),
    isTransitioning: (s) => (adapterId: string) => s.transitioning.includes(adapterId),
    skillMdReadiness: (s) => {
      const enabled = s.skills.filter((k) => k.enabled)
      return { generated: enabled.length, total: s.skills.length }
    },
  },

  actions: {
    /* ───────────────────── 全量加载（真实数据） ───────────────────── */

    /** 读取某一天的任务记录（后端按天一个文件；day 为空取今天） */
    async loadTasks(day = '') {
      if (!(await backendAvailable())) return
      try {
        const res = await listBackendTasks(day)
        this.tasks = mapTaskRecords(res.tasks, this.skills)
      } catch {
        /* 保留现有数据 */
      }
    },

    async loadAll(options: { silent?: boolean } = {}) {
      if (!options.silent) this.loading = true
      try {
        // 全部并行：健康检查、配置、插件、实时 adapter
        // Host API 没就绪时只影响对应数据，不影响 backendOnline
        const [backendUp, envs, records, plugins, composites, liveRes] = await Promise.all([
          backendAvailable(),
          listConfig<Environment>('environments').catch(() => null),
          listConfig<AdapterRecord>('adapters').catch(() => null),
          listPlugins().catch(() => null),
          listConfig<Skill>('skills').catch(() => null),
          listLiveAdapters().catch(() => null),
        ])

        this.hostOnline = envs !== null || records !== null || plugins !== null
        this.backendOnline = backendUp
        this.backendChecked = true

        const live: LiveAdapter[] = liveRes?.adapters ?? []
        const liveById = new Map(live.map((a) => [a.id, a]))
        const recordList = records ?? []
        const pluginList = plugins ?? []

        const adapterRecordIds: Record<string, string> = {}
        // plugin 目录 ∪ config 记录：Web 接入没有 plugin 目录，只有配置记录
        const adapterIds: string[] = [
          ...pluginList.map((plugin) => plugin.id),
          ...recordList
            .map((record) => String(record.id ?? ''))
            .filter((id) => id && !pluginList.some((plugin) => plugin.id === id)),
        ]
        const adapters: Adapter[] = adapterIds.map((adapterId) => {
          const plugin = pluginList.find((item) => item.id === adapterId) ?? { id: adapterId, updatedAt: '' }
          const record = findRecord(recordList, adapterId)
          if (record) adapterRecordIds[adapterId] = record.id
          const info = liveById.get(adapterId)
          const runtimeType = String(record?.runtimeType ?? info?.runtime ?? 'embedded')
          const isWeb = runtimeType === 'web_service' || runtimeType === 'external_api'
          const overrides =
            (record?.skillOverrides as Record<string, { enabled?: boolean }> | undefined) ?? {}
          // 平台记录（刷新时写入的快照）优先；它才是 UI 的稳定来源，
          // 避免 Controller 内存里的旧快照把开关状态带偏。
          const recordSkills = (record?.skills as any[]) ?? []
          const rawSkills = (recordSkills.length ? recordSkills : (info?.skills ?? [])) as any[]
          const skills = rawSkills.map((item) => {
            const ov = overrides?.[String(item?.id)]
            return ov && typeof ov.enabled === 'boolean' ? { ...item, enabled: ov.enabled } : item
          })
          const hasSkills = (recordSkills.length || (info?.skills ?? []).length) > 0
          const synced = Boolean(record?.syncedAt || info?.syncedAt)
          return {
            id: adapterId,
            name: String(record?.name ?? adapterId),
            description: String(record?.description ?? ''),
            projectPath: String(record?.projectPath ?? `plugin/${adapterId}`),
            runtimeId: `rt_${adapterId}`,
            environmentId: String(record?.environmentId ?? info?.environmentId ?? ''),
            status: mapStatus(info?.status),
            version: String(record?.version ?? info?.version ?? '1.0.0'),
            port: info?.port ?? undefined,
            pingMs: info?.status === 'ready' ? 1 : undefined,
            lastStartedAt: info?.startedAt ?? undefined,
            lastHealthCheckAt: info?.syncedAt || undefined,
            createdAt: String(record?.createdAt ?? plugin.updatedAt ?? nowIso()),
            updatedAt: String(record?.updatedAt ?? plugin.updatedAt ?? nowIso()),
            runtimeType,
            // 已创建但还没拉通过：没有 skill 也没同步过
            pending: !hasSkills && !synced,
            // Web 接入 / 本地脚本不需要 Environment 绑定
            bound:
              isWeb ||
              runtimeType === 'local_script' ||
              Boolean(record?.environmentId ?? info?.environmentId),
            profile: (info?.profile as Record<string, unknown>) ?? {},
            pythonHint: String(info?.pythonHint ?? ''),
            startupSkills: (record?.startupSkills as string[]) ?? undefined,
            skillOverrides: overrides,
            baseUrl: String(record?.baseUrl ?? info?.baseUrl ?? ''),
            prefix: String(record?.prefix ?? info?.prefix ?? ''),
            apiKey: String(record?.apiKey ?? ''),
            sdkVersion: String(record?.sdkVersion ?? info?.sdkVersion ?? ''),
            integration: String(record?.integration ?? info?.integration ?? '') as
              | 'direct'
              | 'adapter'
              | '',
            ...({ skills } as Record<string, unknown>),
          } as Adapter
        })

        const runtimes: Runtime[] = adapters.map((adapter) => {
          const record = findRecord(recordList, adapter.id)
          const type = (record?.runtimeType ??
            liveById.get(adapter.id)?.runtime ??
            'embedded') as RuntimeType
          return {
            id: adapter.runtimeId,
            name: `${adapter.name} · ${type}`,
            type,
            status: 'available',
            description: '由 Adapter 创建时确定',
            config: { environmentId: adapter.environmentId, lifecycle: 'managed' },
            lastCheckedAt: adapter.updatedAt,
            createdAt: adapter.createdAt,
            updatedAt: adapter.updatedAt,
          }
        })

        const skills: Skill[] = [
          ...adapters.flatMap((adapter) =>
            (((adapter as unknown as { skills?: any[] }).skills ?? []) as any[]).map((meta) =>
              metaToSkill(adapter, meta),
            ),
          ),
          ...(composites ?? []).filter((s) => s.type === 'composite'),
        ]

        this.environments = (envs ?? []).map((e) => ({ ...e }))
        this.adapters = adapters
        this.runtimes = runtimes
        this.skills = skills
        this.adapterRecordIds = adapterRecordIds

        this.tasks = backendUp ? mapTaskRecords((await listBackendTasks()).tasks, skills) : []

        this.loaded = true
        this.lastError = ''
      } catch (err) {
        this.lastError = err instanceof Error ? err.message : String(err)
      } finally {
        this.loading = false
      }
    },

    /* ───────────────────── 心跳 / 存活检测 ───────────────────── */

    /** 清除 adapter 就绪后不应存在的 stale skillOverrides（写回 config） */
    async clearStaleOverrides() {
      for (const adapter of this.adapters) {
        if (adapter.status !== 'ready') continue
        const startup = adapter.startupSkills?.length
          ? new Set(adapter.startupSkills)
          : null
        const overrides = (adapter as any).skillOverrides as
          | Record<string, { enabled?: boolean }>
          | undefined
        if (!overrides || !Object.keys(overrides).length) continue

        let changed = false
        const next: Record<string, { enabled?: boolean }> = {}
        for (const [key, ov] of Object.entries(overrides)) {
          // adapter 就绪 + skill 在 startupSkills（默认全部）→ 不应有 {enabled: false}
          if (ov?.enabled === false && (!startup || startup.has(key))) {
            changed = true
            continue // 跳过 = 删除该 override
          }
          next[key] = ov
        }
        if (!changed) continue

        // 写回 config
        const recordId = this.adapterRecordIds[adapter.id] ?? adapter.id
        const existing = await readConfig<AdapterRecord>('adapters', recordId)
        if (!existing) continue
        await writeConfig('adapters', recordId, {
          ...existing,
          id: existing.id ?? adapter.id,
          skillOverrides: next,
          updatedAt: nowIso(),
        })
        await this.loadAll({ silent: true })
      }
    },

    /**
     * 轮询 Controller 的健康检查：
     * - 后端离线时 1.5s 快速重试（代理失败不再挂起），在线后 3s 常规轮询；
     * - 后端上线时全量加载，adapter 状态变化时静默重载。
     */
    startHeartbeat() {
      this.stopHeartbeat()
      let lastStatuses = ''
      let firstTick = true
      let stopped = false

      const tick = async () => {
        if (stopped) return
        if (typeof document !== 'undefined' && document.visibilityState === 'hidden') {
          heartbeatTimer = setTimeout(() => void tick(), HEARTBEAT_MS)
          return
        }
        const alive = await backendAvailable()
        const wasOnline = this.backendOnline
        this.backendOnline = alive
        this.backendChecked = true

        // 后端离线：1.5s 后重试（快速感知上线）
        if (!alive) {
          heartbeatTimer = setTimeout(() => void tick(), 1500)
          return
        }

        if (firstTick || !wasOnline) {
          // 首次 tick 或后端刚上线：全量加载
          firstTick = false
          // 避免与 App.vue 的首次 loadAll 并发重复请求
          if (!this.loading) await this.loadAll({ silent: true })
          lastStatuses = this.adapters
            .map((a) => `${a.id}:${a.status}`)
            .sort()
            .join(',')
          await this.clearStaleOverrides()
        } else {
          // 已在线：只比较 adapter 状态，有变化才静默重载
          try {
            const live = (await listLiveAdapters()).adapters
            const statuses = live
              .map((a) => `${a.id}:${a.status}`)
              .sort()
              .join(',')
            if (statuses !== lastStatuses) {
              lastStatuses = statuses
              await this.loadAll({ silent: true })
              await this.clearStaleOverrides()
            }
          } catch {
            /* 单次失败忽略，下一轮再试 */
          }
        }
        heartbeatTimer = setTimeout(() => void tick(), HEARTBEAT_MS)
      }
      void tick()
    },

    stopHeartbeat() {
      if (heartbeatTimer) clearTimeout(heartbeatTimer)
      heartbeatTimer = null
    },

    /* ───────────────────── Adapter ───────────────────── */

    async startAdapter(id: string) {
      if (this.transitioning.includes(id)) return false
      if (!this.backendOnline) {
        this.lastError = 'Controller 未启动，无法启动 Adapter'
        return false
      }
      this.transitioning.push(id)
      try {
        const res = await startLiveAdapter(id)
        this.patchAdapter(id, res.adapter)
        this.backendOnline = true
        // 启动 Adapter → 只启用 startupSkills 勾选的 skill（默认全部）
        await this.setStartupSkillsEnabled(id, true)
        return true
      } catch (err) {
        this.lastError = err instanceof Error ? err.message : String(err)
        return false
      } finally {
        this.transitioning = this.transitioning.filter((x) => x !== id)
        await this.loadAll()
      }
    },

    /** 设置 adapter 启动时哪些 skill 启用（startupSkills：skill key 数组） */
    async setStartupSkills(adapterId: string, skillKeys: string[]) {
      let recordId = this.adapterRecordIds[adapterId] ?? adapterId
      let existing = await readConfig<AdapterRecord>('adapters', recordId)
      if (!existing) {
        const all = (await listConfig<AdapterRecord>('adapters')) ?? []
        const found =
          all.find((r) => r.id === adapterId) ??
          all.find((r) => r.name === adapterId)
        if (!found) return false
        recordId = String(found.id ?? adapterId)
        existing = found
      }
      const ok = await writeConfig('adapters', recordId, {
        ...existing,
        id: existing?.id ?? adapterId,
        startupSkills: skillKeys,
        updatedAt: nowIso(),
      })
      if (ok) await this.loadAll()
      return ok
    },

    async stopAdapter(id: string) {
      if (this.transitioning.includes(id)) return false
      this.transitioning.push(id)
      try {
        const res = await stopLiveAdapter(id)
        this.patchAdapter(id, res.adapter)
        // 停止 Adapter → 其下所有 Skill 一并关闭
        await this.setAllSkillsEnabled(id, false)
        return true
      } catch (err) {
        this.lastError = err instanceof Error ? err.message : String(err)
        return false
      } finally {
        this.transitioning = this.transitioning.filter((x) => x !== id)
        await this.loadAll()
      }
    },

    /** 批量启用/禁用某个 Adapter 下的所有单点 Skill（用于启停级联） */
    async setAllSkillsEnabled(adapterId: string, enabled: boolean): Promise<boolean> {
      const skills = this.skillsOfAdapter(adapterId)
      if (!skills.length) return true

      let recordId = this.adapterRecordIds[adapterId] ?? adapterId
      let existing = await readConfig<AdapterRecord>('adapters', recordId)
      if (!existing) {
        const all = (await listConfig<AdapterRecord>('adapters')) ?? []
        const found =
          all.find((r) => r.id === adapterId) ?? all.find((r) => r.name === adapterId)
        if (!found) return false
        recordId = String(found.id ?? adapterId)
        existing = found
      }

      const overrides = { ...((existing?.skillOverrides as Record<string, unknown>) ?? {}) }
      for (const skill of skills) {
        if (enabled) delete overrides[skill.key]
        else overrides[skill.key] = { enabled: false }
      }

      const ok = await writeConfig('adapters', recordId, {
        ...existing,
        id: existing?.id ?? adapterId,
        skillOverrides: overrides,
        updatedAt: nowIso(),
      })
      if (ok) await this.loadAll()
      return ok
    },

    /** 启动 Adapter 时只启用 startupSkills 勾选的 skill */
    async setStartupSkillsEnabled(adapterId: string, enabled: boolean) {
      const skills = this.skillsOfAdapter(adapterId)
      if (!skills.length) return true

      let recordId = this.adapterRecordIds[adapterId] ?? adapterId
      let existing = await readConfig<AdapterRecord>('adapters', recordId)
      if (!existing) {
        const all = (await listConfig<AdapterRecord>('adapters')) ?? []
        const found =
          all.find((r) => r.id === adapterId) ?? all.find((r) => r.name === adapterId)
        if (!found) return false
        recordId = String(found.id ?? adapterId)
        existing = found
      }

      // 读 startupSkills；没配则默认全部启用
      const startupSkills = (existing?.startupSkills as string[]) ?? skills.map((s) => s.key)
      const overrides = { ...((existing?.skillOverrides as Record<string, unknown>) ?? {}) }

      if (enabled) {
        // 启用勾选的，禁用未勾选的
        for (const skill of skills) {
          if (startupSkills.includes(skill.key)) delete overrides[skill.key]
          else overrides[skill.key] = { enabled: false }
        }
      } else {
        // 停止 adapter：全部禁用
        for (const skill of skills) overrides[skill.key] = { enabled: false }
      }

      const ok = await writeConfig('adapters', recordId, {
        ...existing,
        id: existing?.id ?? adapterId,
        skillOverrides: overrides,
        updatedAt: nowIso(),
      })
      if (ok) await this.loadAll()
      return ok
    },

    /** Web 接入的连接检测：成功返回 true，失败写入 lastError */
    async checkAdapterHealth(id: string): Promise<boolean> {
      try {
        const res = await adapterHealth(id)
        this.backendOnline = true
        this.patchAdapter(id, res.adapter)
        this.lastError = ''
        return Boolean(res.online)
      } catch (err) {
        this.lastError = err instanceof Error ? err.message : String(err)
        return false
      }
    },

    patchAdapter(id: string, live: LiveAdapter) {
      const adapter = this.adapters.find((a) => a.id === id)
      if (!adapter) return
      adapter.status = mapStatus(live.status)
      adapter.port = live.port ?? undefined
      adapter.lastStartedAt = live.startedAt ?? adapter.lastStartedAt
    },

    /** 停进程 → 删平台记录 → 目录「移入垃圾站」或「直接删除」 */
    async deleteAdapter(
      id: string,
      mode: 'trash' | 'delete' = 'trash',
    ): Promise<{ ok: boolean; error?: string; trash?: string; deleted?: boolean; skills: number }> {
      const skillCount = this.skillsOfAdapter(id).length

      if (this.backendOnline) {
        try {
          await stopLiveAdapter(id)
        } catch {
          /* 已停止也继续删除 */
        }
      }

      const res = await removePlugin(id, mode)
      if (!res.ok) return { ok: false, error: res.error || '移除失败', skills: skillCount }

      await this.loadAll()
      return {
        ok: true,
        trash: res.trash,
        deleted: Boolean(res.deleted),
        skills: skillCount,
      }
    },

    /** 更新平台记录（改名/描述/环境等） */
    async updateAdapter(id: string, patch: Partial<Adapter>): Promise<boolean> {
      const adapter = this.adapters.find((a) => a.id === id)
      if (!adapter) return false
      const recordId = this.adapterRecordIds[id] ?? id
      const existing = (await readConfig<AdapterRecord>('adapters', recordId)) ?? {
        id,
        name: adapter.name,
      }
      const ok = await writeConfig('adapters', recordId, {
        ...existing,
        id: existing.id ?? id,
        name: patch.name ?? adapter.name,
        description: patch.description ?? adapter.description,
        environmentId: patch.environmentId ?? adapter.environmentId,
        runtimeType:
          existing.runtimeType ??
          this.runtimeById(adapter.runtimeId)?.type ??
          'embedded',
        projectPath: patch.projectPath ?? adapter.projectPath,
        ...(patch.baseUrl !== undefined ? { baseUrl: patch.baseUrl } : {}),
        ...(patch.prefix !== undefined ? { prefix: patch.prefix } : {}),
        ...(patch.apiKey !== undefined ? { apiKey: patch.apiKey } : {}),
        updatedAt: nowIso(),
      })
      if (ok) await this.loadAll()
      return ok
    },

    /* ───────────────────── 垃圾站 ───────────────────── */

    async loadTrash(): Promise<TrashEntry[]> {
      return (await listTrash()) ?? []
    },

    async restoreTrash(entry: string) {
      const res = await hostRestoreTrash(entry)
      if (res.ok) await this.loadAll()
      return res
    },

    async purgeTrash(entry: string) {
      const res = await hostPurgeTrash(entry)
      if (res.ok) await this.loadAll()
      return res
    },

    /* ───────────────────── Environment ───────────────────── */

    createEnvironment(
      payload: Omit<Environment, 'id' | 'createdAt' | 'updatedAt' | 'lastCheckedAt' | 'status'>,
    ): Environment {
      const env: Environment = {
        ...payload,
        id: uid('env'),
        status: 'ok',
        lastCheckedAt: nowIso(),
        createdAt: nowIso(),
        updatedAt: nowIso(),
      }
      this.environments.push(env)
      // 后台落盘；失败时由后续检测/刷新暴露
      void writeConfig('environments', env.id, env)
      return env
    },

    async updateEnvironment(id: string, patch: Partial<Environment>): Promise<boolean> {
      const env = this.environments.find((e) => e.id === id)
      if (!env) return false
      Object.assign(env, patch, { updatedAt: nowIso() })
      const ok = await writeConfig('environments', id, env)
      if (ok) await this.loadAll()
      return ok
    },

    /** 被引用时 Node 返回 409，这里把原因带回去 */
    async deleteEnvironment(id: string): Promise<{ ok: boolean; error?: string }> {
      const res = await fetch(`/api/host/config/environments/${encodeURIComponent(id)}`, {
        method: 'DELETE',
      })
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; error?: string }
      if (!res.ok || data.ok === false) {
        return { ok: false, error: data.error || `删除失败（HTTP ${res.status}）` }
      }
      await this.loadAll()
      return { ok: true }
    },

    async detectEnvironment(id: string) {
      const env = this.environments.find((e) => e.id === id)
      if (!env) return null
      const result = await detectHostEnvironment(env.pythonExecutable)
      if (!result?.ok) {
        env.status = 'error'
        return env
      }
      env.pythonVersion = result.pythonVersion ?? env.pythonVersion
      env.packages = result.packages ?? env.packages
      env.status = 'ok'
      env.lastCheckedAt = nowIso()
      await this.updateEnvironment(id, env)
      return env
    },

    /* ───────────────────── Runtime（由 Adapter 派生，只读） ───────────────────── */

    /** 兼容旧创建页：返回临时 Runtime（不落盘） */
    createRuntime(payload: Partial<Runtime> & { name?: string; type?: RuntimeType }) {
      const runtime: Runtime = {
        id: uid('rt'),
        name: payload?.name ?? 'Runtime',
        type: (payload?.type as RuntimeType) ?? 'embedded',
        status: 'unknown',
        description: payload?.description ?? '',
        config: (payload?.config as Runtime['config']) ?? {},
        lastCheckedAt: nowIso(),
        createdAt: nowIso(),
        updatedAt: nowIso(),
      }
      this.runtimes.push(runtime)
      return runtime
    },

    /** 兼容旧创建页：只写内存，落盘由页面调用 writeConfig */
    createAdapter(payload: Partial<Adapter> & { name?: string }) {
      const adapter = {
        id: uid('adp'),
        name: payload?.name ?? 'adapter',
        description: payload?.description ?? '',
        projectPath: payload?.projectPath ?? '',
        runtimeId: payload?.runtimeId ?? '',
        environmentId: payload?.environmentId ?? '',
        status: 'stopped',
        version: payload?.version ?? '1.0.0',
        createdAt: nowIso(),
        updatedAt: nowIso(),
        ...payload,
      } as Adapter
      this.adapters.push(adapter)
      return adapter
    },

    /* ───────────────────── Skill ───────────────────── */

    createSkill(payload: Omit<Skill, 'id' | 'createdAt' | 'updatedAt'>) {
      const skill: Skill = { ...payload, id: uid('skl'), createdAt: nowIso(), updatedAt: nowIso() }
      this.skills.push(skill)
      return skill
    },

    async updateSkill(id: string, patch: Partial<Skill>) {
      const skill = this.skills.find((k) => k.id === id)
      if (!skill) return
      Object.assign(skill, patch, { updatedAt: nowIso() })
      if (skill.type === 'composite') {
        await writeConfig('skills', skill.id, skill)
      }
    },

    async toggleSkill(id: string): Promise<boolean> {
      const skill = this.skills.find((k) => k.id === id)
      if (!skill) return false
      if (skill.type === 'single') {
        return this.setSkillEnabled(skill.adapterId, skill.key, !skill.enabled)
      }
      skill.enabled = !skill.enabled
      skill.updatedAt = nowIso()
      return writeConfig('skills', skill.id, skill)
    },

    /** 关闭最后一个启用的 Skill：先禁用，再把 Adapter 进程停掉（保留注册） */
    async disableSkillAndStopAdapter(adapterId: string, skillId: string): Promise<boolean> {
      const skill = this.skills.find((k) => k.id === skillId)
      if (!skill) return false

      const ok = await this.setSkillEnabled(adapterId, skill.key, false)
      if (!ok) return false

      // 停 adapter：失败不吞，让调用方知道
      try {
        await stopLiveAdapter(adapterId)
      } catch (err) {
        this.lastError = err instanceof Error ? err.message : String(err)
        // adapter 没停成功，但 skill 已禁用 → 返回 true（skill 确实禁用了）
        // 调用方可以根据 lastError 判断 adapter 是否停了
      }
      await this.loadAll()
      return true
    },

    /** 启用第一个 Skill 时把 Adapter 一并拉起来（否则平台能调用但进程没跑） */
    async enableSkillAndStartAdapter(
      adapterId: string,
      skillId: string,
    ): Promise<{ ok: boolean; started: boolean; error?: string }> {
      const skill = this.skills.find((k) => k.id === skillId)
      if (!skill) return { ok: false, started: false, error: '找不到该 Skill' }

      const enabled = await this.setSkillEnabled(adapterId, skill.key, true)
      if (!enabled) return { ok: false, started: false, error: '写入配置失败' }

      const adapter = this.adapters.find((a) => a.id === adapterId)
      if (!adapter) return { ok: true, started: false, error: '找不到对应的 Adapter' }
      if (adapter.status === 'ready') return { ok: true, started: true }

      try {
        await startLiveAdapter(adapterId)
        this.backendOnline = true
        await this.loadAll()
        return { ok: true, started: true }
      } catch (err) {
        this.lastError = err instanceof Error ? err.message : String(err)
        await this.loadAll()
        return { ok: true, started: false, error: this.lastError }
      }
    },

    /** 平台侧启用/禁用单点 Skill（写在 adapter 记录的 skillOverrides，刷新后保留） */
    async setSkillEnabled(adapterId: string, skillKey: string, enabled: boolean) {
      const skill = this.skills.find((k) => k.adapterId === adapterId && k.key === skillKey)
      const before = skill?.enabled
      // 先乐观更新，界面立即响应；失败再回滚
      if (skill) skill.enabled = enabled

      // 记录 id 可能来自旧版本（adp_xxx），这里做一次兜底查找
      let recordId = this.adapterRecordIds[adapterId] ?? adapterId
      let existing = await readConfig<AdapterRecord>('adapters', recordId)

      if (!existing) {
        const all = (await listConfig<AdapterRecord>('adapters')) ?? []
        const found =
          all.find((r) => r.id === adapterId) ??
          all.find((r) => r.name === adapterId) ??
          all.find((r) => String(r.projectPath || '').replace(/\\/g, '/').split('/').pop() === adapterId)
        if (found) {
          recordId = String(found.id ?? adapterId)
          existing = found
        }
      }

      if (!existing) {
        if (skill && before !== undefined) skill.enabled = before
        this.lastError = `找不到 Adapter 记录：config/adapters/${recordId}.json`
        console.warn('[skillhub] 找不到 Adapter 记录', { adapterId, recordId })
        return false
      }

      const overrides = { ...((existing?.skillOverrides as Record<string, unknown>) ?? {}) }
      if (enabled) delete overrides[skillKey]
      else overrides[skillKey] = { enabled: false }

      const ok = await writeConfig('adapters', recordId, {
        ...(existing ?? { id: adapterId }),
        id: existing?.id ?? adapterId,
        skillOverrides: overrides,
        updatedAt: nowIso(),
      })

      if (!ok) {
        console.warn('[skillhub] 写入 skillOverrides 失败', { adapterId, recordId, skillKey, enabled })
        if (skill && before !== undefined) skill.enabled = before
        this.lastError = `写入 config/adapters/${recordId}.json 失败`
        return false
      }

      // 写入后回读一次，确认真的落盘（避免静默失败）
      const saved = await readConfig<AdapterRecord>('adapters', recordId)
      const savedOverrides = (saved?.skillOverrides as Record<string, unknown>) ?? {}
      const applied = enabled ? !(skillKey in savedOverrides) : Boolean(savedOverrides[skillKey])

      await this.loadAll()
      if (!applied) {
        console.warn('[skillhub] skillOverrides 未生效', { recordId, savedOverrides })
        this.lastError = `配置未生效：${recordId}.json`
        return false
      }
      return true
    },

    async deleteSkill(id: string) {
      const skill = this.skills.find((k) => k.id === id)
      this.skills = this.skills.filter((k) => k.id !== id)
      if (skill?.type === 'composite') {
        await deleteConfig('skills', skill.id)
      }
    },

    duplicateSkill(id: string) {
      const skill = this.skills.find((k) => k.id === id)
      if (!skill) return undefined
      const copy: Skill = {
        ...skill,
        id: uid('skl'),
        key: `${skill.key}_copy`,
        name: `${skill.name} 副本`,
        enabled: false,
        createdAt: nowIso(),
        updatedAt: nowIso(),
      }
      this.skills.push(copy)
      if (copy.type === 'composite') void writeConfig('skills', copy.id, copy)
      return copy
    },

    /** P2：真实调用改走 backend；Skill 详情页当前仍用示例值演示 */
    testInvoke(skill: Skill, params: Record<string, unknown>) {
      void params
      const start = performance.now()
      const data: Record<string, unknown> = {}
      for (const output of skill.outputs) {
        data[output.name] = output.example || null
      }
      return {
        success: true,
        request_id: uid('req'),
        adapter_id: skill.adapterId || null,
        skill_id: skill.key,
        data,
        error: null,
        metadata: { duration_ms: Math.round(performance.now() - start), mock: true },
      }
    },

    async saveSkillsSnapshot(id: string, skills: unknown[], syncedAt: string): Promise<boolean> {
      const adapter = this.adapters.find((a) => a.id === id)
      const recordId = this.adapterRecordIds[id] ?? id
      const existing = (await readConfig<AdapterRecord>('adapters', recordId)) ?? { id }
      const ok = await writeConfig('adapters', recordId, {
        ...existing,
        id: existing.id ?? id,
        name: existing.name ?? adapter?.name ?? id,
        description: existing.description ?? adapter?.description ?? '',
        environmentId: existing.environmentId ?? adapter?.environmentId ?? '',
        runtimeType:
          existing.runtimeType ??
          (adapter ? this.runtimeById(adapter.runtimeId)?.type : undefined) ??
          'embedded',
        projectPath: existing.projectPath ?? `plugin/${id}`,
        skills,
        syncedAt,
        updatedAt: nowIso(),
      })
      if (ok) await this.loadAll()
      return ok
    },

    async refreshAdapter(id: string) {
      return refreshLiveAdapter(id)
    },
  },
})
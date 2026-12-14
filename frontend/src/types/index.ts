/**
 * SkillHub 领域模型
 * 四个核心实体严格区分：Environment（用什么环境） / Runtime（怎么运行）
 * / Adapter（接入了哪个项目） / Skill（暴露给 Agent 的能力）
 */

/* ───────────────────────── Environment ───────────────────────── */

export type EnvironmentType = 'conda' | 'venv' | 'embedded' | 'existing'
export type EnvironmentStatus = 'ok' | 'warning' | 'error'

export interface InstalledPackage {
  name: string
  version: string
  installed: boolean
}

export interface Environment {
  id: string
  name: string
  type: EnvironmentType
  pythonVersion: string
  pythonExecutable: string
  path: string
  /** conda only */
  condaEnvName?: string
  condaExecutable?: string
  /** embedded only */
  hasStdLib?: boolean
  hasPip?: boolean
  status: EnvironmentStatus
  packages: InstalledPackage[]
  description: string
  /** SkillHub 自身运行环境，不允许删除 */
  isBuiltin?: boolean
  lastCheckedAt: string
  createdAt: string
  updatedAt: string
}

/* ───────────────────────── Runtime ───────────────────────── */

export type RuntimeType = 'local_script' | 'web_service' | 'external_api' | 'embedded'
export type RuntimeStatus = 'available' | 'unavailable' | 'unknown'

export interface RuntimeEnvVar {
  key: string
  value: string
}

export interface RuntimeConfig {
  /** local_script / web_service / embedded */
  command?: string
  scriptPath?: string
  workingDirectory?: string
  args?: string[]
  envVars?: RuntimeEnvVar[]
  /** 绑定的 Environment（embedded/external_api 可为空） */
  environmentId?: string
  /** web_service / external_api */
  baseUrl?: string
  port?: number
  healthPath?: string
  /** managed：平台负责拉起并常驻；attached：外部已运行，平台只连接 */
  lifecycle?: 'managed' | 'attached'
  /** external_api */
  apiKeyMasked?: string
  timeoutSeconds?: number
  /** embedded */
  programDir?: string
  entry?: string
}

export interface Runtime {
  id: string
  name: string
  type: RuntimeType
  status: RuntimeStatus
  description: string
  config: RuntimeConfig
  lastCheckedAt: string
  createdAt: string
  updatedAt: string
}

/* ───────────────────────── Adapter ───────────────────────── */

export type AdapterStatus = 'ready' | 'starting' | 'stopping' | 'stopped' | 'degraded' | 'error'

export interface Adapter {
  id: string
  name: string
  description: string
  projectPath: string
  runtimeId: string
  environmentId: string
  status: AdapterStatus
  version: string
  /** Adapter 自身 HTTP 端口（本机 127.0.0.1） */
  port?: number
  pingMs?: number
  lastStartedAt?: string
  lastHealthCheckAt?: string
  createdAt: string
  updatedAt: string
  /** 是否已绑定 Environment（拷贝来的项目为 false） */
  bound?: boolean
  /** adapter.py 里 @profile 记录的基本信息 */
  profile?: Record<string, unknown>
  /** profile 里声明的 Python 版本（仅展示） */
  pythonHint?: string
  /** 启动 Adapter 时默认启用的 Skill key 列表（启动配置） */
  startupSkills?: string[]
  /** 运行限制：并发 / 超时（平台队列容量 = max_concurrency） */
  limits?: Record<string, number>
  /** 接入方式（embedded / web_service / external_api / local_script） */
  runtimeType?: string
  /** 已创建但尚未调通（没有 Skill 也没同步过） */
  pending?: boolean
  /** Web 接入：服务地址（如 http://127.0.0.1:9000） */
  baseUrl?: string
  /** Web 接入：接口前缀（默认 /skillhub） */
  prefix?: string
  /** Web 接入：与服务端共享的密钥 */
  apiKey?: string
  /** Web 接入：SDK 版本 */
  sdkVersion?: string
  /** Web 接入：direct（直连 SDK）| adapter（写 adapter.py 代理） */
  integration?: 'direct' | 'adapter'
  /** skill 启停覆盖（adapter 就绪时不应有 {enabled:false}） */
  skillOverrides?: Record<string, { enabled?: boolean }>
}

/* ───────────────────────── Skill ───────────────────────── */

export type SkillParamType = 'string' | 'number' | 'boolean' | 'object' | 'array' | 'file' | 'image'

export interface SkillParameter {
  id: string
  name: string
  type: SkillParamType
  required: boolean
  defaultValue: string | null
  description: string
  /** 派生参数：由连线自动吸附生成（可在组合入参中删除） */
  derived?: boolean
}

export interface SkillOutput {
  id: string
  name: string
  type: SkillParamType
  description: string
  example: string
}

export interface SkillExecution {
  mode: 'sync' | 'async'
  timeoutSeconds: number
  maxConcurrency: number
  queueEnabled: boolean
}

export interface Skill {
  id: string
  /** 对外唯一标识，如 image_ocr（后端 skill_id） */
  key: string
  name: string
  description: string
  /** single = adapter 提供的单点能力；composite = 平台侧编排的组合能力（无 adapterId） */
  type: SkillType
  adapterId: string
  category: string
  version: string
  enabled: boolean
  /** adapter 是否在运行：false = skill 因 adapter 停止而显示禁用（不是手动禁用） */
  adapterReady?: boolean
  parameters: SkillParameter[]
  outputs: SkillOutput[]
  execution: SkillExecution
  examples: { title: string; params: Record<string, unknown> }[]
  /** 仅组合 Skill 有值：编排类型（pipeline=固定流程 / checkpoint=Agent 介入） */
  compositeType?: 'pipeline' | 'checkpoint'
  /** 仅组合 Skill 有值 */
  steps?: CompositeStep[]
  /** 仅组合 Skill 有值：返回字段 → 来源绑定 */
  returns?: CompositeReturnField[]
  /** 仅组合 Skill 有值：画布布局（开始/结束节点与步骤节点坐标），编辑时还原 */
  flowPositions?: CompositeFlowPositions | FlowPosition[]
  /** 仅组合 Skill 有值：结束节点配置的回调 */
  callbacks?: CompositeCallbacks
  /** 单点 Skill：该 skill 已实现的生命周期回调种类（on_complete / on_error / on_cancel） */
  lifecycle?: string[]
  createdAt: string
  updatedAt: string
}

export type SkillType = 'single' | 'composite'

/**
 * 绑定表达式，只允许三种形式（不引入表达式引擎，保证可校验、可静态分析）：
 * - 字面量：`"ch"`、`1080x1920`、`true`
 * - 组合 Skill 的入参：`$input.image_path`
 * - 前面某一步的输出：`$steps.s0.data.text`
 */
export type BindingValue = string

export interface CompositeStep {
  id: string
  /** 被编排的 skill.id（只允许单点 skill） */
  skillId: string
  note: string
  /** 目标参数名 → 绑定表达式 */
  bindings: Record<string, BindingValue>
}

export interface CompositeReturnField {
  /** 组合 Skill 对外返回的字段名 */
  name: string
  type: SkillParamType
  description: string
  /** 来源绑定，如 `$steps.s1.data.image_path` */
  from: BindingValue
  /** 派生字段：由连线自动吸附生成（可删除） */
  derived?: boolean
}

/** 结束节点配置的生命周期回调（按顺序执行） */
export interface CompositeCallbackEntry {
  /** 提供回调的步骤节点 id（仅用于界面定位） */
  nodeId?: string
  /** 回调所属的单点 Skill key */
  skillId: string
  /** on_complete / on_error */
  name: string
}

export interface CompositeCallbacks {
  on_complete?: CompositeCallbackEntry[]
  on_error?: CompositeCallbackEntry[]
}

export interface FlowPosition {
  x: number
  y: number
}

/** 画布布局：开始/结束节点 + 各步骤节点（与 steps 顺序一一对应） */
export interface CompositeFlowPositions {
  input?: FlowPosition
  return?: FlowPosition
  steps?: FlowPosition[]
}

/* ───────────────────────── Task ───────────────────────── */

export type TaskStatus = 'pending' | 'running' | 'success' | 'failed' | 'cancelled'
export type TaskType = 'skill_call' | 'composite' | 'adapter_start' | 'adapter_stop' | 'health_check'

export interface TaskLogEntry {
  time: string
  level: 'INFO' | 'WARN' | 'ERROR'
  message: string
}

export interface TaskTimelineEntry {
  time: string
  title: string
  status: TaskStatus
}

/** 组合任务里的单步轨迹：只记链路，日志留在对应子任务里，按 taskId 关联 */
export interface TaskStepTrace {
  id: string
  /** 单点 Skill 的 key */
  skillId: string
  /** 该步骤产生的子任务 id（没有跑起来时为空） */
  taskId: string
  status: TaskStatus
  startedAt?: string
  finishedAt?: string | null
  durationMs?: number | null
  error?: string | null
}

export interface Task {
  id: string
  name: string
  type: TaskType
  adapterId?: string
  skillId?: string
  status: TaskStatus
  startedAt: string
  finishedAt?: string
  durationMs?: number
  requestPayload?: Record<string, unknown>
  responsePayload?: Record<string, unknown>
  error?: string
  logs: TaskLogEntry[]
  timeline: TaskTimelineEntry[]
  /** 仅组合任务有值：按顺序的步骤轨迹 */
  steps?: TaskStepTrace[]
  /** 异步任务（调用立即返回，后台执行） */
  async?: boolean
  /** 队列等待耗时（毫秒） */
  queueMs?: number | null
  /** Controller 重启导致的中断 */
  interrupted?: boolean
}

/* ───────────────────────── Settings ───────────────────────── */

export interface ApiKeyItem {
  id: string
  name: string
  masked: string
  createdAt: string
  lastUsedAt?: string
}

export interface AppSettings {
  platformName: string
  language: 'zh-CN' | 'en-US'
  theme: 'light' | 'dark' | 'system'
  timeFormat: '24h' | '12h'
  skillOutputDir: string
  autoGenerateSkillMd: boolean
  agentScanDirs: string[]
  defaultTimeoutSeconds: number
  /** 新建 Adapter 的默认空闲超时（秒） */
  idleTimeoutSeconds: number
  logLevel: 'debug' | 'info' | 'warn' | 'error'
  maxConcurrency: number
  apiKeys: ApiKeyItem[]
  maskSecrets: boolean
  allowLocalLogin: boolean
}

/* ───────────────────────── 状态展示元信息 ───────────────────────── */

export type StatusTone = 'running' | 'stopped' | 'starting' | 'error' | 'warning' | 'info'

export interface StatusMeta {
  label: string
  tone: StatusTone
}

export const ADAPTER_STATUS_META: Record<AdapterStatus, StatusMeta> = {
  ready: { label: '运行中', tone: 'running' },
  starting: { label: '启动中', tone: 'starting' },
  stopping: { label: '停止中', tone: 'starting' },
  stopped: { label: '已停止', tone: 'stopped' },
  degraded: { label: '降级', tone: 'warning' },
  error: { label: '异常', tone: 'error' },
}

export const ENVIRONMENT_STATUS_META: Record<EnvironmentStatus, StatusMeta> = {
  ok: { label: '正常', tone: 'running' },
  warning: { label: '异常', tone: 'warning' },
  error: { label: '不可用', tone: 'error' },
}

export const RUNTIME_STATUS_META: Record<RuntimeStatus, StatusMeta> = {
  available: { label: '可用', tone: 'running' },
  unavailable: { label: '不可用', tone: 'error' },
  unknown: { label: '未检测', tone: 'stopped' },
}

export const TASK_STATUS_META: Record<TaskStatus, StatusMeta> = {
  pending: { label: '等待中', tone: 'stopped' },
  running: { label: '执行中', tone: 'starting' },
  success: { label: '成功', tone: 'running' },
  failed: { label: '失败', tone: 'error' },
  cancelled: { label: '已取消', tone: 'stopped' },
}

export const ENVIRONMENT_TYPE_LABEL: Record<EnvironmentType, string> = {
  conda: 'Conda',
  venv: 'Python venv',
  embedded: 'Embedded Python',
  existing: 'Existing Python',
}

export const RUNTIME_TYPE_LABEL: Record<RuntimeType, string> = {
  local_script: 'Local Script',
  web_service: 'Web Service',
  external_api: 'External API',
  embedded: 'Embedded',
}

export const TASK_TYPE_LABEL: Record<TaskType, string> = {
  skill_call: 'Skill 调用',
  composite: '组合任务',
  adapter_start: 'Adapter 启动',
  adapter_stop: 'Adapter 停止',
  health_check: '健康检查',
}

export const SKILL_CATEGORIES = ['OCR', '语音识别', '语音合成', '图像生成', '视频生成', '图像理解', '文本处理']

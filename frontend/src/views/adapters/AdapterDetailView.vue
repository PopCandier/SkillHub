<script setup lang="ts">
/** Adapter 详情：概览 / Skills / 运行配置 / 日志 四个页签，全部读写 catalog store */
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  BoxesIcon,
  BlocksIcon,
  CopyIcon,
  EraserIcon,
  FolderOpenIcon,
  KeyRoundIcon,
  PackagePlusIcon,
  PencilIcon,
  PlayIcon,
  PlugZapIcon,
  RefreshCwIcon,
  ScrollTextIcon,
  SearchIcon,
  SparklesIcon,
  SquareIcon,
  Trash2Icon,
  WorkflowIcon,
  ArrowLeftIcon,
} from '@lucide/vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import PageHeader from '@/components/common/PageHeader.vue'
import StatusBadge from '@/components/common/StatusBadge.vue'
import ResourceCard from '@/components/common/ResourceCard.vue'
import DataTable from '@/components/common/DataTable.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import AdapterDeleteDialog from '@/components/common/AdapterDeleteDialog.vue'
import SelectField from '@/components/common/SelectField.vue'
import FormSection from '@/components/common/FormSection.vue'
import FolderPicker from '@/components/common/FolderPicker.vue'
import type { DataColumn } from '@/components/common/types'
import { useCatalogStore } from '@/stores/catalog'
import {
  ADAPTER_STATUS_META,
  ENVIRONMENT_TYPE_LABEL,
  RUNTIME_TYPE_LABEL,
  type Runtime,
} from '@/types'
import { copyText, formatDateTime } from '@/lib/utils'
import { openFolder, scaffoldPlugin } from '@/lib/host-api'
import { refreshAdapter, type SkillDiff } from '@/lib/backend-api'
import { toast } from 'vue-sonner'

const route = useRoute()
const router = useRouter()
const catalog = useCatalogStore()

const adapterId = computed(() => String(route.params.id))
const adapter = computed(() => catalog.adapterById(adapterId.value))
const runtime = computed(() => (adapter.value ? catalog.runtimeById(adapter.value.runtimeId) : undefined))
const environment = computed(() =>
  adapter.value ? catalog.environmentById(adapter.value.environmentId) : undefined,
)
const skills = computed(() => (adapter.value ? catalog.skillsOfAdapter(adapter.value.id) : []))

/** Web 接入（本地 web / 外部 web）用户分类 */
const isWeb = computed(() => {
  const type = String(adapter.value?.runtimeType ?? runtime.value?.type ?? '')
  return type === 'web_service' || type === 'external_api'
})

/** 直连 SDK：平台只连接，不生成 plugin 目录 */
const isDirectWeb = computed(() => {
  if (!isWeb.value) return false
  const integration = String(adapter.value?.integration ?? '')
  if (integration) return integration === 'direct'
  // 兼容旧记录：有 baseUrl 视为直连
  return Boolean(adapter.value?.baseUrl)
})

/** 需要 Environment 的接入方式（local_script / 直连 Web 不需要） */
const needsEnvironment = computed(
  () => !isWeb.value && adapter.value?.runtimeType !== 'local_script',
)

const integrationLabel = computed(() =>
  isWeb.value ? (isDirectWeb.value ? '直连 SDK' : 'Adapter 代理') : '',
)

/** 从 Base URL 解析主机与端口（Web 接入没有进程端口） */
function parseBaseUrl(url?: string): { host: string; port: string } {
  try {
    const parsed = new URL(String(url || ''))
    return {
      host: parsed.hostname,
      port: parsed.port || (parsed.protocol === 'https:' ? '443' : '80'),
    }
  } catch {
    return { host: '', port: '' }
  }
}

const webEndpoint = computed(() => parseBaseUrl(adapter.value?.baseUrl))
const displayAddress = computed(() =>
  isWeb.value
    ? `${webEndpoint.value.host || '—'}:${webEndpoint.value.port || '—'}`
    : `127.0.0.1:${adapter.value?.port ?? '—'}`,
)

/* 启动配置：startupSkills 为空时默认全部勾选 */
const startupSkills = computed<string[]>(() => {
  const configured = adapter.value?.startupSkills
  if (configured && configured.length) return configured
  return skills.value.map((s) => s.key)
})

function isStartupSkill(skill: { key: string }) {
  return startupSkills.value.includes(skill.key)
}

async function toggleStartupSkill(skill: { key: string }) {
  const key = skill.key
  const current = startupSkills.value
  const next = isStartupSkill(skill)
    ? current.filter((k) => k !== key)
    : [...current, key]
  const ok = await catalog.setStartupSkills(adapterId.value, next)
  if (!ok) {
    toast.error('保存启动配置失败', { description: catalog.lastError })
    return
  }
  toast.success('启动配置已保存', { description: `${next.length} 个 Skill 将在启动时启用` })
}

const tab = ref('overview')

const statusMeta = computed(() => ADAPTER_STATUS_META[adapter.value?.status ?? 'stopped'])
const pulsing = computed(() => ['starting', 'stopping'].includes(adapter.value?.status ?? ''))
const transitioning = computed(() => (adapter.value ? catalog.isTransitioning(adapter.value.id) : false))

/* ───────────────────────── 概览 ───────────────────────── */

interface FactRow {
  label: string
  value: string
  mono?: boolean
  status?: boolean
}

const overviewFacts = computed<FactRow[]>(() => {
  const a = adapter.value
  if (!a) return []
  const webRows: FactRow[] = isWeb.value
    ? [
        { label: 'Base URL', value: a.baseUrl || '—', mono: true },
        { label: '主机 / 端口', value: displayAddress.value, mono: true },
        { label: 'Prefix', value: a.prefix || '/skillhub', mono: true },
        { label: 'SDK 版本', value: a.sdkVersion || '—', mono: true },
      ]
    : []
  return [
    { label: 'Adapter ID', value: a.id, mono: true },
    { label: '接入方式', value: runtime.value ? RUNTIME_TYPE_LABEL[runtime.value.type] : '—' },
    { label: '版本', value: `v${a.version}` },
    { label: '状态', value: a.status, status: true },
    ...webRows,
    ...(isDirectWeb.value
      ? []
      : [{ label: '项目路径', value: a.projectPath || '—', mono: true }]),
    { label: '监听端口', value: displayAddress.value, mono: true },
    { label: '创建时间', value: formatDateTime(a.createdAt) },
    { label: '最近启动', value: formatDateTime(a.lastStartedAt) },
    { label: '最近健康检查', value: formatDateTime(a.lastHealthCheckAt) },
    { label: '健康延迟', value: a.pingMs == null ? '—' : `${a.pingMs} ms` },
  ]
})

const runtimeCardDescription = computed(() => {
  const r = runtime.value
  if (!r) return '未绑定 Runtime'
  const lifecycle = r.config.lifecycle === 'attached' ? '外联连接，不托管进程' : '平台托管进程'
  return `${RUNTIME_TYPE_LABEL[r.type]} · ${lifecycle}`
})

const environmentCardDescription = computed(() => {
  const e = environment.value
  if (adapter.value?.runtimeType === 'local_script') return '本地脚本不需要 Environment'
  if (!e) return '未绑定 Environment'
  const shared = catalog.environmentUsageCount(e.id)
  return `${ENVIRONMENT_TYPE_LABEL[e.type]} · Python ${e.pythonVersion} · 被 ${shared} 个 Adapter 共享`
})

/* ───────────────────────── Skills ───────────────────────── */

const skillColumns: DataColumn[] = [
  { key: 'name', label: '名称', sortable: true },
  { key: 'key', label: 'Key' },
  { key: 'category', label: '分类', sortable: true },
  { key: 'enabled', label: '启用', align: 'center', sortable: true },
  { key: 'updatedAt', label: '更新时间', sortable: true },
]

const skillRows = computed(() => skills.value.map((s) => ({ ...s })))

/* ───────────────────────── 运行配置（只读） ───────────────────────── */

interface ConfigRow {
  label: string
  value: string
  mono?: boolean
  note?: string
}

const lifecycleText = (r: Runtime) =>
  r.config.lifecycle === 'attached' ? '外联连接（attached）' : '平台托管（managed）'

const configRows = computed<ConfigRow[]>(() => {
  const r = runtime.value
  if (!r) return []
  const c = r.config
  const rows: ConfigRow[] = []

  if (isDirectWeb.value) {
    rows.push({ label: 'Base URL', value: adapter.value?.baseUrl || '—', mono: true })
    rows.push({ label: '主机 / 端口', value: displayAddress.value, mono: true })
    rows.push({ label: 'Prefix', value: adapter.value?.prefix || '/skillhub', mono: true })
    rows.push({ label: 'SDK 版本', value: adapter.value?.sdkVersion || '—', mono: true })
    rows.push({ label: '接入方式', value: '直连 SDK（服务端嵌入，平台只连接）' })
    return rows
  }

  if (r.type === 'external_api') {
    rows.push({ label: '地址', value: c.baseUrl ?? '—', mono: true })
    rows.push({ label: '端口', value: c.port == null ? '—' : String(c.port), mono: true })
    rows.push({ label: '健康检查路径', value: c.healthPath ?? '—', mono: true })
    rows.push({
      label: 'API Key',
      value: c.apiKeyMasked ?? '—',
      mono: true,
      note: '只显示脱敏状态',
    })
    rows.push({ label: '超时', value: c.timeoutSeconds == null ? '—' : `${c.timeoutSeconds} 秒` })
    rows.push({ label: '托管方式', value: lifecycleText(r) })
    return rows
  }

  if (r.type === 'embedded') {
    rows.push({ label: '程序目录', value: c.programDir ?? '—', mono: true })
    rows.push({ label: '入口', value: c.entry ?? '—', mono: true })
    rows.push({ label: '工作目录', value: c.workingDirectory ?? '—', mono: true })
    rows.push({ label: '超时', value: c.timeoutSeconds == null ? '—' : `${c.timeoutSeconds} 秒` })
    return rows
  }

  rows.push({ label: '命令', value: c.command ?? '—', mono: true })
  rows.push({ label: '脚本', value: c.scriptPath ?? '—', mono: true })
  rows.push({ label: '工作目录', value: c.workingDirectory ?? '—', mono: true })
  rows.push({ label: '参数', value: c.args?.length ? c.args.join(' ') : '—', mono: true })

  if (r.type === 'web_service') {
    rows.push({ label: '地址', value: c.baseUrl ?? '—', mono: true })
    rows.push({ label: '端口', value: c.port == null ? '—' : String(c.port), mono: true })
    rows.push({ label: '健康检查', value: c.healthPath ?? '—', mono: true })
    rows.push({ label: '托管方式', value: lifecycleText(r) })
  }

  rows.push({ label: '超时', value: c.timeoutSeconds == null ? '—' : `${c.timeoutSeconds} 秒` })
  return rows
})

const envVars = computed(() => {
  const r = runtime.value
  if (!r) return []
  if (r.type === 'external_api' || r.type === 'embedded') return []
  return r.config.envVars ?? []
})

const configTitle = computed(() =>
  runtime.value ? `运行配置 · ${RUNTIME_TYPE_LABEL[runtime.value.type]}` : '运行配置',
)

/* ───────────────────────── 日志（由任务派生的 Mock 数据） ───────────────────────── */

interface LogRow {
  id: string
  time: string
  level: 'INFO' | 'WARN' | 'ERROR'
  message: string
}

const adapterTasks = computed(() => (adapter.value ? catalog.tasksOfAdapter(adapter.value.id) : []))

const logRows = computed<LogRow[]>(() =>
  adapterTasks.value
    .flatMap((t) =>
      t.logs.map((l, i) => ({
        id: `${t.id}-${i}`,
        time: l.time,
        level: l.level,
        message: l.message,
      })),
    )
    .sort((a, b) => new Date(b.time).getTime() - new Date(a.time).getTime()),
)

const logKeyword = ref('')
const logLevel = ref('')
const logsCleared = ref(false)

const logLevelOptions = [
  { label: '全部级别', value: '' },
  { label: 'INFO', value: 'INFO' },
  { label: 'WARN', value: 'WARN' },
  { label: 'ERROR', value: 'ERROR' },
]

const filteredLogs = computed(() => {
  if (logsCleared.value) return []
  const kw = logKeyword.value.trim().toLowerCase()
  return logRows.value.filter((row) => {
    if (logLevel.value && row.level !== logLevel.value) return false
    if (kw && !row.message.toLowerCase().includes(kw)) return false
    return true
  })
})

function levelClass(level: LogRow['level']) {
  if (level === 'ERROR') return 'text-status-error'
  if (level === 'WARN') return 'text-status-warning'
  return 'text-muted-foreground'
}

async function copyLogs() {
  if (!filteredLogs.value.length) {
    toast.error('没有可复制的日志')
    return
  }
  const text = filteredLogs.value
    .map((r) => `${formatDateTime(r.time)} [${r.level}] ${r.message}`)
    .join('\n')
  const ok = await copyText(text)
  if (ok) toast.success('日志已复制', { description: `共 ${filteredLogs.value.length} 行` })
  else toast.error('复制失败', { description: '当前浏览器不允许访问剪贴板' })
}

function toggleClear() {
  logsCleared.value = !logsCleared.value
  toast.success(logsCleared.value ? '已清空日志显示' : '已恢复日志显示', {
    description: '仅影响当前页面显示，不会删除任务记录',
  })
}

/* ───────────────────────── 操作：启动 / 停止 / 删除 ───────────────────────── */

async function toggleRun() {
  const a = adapter.value
  if (!a) return
  if (a.status === 'ready') {
    const ok = await catalog.stopAdapter(a.id)
    if (ok) toast.success('已停止', { description: a.name })
    else toast.error('停止失败', { description: catalog.lastError })
    return
  }
  const ok = await catalog.startAdapter(a.id)
  if (ok) toast.success('启动成功', { description: `${a.name} 已就绪` })
  else toast.error('启动失败', { description: catalog.lastError || '请检查 Environment 与 adapter.py' })
}

/* ───────────────────────── Web：检测连接 ───────────────────────── */

async function checkConnection() {
  const a = adapter.value
  if (!a) return
  const ok = await catalog.checkAdapterHealth(a.id)
  if (ok) toast.success('连接正常', { description: `${a.name} 在线` })
  else toast.error('连接失败', { description: catalog.lastError || '服务不可达' })
}

/* ───────────────────────── 刷新插件实现（手动） ───────────────────────── */

const refreshing = ref(false)

function describeDiff(diff: SkillDiff, total: number): { title: string; description: string } {
  const parts: string[] = []
  if (diff.added.length) parts.push(`新增 ${diff.added.length} 个（${diff.added.join('、')}）`)
  if (diff.changed.length) parts.push(`修改 ${diff.changed.length} 个（${diff.changed.join('、')}）`)
  if (diff.removed.length) parts.push(`移除 ${diff.removed.length} 个（${diff.removed.join('、')}）`)
  if (!parts.length) return { title: '无更新', description: `${total} 个 Skill 与上次一致` }
  return { title: '已更新', description: parts.join('；') }
}

async function refreshSkills() {
  const a = adapter.value
  if (!a || refreshing.value) return
  refreshing.value = true
  try {
    const result = await refreshAdapter(a.id)
    await catalog.saveSkillsSnapshot(a.id, result.skills, result.syncedAt)
    const { title, description } = describeDiff(result.diff, result.skills.length)
    toast.success(`Adapter 已更新：${title}`, { description })
  } catch (err) {
    const raw = err instanceof Error ? err.message : String(err)
    const network = /failed to fetch|networkerror|load failed|aborted|econnrefused|10061/i.test(raw)
    toast.error('刷新失败', {
      description: network ? `${raw}（确认已启动 Controller：python backend/main.py）` : raw,
    })
  } finally {
    refreshing.value = false
  }
}

const deleteOpen = ref(false)
const deleting = ref(false)

async function doDelete(mode: 'trash' | 'delete') {
  const a = adapter.value
  if (!a || deleting.value) return
  deleting.value = true
  const result = await catalog.deleteAdapter(a.id, mode)
  deleting.value = false
  if (!result.ok) {
    toast.error('删除失败', { description: result.error })
    return
  }
  deleteOpen.value = false
  toast.success(mode === 'trash' ? '已放入垃圾站' : '已彻底删除', {
    description: mode === 'trash' ? '可在 Adapter 页的「垃圾站」中恢复' : a.name,
  })
  router.push('/adapters')
}

/* ───────────────────────── 绑定 Environment（拷贝来的项目） ───────────────────────── */

const bindEnvId = ref('')
const binding = ref(false)

const environmentOptions = computed(() =>
  catalog.environments.map((e) => ({
    label: `${e.name}（Python ${e.pythonVersion}）`,
    value: e.id,
  })),
)

async function bindEnvironment() {
  const a = adapter.value
  if (!a || !bindEnvId.value) return
  binding.value = true
  const ok = await catalog.updateAdapter(a.id, { environmentId: bindEnvId.value })
  binding.value = false
  if (ok) toast.success('已绑定 Environment', { description: bindEnvId.value })
  else toast.error('绑定失败', { description: catalog.lastError || '写入配置失败' })
}

/* ───────────────────────── 操作：编辑 ───────────────────────── */

const editOpen = ref(false)
const editForm = ref({
  name: '',
  description: '',
  projectPath: '',
  webHost: '',
  webPort: '',
  prefix: '',
  apiKey: '',
})
const editErrors = ref<Record<string, string>>({})

function openEdit() {
  const a = adapter.value
  if (!a) return
  editForm.value = {
    name: a.name,
    description: a.description,
    projectPath: a.projectPath,
    webHost: webEndpoint.value.host || '127.0.0.1',
    webPort: webEndpoint.value.port || '9000',
    prefix: a.prefix || '/skillhub',
    apiKey: a.apiKey || '',
  }
  editErrors.value = {}
  editOpen.value = true
}

async function saveEdit() {
  const a = adapter.value
  if (!a) return
  const errors: Record<string, string> = {}
  if (!editForm.value.name.trim()) errors.name = '请填写 Adapter 名称'
  if (!isWeb.value && !editForm.value.projectPath.trim()) errors.projectPath = '请选择项目目录'
  if (isWeb.value) {
    if (!editForm.value.webHost.trim()) errors.webHost = '请填写主机'
    if (!/^\d+$/.test(editForm.value.webPort.trim())) errors.webPort = '端口需为数字'
  }
  editErrors.value = errors
  if (Object.keys(errors).length) {
    toast.error('请检查表单填写', { description: Object.values(errors)[0] })
    return
  }

  const patch: Record<string, unknown> = {
    name: editForm.value.name.trim(),
    description: editForm.value.description.trim(),
    projectPath: editForm.value.projectPath.trim(),
  }
  if (isWeb.value) {
    const port = editForm.value.webPort.trim()
    patch.baseUrl = `http://${editForm.value.webHost.trim()}:${port}`
    patch.prefix = editForm.value.prefix.trim() || '/skillhub'
    patch.apiKey = editForm.value.apiKey.trim()
  }
  const ok = await catalog.updateAdapter(a.id, patch)
  if (!ok) {
    toast.error('更新失败', { description: catalog.lastError || '写入配置失败' })
    return
  }
  editOpen.value = false
  toast.success('Adapter 已更新', { description: editForm.value.name.trim() })
}

/* ───────────────────────── 插件目录 ───────────────────────── */

async function openPluginDir() {
  const a = adapter.value
  if (!a) return
  const target = a.projectPath || `plugin/${a.name}`
  const res = await openFolder(target)
  if (res?.ok) toast.success('已在文件管理器打开', { description: target })
  else toast.error('打开失败', { description: 'Host API 未连接，或该目录不存在' })
}

/** 补齐 plugin/<名称>/ 骨架（已存在的文件不会覆盖） */
async function ensureScaffold() {
  const a = adapter.value
  if (!a) return
  const res = await scaffoldPlugin(a.name, {
    name: a.name,
    description: a.description,
    runtime: runtime.value?.type,
    python: String(a.profile?.python ?? ''),
  })
  if (res?.ok) {
    toast.success('目录已就绪', {
      description: res.created.length
        ? `新建 ${res.created.length} 个文件：${res.created.join(', ')}`
        : '所有文件已存在',
    })
  } else {
    toast.error('生成失败', { description: 'Host API 未连接' })
  }
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <EmptyState
      v-if="!adapter"
      :icon="BlocksIcon"
      title="Adapter 不存在或已被删除"
      description="该 Adapter 可能已被移除，返回列表查看当前已接入的项目。"
      action-label="返回列表"
      @action="router.push('/adapters')"
    />

    <template v-else>
      <PageHeader :title="adapter.name" :description="adapter.description" :back="true">
        <template #meta>
          <Badge v-if="runtime" variant="secondary">{{ RUNTIME_TYPE_LABEL[runtime.type] }}</Badge>
          <Badge v-if="isWeb" variant="outline">{{ integrationLabel }}</Badge>
          <StatusBadge :meta="statusMeta" :pulse="pulsing" />
          <span class="font-mono text-xs text-muted-foreground">
            {{ displayAddress }}
          </span>
          <Badge variant="outline">v{{ adapter.version }}</Badge>
        </template>

        <template #actions>
          <Button v-if="!isDirectWeb" variant="outline" size="sm" @click="openPluginDir">
            <FolderOpenIcon />
            打开目录
          </Button>
          <Button variant="outline" size="sm" :disabled="refreshing" @click="refreshSkills">
            <RefreshCwIcon :class="refreshing && 'animate-spin'" />
            {{ refreshing ? '更新中…' : '更新 Adapter' }}
          </Button>
          <Button variant="outline" size="sm" @click="openEdit">
            <PencilIcon />
            编辑
          </Button>
          <Button
            v-if="isDirectWeb"
            variant="outline"
            size="sm"
            :disabled="refreshing"
            @click="checkConnection"
          >
            <PlugZapIcon />
            检测连接
          </Button>
          <Button
            v-else
            :variant="adapter.status === 'ready' ? 'outline' : 'default'"
            size="sm"
            :disabled="transitioning"
            @click="toggleRun"
          >
            <RefreshCwIcon v-if="transitioning" class="animate-spin" />
            <SquareIcon v-else-if="adapter.status === 'ready'" />
            <PlayIcon v-else />
            {{ transitioning ? '启动中…' : adapter.status === 'ready' ? '停止' : '启动' }}
          </Button>
          <Button variant="destructive" size="sm" @click="deleteOpen = true">
            <Trash2Icon />
            删除
          </Button>
        </template>
      </PageHeader>

      <Tabs v-model="tab">
        <TabsList variant="line">
          <TabsTrigger value="overview">概览</TabsTrigger>
          <TabsTrigger value="startup">启动配置</TabsTrigger>
          <TabsTrigger value="skills">Skills</TabsTrigger>
          <TabsTrigger value="config">运行配置</TabsTrigger>
          <TabsTrigger value="logs">日志</TabsTrigger>
        </TabsList>

        <!-- 概览 -->
        <TabsContent value="overview" class="mt-3">
          <Card v-if="adapter.bound === false && needsEnvironment" class="mb-4 border-dashed border-primary/40">
            <CardHeader class="pb-2">
              <CardTitle>待绑定运行环境</CardTitle>
              <CardDescription>
                这个 Adapter 是拷贝进来的：代码与 @profile 已就位，选择本机 Environment 后即可启动。
              </CardDescription>
            </CardHeader>
            <CardContent class="flex flex-wrap items-end gap-2">
              <div class="grid min-w-64 gap-1.5">
                <Label>Environment</Label>
                <SelectField
                  v-model="bindEnvId"
                  :options="environmentOptions"
                  placeholder="选择运行环境"
                />
              </div>
              <Button size="sm" :disabled="!bindEnvId || binding" @click="bindEnvironment">
                {{ binding ? '绑定中…' : '绑定' }}
              </Button>
            </CardContent>
          </Card>

          <div class="grid gap-4 lg:grid-cols-3">
            <Card class="lg:col-span-2">
              <CardHeader>
                <CardTitle>基本信息</CardTitle>
                <CardDescription>Adapter 注册信息与运行时健康数据</CardDescription>
              </CardHeader>
              <CardContent>
                <dl class="grid gap-x-4 gap-y-3 sm:grid-cols-2">
                  <div v-for="fact in overviewFacts" :key="fact.label" class="min-w-0">
                    <dt class="text-xs text-muted-foreground">{{ fact.label }}</dt>
                    <dd v-if="fact.status" class="mt-1">
                      <StatusBadge :meta="statusMeta" :pulse="pulsing" />
                    </dd>
                    <dd
                      v-else
                      class="mt-0.5 break-all"
                      :class="fact.mono ? 'font-mono text-xs' : 'text-sm'"
                    >
                      {{ fact.value }}
                    </dd>
                  </div>
                </dl>
              </CardContent>
            </Card>

            <div class="flex flex-col gap-3">
              <ResourceCard
                :title="runtime?.name ?? '未绑定 Runtime'"
                :description="runtimeCardDescription"
                :icon="WorkflowIcon"
              />

              <ResourceCard
                v-if="needsEnvironment"
                :title="environment?.name ?? '未绑定 Environment'"
                :description="environmentCardDescription"
                :icon="BoxesIcon"
                :to="environment ? `/environments/${environment.id}` : undefined"
              />

              <div class="cursor-pointer" @click="tab = 'skills'">
                <ResourceCard
                  title="提供的 Skill"
                  :description="`${skills.length} 个 Skill · 点击查看 Skills 页签`"
                  :icon="SparklesIcon"
                />
              </div>
            </div>
          </div>
        </TabsContent>

        <!-- 启动配置 -->
        <TabsContent value="startup" class="mt-3">
          <FormSection
            title="启动配置"
            description="勾选启动 Adapter 时要启用的 Skill；未勾选的会保持禁用。"
          >
            <div class="space-y-2">
              <label
                v-for="skill in skillRows"
                :key="skill.id"
                class="flex items-center gap-2 rounded-md border border-border px-3 py-2 text-sm hover:bg-accent"
              >
                <input
                  type="checkbox"
                  :checked="isStartupSkill(skill)"
                  @change="toggleStartupSkill(skill)"
                />
                <span class="font-medium">{{ skill.name }}</span>
                <span class="font-mono text-xs text-muted-foreground">{{ skill.key }}</span>
                <Badge variant="secondary" class="ml-auto">{{ skill.category }}</Badge>
              </label>
              <p v-if="!skillRows.length" class="text-xs text-muted-foreground">
                该 Adapter 还没有 Skill。
              </p>
            </div>
          </FormSection>
        </TabsContent>

        <!-- Skills -->
        <TabsContent value="skills" class="mt-3">
          <FormSection
            title="该 Adapter 提供的 Skill"
            description="Skill 由 adapter.py 的 @skill 装饰器定义，不允许在平台新增。"
          >
            <DataTable
              :columns="skillColumns"
              :rows="skillRows"
              row-key="id"
              :page-size="8"
              empty-title="该 Adapter 还没有 Skill"
              empty-description="Skill 由 adapter.py 的 @skill 装饰器定义，不允许在平台新增。"
              @row-click="router.push(`/skills/${$event.id}`)"
            >
              <template #cell-name="{ row }">
                <span class="font-medium">{{ row.name }}</span>
              </template>

              <template #cell-key="{ row }">
                <span class="font-mono text-xs text-muted-foreground">{{ row.key }}</span>
              </template>

              <template #cell-category="{ row }">
                <Badge variant="secondary">{{ row.category }}</Badge>
              </template>

              <template #cell-enabled="{ row }">
                <Badge v-if="row.enabled" variant="outline" class="text-status-running">已启用</Badge>
                <Badge v-else variant="outline" class="text-muted-foreground">已禁用</Badge>
              </template>

              <template #cell-updatedAt="{ row }">
                <span class="text-muted-foreground">{{ formatDateTime(row.updatedAt) }}</span>
              </template>
            </DataTable>
          </FormSection>
        </TabsContent>

        <!-- 运行配置 -->
        <TabsContent value="config" class="mt-3">
          <Card>
            <CardHeader>
              <CardTitle>{{ configTitle }}</CardTitle>
              <CardDescription>
                {{ isDirectWeb
                  ? '直连模式：平台只连接你的服务，不托管进程。'
                  : '运行配置由所属 Runtime 定义，此处为只读展示。' }}
              </CardDescription>
            </CardHeader>
            <CardContent class="flex flex-col gap-3">
              <EmptyState
                v-if="!runtime"
                :icon="WorkflowIcon"
                title="没有关联的 Runtime"
                description="请先为该 Adapter 绑定一个 Runtime，再查看运行配置。"
              />

              <template v-else>
                <dl class="grid gap-x-4 gap-y-3 sm:grid-cols-2">
                  <div v-for="row in configRows" :key="row.label" class="min-w-0">
                    <dt class="text-xs text-muted-foreground">{{ row.label }}</dt>
                    <dd
                      class="mt-0.5 break-all"
                      :class="row.mono ? 'font-mono text-xs' : 'text-sm'"
                    >
                      {{ row.value }}
                    </dd>
                    <p v-if="row.note" class="mt-0.5 text-[10px] text-muted-foreground">
                      {{ row.note }}
                    </p>
                  </div>
                </dl>

                <div v-if="envVars.length" class="rounded-lg border border-border">
                  <div class="border-b border-border px-3 py-1.5 text-xs font-medium">环境变量</div>
                  <div class="divide-y divide-border">
                    <div
                      v-for="env in envVars"
                      :key="env.key"
                      class="flex items-center justify-between gap-3 px-3 py-1.5"
                    >
                      <span class="font-mono text-xs">{{ env.key }}</span>
                      <span class="font-mono text-xs text-muted-foreground">{{ env.value }}</span>
                    </div>
                  </div>
                </div>

                <div
                  v-if="runtime.type === 'external_api'"
                  class="rounded-lg border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground"
                >
                  外联连接：平台只连接不托管进程
                </div>

                <div class="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                  <p class="flex items-center gap-1.5 text-xs text-muted-foreground">
                    <KeyRoundIcon class="size-3.5" />
                    运行配置在创建 Adapter 时确定，如需调整请编辑 config/adapters 下的配置文件
                  </p>
                  <div v-if="!isDirectWeb" class="flex items-center gap-2">
                    <Button variant="ghost" size="sm" @click="ensureScaffold">
                      <PackagePlusIcon />
                      初始化插件目录
                    </Button>
                    <Button variant="outline" size="sm" @click="openPluginDir">
                      <FolderOpenIcon />
                      plugin/{{ adapter.name }}
                    </Button>
                  </div>
                </div>
              </template>
            </CardContent>
          </Card>
        </TabsContent>

        <!-- 日志 -->
        <TabsContent value="logs" class="mt-3">
          <Card>
            <CardHeader class="flex items-center justify-between gap-2">
              <div class="min-w-0">
                <CardTitle>运行日志</CardTitle>
                <CardDescription>由该 Adapter 关联任务的日志条目派生</CardDescription>
              </div>
              <div class="flex shrink-0 items-center gap-2">
                <Badge variant="outline" class="text-[10px]">Mock 数据</Badge>
                <Button variant="ghost" size="sm" @click="copyLogs">
                  <CopyIcon />
                  复制全部
                </Button>
                <Button variant="ghost" size="sm" @click="toggleClear">
                  <EraserIcon />
                  {{ logsCleared ? '恢复显示' : '清空显示' }}
                </Button>
              </div>
            </CardHeader>

            <CardContent class="flex flex-col gap-3">
              <div class="flex flex-wrap items-center gap-2">
                <div class="relative min-w-0 flex-1">
                  <SearchIcon class="absolute top-1/2 left-2 size-3.5 -translate-y-1/2 text-muted-foreground" />
                  <Input v-model="logKeyword" class="h-8 pl-7" placeholder="搜索日志内容…" />
                </div>
                <SelectField
                  v-model="logLevel"
                  :options="logLevelOptions"
                  placeholder="全部级别"
                  class="w-32"
                />
              </div>

              <div v-if="filteredLogs.length" class="overflow-hidden rounded-lg border border-border">
                <div class="max-h-96 divide-y divide-border overflow-y-auto">
                  <div
                    v-for="row in filteredLogs"
                    :key="row.id"
                    class="flex items-start gap-2 px-3 py-1.5"
                  >
                    <span class="w-28 shrink-0 font-mono text-xs text-muted-foreground">
                      {{ formatDateTime(row.time) }}
                    </span>
                    <Badge variant="outline" :class="['w-14 shrink-0 justify-center', levelClass(row.level)]">
                      {{ row.level }}
                    </Badge>
                    <span class="min-w-0 flex-1 break-all font-mono text-xs">{{ row.message }}</span>
                  </div>
                </div>
              </div>

              <EmptyState
                v-else
                :icon="ScrollTextIcon"
                :title="logsCleared ? '日志显示已清空' : '没有匹配的日志'"
                :description="
                  logsCleared
                    ? '当前页面已隐藏日志内容，任务记录未受影响。'
                    : '调整关键字或级别筛选后重试。'
                "
                :action-label="logsCleared ? '恢复显示' : undefined"
                @action="toggleClear"
              />
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>

      <!-- 编辑 -->
      <Dialog v-model:open="editOpen">
        <DialogContent class="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>编辑 Adapter</DialogTitle>
            <DialogDescription>
              Runtime、Environment 绑定不在本页修改，请前往对应页面调整。
            </DialogDescription>
          </DialogHeader>

          <div class="grid gap-3">
            <div class="grid gap-1.5">
              <Label for="edit-name">名称</Label>
              <Input id="edit-name" v-model="editForm.name" :aria-invalid="!!editErrors.name" />
              <p v-if="editErrors.name" class="text-xs text-destructive">{{ editErrors.name }}</p>
            </div>

            <div class="grid gap-1.5">
              <Label for="edit-description">描述</Label>
              <Textarea id="edit-description" v-model="editForm.description" :rows="3" />
            </div>

            <div v-if="!isWeb" class="grid gap-1.5">
              <Label for="edit-project-path">项目目录</Label>
              <FolderPicker
                id="edit-project-path"
                v-model="editForm.projectPath"
                placeholder="选择 Adapter 所在文件夹"
              />
              <p v-if="editErrors.projectPath" class="text-xs text-destructive">
                {{ editErrors.projectPath }}
              </p>
            </div>

            <template v-else>
              <div class="grid gap-3 sm:grid-cols-2">
                <div class="grid gap-1.5">
                  <Label for="edit-web-host">主机</Label>
                  <Input
                    id="edit-web-host"
                    v-model="editForm.webHost"
                    class="font-mono text-xs"
                    placeholder="127.0.0.1"
                    :aria-invalid="!!editErrors.webHost"
                  />
                  <p v-if="editErrors.webHost" class="text-xs text-destructive">
                    {{ editErrors.webHost }}
                  </p>
                </div>
                <div class="grid gap-1.5">
                  <Label for="edit-web-port">端口</Label>
                  <Input
                    id="edit-web-port"
                    v-model="editForm.webPort"
                    class="font-mono text-xs"
                    placeholder="9000"
                    :aria-invalid="!!editErrors.webPort"
                  />
                  <p v-if="editErrors.webPort" class="text-xs text-destructive">
                    {{ editErrors.webPort }}
                  </p>
                </div>
              </div>
              <div class="grid gap-1.5">
                <Label for="edit-web-prefix">Prefix</Label>
                <Input id="edit-web-prefix" v-model="editForm.prefix" class="font-mono text-xs" />
              </div>
              <div class="grid gap-1.5">
                <Label for="edit-web-key">API Key</Label>
                <Input id="edit-web-key" v-model="editForm.apiKey" class="font-mono text-xs" />
              </div>
            </template>
          </div>

          <DialogFooter>
            <Button class="mr-auto" variant="outline" size="sm" @click="editOpen = false"><ArrowLeftIcon /></Button>
            <Button size="sm" @click="saveEdit">保存</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <AdapterDeleteDialog
        :open="deleteOpen"
        :name="adapter.name"
        :skill-count="skills.length"
        :busy="deleting"
        @update:open="deleteOpen = $event"
        @trash="doDelete('trash')"
        @delete="doDelete('delete')"
      />
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  BlocksIcon,
  CircleAlertIcon,
  CopyIcon,
  DownloadIcon,
  FileTextIcon,
  MoreHorizontalIcon,
  PencilIcon,
  PlayIcon,
  PlusIcon,
  RefreshCwIcon,
  SparklesIcon,
  SquareIcon,
  Trash2Icon,
  ArrowLeftIcon,
} from '@lucide/vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import SkillDisableDialog from '@/components/common/SkillDisableDialog.vue'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import PageHeader from '@/components/common/PageHeader.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import DataTable from '@/components/common/DataTable.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import SelectField from '@/components/common/SelectField.vue'
import type { DataColumn } from '@/components/common/types'
import { useCatalogStore } from '@/stores/catalog'
import { SKILL_CATEGORIES, type Skill, type SkillOutput, type SkillParameter, type SkillParamType } from '@/types'
import { buildSkillMd } from '@/lib/skillMd'
import { renderMarkdown } from '@/lib/markdown'
import { copyText, downloadText, formatDateTime, formatDuration, prettyJson, uid } from '@/lib/utils'
import { invokeComposite, invokeSkill } from '@/lib/backend-api'
import { toast } from 'vue-sonner'

const route = useRoute()
const router = useRouter()
const catalog = useCatalogStore()

/* ───────────────────────── 基础数据 ───────────────────────── */

const skill = computed(() => catalog.skillById(String(route.params.id)))
const adapter = computed(() => (skill.value ? catalog.adapterById(skill.value.adapterId) : undefined))
const skillAdapterStopped = computed(() => {
  if (!skill.value || skill.value.type !== 'single') return false
  return !!adapter.value && adapter.value.status !== 'ready'
})
const environment = computed(() =>
  adapter.value ? catalog.environmentById(adapter.value.environmentId) : undefined,
)

const EXEC_MODE_LABEL: Record<'sync' | 'async', string> = {
  sync: '同步调用',
  async: '异步任务',
}

/* ───────────────────────── 顶部操作 ───────────────────────── */

const lastSkillOpen = ref(false)
const lastSkillTarget = ref<Skill | null>(null)

async function toggleSkillEnabled() {
  const current = skill.value
  if (!current) return
  const value = !current.enabled

  // 关闭最后一个启用的单点 Skill → 会停止整个 Adapter，先确认
  if (
    !value &&
    current.type === 'single' &&
    catalog.enabledSkillCountOfAdapter(current.adapterId) <= 1
  ) {
    lastSkillTarget.value = current
    lastSkillOpen.value = true
    return
  }

  // 启用该 Adapter 的第一个 Skill → 顺带把 Adapter 拉起来
  if (
    value &&
    current.type === 'single' &&
    catalog.enabledSkillCountOfAdapter(current.adapterId) === 0
  ) {
    // adapter 未运行时，不允许从 skill 页面启动
    const adapter = catalog.adapters.find((a) => a.id === current.adapterId)
    if (adapter && adapter.status !== 'ready') {
      toast.error('Adapter 未启动', {
        description: `请先到 Adapter 页面启动 ${adapter.name}，再启用 Skill`,
      })
      return
    }
    const res = await catalog.enableSkillAndStartAdapter(current.adapterId, current.id)
    if (!res.ok) {
      toast.error('启用失败', { description: res.error })
      return
    }
    if (!res.started) {
      toast.warning('Skill 已启用，但 Adapter 启动失败', {
        description: res.error || '请到 Adapter 详情查看日志',
      })
      return
    }
    toast.success('已启用 Skill 并启动 Adapter', { description: current.name })
    return
  }

  await applyToggle(current)
}

async function applyToggle(current: Skill) {
  const ok = await catalog.toggleSkill(current.id)
  if (!ok) {
    toast.error('切换失败', { description: '写入配置失败，请确认 Host API 可用' })
    return
  }
  const enabled = catalog.skillById(current.id)?.enabled
  if (enabled) toast.success('Skill 已启用', { description: current.name })
  else toast.success('Skill 已禁用', { description: '禁用后调用会返回 SKILL_DISABLED' })
}

async function confirmLastSkillOff() {
  const target = lastSkillTarget.value
  if (!target) return
  const ok = await catalog.disableSkillAndStopAdapter(target.adapterId, target.id)
  lastSkillOpen.value = false
  lastSkillTarget.value = null
  if (!ok) {
    toast.error('关闭失败', { description: catalog.lastError || '写入配置失败，请确认 Host API 可用' })
    return
  }
  toast.success('已关闭并停止 Adapter', { description: `${target.name} 是最后一个启用的 Skill` })
}

/* 编辑基本信息 */
const editOpen = ref(false)
const editForm = reactive({ name: '', description: '', category: '', version: '' })
const editErrors = reactive<Record<string, string>>({})

const categoryOptions = computed(() => {
  const current = skill.value?.category
  const pool = current && !SKILL_CATEGORIES.includes(current) ? [...SKILL_CATEGORIES, current] : SKILL_CATEGORIES
  return pool.map((item) => ({ label: item, value: item }))
})

function clearErrors(bag: Record<string, string>) {
  for (const key of Object.keys(bag)) delete bag[key]
}

function openEdit() {
  const current = skill.value
  if (!current) return
  editForm.name = current.name
  editForm.description = current.description
  editForm.category = current.category
  editForm.version = current.version
  clearErrors(editErrors)
  editOpen.value = true
}

function saveEdit() {
  const current = skill.value
  if (!current) return
  clearErrors(editErrors)
  if (!editForm.name.trim()) editErrors.name = '请填写 Skill 名称'
  if (!editForm.description.trim()) editErrors.description = '请填写 Skill 描述'
  if (!editForm.version.trim()) editErrors.version = '请填写版本号'
  if (Object.keys(editErrors).length) {
    toast.error('请检查基本信息填写')
    return
  }
  catalog.updateSkill(current.id, {
    name: editForm.name.trim(),
    description: editForm.description.trim(),
    category: editForm.category || current.category,
    version: editForm.version.trim(),
  })
  editOpen.value = false
  toast.success('基本信息已保存', { description: 'SKILL.md 会按新元数据重新生成' })
}

/** 复制：平台不提供 Skill 复制，统一通过 adapter.py 调整 */

/* 删除 */
const deleteOpen = ref(false)

function confirmDelete() {
  const current = skill.value
  if (!current) return
  catalog.deleteSkill(current.id)
  deleteOpen.value = false
  toast.success('Skill 已删除', { description: current.name })
  router.push('/skills')
}

/* ───────────────────────── Tab 1：基本信息 ───────────────────────── */

interface InfoRow {
  label: string
  value: string
  mono?: boolean
  to?: string
}

const basicInfo = computed<InfoRow[]>(() => {
  const current = skill.value
  if (!current) return []
  return [
    { label: 'Skill ID', value: current.key, mono: true },
    { label: '名称', value: current.name },
    { label: '描述', value: current.description },
    { label: '分类', value: current.category },
    {
      label: '所属 Adapter',
      value: adapter.value?.name ?? '未关联 Adapter',
      to: `/adapters/${current.adapterId}`,
    },
    { label: '版本', value: `v${current.version}` },
    { label: '执行模式', value: EXEC_MODE_LABEL[current.execution.mode] },
    { label: '超时', value: `${current.execution.timeoutSeconds} 秒` },
    { label: '最大并发', value: String(current.execution.maxConcurrency) },
    { label: '任务排队', value: current.execution.queueEnabled ? '已开启' : '已关闭' },
    { label: '创建时间', value: formatDateTime(current.createdAt) },
    { label: '更新时间', value: formatDateTime(current.updatedAt) },
  ]
})

/* ───────────────────────── Tab 2 / 3：输入参数与输出定义 ───────────────────────── */

const PARAM_TYPE_OPTIONS: { label: string; value: SkillParamType }[] = [
  { label: 'string（文本）', value: 'string' },
  { label: 'number（数字）', value: 'number' },
  { label: 'boolean（布尔）', value: 'boolean' },
  { label: 'object（对象）', value: 'object' },
  { label: 'array（数组）', value: 'array' },
  { label: 'file（文件路径）', value: 'file' },
  { label: 'image（图片路径）', value: 'image' },
]

const paramColumns: DataColumn[] = [
  { key: 'name', label: '参数名称' },
  { key: 'type', label: '类型', width: '120px' },
  { key: 'required', label: '必填', width: '88px', align: 'center' },
  { key: 'defaultValue', label: '默认值', width: '160px' },
  { key: 'description', label: '描述', wrap: true },
  { key: 'actions', label: '操作', width: '64px', align: 'right' },
]

const outputColumns: DataColumn[] = [
  { key: 'name', label: '输出名称' },
  { key: 'type', label: '类型', width: '120px' },
  { key: 'description', label: '描述', wrap: true },
  { key: 'example', label: '示例', wrap: true },
  { key: 'actions', label: '操作', width: '64px', align: 'right' },
]

const paramRows = computed<Record<string, unknown>[]>(() =>
  (skill.value?.parameters ?? []).map((item) => ({ ...item })),
)

const outputRows = computed<Record<string, unknown>[]>(() =>
  (skill.value?.outputs ?? []).map((item) => ({ ...item })),
)

/* 参数 Dialog */
const paramOpen = ref(false)
const paramEditingId = ref<string | null>(null)
const paramForm = reactive({
  name: '',
  type: 'string' as string,
  required: false,
  defaultValue: '',
  description: '',
})
const paramErrors = reactive<Record<string, string>>({})

function openCreateParam() {
  paramEditingId.value = null
  paramForm.name = ''
  paramForm.type = 'string'
  paramForm.required = false
  paramForm.defaultValue = ''
  paramForm.description = ''
  clearErrors(paramErrors)
  paramOpen.value = true
}

function openEditParam(row: Record<string, unknown>) {
  const target = row as unknown as SkillParameter
  paramEditingId.value = target.id
  paramForm.name = target.name
  paramForm.type = target.type
  paramForm.required = target.required
  paramForm.defaultValue = target.defaultValue ?? ''
  paramForm.description = target.description
  clearErrors(paramErrors)
  paramOpen.value = true
}

function saveParam() {
  const current = skill.value
  if (!current) return
  const editingId = paramEditingId.value
  clearErrors(paramErrors)

  const name = paramForm.name.trim()
  if (!name) paramErrors.name = '请填写参数名称'
  else if (/\s/.test(name)) paramErrors.name = '参数名称不能包含空格'
  else if (current.parameters.some((item) => item.name === name && item.id !== editingId))
    paramErrors.name = '参数名称已存在'
  if (!paramForm.type) paramErrors.type = '请选择参数类型'

  if (Object.keys(paramErrors).length) {
    toast.error('参数校验未通过')
    return
  }

  const payload: SkillParameter = {
    id: editingId ?? uid('param'),
    name,
    type: paramForm.type as SkillParamType,
    required: paramForm.required,
    defaultValue: paramForm.defaultValue.trim() === '' ? null : paramForm.defaultValue,
    description: paramForm.description.trim(),
  }

  const parameters = editingId
    ? current.parameters.map((item) => (item.id === editingId ? payload : item))
    : [...current.parameters, payload]

  catalog.updateSkill(current.id, { parameters })
  paramOpen.value = false
  toast.success(editingId ? '参数已更新' : '参数已新增', { description: payload.name })
}

function removeParam(row: Record<string, unknown>) {
  const current = skill.value
  if (!current) return
  const target = row as unknown as SkillParameter
  catalog.updateSkill(current.id, {
    parameters: current.parameters.filter((item) => item.id !== target.id),
  })
  toast.success('参数已删除', { description: target.name })
}

/* 输出 Dialog */
const outputOpen = ref(false)
const outputEditingId = ref<string | null>(null)
const outputForm = reactive({
  name: '',
  type: 'string' as string,
  description: '',
  example: '',
})
const outputErrors = reactive<Record<string, string>>({})

function openCreateOutput() {
  outputEditingId.value = null
  outputForm.name = ''
  outputForm.type = 'string'
  outputForm.description = ''
  outputForm.example = ''
  clearErrors(outputErrors)
  outputOpen.value = true
}

function openEditOutput(row: Record<string, unknown>) {
  const target = row as unknown as SkillOutput
  outputEditingId.value = target.id
  outputForm.name = target.name
  outputForm.type = target.type
  outputForm.description = target.description
  outputForm.example = target.example
  clearErrors(outputErrors)
  outputOpen.value = true
}

function saveOutput() {
  const current = skill.value
  if (!current) return
  const editingId = outputEditingId.value
  clearErrors(outputErrors)

  const name = outputForm.name.trim()
  if (!name) outputErrors.name = '请填写输出名称'
  else if (/\s/.test(name)) outputErrors.name = '输出名称不能包含空格'
  else if (current.outputs.some((item) => item.name === name && item.id !== editingId))
    outputErrors.name = '输出名称已存在'
  if (!outputForm.type) outputErrors.type = '请选择输出类型'

  if (Object.keys(outputErrors).length) {
    toast.error('输出定义校验未通过')
    return
  }

  const payload: SkillOutput = {
    id: editingId ?? uid('output'),
    name,
    type: outputForm.type as SkillParamType,
    description: outputForm.description.trim(),
    example: outputForm.example.trim(),
  }

  const outputs = editingId
    ? current.outputs.map((item) => (item.id === editingId ? payload : item))
    : [...current.outputs, payload]

  catalog.updateSkill(current.id, { outputs })
  outputOpen.value = false
  toast.success(editingId ? '输出定义已更新' : '输出定义已新增', { description: payload.name })
}

function removeOutput(row: Record<string, unknown>) {
  const current = skill.value
  if (!current) return
  const target = row as unknown as SkillOutput
  catalog.updateSkill(current.id, {
    outputs: current.outputs.filter((item) => item.id !== target.id),
  })
  toast.success('输出定义已删除', { description: target.name })
}

/* ───────────────────────── Tab 4：SKILL.md ───────────────────────── */

const generatedAt = ref(new Date())

/** SKILL.md 只能由元数据生成，页面不提供任何手改入口 */
const mdText = computed(() => {
  const current = skill.value
  if (!current) return ''
  return buildSkillMd({
    skill: current,
    adapter: adapter.value,
    environment: environment.value,
    allSkills: catalog.skills,
    generatedAt: generatedAt.value,
  })
})

const mdHtml = computed(() => renderMarkdown(mdText.value))

const mdSummary = computed<InfoRow[]>(() => {
  const current = skill.value
  if (!current) return []
  return [
    { label: 'Skill ID', value: current.key, mono: true },
    { label: '名称', value: current.name },
    { label: '分类', value: current.category },
    { label: '版本', value: `v${current.version}` },
    { label: '执行模式', value: EXEC_MODE_LABEL[current.execution.mode] },
    { label: 'Adapter', value: adapter.value?.name ?? '—' },
    {
      label: 'Environment',
      value: environment.value
        ? `${environment.value.name}（Python ${environment.value.pythonVersion}）`
        : '沿用 Runtime 配置',
    },
  ]
})

async function copyMd() {
  const ok = await copyText(mdText.value)
  if (ok) toast.success('SKILL.md 已复制到剪贴板')
  else toast.error('复制失败', { description: '请手动选择预览内容复制' })
}

function downloadMd() {
  const current = skill.value
  if (!current) return
  downloadText(`${current.key}.md`, mdText.value)
  toast.success('已下载 SKILL.md', { description: `${current.key}.md` })
}

function regenerate() {
  generatedAt.value = new Date()
  toast.success('已根据最新元数据重新生成', { description: '生成时间已刷新' })
}

/* ───────────────────────── Tab 5：调用测试 ───────────────────────── */

interface InvokeEnvelope {
  success: boolean
  request_id?: string
  adapter_id?: string | null
  skill_id?: string
  data?: unknown
  error?: { code: string; message: string; details?: unknown; retryable?: boolean } | null
  metadata?: { duration_ms?: number; created_at?: string; mock?: boolean }
}

const invokeValues = reactive<Record<string, string | boolean>>({})
const invokeErrors = reactive<Record<string, string>>({})
const invoking = ref(false)
const invokeResult = ref<InvokeEnvelope | null>(null)
const lastPayload = ref<Record<string, unknown> | null>(null)

function getText(name: string): string {
  const value = invokeValues[name]
  return typeof value === 'string' ? value : ''
}

function setText(name: string, value: string | number) {
  invokeValues[name] = String(value)
}

function getBool(name: string): boolean {
  return invokeValues[name] === true
}

function setBool(name: string, value: boolean) {
  invokeValues[name] = value
}

/** 元数据变化时补齐 / 清理表单字段，已填写的值尽量保留 */
function syncInvokeForm() {
  const current = skill.value
  if (!current) return
  const names = new Set(current.parameters.map((item) => item.name))
  for (const key of Object.keys(invokeValues)) {
    if (!names.has(key)) delete invokeValues[key]
  }
  for (const parameter of current.parameters) {
    if (parameter.name in invokeValues) continue
    if (parameter.type === 'boolean') invokeValues[parameter.name] = parameter.defaultValue === 'true'
    else invokeValues[parameter.name] = parameter.defaultValue ?? ''
  }
}

watch(
  () => skill.value?.parameters.map((item) => `${item.id}:${item.name}`).join('|') ?? '',
  () => {
    clearErrors(invokeErrors)
    syncInvokeForm()
  },
  { immediate: true },
)

/** 组装请求参数；顺带完成必填校验与 JSON 解析 */
function resolveParams(): Record<string, unknown> | null {
  const current = skill.value
  if (!current) return null
  clearErrors(invokeErrors)
  const payload: Record<string, unknown> = {}
  let valid = true

  for (const parameter of current.parameters) {
    if (parameter.type === 'boolean') {
      payload[parameter.name] = getBool(parameter.name)
      continue
    }

    const text = getText(parameter.name).trim()
    if (!text) {
      if (parameter.required) {
        invokeErrors[parameter.name] = '该参数为必填'
        valid = false
      }
      continue
    }

    if (parameter.type === 'number') {
      const parsed = Number(text)
      if (Number.isNaN(parsed)) {
        invokeErrors[parameter.name] = '需要填写数字'
        valid = false
      } else {
        payload[parameter.name] = parsed
      }
      continue
    }

    if (parameter.type === 'array' || parameter.type === 'object') {
      try {
        payload[parameter.name] = JSON.parse(text)
      } catch {
        invokeErrors[parameter.name] = 'JSON 格式不正确'
        valid = false
      }
      continue
    }

    payload[parameter.name] = text
  }

  return valid ? payload : null
}

async function runInvoke() {
  const current = skill.value
  if (!current || invoking.value) return

  const params = resolveParams()
  if (!params) {
    toast.error('参数校验未通过', { description: '请检查必填项与 JSON 格式' })
    return
  }

  if (current.type === 'composite') {
    const skillMap: Record<string, string> = {}
    for (const item of catalog.skills) {
      if (item.type === 'single') skillMap[item.id] = item.key
    }
    invoking.value = true
    lastPayload.value = params
    try {
      const res = await invokeComposite(current.id, params, skillMap)
      const envelope = res.envelope as InvokeEnvelope
      invokeResult.value = envelope
      if (envelope?.success) {
        toast.success('组合执行成功', { description: `${current.steps?.length ?? 0} 步全部完成` })
      } else {
        toast.error('组合执行失败', { description: envelope?.error?.message ?? '未知错误' })
      }
      await catalog.loadAll()
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err)
      invokeResult.value = {
        success: false,
        data: null,
        error: { code: 'REQUEST_FAILED', message },
        metadata: {},
      }
      toast.error('组合执行失败', { description: `${message}（确认 Controller 已启动）` })
    } finally {
      invoking.value = false
    }
    return
  }

  if (!current.adapterId) {
    toast.error('该 Skill 没有关联 Adapter')
    return
  }

  invoking.value = true
  lastPayload.value = params
  try {
    const res = await invokeSkill(current.key, current.adapterId, params)
    const envelope = res.envelope as InvokeEnvelope
    invokeResult.value = envelope
    if (envelope?.success) {
      toast.success('调用成功', { description: `耗时 ${formatDuration(envelope.metadata?.duration_ms)}` })
    } else {
      toast.error('调用失败', { description: envelope?.error?.message ?? '未知错误' })
    }
    await catalog.loadAll()
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err)
    invokeResult.value = {
      success: false,
      data: null,
      error: { code: 'REQUEST_FAILED', message },
      metadata: {},
    }
    toast.error('调用失败', {
      description: `${message}（确认 Controller 已启动）`,
    })
  } finally {
    invoking.value = false
  }
}

const adapterReady = computed(() => adapter.value?.status === 'ready')
</script>

<template>
  <div class="flex flex-col gap-4">
    <EmptyState
      v-if="!skill"
      :icon="SparklesIcon"
      title="Skill 不存在或已被删除"
      description="该 Skill 可能已被删除，或链接中的 ID 有误。"
      action-label="返回列表"
      @action="router.push('/skills')"
    />

    <template v-else>
      <PageHeader :title="skill.name" :description="skill.description" :back="true">
        <template #meta>
          <Button
            variant="secondary"
            size="xs"
            @click="router.push(`/adapters/${skill.adapterId}`)"
          >
            <BlocksIcon />
            {{ adapter?.name ?? '未关联 Adapter' }}
          </Button>
          <Badge variant="secondary">{{ skill.category }}</Badge>
          <span class="text-xs text-muted-foreground">v{{ skill.version }}</span>
          <Badge :variant="skill.enabled ? 'default' : 'outline'">
            {{ skill.enabled
              ? '已启用'
              : skillAdapterStopped
                ? 'Adapter 未运行'
                : '已禁用' }}
          </Badge>
        </template>

        <template #actions>
          <Button
            variant="ghost"
            size="icon-sm"
            :aria-label="skill.enabled ? '停用该 Skill' : '启用该 Skill'"
            :title="skill.enabled ? '停用该 Skill' : '启用该 Skill'"
            @click="toggleSkillEnabled"
          >
            <SquareIcon v-if="skill.enabled" />
            <PlayIcon v-else />
          </Button>
          <Button v-if="skill.type === 'composite'" variant="outline" size="sm" @click="openEdit">
            <PencilIcon />
            编辑
          </Button>
          <Button
            v-if="skill.type === 'composite'"
            variant="outline"
            size="sm"
            class="text-destructive hover:text-destructive"
            @click="deleteOpen = true"
          >
            <Trash2Icon />
            删除
          </Button>
        </template>
      </PageHeader>

      <Tabs default-value="basic">
        <TabsList variant="line">
          <TabsTrigger value="basic">基本信息</TabsTrigger>
          <TabsTrigger value="params">
            输入参数
            <span class="text-xs tabular text-muted-foreground">{{ skill.parameters.length }}</span>
          </TabsTrigger>
          <TabsTrigger value="outputs">
            输出定义
            <span class="text-xs tabular text-muted-foreground">{{ skill.outputs.length }}</span>
          </TabsTrigger>
          <TabsTrigger value="md">SKILL.md</TabsTrigger>
          <TabsTrigger v-if="skill.type === 'composite'" value="flow">
            编排链路
            <span class="text-xs tabular text-muted-foreground">{{ skill.steps?.length ?? 0 }}</span>
          </TabsTrigger>
          <TabsTrigger value="test">调用测试</TabsTrigger>
        </TabsList>

        <!-- 组合 Skill 的编排链路（只读） -->
        <TabsContent v-if="skill.type === 'composite'" value="flow">
          <div class="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
            <Card>
              <CardHeader class="pb-2">
                <CardTitle>编排步骤</CardTitle>
                <CardDescription>由平台按顺序执行，Agent 无需关心中间步骤。</CardDescription>
              </CardHeader>
              <CardContent class="flex flex-col gap-3">
                <div
                  v-for="(s, idx) in skill.steps ?? []"
                  :key="s.id"
                  class="rounded-lg border border-border p-3"
                >
                  <div class="flex flex-wrap items-center gap-2">
                    <Badge variant="secondary" class="text-[10px]">第 {{ idx + 1 }} 步</Badge>
                    <span class="text-sm font-medium">
                      {{ catalog.skillById(s.skillId)?.name ?? s.skillId }}
                    </span>
                    <code class="text-[10px] text-muted-foreground">{{ s.id }}</code>
                  </div>
                  <p v-if="s.note" class="mt-1 text-xs text-muted-foreground">{{ s.note }}</p>
                  <ul class="mt-2 flex flex-col gap-0.5">
                    <li v-for="(v, k) in s.bindings" :key="k" class="text-xs">
                      <code class="font-mono">{{ k }}</code>
                      <span class="text-muted-foreground"> ← </span>
                      <code class="font-mono text-primary">{{ v || '（空）' }}</code>
                    </li>
                  </ul>
                </div>
              </CardContent>
            </Card>

            <Card class="self-start">
              <CardHeader class="pb-2">
                <CardTitle>返回字段来源</CardTitle>
              </CardHeader>
              <CardContent class="flex flex-col gap-2">
                <div v-for="r in skill.returns ?? []" :key="r.name" class="flex flex-wrap items-center gap-2 text-sm">
                  <code class="font-mono text-xs">{{ r.name }}</code>
                  <span class="text-xs text-muted-foreground">{{ r.type }}</span>
                  <span class="text-muted-foreground">←</span>
                  <code class="font-mono text-xs text-primary">{{ r.from }}</code>
                </div>
                <p v-if="!skill.returns?.length" class="text-xs text-muted-foreground">未定义返回字段</p>
              </CardContent>
            </Card>
          </div>
        </TabsContent>

        <!-- 1. 基本信息 -->
        <TabsContent value="basic">
          <Card class="gap-0">
            <CardHeader class="border-b border-border pb-3">
              <CardTitle class="text-sm">Skill 元数据</CardTitle>
              <CardDescription>元数据是能力的唯一可信来源，SKILL.md 由它自动生成。</CardDescription>
            </CardHeader>

            <dl class="divide-y divide-border">
              <div v-for="row in basicInfo" :key="row.label" class="flex items-start gap-3 px-4 py-2">
                <dt class="w-24 shrink-0 text-xs leading-5 text-muted-foreground">{{ row.label }}</dt>
                <dd class="min-w-0 flex-1">
                  <code
                    v-if="row.mono"
                    class="rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-foreground"
                  >
                    {{ row.value }}
                  </code>
                  <RouterLink
                    v-else-if="row.to"
                    :to="row.to"
                    class="font-medium text-primary hover:underline"
                  >
                    {{ row.value }}
                  </RouterLink>
                  <span v-else class="break-words leading-5">{{ row.value }}</span>
                </dd>
              </div>
            </dl>

            <div class="border-t border-border px-4 pt-3">
              <p class="text-xs leading-5 text-muted-foreground">
                调用入口
                <code class="ml-1 rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-foreground">
                  POST /v1/skills/{{ skill.key }}/execute
                </code>
              </p>
            </div>
          </Card>
        </TabsContent>

        <!-- 2. 输入参数 -->
        <TabsContent value="params">
          <Card class="gap-3">
            <div class="flex items-start justify-between gap-3 px-4">
              <div class="min-w-0">
                <p class="font-medium">输入参数</p>
                <p class="text-xs text-muted-foreground">
                  <template v-if="skill.type === 'single'">
                    单点 Skill 只读：参数由 adapter.py 的 @skill 函数签名定义；
                    修改后到 Adapter 详情点「刷新」即可。
                  </template>
                  <template v-else>
                    参数定义会写入 SKILL.md，并由 Adapter 端按 Schema 再次校验。
                  </template>
                </p>
              </div>
              <Button v-if="skill.type === 'composite'" size="sm" @click="openCreateParam">
                <PlusIcon />
                新增参数
              </Button>
            </div>

            <CardContent>
              <DataTable
                :columns="paramColumns"
                :rows="paramRows"
                row-key="id"
                empty-title="还没有输入参数"
                empty-description="没有参数的 Skill 只能执行固定的行为。"
                :empty-action-label="skill.type === 'composite' ? '新增参数' : undefined"
                @empty-action="skill.type === 'composite' && openCreateParam()"
              >
                <template #cell-name="{ row }">
                  <code class="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">{{ row.name }}</code>
                </template>

                <template #cell-type="{ row }">
                  <Badge variant="outline">{{ row.type }}</Badge>
                </template>

                <template #cell-required="{ row }">
                  <Badge :variant="row.required ? 'secondary' : 'outline'">
                    {{ row.required ? '必填' : '可选' }}
                  </Badge>
                </template>

                <template #cell-defaultValue="{ row }">
                  <code v-if="row.defaultValue" class="font-mono text-xs">{{ row.defaultValue }}</code>
                  <span v-else class="text-muted-foreground">—</span>
                </template>

                <template #cell-description="{ row }">
                  <span class="whitespace-normal text-muted-foreground">{{ row.description || '—' }}</span>
                </template>

                <template #cell-actions="{ row }">
                  <div v-if="skill.type === 'composite'" class="flex justify-end" @click.stop>
                    <DropdownMenu>
                      <DropdownMenuTrigger as-child>
                        <Button variant="ghost" size="icon-sm" aria-label="参数操作">
                          <MoreHorizontalIcon />
                        </Button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end">
                        <DropdownMenuItem @select="openEditParam(row)">
                          <PencilIcon />
                          编辑
                        </DropdownMenuItem>
                        <DropdownMenuSeparator />
                        <DropdownMenuItem variant="destructive" @select="removeParam(row)">
                          <Trash2Icon />
                          删除
                        </DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </div>
                </template>
              </DataTable>
            </CardContent>
          </Card>
        </TabsContent>

        <!-- 3. 输出定义 -->
        <TabsContent value="outputs">
          <Card class="gap-3">
            <div class="flex items-start justify-between gap-3 px-4">
              <div class="min-w-0">
                <p class="font-medium">输出定义</p>
                <p class="text-xs text-muted-foreground">
                  <template v-if="skill.type === 'single'">
                    单点 Skill 只读：返回字段由 @skill 的 returns 定义；
                    修改后到 Adapter 详情点「刷新」即可。
                  </template>
                  <template v-else>
                    声明返回字段与示例，调用测试的 Mock 数据由这些定义生成。
                  </template>
                </p>
              </div>
              <Button v-if="skill.type === 'composite'" size="sm" @click="openCreateOutput">
                <PlusIcon />
                新增输出
              </Button>
            </div>

            <CardContent>
              <DataTable
                :columns="outputColumns"
                :rows="outputRows"
                row-key="id"
                empty-title="还没有输出定义"
                empty-description="建议至少声明一个输出字段，便于 Agent 理解返回结构。"
                :empty-action-label="skill.type === 'composite' ? '新增输出' : undefined"
                @empty-action="skill.type === 'composite' && openCreateOutput()"
              >
                <template #cell-name="{ row }">
                  <code class="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">{{ row.name }}</code>
                </template>

                <template #cell-type="{ row }">
                  <Badge variant="outline">{{ row.type }}</Badge>
                </template>

                <template #cell-description="{ row }">
                  <span class="whitespace-normal text-muted-foreground">{{ row.description || '—' }}</span>
                </template>

                <template #cell-example="{ row }">
                  <code v-if="row.example" class="whitespace-normal break-all font-mono text-xs text-muted-foreground">
                    {{ row.example }}
                  </code>
                  <span v-else class="text-muted-foreground">—</span>
                </template>

                <template #cell-actions="{ row }">
                  <div v-if="skill.type === 'composite'" class="flex justify-end" @click.stop>
                    <DropdownMenu>
                      <DropdownMenuTrigger as-child>
                        <Button variant="ghost" size="icon-sm" aria-label="输出操作">
                          <MoreHorizontalIcon />
                        </Button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end">
                        <DropdownMenuItem @select="openEditOutput(row)">
                          <PencilIcon />
                          编辑
                        </DropdownMenuItem>
                        <DropdownMenuSeparator />
                        <DropdownMenuItem variant="destructive" @select="removeOutput(row)">
                          <Trash2Icon />
                          删除
                        </DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </div>
                </template>
              </DataTable>
            </CardContent>
          </Card>
        </TabsContent>

        <!-- 4. SKILL.md -->
        <TabsContent value="md">
          <div class="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
            <Card class="gap-0 self-start">
              <CardHeader class="border-b border-border pb-3">
                <CardTitle class="text-sm">配置摘要</CardTitle>
                <CardDescription>以下字段是 SKILL.md 的唯一输入</CardDescription>
              </CardHeader>

              <dl class="divide-y divide-border">
                <div v-for="row in mdSummary" :key="row.label" class="flex items-start gap-3 px-4 py-2">
                  <dt class="w-24 shrink-0 text-xs leading-5 text-muted-foreground">{{ row.label }}</dt>
                  <dd class="min-w-0 flex-1">
                    <code
                      v-if="row.mono"
                      class="rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-foreground"
                    >
                      {{ row.value }}
                    </code>
                    <span v-else class="break-words leading-5">{{ row.value }}</span>
                  </dd>
                </div>
              </dl>

              <div class="border-t border-border px-4 pt-3">
                <p class="text-xs leading-5 text-muted-foreground">
                  生成产物只读：可复制 / 下载 / 重新生成，页面不提供手改 Markdown 的入口。
                </p>
              </div>
            </Card>

            <Card class="gap-3">
              <div class="flex flex-wrap items-center justify-between gap-2 px-4">
                <div class="flex items-center gap-2">
                  <FileTextIcon class="text-primary" />
                  <span class="font-medium">SKILL.md</span>
                  <Badge variant="secondary">只读产物</Badge>
                </div>
                <div class="flex items-center gap-2">
                  <Button variant="outline" size="sm" @click="copyMd">
                    <CopyIcon />
                    复制
                  </Button>
                  <Button variant="outline" size="sm" @click="downloadMd">
                    <DownloadIcon />
                    下载
                  </Button>
                  <Button variant="outline" size="sm" @click="regenerate">
                    <RefreshCwIcon />
                    重新生成
                  </Button>
                </div>
              </div>

              <div class="flex flex-wrap items-center gap-2 px-4">
                <Badge variant="outline">
                  <CircleAlertIcon />
                  本文件由 Skill 元数据自动生成，请勿手动编辑
                </Badge>
                <span class="text-xs text-muted-foreground">
                  生成时间：{{ formatDateTime(generatedAt.toISOString()) }}
                </span>
              </div>

              <div class="border-t border-border" />

              <CardContent class="max-h-[70vh] overflow-y-auto">
                <div class="markdown-body" v-html="mdHtml" />
              </CardContent>
            </Card>
          </div>
        </TabsContent>

        <!-- 5. 调用测试 -->
        <TabsContent value="test">
          <div class="grid gap-4 lg:grid-cols-2">
            <Card class="gap-3 self-start">
              <div class="px-4">
                <p class="font-medium">请求参数</p>
                <p class="text-xs text-muted-foreground">
                  表单按输入参数动态生成，默认值已预填；文件类参数填写工作区相对路径。
                </p>
              </div>

              <CardContent class="flex flex-col gap-3">
                <p
                  v-if="!skill.enabled || !adapterReady"
                  class="rounded-lg border border-border bg-muted px-3 py-2 text-xs leading-5 text-muted-foreground"
                >
                  {{
                    skill.enabled
                      ? 'Adapter 当前未就绪，调用会返回 RUNTIME_NOT_READY。'
                      : '该 Skill 已禁用，调用会返回 SKILL_DISABLED。'
                  }}
                </p>

                <p
                  v-if="!skill.parameters.length"
                  class="rounded-lg border border-dashed border-border px-3 py-6 text-center text-xs text-muted-foreground"
                >
                  该 Skill 没有输入参数，可直接发起调用。
                </p>

                <div v-for="parameter in skill.parameters" :key="parameter.id" class="flex flex-col gap-1.5">
                  <div class="flex flex-wrap items-center gap-1.5">
                    <Label :for="`invoke-${parameter.id}`">{{ parameter.name }}</Label>
                    <span v-if="parameter.required" class="text-xs text-destructive">*</span>
                    <code class="rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-muted-foreground">
                      {{ parameter.type }}
                    </code>
                  </div>

                  <Switch
                    v-if="parameter.type === 'boolean'"
                    :model-value="getBool(parameter.name)"
                    @update:model-value="setBool(parameter.name, $event)"
                  />

                  <Textarea
                    v-else-if="parameter.type === 'array' || parameter.type === 'object'"
                    :id="`invoke-${parameter.id}`"
                    :model-value="getText(parameter.name)"
                    rows="3"
                    class="font-mono text-xs"
                    :aria-invalid="!!invokeErrors[parameter.name]"
                    :placeholder="parameter.type === 'array' ? '[]' : '{}'"
                    @update:model-value="setText(parameter.name, $event)"
                  />

                  <Input
                    v-else
                    :id="`invoke-${parameter.id}`"
                    :model-value="getText(parameter.name)"
                    :type="parameter.type === 'number' ? 'number' : 'text'"
                    :aria-invalid="!!invokeErrors[parameter.name]"
                    :placeholder="
                      parameter.type === 'file' || parameter.type === 'image'
                        ? '工作区相对路径'
                        : parameter.description || '请输入'
                    "
                    @update:model-value="setText(parameter.name, $event)"
                  />

                  <p v-if="invokeErrors[parameter.name]" class="text-xs text-destructive">
                    {{ invokeErrors[parameter.name] }}
                  </p>
                  <p v-else-if="parameter.description" class="text-xs text-muted-foreground">
                    {{ parameter.description }}
                  </p>
                </div>
              </CardContent>

              <div class="flex items-center justify-between gap-2 border-t border-border px-4 pt-3">
                <span class="text-xs text-muted-foreground">
                  {{ EXEC_MODE_LABEL[skill.execution.mode] }} · 超时
                  {{ skill.execution.timeoutSeconds }}s
                </span>
                <Button size="sm" :disabled="invoking" @click="runInvoke">
                  <RefreshCwIcon v-if="invoking" class="animate-spin" />
                  <PlayIcon v-else />
                  {{ invoking ? '调用中…' : '发起调用' }}
                </Button>
              </div>
            </Card>

            <Card class="gap-3">
              <div class="flex items-center justify-between gap-2 px-4">
                <div class="flex items-center gap-2">
                  <span class="font-medium">调用结果</span>
                  <Badge v-if="invokeResult" variant="secondary">真实响应</Badge>
                </div>
                <Badge v-if="invokeResult" :variant="invokeResult.success ? 'default' : 'destructive'">
                  {{ invokeResult.success ? '成功' : '失败' }}
                </Badge>
              </div>

              <CardContent v-if="!invokeResult" class="flex flex-col items-center gap-1 py-10 text-center">
                <span class="grid size-10 place-items-center rounded-full bg-muted text-muted-foreground">
                  <PlayIcon />
                </span>
                <p class="mt-2 font-medium">点击发起调用</p>
                <p class="max-w-xs text-xs leading-5 text-muted-foreground">
                  调用会写入一条任务记录，可在「任务记录」页查看完整日志与时间线。
                </p>
              </CardContent>

              <CardContent v-else class="flex flex-col gap-3">
                <div class="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
                  <span class="flex items-center gap-1.5">
                    <span class="text-muted-foreground">执行状态</span>
                    <Badge :variant="invokeResult.success ? 'default' : 'destructive'">
                      {{ invokeResult.success ? '成功' : '失败' }}
                    </Badge>
                  </span>
                  <span class="flex items-center gap-1.5">
                    <span class="text-muted-foreground">耗时</span>
                    <span class="tabular font-medium">
                      {{ formatDuration(invokeResult.metadata?.duration_ms) }}
                    </span>
                  </span>
                  <span class="flex items-center gap-1.5">
                    <span class="text-muted-foreground">request_id</span>
                    <code class="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">
                      {{ invokeResult.request_id ?? '—' }}
                    </code>
                  </span>
                </div>

                <div>
                  <p class="mb-1.5 text-xs text-muted-foreground">请求参数</p>
                  <pre class="rounded-lg bg-foreground/95 p-3 font-mono text-xs leading-5 text-background overflow-x-auto">{{ prettyJson(lastPayload) }}</pre>
                </div>

                <div v-if="invokeResult.success">
                  <p class="mb-1.5 text-xs text-muted-foreground">返回数据</p>
                  <pre class="rounded-lg bg-foreground/95 p-3 font-mono text-xs leading-5 text-background overflow-x-auto">{{ prettyJson(invokeResult.data) }}</pre>
                </div>

                <div
                  v-else-if="invokeResult.error"
                  class="rounded-lg border border-destructive/30 px-3 py-2"
                >
                  <p class="flex items-center gap-1.5 text-xs font-medium text-destructive">
                    <CircleAlertIcon />
                    {{ invokeResult.error.code }}
                  </p>
                  <p class="mt-1 text-xs leading-5 text-muted-foreground">{{ invokeResult.error.message }}</p>
                </div>
              </CardContent>
            </Card>
          </div>
        </TabsContent>
      </Tabs>

      <!-- 编辑基本信息 -->
      <Dialog v-model:open="editOpen">
        <DialogContent class="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>编辑基本信息</DialogTitle>
            <DialogDescription>修改后 SKILL.md 会按新元数据重新生成。</DialogDescription>
          </DialogHeader>

          <div class="flex flex-col gap-3">
            <div class="flex flex-col gap-2">
              <Label for="edit-name">名称</Label>
              <Input
                id="edit-name"
                v-model="editForm.name"
                :aria-invalid="!!editErrors.name"
                placeholder="例如：图片文字识别"
              />
              <p v-if="editErrors.name" class="text-xs text-destructive">{{ editErrors.name }}</p>
            </div>

            <div class="flex flex-col gap-2">
              <Label for="edit-description">描述</Label>
              <Textarea
                id="edit-description"
                v-model="editForm.description"
                rows="3"
                :aria-invalid="!!editErrors.description"
                placeholder="面向 Agent 的能力说明"
              />
              <p v-if="editErrors.description" class="text-xs text-destructive">
                {{ editErrors.description }}
              </p>
            </div>

            <div class="grid gap-3 sm:grid-cols-2">
              <div class="flex flex-col gap-2">
                <Label for="edit-category">分类</Label>
                <SelectField id="edit-category" v-model="editForm.category" :options="categoryOptions" />
              </div>
              <div class="flex flex-col gap-2">
                <Label for="edit-version">版本</Label>
                <Input
                  id="edit-version"
                  v-model="editForm.version"
                  :aria-invalid="!!editErrors.version"
                  placeholder="1.0.0"
                />
                <p v-if="editErrors.version" class="text-xs text-destructive">{{ editErrors.version }}</p>
              </div>
            </div>

            <p class="rounded-lg bg-muted px-3 py-2 text-xs leading-5 text-muted-foreground">
              Skill ID（<code class="font-mono">{{ skill.key }}</code>）是 Agent 调用标识，创建后不可修改。
            </p>
          </div>

          <DialogFooter>
            <Button class="mr-auto" variant="outline" size="sm" @click="editOpen = false"><ArrowLeftIcon /></Button>
            <Button size="sm" @click="saveEdit">保存</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <!-- 输入参数 -->
      <Dialog v-model:open="paramOpen">
        <DialogContent class="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{{ paramEditingId ? '编辑输入参数' : '新增输入参数' }}</DialogTitle>
            <DialogDescription>字段会同时写入 SKILL.md 的参数表。</DialogDescription>
          </DialogHeader>

          <div class="flex flex-col gap-3">
            <div class="grid gap-3 sm:grid-cols-2">
              <div class="flex flex-col gap-2">
                <Label for="param-name">名称</Label>
                <Input
                  id="param-name"
                  v-model="paramForm.name"
                  class="font-mono"
                  :aria-invalid="!!paramErrors.name"
                  placeholder="例如：image_path"
                />
                <p v-if="paramErrors.name" class="text-xs text-destructive">{{ paramErrors.name }}</p>
              </div>

              <div class="flex flex-col gap-2">
                <Label for="param-type">类型</Label>
                <SelectField
                  id="param-type"
                  v-model="paramForm.type"
                  :options="PARAM_TYPE_OPTIONS"
                  placeholder="请选择类型"
                />
                <p v-if="paramErrors.type" class="text-xs text-destructive">{{ paramErrors.type }}</p>
              </div>
            </div>

            <div class="grid gap-3 sm:grid-cols-2">
              <div class="flex flex-col gap-2">
                <Label for="param-default">默认值</Label>
                <Input id="param-default" v-model="paramForm.defaultValue" placeholder="留空表示无默认值" />
                <p class="text-xs text-muted-foreground">留空时存为 null</p>
              </div>

              <div class="flex flex-col gap-2">
                <Label>是否必填</Label>
                <label class="flex h-8 items-center gap-2 text-sm">
                  <Checkbox v-model="paramForm.required" />
                  {{ paramForm.required ? '必填' : '可选' }}
                </label>
              </div>
            </div>

            <div class="flex flex-col gap-2">
              <Label for="param-description">描述</Label>
              <Textarea
                id="param-description"
                v-model="paramForm.description"
                rows="2"
                placeholder="给 Agent 看的参数说明"
              />
            </div>
          </div>

          <DialogFooter>
            <Button class="mr-auto" variant="outline" size="sm" @click="paramOpen = false"><ArrowLeftIcon /></Button>
            <Button size="sm" @click="saveParam">{{ paramEditingId ? '保存' : '新增' }}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <!-- 输出定义 -->
      <Dialog v-model:open="outputOpen">
        <DialogContent class="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{{ outputEditingId ? '编辑输出定义' : '新增输出定义' }}</DialogTitle>
            <DialogDescription>示例值会用于调用测试的 Mock 返回数据。</DialogDescription>
          </DialogHeader>

          <div class="flex flex-col gap-3">
            <div class="grid gap-3 sm:grid-cols-2">
              <div class="flex flex-col gap-2">
                <Label for="output-name">名称</Label>
                <Input
                  id="output-name"
                  v-model="outputForm.name"
                  class="font-mono"
                  :aria-invalid="!!outputErrors.name"
                  placeholder="例如：text"
                />
                <p v-if="outputErrors.name" class="text-xs text-destructive">{{ outputErrors.name }}</p>
              </div>

              <div class="flex flex-col gap-2">
                <Label for="output-type">类型</Label>
                <SelectField
                  id="output-type"
                  v-model="outputForm.type"
                  :options="PARAM_TYPE_OPTIONS"
                  placeholder="请选择类型"
                />
                <p v-if="outputErrors.type" class="text-xs text-destructive">{{ outputErrors.type }}</p>
              </div>
            </div>

            <div class="flex flex-col gap-2">
              <Label for="output-description">描述</Label>
              <Textarea
                id="output-description"
                v-model="outputForm.description"
                rows="2"
                placeholder="返回值的含义"
              />
            </div>

            <div class="flex flex-col gap-2">
              <Label for="output-example">示例</Label>
              <Input id="output-example" v-model="outputForm.example" placeholder="例如：识别出的文字" />
            </div>
          </div>

          <DialogFooter>
            <Button class="mr-auto" variant="outline" size="sm" @click="outputOpen = false"><ArrowLeftIcon /></Button>
            <Button size="sm" @click="saveOutput">{{ outputEditingId ? '保存' : '新增' }}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        :model-value="deleteOpen"
        title="删除 Skill"
        confirm-label="删除"
        @update:model-value="deleteOpen = false"
        @confirm="confirmDelete"
      >
        确认删除「{{ skill.name }}」？删除后元数据与 SKILL.md 一并移除，Agent 将无法再调用该能力，此操作不可撤销。
      </ConfirmDialog>

      <SkillDisableDialog
        :open="lastSkillOpen"
        :name="lastSkillTarget?.name"
        @update:open="lastSkillOpen = $event"
        @confirm="confirmLastSkillOff"
      />
    </template>
  </div>
</template>

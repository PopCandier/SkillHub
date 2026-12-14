<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  BanIcon,
  CalendarIcon,
  CircleXIcon,
  CopyIcon,
  EyeIcon,
  RefreshCwIcon,
  RotateCcwIcon,
  SparklesIcon,
  ZapIcon,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import PageHeader from '@/components/common/PageHeader.vue'
import SearchFilter from '@/components/common/SearchFilter.vue'
import StatusBadge from '@/components/common/StatusBadge.vue'
import DataTable from '@/components/common/DataTable.vue'
import type { DataColumn } from '@/components/common/types'
import { useCatalogStore } from '@/stores/catalog'
import { TASK_STATUS_META, TASK_TYPE_LABEL, type Task, type TaskLogEntry, type TaskStatus, type TaskStepTrace } from '@/types'
import { taskById, retryTask, cancelTask, type TaskRecord } from '@/lib/backend-api'
import { cn, copyText, formatDateTime, formatDuration, prettyJson } from '@/lib/utils'
import { toast } from 'vue-sonner'

/** 表格行：Task 关系展开后的扁平结构 */
type TaskRow = Task & { adapterName: string; skillName: string }

const router = useRouter()
const catalog = useCatalogStore()

/* ─────────────── 筛选 ─────────────── */

const keyword = ref('')
const filters = ref({ type: '', status: '', adapterId: '', skillId: '' })
const refreshing = ref(false)

const filterDefs = computed(() => [
  {
    key: 'type',
    placeholder: '任务类型',
    value: filters.value.type,
    options: [
      { label: '全部类型', value: '' },
      ...Object.entries(TASK_TYPE_LABEL).map(([value, label]) => ({ label, value })),
    ],
  },
  {
    key: 'status',
    placeholder: '执行状态',
    value: filters.value.status,
    options: [
      { label: '全部状态', value: '' },
      ...Object.entries(TASK_STATUS_META).map(([value, meta]) => ({ label: meta.label, value })),
    ],
  },
  {
    key: 'adapterId',
    placeholder: '关联 Adapter',
    value: filters.value.adapterId,
    options: [
      { label: '全部 Adapter', value: '' },
      ...catalog.adapters.map((a) => ({ label: a.name, value: a.id })),
    ],
  },
  {
    key: 'skillId',
    placeholder: '关联 Skill',
    value: filters.value.skillId,
    options: [
      { label: '全部 Skill', value: '' },
      ...catalog.skills.map((k) => ({ label: k.name, value: k.key })),
    ],
  },
])

const activeFilterCount = computed(
  () => Object.values(filters.value).filter(Boolean).length + (keyword.value ? 1 : 0),
)

function onFilter(key: string, value: string) {
  filters.value = { ...filters.value, [key]: value }
}

function resetFilters() {
  keyword.value = ''
  filters.value = { type: '', status: '', adapterId: '', skillId: '' }
}

/* ─────────────── 表格数据 ─────────────── */

const columns: DataColumn[] = [
  { key: 'id', label: '任务 ID', sortable: true },
  { key: 'name', label: '任务名称', sortable: true },
  { key: 'type', label: '类型', sortable: true },
  { key: 'adapterName', label: 'Adapter' },
  { key: 'skillName', label: 'Skill' },
  { key: 'status', label: '状态', sortable: true },
  { key: 'startedAt', label: '开始时间', sortable: true },
  { key: 'durationMs', label: '耗时', align: 'right', sortable: true },
  { key: 'actions', label: '', align: 'right', width: '88px' },
]

/** YYYY-MM-DD */
function dayString(offsetDays = 0): string {
  const d = new Date()
  d.setDate(d.getDate() + offsetDays)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

/** 任务按天归档：一天一个文件，界面只选单天 */
const day = ref(dayString(0))

async function loadDay() {
  if (!day.value) return
  await catalog.loadTasks(day.value)
}

const rows = computed(() => {
  const kw = keyword.value.trim().toLowerCase()

  return catalog.tasks
    .filter((t) => {
      if (kw && !t.name.toLowerCase().includes(kw)) return false
      if (filters.value.type && t.type !== filters.value.type) return false
      if (filters.value.status && t.status !== filters.value.status) return false
      if (filters.value.adapterId && t.adapterId !== filters.value.adapterId) return false
      if (filters.value.skillId && t.skillId !== filters.value.skillId) return false
      return true
    })
    .sort((a, b) => new Date(b.startedAt).getTime() - new Date(a.startedAt).getTime())
    .map((t) => ({
      ...t,
      adapterName: t.adapterId ? (catalog.adapterById(t.adapterId)?.name ?? '—') : '—',
      skillName: t.skillId ? (catalog.skillById(t.skillId)?.name ?? '—') : '—',
    }))
})

async function refresh() {
  refreshing.value = true
  try {
    await catalog.loadAll()
    await loadDay()
  } finally {
    refreshing.value = false
  }
  toast.success('已刷新当天记录')
}

onMounted(() => {
  void refresh()
})

/* ─────────────── 详情抽屉 ─────────────── */

const sheetOpen = ref(false)
const selectedId = ref('')

const selectedTask = computed(() => (selectedId.value ? (catalog.taskById(selectedId.value) ?? null) : null))

function openTask(task: Task) {
  selectedId.value = task.id
  sheetOpen.value = true
  if (task.steps?.length) void loadStepTasks(task)
}

/* ─────────────── 组合任务：按 taskId 关联子任务日志 ─────────────── */

/** 当天列表里没有的子任务（跨天时），按 id 从后端补拉 */
const fetchedSteps = ref<Record<string, TaskRecord>>({})

async function loadStepTasks(task: Task) {
  for (const step of task.steps ?? []) {
    if (!step.taskId) continue
    if (catalog.taskById(step.taskId) || fetchedSteps.value[step.taskId]) continue
    try {
      const res = await taskById(step.taskId)
      fetchedSteps.value = { ...fetchedSteps.value, [step.taskId]: res.task }
    } catch {
      /* 子任务可能已被保留期清理，忽略 */
    }
  }
}

function skillName(key: string): string {
  return catalog.skillById(key)?.name ?? key
}

/** 单个步骤的日志：优先取 store 里的子任务，其次取补拉结果 */
function stepLogs(step: TaskStepTrace): TaskLogEntry[] {
  const local = catalog.taskById(step.taskId)
  if (local) return local.logs
  const remote = fetchedSteps.value[step.taskId]
  return (remote?.logs ?? []).map((row) => ({
    time: row.time,
    level: row.level,
    message: row.message,
  }))
}

function stepDuration(step: TaskStepTrace): number | null {
  if (step.durationMs != null) return step.durationMs
  return catalog.taskById(step.taskId)?.durationMs ?? fetchedSteps.value[step.taskId]?.durationMs ?? null
}

function goStepTask(step: TaskStepTrace) {
  if (!step.taskId) return
  if (catalog.taskById(step.taskId)) {
    selectedId.value = step.taskId
    return
  }
  toast.info('该子任务不在当前日期', { description: '跨天的子任务请在对应日期查看' })
}

function skillRouteId(key?: string): string {
  if (!key) return ''
  // 任务记录里的 skillId 是 skill key，路由需要 store 里的 id
  return catalog.skillById(key)?.id ?? key
}

function goSkill(skillId?: string) {
  if (!skillId) return
  sheetOpen.value = false
  router.push(`/skills/${skillRouteId(skillId)}`)
}

async function copyPayload(value: unknown, label: string) {
  const ok = await copyText(prettyJson(value))
  if (ok) toast.success(`${label}已复制`)
  else toast.error('复制失败', { description: '当前浏览器不支持剪贴板访问' })
}

/* ─────────────── 取消 / 强杀 / 重跑 ─────────────── */

const killing = ref(false)

/** 正在执行或排队中的任务才允许取消 */
const canCancel = computed(() =>
  ['pending', 'running'].includes(selectedTask.value?.status ?? ''),
)

async function cancelSelected(force = false) {
  const task = selectedTask.value
  if (!task) return
  if (force && !killing.value) {
    killing.value = true
    try {
      const res = await cancelTask(task.id, true)
      if (!res.ok) toast.error('强杀失败', { description: res.error })
      else toast.warning('已终止 Adapter 进程', { description: '该 Adapter 上所有请求都会失败' })
      await refresh()
    } finally {
      killing.value = false
    }
    return
  }
  const res = await cancelTask(task.id, false)
  if (!res.ok) {
    toast.error('取消失败', { description: res.error })
    return
  }
  toast.success('已请求取消', {
    description: res.mode === 'dequeued' ? '任务还在排队，已直接出队' : '正在执行的 Skill 会尽快退出',
  })
  await refresh()
}

async function retrySelected() {
  const task = selectedTask.value
  if (!task) return
  const res = await retryTask(task.id)
  if (!res.ok) {
    toast.error('无法重跑', { description: res.error })
    return
  }
  toast.success('已重新发起', { description: `新任务 ${res.task?.id ?? ''}` })
  await refresh()
  if (res.task?.id) selectedId.value = res.task.id
}

/** 时间线圆点配色 */
const DOT_CLASS: Record<TaskStatus, string> = {
  pending: 'bg-status-stopped',
  running: 'bg-status-starting',
  success: 'bg-status-running',
  failed: 'bg-status-error',
  cancelled: 'bg-status-stopped',
}

/** 日志级别配色 */
const LEVEL_CLASS: Record<'INFO' | 'WARN' | 'ERROR', string> = {
  INFO: 'text-muted-foreground',
  WARN: 'text-status-starting',
  ERROR: 'text-status-error',
}

function timeLabel(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader title="任务记录" description="查看平台中的执行记录与运行结果。">
      <template #actions>
        <Button variant="outline" size="sm" :disabled="refreshing" @click="refresh">
          <RefreshCwIcon :class="refreshing && 'animate-spin'" />
          刷新
        </Button>
      </template>
    </PageHeader>

    <!-- 单天选择：任务按天归档，一天一个文件 -->
    <div class="flex flex-wrap items-center gap-2">
      <div class="relative">
        <CalendarIcon class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
        <input
          v-model="day"
          type="date"
          aria-label="选择日期"
          class="h-8 rounded-lg border border-input bg-transparent pr-2.5 pl-8 text-xs shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
          @change="loadDay"
        />
      </div>
      <Button variant="ghost" size="sm" :disabled="!day" @click="day = dayString(0); loadDay()">
        今天
      </Button>
      <span v-if="day" class="text-xs text-muted-foreground">
        只展示 {{ day }} 的记录，历史按保留天数自动清理
      </span>
    </div>

    <SearchFilter
      v-model:keyword="keyword"
      :filters="filterDefs"
      :active-count="activeFilterCount"
      placeholder="搜索任务名称…"
      @update:filter="onFilter"
      @reset="resetFilters"
    />

    <DataTable
      :columns="columns"
      :rows="rows"
      row-key="id"
      :page-size="10"
      empty-title="没有匹配的任务"
      empty-description="调整筛选条件，或等待新的执行记录产生。"
      @row-click="openTask($event as TaskRow)"
    >
      <template #cell-id="{ row }">
        <span class="font-mono text-xs text-muted-foreground">{{ row.id }}</span>
      </template>

      <template #cell-name="{ row }">
        <div class="flex items-center gap-1.5">
          <CircleXIcon
            v-if="(row as TaskRow).status === 'failed'"
            class="size-3.5 shrink-0 text-status-error"
          />
          <span class="font-medium">{{ row.name }}</span>
        </div>
      </template>

      <template #cell-type="{ row }">
        <Badge variant="secondary">{{ TASK_TYPE_LABEL[(row as TaskRow).type] }}</Badge>
      </template>

      <template #cell-adapterName="{ row }">
        <button
          v-if="(row as TaskRow).adapterId"
          type="button"
          class="text-primary hover:underline"
          @click.stop="router.push(`/adapters/${(row as TaskRow).adapterId}`)"
        >
          {{ row.adapterName }}
        </button>
        <span v-else class="text-muted-foreground">—</span>
      </template>

      <template #cell-skillName="{ row }">
        <button
          v-if="(row as TaskRow).skillId"
          type="button"
          class="text-primary hover:underline"
          @click.stop="router.push(`/skills/${skillRouteId((row as TaskRow).skillId)}`)"
        >
          {{ row.skillName }}
        </button>
        <span v-else class="text-muted-foreground">—</span>
      </template>

      <template #cell-status="{ row }">
        <StatusBadge
          :meta="TASK_STATUS_META[(row as TaskRow).status]"
          :pulse="(row as TaskRow).status === 'running'"
        />
      </template>

      <template #cell-startedAt="{ row }">
        <span class="text-muted-foreground">{{ formatDateTime((row as TaskRow).startedAt) }}</span>
      </template>

      <template #cell-durationMs="{ row }">
        <span class="tabular-nums text-muted-foreground">{{ formatDuration((row as TaskRow).durationMs) }}</span>
      </template>

      <template #cell-actions="{ row }">
        <div class="flex items-center justify-end" @click.stop>
          <Button variant="ghost" size="sm" @click="openTask(row as TaskRow)">
            <EyeIcon />
            查看
          </Button>
        </div>
      </template>
    </DataTable>

    <Sheet v-model:open="sheetOpen">
      <SheetContent side="right" class="sm:max-w-xl">
        <SheetHeader class="border-b border-border">
          <SheetTitle>任务详情</SheetTitle>
          <SheetDescription>{{ selectedTask?.name ?? '—' }}</SheetDescription>
        </SheetHeader>

        <div v-if="selectedTask" class="flex flex-1 flex-col gap-4 overflow-y-auto px-4 pb-4">
          <!-- 状态 + 类型 + 操作 -->
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <StatusBadge
                :meta="TASK_STATUS_META[selectedTask.status]"
                :pulse="selectedTask.status === 'running'"
              />
              <Badge variant="secondary">{{ TASK_TYPE_LABEL[selectedTask.type] }}</Badge>
              <Badge v-if="selectedTask.async" variant="outline" class="text-[10px]">异步</Badge>
            </div>

            <div class="flex items-center gap-1.5">
              <template v-if="canCancel">
                <Button variant="outline" size="sm" @click="cancelSelected(false)">
                  <BanIcon />
                  取消
                </Button>
                <Button
                  variant="destructive"
                  size="sm"
                  :disabled="killing"
                  title="终止该 Adapter 进程：其上正在执行的请求都会失败"
                  @click="cancelSelected(true)"
                >
                  <ZapIcon />
                  {{ killing ? '终止中…' : '强制终止' }}
                </Button>
              </template>
              <Button
                v-else-if="selectedTask.type !== 'composite' && selectedTask.requestPayload"
                variant="outline"
                size="sm"
                @click="retrySelected"
              >
                <RotateCcwIcon />
                重新执行
              </Button>
            </div>
          </div>

          <!-- 排队 / 中断提示 -->
          <p
            v-if="selectedTask.status === 'pending'"
            class="rounded-lg border border-border bg-muted px-3 py-2 text-xs text-muted-foreground"
          >
            {{
              selectedTask.queueMs
                ? `排队中，前面已等待 ${formatDuration(selectedTask.queueMs)}`
                : '排队中，等待 Adapter 空闲'
            }}
          </p>
          <p
            v-if="selectedTask.interrupted"
            class="rounded-lg border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive"
          >
            该任务因 Controller 重启被中断，可按需重新执行。
          </p>

          <!-- 基本信息 -->
          <div class="grid grid-cols-2 gap-x-4 gap-y-3">
            <div class="min-w-0">
              <p class="text-xs text-muted-foreground">任务 ID</p>
              <p class="mt-0.5 truncate font-mono text-xs">{{ selectedTask.id }}</p>
            </div>
            <div class="min-w-0">
              <p class="text-xs text-muted-foreground">耗时</p>
              <p class="mt-0.5 tabular-nums">{{ formatDuration(selectedTask.durationMs) }}</p>
            </div>
            <div class="min-w-0">
              <p class="text-xs text-muted-foreground">开始时间</p>
              <p class="mt-0.5">{{ formatDateTime(selectedTask.startedAt) }}</p>
            </div>
            <div class="min-w-0">
              <p class="text-xs text-muted-foreground">结束时间</p>
              <p class="mt-0.5">{{ formatDateTime(selectedTask.finishedAt) }}</p>
            </div>
            <div class="min-w-0">
              <p class="text-xs text-muted-foreground">关联 Adapter</p>
              <button
                v-if="selectedTask.adapterId"
                type="button"
                class="mt-0.5 block max-w-full truncate text-left text-primary hover:underline"
                @click="router.push(`/adapters/${selectedTask.adapterId}`)"
              >
                {{ catalog.adapterById(selectedTask.adapterId)?.name ?? selectedTask.adapterId }}
              </button>
              <p v-else class="mt-0.5 text-muted-foreground">—</p>
            </div>
            <div class="min-w-0">
              <p class="text-xs text-muted-foreground">关联 Skill</p>
              <button
                v-if="selectedTask.skillId"
                type="button"
                class="mt-0.5 block max-w-full truncate text-left text-primary hover:underline"
                @click="goSkill(selectedTask.skillId)"
              >
                {{ catalog.skillById(selectedTask.skillId)?.name ?? selectedTask.skillId }}
              </button>
              <p v-else class="mt-0.5 text-muted-foreground">—</p>
            </div>
          </div>

          <!-- 请求参数 -->
          <div class="flex flex-col gap-1.5">
            <div class="flex items-center justify-between">
              <p class="font-medium">请求参数</p>
              <Button
                v-if="selectedTask.requestPayload"
                variant="ghost"
                size="icon-xs"
                aria-label="复制请求参数"
                @click="copyPayload(selectedTask.requestPayload, '请求参数')"
              >
                <CopyIcon />
              </Button>
            </div>
            <pre
              v-if="selectedTask.requestPayload"
              class="overflow-x-auto rounded-lg border border-border bg-muted p-3 font-mono text-xs leading-5 text-foreground"
            >{{ prettyJson(selectedTask.requestPayload) }}</pre>
            <p v-else class="text-xs text-muted-foreground">该任务没有请求参数</p>
          </div>

          <!-- 返回结果 -->
          <div class="flex flex-col gap-1.5">
            <div class="flex items-center justify-between">
              <p class="font-medium">返回结果</p>
              <Button
                v-if="selectedTask.responsePayload"
                variant="ghost"
                size="icon-xs"
                aria-label="复制返回结果"
                @click="copyPayload(selectedTask.responsePayload, '返回结果')"
              >
                <CopyIcon />
              </Button>
            </div>
            <pre
              v-if="selectedTask.responsePayload"
              class="overflow-x-auto rounded-lg border border-border bg-muted p-3 font-mono text-xs leading-5 text-foreground"
            >{{ prettyJson(selectedTask.responsePayload) }}</pre>
            <p v-else class="text-xs text-muted-foreground">该任务没有返回结果</p>
          </div>

          <!-- 错误信息 -->
          <div v-if="selectedTask.error" class="flex flex-col gap-1.5">
            <p class="font-medium">错误信息</p>
            <p class="rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-xs text-destructive">
              {{ selectedTask.error }}
            </p>
          </div>

          <!-- 组合任务的执行链路 + 各步骤日志（按 taskId 关联子任务） -->
          <div v-if="selectedTask.steps?.length" class="flex flex-col gap-2">
            <div class="flex items-center justify-between">
              <p class="font-medium">执行链路</p>
              <span class="text-xs text-muted-foreground">{{ selectedTask.steps.length }} 个步骤</span>
            </div>

            <ol class="flex flex-col gap-2">
              <li
                v-for="(step, i) in selectedTask.steps"
                :key="step.id"
                class="overflow-hidden rounded-lg border border-border"
              >
                <div class="flex flex-wrap items-center gap-2 border-b border-border bg-muted/30 px-3 py-2">
                  <span :class="cn('size-2 shrink-0 rounded-full', DOT_CLASS[step.status])" />
                  <span class="text-xs font-medium">第 {{ i + 1 }} 步</span>
                  <span class="min-w-0 flex-1 truncate text-xs">{{ skillName(step.skillId) }}</span>
                  <Badge variant="outline" class="text-[10px]">
                    {{ TASK_STATUS_META[step.status]?.label ?? step.status }}
                  </Badge>
                  <span class="tabular-nums text-[10px] text-muted-foreground">
                    {{ formatDuration(stepDuration(step)) }}
                  </span>
                  <Button
                    v-if="step.taskId"
                    variant="ghost"
                    size="icon-xs"
                    aria-label="查看子任务"
                    title="查看该步骤的子任务"
                    @click="goStepTask(step)"
                  >
                    <EyeIcon />
                  </Button>
                </div>

                <p v-if="step.error" class="px-3 py-2 text-xs text-destructive">{{ step.error }}</p>

                <div
                  v-if="stepLogs(step).length"
                  class="max-h-48 overflow-auto px-3 py-2 font-mono text-xs"
                >
                  <div
                    v-for="(log, j) in stepLogs(step)"
                    :key="`${log.time}-${j}`"
                    class="flex gap-2 leading-5"
                  >
                    <span class="shrink-0 text-muted-foreground">{{ timeLabel(log.time) }}</span>
                    <span :class="cn('shrink-0 font-medium', LEVEL_CLASS[log.level])">
                      {{ log.level }}
                    </span>
                    <span class="min-w-0 flex-1 break-words" :class="LEVEL_CLASS[log.level]">
                      {{ log.message }}
                    </span>
                  </div>
                </div>
                <p v-else class="px-3 py-2 text-xs text-muted-foreground">
                  {{ step.taskId ? '该步骤没有日志' : '该步骤没有执行' }}
                </p>
              </li>
            </ol>
          </div>

          <!-- 时间线 -->
          <div v-if="!selectedTask.steps?.length" class="flex flex-col gap-1.5">
            <p class="font-medium">时间线</p>
            <ol v-if="selectedTask.timeline.length" class="flex flex-col">
              <li
                v-for="(step, i) in selectedTask.timeline"
                :key="`${step.time}-${i}`"
                class="flex gap-2.5"
              >
                <div class="flex flex-col items-center">
                  <span :class="cn('mt-1.5 size-1.5 shrink-0 rounded-full', DOT_CLASS[step.status])" />
                  <span v-if="i < selectedTask.timeline.length - 1" class="w-px flex-1 bg-border" />
                </div>
                <div class="flex min-w-0 flex-1 items-baseline justify-between gap-2 pb-3">
                  <span class="min-w-0 truncate text-xs">{{ step.title }}</span>
                  <span class="shrink-0 tabular-nums text-[10px] text-muted-foreground">
                    {{ timeLabel(step.time) }}
                  </span>
                </div>
              </li>
            </ol>
            <p v-else class="text-xs text-muted-foreground">暂无时间线记录</p>
          </div>

          <!-- 执行日志（组合任务的日志分散在上面的链路里） -->
          <div v-if="!selectedTask.steps?.length" class="flex flex-col gap-1.5">
            <p class="font-medium">执行日志</p>
            <div v-if="selectedTask.logs.length" class="flex flex-col font-mono text-xs">
              <div
                v-for="(log, i) in selectedTask.logs"
                :key="`${log.time}-${i}`"
                class="flex gap-2 leading-5"
              >
                <span class="shrink-0 text-muted-foreground">{{ timeLabel(log.time) }}</span>
                <span :class="cn('shrink-0 font-medium', LEVEL_CLASS[log.level])">{{ log.level }}</span>
                <span class="min-w-0 flex-1 break-words" :class="LEVEL_CLASS[log.level]">
                  {{ log.message }}
                </span>
              </div>
            </div>
            <p v-else class="text-xs text-muted-foreground">暂无执行日志</p>
          </div>
        </div>

        <SheetFooter class="flex-row justify-end border-t border-border">
          <Button variant="outline" size="sm" @click="sheetOpen = false">关闭</Button>
          <Button v-if="selectedTask?.skillId" size="sm" @click="goSkill(selectedTask.skillId)">
            <SparklesIcon />
            查看 Skill
          </Button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  </div>
</template>

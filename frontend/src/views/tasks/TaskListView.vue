<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  BanIcon,
  CircleXIcon,
  CopyIcon,
  EyeIcon,
  RefreshCwIcon,
  SparklesIcon,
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
import { TASK_STATUS_META, TASK_TYPE_LABEL, type Task, type TaskStatus } from '@/types'
import { cn, copyText, formatDateTime, formatDuration, prettyJson } from '@/lib/utils'
import { toast } from 'vue-sonner'

/** 表格行：Task 关系展开后的扁平结构 */
type TaskRow = Task & { adapterName: string; skillName: string }

const router = useRouter()
const catalog = useCatalogStore()

/* ─────────────── 筛选 ─────────────── */

const keyword = ref('')
const filters = ref({ type: '', status: '', adapterId: '', skillId: '', timeRange: '' })
const refreshing = ref(false)

/** 时间范围 → 毫秒窗口 */
const TIME_WINDOW: Record<string, number> = {
  '1h': 60 * 60 * 1000,
  '24h': 24 * 60 * 60 * 1000,
  '7d': 7 * 24 * 60 * 60 * 1000,
}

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
  {
    key: 'timeRange',
    placeholder: '时间范围',
    value: filters.value.timeRange,
    options: [
      { label: '全部时间', value: '' },
      { label: '最近 1 小时', value: '1h' },
      { label: '最近 24 小时', value: '24h' },
      { label: '最近 7 天', value: '7d' },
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
  filters.value = { type: '', status: '', adapterId: '', skillId: '', timeRange: '' }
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

const rows = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  const windowMs = TIME_WINDOW[filters.value.timeRange] || 0
  const cutoff = windowMs ? Date.now() - windowMs : 0

  return catalog.tasks
    .filter((t) => {
      if (kw && !t.name.toLowerCase().includes(kw)) return false
      if (filters.value.type && t.type !== filters.value.type) return false
      if (filters.value.status && t.status !== filters.value.status) return false
      if (filters.value.adapterId && t.adapterId !== filters.value.adapterId) return false
      if (filters.value.skillId && t.skillId !== filters.value.skillId) return false
      if (cutoff && new Date(t.startedAt).getTime() < cutoff) return false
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
  } finally {
    refreshing.value = false
  }
  toast.success('任务记录已刷新')
}

onMounted(() => {
  void refresh()
})

/* ─────────────── 详情抽屉 ─────────────── */

const sheetOpen = ref(false)
const selectedId = ref('')

/** 始终从 store 取，保证取消任务后状态/日志即时刷新 */
const selectedTask = computed(() => (selectedId.value ? (catalog.taskById(selectedId.value) ?? null) : null))

function openTask(task: Task) {
  selectedId.value = task.id
  sheetOpen.value = true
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

function cancelSelected() {
  const task = selectedTask.value
  if (!task) return
  const ok = catalog.cancelTask(task.id)
  if (ok) toast.success('任务已取消', { description: task.name })
  else toast.error('无法取消该任务', { description: '仅执行中的任务可以取消' })
}

async function copyPayload(value: unknown, label: string) {
  const ok = await copyText(prettyJson(value))
  if (ok) toast.success(`${label}已复制`)
  else toast.error('复制失败', { description: '当前浏览器不支持剪贴板访问' })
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
          <!-- 状态 + 类型 + 取消 -->
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <StatusBadge
                :meta="TASK_STATUS_META[selectedTask.status]"
                :pulse="selectedTask.status === 'running'"
              />
              <Badge variant="secondary">{{ TASK_TYPE_LABEL[selectedTask.type] }}</Badge>
            </div>

            <Button
              v-if="selectedTask.status === 'running'"
              variant="outline"
              size="sm"
              @click="cancelSelected"
            >
              <BanIcon />
              取消任务
            </Button>
          </div>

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
              class="overflow-x-auto rounded-lg bg-foreground/95 p-3 font-mono text-xs leading-5 text-background"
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
              class="overflow-x-auto rounded-lg bg-foreground/95 p-3 font-mono text-xs leading-5 text-background"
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

          <!-- 时间线 -->
          <div class="flex flex-col gap-1.5">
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

          <!-- 执行日志 -->
          <div class="flex flex-col gap-1.5">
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

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ActivityIcon,
  ArrowRightIcon,
  BlocksIcon,
  BoxesIcon,
  CircleAlertIcon,
  ListTodoIcon,
  PlusIcon,
  RefreshCwIcon,
  SparklesIcon,
  WorkflowIcon,
} from '@lucide/vue'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Progress } from '@/components/ui/progress'
import { Separator } from '@/components/ui/separator'
import { Item, ItemContent, ItemDescription, ItemMedia, ItemTitle } from '@/components/ui/item'
import PageHeader from '@/components/common/PageHeader.vue'
import StatCard from '@/components/common/StatCard.vue'
import StatusBadge from '@/components/common/StatusBadge.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import TaskTrendChart from '@/components/common/TaskTrendChart.vue'
import { useCatalogStore } from '@/stores/catalog'
import { ADAPTER_STATUS_META, TASK_STATUS_META } from '@/types'
import { formatDuration, formatFromNow } from '@/lib/utils'
import { fetchSystemMetrics, type SystemMetrics } from '@/lib/host-api'
import { toast } from 'vue-sonner'

const router = useRouter()
const catalog = useCatalogStore()

const recentAdapters = computed(() =>
  [...catalog.adapters]
    .sort((a, b) => new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime())
    .slice(0, 5),
)

/* ───────────────────────── 系统指标（真实采集） ───────────────────────── */

const metrics = ref<SystemMetrics | null>(null)
const metricsError = ref('')
let metricsTimer: ReturnType<typeof setInterval> | null = null

async function loadMetrics() {
  const data = await fetchSystemMetrics()
  if (data?.ok) {
    metrics.value = data
    metricsError.value = ''
  } else {
    metrics.value = null
    metricsError.value = 'Host API 未连接，无法采集系统指标'
  }
}

const resources = computed(() => {
  const m = metrics.value
  return [
    { label: 'CPU 使用率', value: m ? m.cpu.usagePct : null, detail: m ? `${m.cpu.cores} 核` : '' },
    {
      label: '内存使用率',
      value: m ? m.memory.usagePct : null,
      detail: m ? `${(m.memory.usedBytes / 1024 ** 3).toFixed(1)} / ${(m.memory.totalBytes / 1024 ** 3).toFixed(1)} GB` : '',
    },
    {
      label: 'GPU 使用率',
      value: m?.gpu ? m.gpu.usagePct : null,
      detail: m?.gpu ? `${m.gpu.name} · ${m.gpu.memUsedMb}/${m.gpu.memTotalMb} MB` : (m?.gpuError ?? ''),
    },
  ]
})

/** 近 7 天任务量：按任务真实时间戳聚合 */
const trend = computed(() => {
  const days: { day: string; count: number }[] = []
  const now = new Date()
  for (let i = 6; i >= 0; i--) {
    const d = new Date(now)
    d.setDate(now.getDate() - i)
    const key = `${d.getMonth() + 1}/${d.getDate()}`
    const count = catalog.tasks.filter((t) => {
      const td = new Date(t.startedAt)
      return td.getFullYear() === d.getFullYear() && td.getMonth() === d.getMonth() && td.getDate() === d.getDate()
    }).length
    days.push({ day: key, count })
  }
  return days
})

const recentTasks = computed(() => catalog.recentTasks.slice(0, 5))

onMounted(() => {
  loadMetrics()
  metricsTimer = setInterval(loadMetrics, 5000)
})

onBeforeUnmount(() => {
  if (metricsTimer) clearInterval(metricsTimer)
})
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader title="工作台" description="查看 AI 项目、运行环境与 Skill 的整体状态。">
      <template #actions>
        <Button variant="outline" size="sm" @click="toast.success('工作台数据已刷新')">
          <RefreshCwIcon />
          刷新
        </Button>
        <Button size="sm" @click="router.push('/adapters/create')">
          <PlusIcon />
          添加 Adapter
        </Button>
      </template>
    </PageHeader>

    <EmptyState
      v-if="!catalog.adapters.length"
      :icon="BlocksIcon"
      title="还没有接入任何 AI 项目"
      description="添加第一个 Adapter，开始管理你的 AI 项目。"
      action-label="添加 Adapter"
      @action="router.push('/adapters/create')"
    />

    <template v-else>
      <div class="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        <StatCard
          title="Adapter 总数"
          :value="catalog.adapterStats.total"
          :icon="BlocksIcon"
          :hints="[
            { label: '运行中', value: catalog.adapterStats.running, tone: 'running' },
            { label: '已停止', value: catalog.adapterStats.stopped, tone: 'stopped' },
          ]"
        />
        <StatCard
          title="Skill 总数"
          :value="catalog.skillStats.total"
          :icon="SparklesIcon"
          :hints="[
            { label: '已启用', value: catalog.skillStats.enabled, tone: 'running' },
            { label: '已禁用', value: catalog.skillStats.disabled, tone: 'stopped' },
          ]"
        />
        <StatCard
          title="Environment"
          :value="catalog.environmentStats.total"
          :icon="BoxesIcon"
          :hints="[
            { label: '正常', value: catalog.environmentStats.ok, tone: 'running' },
            { label: '异常', value: catalog.environmentStats.abnormal, tone: 'error' },
          ]"
        />
        <StatCard
          title="Runtime"
          :value="catalog.runtimeStats.total"
          :icon="WorkflowIcon"
          :hints="[
            { label: '可用', value: catalog.runtimeStats.available, tone: 'running' },
            { label: '异常', value: catalog.runtimeStats.abnormal, tone: 'error' },
          ]"
        />
      </div>

      <div class="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Card>
          <CardHeader class="flex-row items-center justify-between pb-2">
            <div>
              <CardTitle>最近运行的 Adapter</CardTitle>
              <CardDescription>按最近更新时间排序</CardDescription>
            </div>
            <Button variant="ghost" size="sm" class="text-muted-foreground" @click="router.push('/adapters')">
              查看全部
              <ArrowRightIcon />
            </Button>
          </CardHeader>
          <CardContent class="px-0">
            <div class="divide-y divide-border">
              <Item
                v-for="a in recentAdapters"
                :key="a.id"
                as-child
                class="cursor-pointer rounded-none border-0 px-4"
              >
                <button type="button" class="w-full min-w-0" @click="router.push(`/adapters/${a.id}`)">
                  <ItemMedia variant="icon">
                    <ActivityIcon />
                  </ItemMedia>
                  <ItemContent class="min-w-0">
                    <ItemTitle class="truncate">{{ a.name }}</ItemTitle>
                    <ItemDescription class="truncate">
                      {{ catalog.runtimeById(a.runtimeId)?.name ?? '—' }} · {{ catalog.environmentById(a.environmentId)?.name ?? '未绑定环境' }}
                    </ItemDescription>
                  </ItemContent>
                  <StatusBadge :meta="ADAPTER_STATUS_META[a.status]" />
                  <span class="w-16 shrink-0 text-right text-xs text-muted-foreground">
                    {{ formatFromNow(a.lastStartedAt) }}
                  </span>
                </button>
              </Item>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader class="flex-row items-center justify-between pb-2">
            <CardTitle>系统资源概览</CardTitle>
            <Badge variant="outline" class="text-[10px]">
              {{ metrics ? `真实采集 · ${metrics.cpu.cores} 核` : '未连接' }}
            </Badge>
          </CardHeader>
          <CardContent class="flex flex-col gap-3">
            <div v-for="r in resources" :key="r.label" class="flex flex-col gap-1.5">
              <div class="flex items-center justify-between text-xs">
                <span class="text-muted-foreground">{{ r.label }}</span>
                <span v-if="r.value !== null" class="tabular font-medium">{{ r.value }}%</span>
                <span v-else class="text-[10px] text-muted-foreground">{{ r.detail || '未采集' }}</span>
              </div>
              <Progress :model-value="r.value ?? 0" class="h-1.5" />
              <p v-if="r.detail && r.value !== null" class="truncate text-[10px] text-muted-foreground">{{ r.detail }}</p>
            </div>

            <Separator />

            <div class="flex items-center justify-between text-xs">
              <span class="text-muted-foreground">运行中的 Adapter</span>
              <span class="tabular font-medium">{{ catalog.adapterStats.running }}</span>
            </div>
            <div v-if="metricsError" class="text-[10px] text-muted-foreground">{{ metricsError }}</div>
            <div v-else-if="metrics" class="flex items-center justify-between text-xs">
              <span class="text-muted-foreground">Node / 运行时长</span>
              <span class="tabular text-[10px]">{{ metrics.nodeVersion }} · {{ Math.floor(metrics.uptimeSec / 60) }} 分钟</span>
            </div>

            <div class="rounded-lg border border-border p-3">
              <div class="mb-1 flex items-center justify-between">
                <span class="text-xs font-medium">近 7 天任务量</span>
                <span class="text-[10px] text-muted-foreground">按任务时间聚合</span>
              </div>
              <TaskTrendChart :data="trend" />
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader class="flex-row items-center justify-between pb-2">
          <div>
            <CardTitle>最近任务</CardTitle>
            <CardDescription>Skill 调用与 Adapter 运行记录</CardDescription>
          </div>
          <Button variant="ghost" size="sm" class="text-muted-foreground" @click="router.push('/tasks')">
            查看全部
            <ArrowRightIcon />
          </Button>
        </CardHeader>
        <CardContent class="px-0">
          <div class="divide-y divide-border">
            <button
              v-for="t in recentTasks"
              :key="t.id"
              type="button"
              class="flex w-full items-center gap-3 px-4 py-2 text-left transition-colors hover:bg-muted/50"
              @click="router.push('/tasks')"
            >
              <component
                :is="t.status === 'failed' ? CircleAlertIcon : ListTodoIcon"
                class="size-4 shrink-0"
                :class="t.status === 'failed' ? 'text-status-error' : 'text-muted-foreground'"
              />
              <div class="min-w-0 flex-1">
                <p class="truncate text-sm">{{ t.name }}</p>
                <p class="truncate text-xs text-muted-foreground">{{ t.id }}</p>
              </div>
              <StatusBadge :meta="TASK_STATUS_META[t.status]" />
              <span class="tabular w-14 shrink-0 text-right text-xs text-muted-foreground">
                {{ formatDuration(t.durationMs) }}
              </span>
              <span class="w-16 shrink-0 text-right text-xs text-muted-foreground">
                {{ formatFromNow(t.startedAt) }}
              </span>
            </button>
          </div>
        </CardContent>
      </Card>
    </template>
  </div>
</template>

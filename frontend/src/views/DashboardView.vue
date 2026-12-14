<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  BlocksIcon,
  BoxesIcon,
  BookOpenIcon,
  CpuIcon,
  HardDriveIcon,
  ListTodoIcon,
  MemoryStickIcon,
  MonitorSmartphoneIcon,
  PlusIcon,
  RefreshCwIcon,
  Share2Icon,
  SparklesIcon,
} from '@lucide/vue'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Progress } from '@/components/ui/progress'
import { Separator } from '@/components/ui/separator'
import PageHeader from '@/components/common/PageHeader.vue'
import StatCard from '@/components/common/StatCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import TaskResultChart from '@/components/common/TaskResultChart.vue'
import GiteeIcon from '@/components/common/GiteeIcon.vue'
import { useCatalogStore } from '@/stores/catalog'
import { systemInfo, type SystemInfo } from '@/lib/backend-api'
import { toast } from 'vue-sonner'

const router = useRouter()
const catalog = useCatalogStore()

const sys = ref<SystemInfo | null>(null)
const loading = ref(false)
/** 最后一次成功刷新的时间（页面不再轮询，靠用户手动刷新） */
const lastSync = ref<Date | null>(null)

async function loadSystem() {
  try {
    sys.value = await systemInfo()
    if (sys.value?.ok) lastSync.value = new Date()
  } catch {
    sys.value = null
  }
}

const controllerOnline = computed(() => Boolean(sys.value?.ok))

/* ───────────────────────── 资源 ───────────────────────── */

function gb(bytes: number | null | undefined): string {
  if (bytes == null) return '—'
  return `${(bytes / 1024 ** 3).toFixed(1)} GB`
}

const resources = computed(() => {
  const s = sys.value
  return [
    {
      label: 'CPU',
      icon: CpuIcon,
      value: s?.cpu.usagePct ?? null,
      detail: s ? `${s.os.cpuCount} 核 · ${s.os.processor || s.os.machine}` : '未连接',
    },
    {
      label: '内存',
      icon: MemoryStickIcon,
      value: s?.memory?.usagePct ?? null,
      detail: s?.memory ? `${gb(s.memory.usedBytes)} / ${gb(s.memory.totalBytes)}` : '未连接',
    },
    {
      label: 'GPU',
      icon: MonitorSmartphoneIcon,
      value: s?.gpu?.usagePct ?? null,
      detail: s?.gpu ? `${s.gpu.name} · ${s.gpu.memUsedMb}/${s.gpu.memTotalMb} MB` : '未检测到 NVIDIA GPU',
    },
    {
      label: '磁盘',
      icon: HardDriveIcon,
      value: s?.disk.usagePct ?? null,
      detail: s ? `${gb(s.disk.usedBytes)} / ${gb(s.disk.totalBytes)}` : '未连接',
    },
  ]
})

/* ───────────────────────── 任务结果 ───────────────────────── */

/** 优先用 /system 的完整统计（最多 200 条历史），离线时退回 catalog */
const outcome = computed(() => {
  const success =
    sys.value?.tasks.success ?? catalog.tasks.filter((t) => t.status === 'success').length
  const failed =
    sys.value?.tasks.failed ?? catalog.tasks.filter((t) => t.status === 'failed').length
  const total = success + failed
  return { success, failed, total }
})

/** 近 7 天成功 / 失败 */
const trend = computed(() => {
  const days: { day: string; success: number; failed: number }[] = []
  const now = new Date()
  for (let i = 6; i >= 0; i--) {
    const d = new Date(now)
    d.setDate(now.getDate() - i)
    const same = catalog.tasks.filter((t) => {
      const td = new Date(t.startedAt)
      return (
        td.getFullYear() === d.getFullYear() &&
        td.getMonth() === d.getMonth() &&
        td.getDate() === d.getDate()
      )
    })
    days.push({
      day: `${d.getMonth() + 1}/${d.getDate()}`,
      success: same.filter((t) => t.status === 'success').length,
      failed: same.filter((t) => t.status === 'failed').length,
    })
  }
  return days
})

/* ───────────────────────── 刷新 ───────────────────────── */

async function refreshAll() {
  if (loading.value) return
  loading.value = true
  try {
    await Promise.all([catalog.loadAll(), loadSystem()])
    toast.success('工作台已刷新')
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  // 不轮询：进页面取一次，之后由用户点「刷新」
  void loadSystem()
})
</script>

<template>
  <div class="flex h-[calc(100svh-5rem)] flex-col gap-3 md:h-[calc(100svh-6rem)]">
    <PageHeader
      class="shrink-0"
      title="工作台"
      description="Adapter、Skill 与运行状态的总体概览（手动刷新，不自动轮询）。"
    >
      <template #meta>
        <span v-if="lastSync" class="text-xs text-muted-foreground">
          最后更新 {{ lastSync.toLocaleTimeString('zh-CN', { hour12: false }) }}
        </span>
        <span v-else class="text-xs text-muted-foreground">尚未获取数据</span>
      </template>
      <template #actions>
        <Button variant="outline" size="sm" @click="router.push('/agents')">
          <Share2Icon />
          <span class="max-md:hidden">同步 Skill 到 Agent</span>
        </Button>
        <Button variant="outline" size="sm" @click="router.push('/platform-api')">
          <BookOpenIcon />
          <span class="max-md:hidden">平台 API</span>
        </Button>
        <Button variant="outline" size="sm" :disabled="loading" @click="refreshAll">
          <RefreshCwIcon :class="loading && 'animate-spin'" />
          <span class="max-md:hidden">刷新</span>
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
      title="还没有接入任何 Adapter"
      description="添加第一个 Adapter，把它的 Skill 同步给你的 Agent。"
      action-label="添加 Adapter"
      @action="router.push('/adapters/create')"
    />

    <template v-else>
      <!-- 指标卡：可点击跳转 -->
      <div class="grid shrink-0 gap-3 md:grid-cols-2 lg:grid-cols-4">
        <StatCard
          title="Adapter"
          :value="catalog.adapterStats.total"
          :icon="BlocksIcon"
          class="cursor-pointer transition-colors hover:bg-muted/50"
          :hints="[
            { label: '运行中', value: catalog.adapterStats.running, tone: 'running' },
            { label: '已停止', value: catalog.adapterStats.stopped, tone: 'stopped' },
            { label: '异常', value: catalog.adapterStats.error, tone: 'error' },
          ]"
          @click="router.push('/adapters')"
        />
        <StatCard
          title="Skill"
          :value="catalog.skillStats.total"
          :icon="SparklesIcon"
          class="cursor-pointer transition-colors hover:bg-muted/50"
          :hints="[
            { label: '已启用', value: catalog.skillStats.enabled, tone: 'running' },
            { label: '已禁用', value: catalog.skillStats.disabled, tone: 'stopped' },
          ]"
          @click="router.push('/skills')"
        />
        <StatCard
          title="Environment"
          :value="catalog.environmentStats.total"
          :icon="BoxesIcon"
          class="cursor-pointer transition-colors hover:bg-muted/50"
          :hints="[
            { label: '正常', value: catalog.environmentStats.ok, tone: 'running' },
            { label: '异常', value: catalog.environmentStats.abnormal, tone: 'error' },
          ]"
          @click="router.push('/environments')"
        />
        <StatCard
          title="任务"
          :value="catalog.taskStats.total"
          :icon="ListTodoIcon"
          class="cursor-pointer transition-colors hover:bg-muted/50"
          :hints="[
            { label: '执行中', value: sys?.tasks.running ?? catalog.taskStats.running, tone: 'starting' },
            { label: '失败', value: catalog.taskStats.failed, tone: 'error' },
          ]"
          @click="router.push('/tasks')"
        />
      </div>

      <div class="grid min-h-0 flex-1 gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <!-- 运行状态 -->
        <Card class="flex min-h-0 flex-col">
          <CardHeader class="shrink-0 flex-row items-center justify-between pb-2">
            <div>
              <CardTitle>运行状态</CardTitle>
              <CardDescription>Controller 与本机资源</CardDescription>
            </div>
            <Badge :variant="controllerOnline ? 'default' : 'outline'">
              {{ controllerOnline ? 'Controller 在线' : 'Controller 离线' }}
            </Badge>
          </CardHeader>

          <CardContent class="flex min-h-0 flex-1 flex-col gap-3 overflow-hidden">
            <div v-if="controllerOnline" class="grid gap-1.5 text-xs sm:grid-cols-2">
              <div class="flex items-center justify-between gap-2 rounded-md border border-border px-2.5 py-1.5">
                <span class="text-muted-foreground">版本</span>
                <span class="tabular font-medium">v{{ sys?.controller.version }}</span>
              </div>
              <div class="flex items-center justify-between gap-2 rounded-md border border-border px-2.5 py-1.5">
                <span class="text-muted-foreground">PID</span>
                <span class="tabular font-medium">{{ sys?.controller.pid }}</span>
              </div>
              <div class="flex items-center justify-between gap-2 rounded-md border border-border px-2.5 py-1.5">
                <span class="text-muted-foreground">运行时长</span>
                <span class="tabular font-medium">
                  {{ Math.floor((sys?.controller.uptimeSeconds ?? 0) / 60) }} 分钟
                </span>
              </div>
              <div class="flex items-center justify-between gap-2 rounded-md border border-border px-2.5 py-1.5">
                <span class="shrink-0 text-muted-foreground">系统</span>
                <span class="truncate font-medium">{{ sys?.os.system }} {{ sys?.os.release }}</span>
              </div>
              <div class="flex items-center justify-between gap-2 rounded-md border border-border px-2.5 py-1.5 sm:col-span-2">
                <span class="shrink-0 text-muted-foreground">工作区</span>
                <span class="truncate font-mono text-[11px]" :title="sys?.disk.path">{{ sys?.disk.path }}</span>
              </div>
            </div>
            <div v-else class="rounded-lg border border-dashed border-border px-3 py-2 text-xs text-muted-foreground">
              Controller 未启动：运行 <span class="font-mono">python backend/main.py</span>
            </div>

            <Separator />

            <div class="grid gap-2 sm:grid-cols-2">
              <div v-for="r in resources" :key="r.label" class="flex flex-col gap-1.5">
                <div class="flex items-center justify-between text-xs">
                  <span class="flex items-center gap-1.5 text-muted-foreground">
                    <component :is="r.icon" class="size-3.5" />
                    {{ r.label }}
                  </span>
                  <span v-if="r.value !== null" class="tabular font-medium">{{ r.value }}%</span>
                  <span v-else class="text-[10px] text-muted-foreground">未采集</span>
                </div>
                <Progress :model-value="r.value ?? 0" class="h-1.5" />
                <p class="truncate text-[10px] text-muted-foreground">{{ r.detail }}</p>
              </div>
            </div>

            <a
              href="https://gitee.com/CandyPop/skill-hub"
              target="_blank"
              rel="noopener noreferrer"
              class="mt-auto flex items-center gap-1.5 border-t border-border pt-3 text-[11px] text-muted-foreground transition-colors hover:text-foreground"
            >
              <GiteeIcon :size="14" />
              <span>gitee.com/CandyPop/skill-hub</span>
            </a>
          </CardContent>
        </Card>

        <!-- 任务结果 -->
        <Card class="flex min-h-0 flex-col">
          <CardHeader class="shrink-0 flex-row items-center justify-between pb-2">
            <div>
              <CardTitle>任务结果</CardTitle>
              <CardDescription>成功与失败的比例</CardDescription>
            </div>
          </CardHeader>
          <CardContent class="flex min-h-0 flex-1 flex-col overflow-hidden">
            <TaskResultChart
              :success="outcome.success"
              :failed="outcome.failed"
              :trend="trend"
            />
          </CardContent>
        </Card>
      </div>
    </template>
  </div>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ContainerIcon,
  EyeIcon,
  MoreHorizontalIcon,
  PencilIcon,
  PlusIcon,
  RefreshCwIcon,
  ScanSearchIcon,
  Trash2Icon,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import PageHeader from '@/components/common/PageHeader.vue'
import StatCard from '@/components/common/StatCard.vue'
import SearchFilter from '@/components/common/SearchFilter.vue'
import StatusBadge from '@/components/common/StatusBadge.vue'
import DataTable from '@/components/common/DataTable.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import type { DataColumn } from '@/components/common/types'
import { useCatalogStore } from '@/stores/catalog'
import { ENVIRONMENT_STATUS_META, ENVIRONMENT_TYPE_LABEL, type Environment } from '@/types'
import { detectEnvironment } from '@/lib/host-api'
import { toast } from 'vue-sonner'

const router = useRouter()
const catalog = useCatalogStore()

const keyword = ref('')
const filters = ref({ type: '', status: '' })
const refreshing = ref(false)
const detectingId = ref<string | null>(null)

const columns: DataColumn[] = [
  { key: 'name', label: '名称', sortable: true },
  { key: 'type', label: '类型', sortable: true },
  { key: 'pythonVersion', label: 'Python 版本', align: 'center', sortable: true },
  { key: 'path', label: '路径' },
  { key: 'usage', label: '使用 Adapter', align: 'center', sortable: true },
  { key: 'status', label: '状态', sortable: true },
  { key: 'actions', label: '', align: 'right', width: '56px' },
]

const filterDefs = computed(() => [
  {
    key: 'type',
    placeholder: '环境类型',
    value: filters.value.type,
    options: [
      { label: '全部类型', value: '' },
      ...Object.entries(ENVIRONMENT_TYPE_LABEL).map(([value, label]) => ({ label, value })),
    ],
  },
  {
    key: 'status',
    placeholder: '环境状态',
    value: filters.value.status,
    options: [
      { label: '全部状态', value: '' },
      { label: '正常', value: 'ok' },
      { label: '异常', value: 'warning' },
      { label: '不可用', value: 'error' },
    ],
  },
])

const activeFilterCount = computed(
  () => Object.values(filters.value).filter(Boolean).length + (keyword.value ? 1 : 0),
)

const rows = computed(() =>
  catalog.environments
    .filter((e) => {
      const kw = keyword.value.trim().toLowerCase()
      if (kw && !`${e.name} ${e.path} ${e.description}`.toLowerCase().includes(kw)) return false
      if (filters.value.type && e.type !== filters.value.type) return false
      if (filters.value.status && e.status !== filters.value.status) return false
      return true
    })
    .map((e) => ({
      ...e,
      typeLabel: ENVIRONMENT_TYPE_LABEL[e.type],
      usage: catalog.environmentUsageCount(e.id),
    })),
)

function onFilter(key: string, value: string) {
  filters.value = { ...filters.value, [key]: value }
}

function resetFilters() {
  keyword.value = ''
  filters.value = { type: '', status: '' }
}

async function refresh() {
  refreshing.value = true
  await catalog.loadAll()
  refreshing.value = false
  toast.success(catalog.lastError ? '刷新失败' : 'Environment 列表已刷新', {
    description: catalog.lastError || undefined,
  })
}

async function detect(environment: Environment) {
  if (detectingId.value) return
  detectingId.value = environment.id

  const result = await detectEnvironment(environment.pythonExecutable)
  detectingId.value = null

  if (result === null) {
    toast.error('检测失败', { description: 'Host API 不可用，请确认 dev server 已启动。' })
    return
  }
  if (!result.ok) {
    catalog.updateEnvironment(environment.id, { status: 'error' })
    toast.error('环境检测失败', { description: result.error })
    return
  }

  const status = result.hasPip && result.hasStdLib ? 'ok' : 'warning'
  catalog.updateEnvironment(environment.id, {
    pythonVersion: result.pythonVersion ?? environment.pythonVersion,
    pythonExecutable: result.pythonExecutable ?? environment.pythonExecutable,
    path: result.path ?? environment.path,
    hasStdLib: result.hasStdLib,
    hasPip: result.hasPip,
    packages: result.packages ?? [],
    status,
  })

  toast.success('Environment 检测完成', {
    description: `${environment.name} · Python ${result.pythonVersion} · ${result.packageCount} 个包 · ${
      ENVIRONMENT_STATUS_META[status].label
    }`,
  })
}

const deleteTarget = ref<Environment | null>(null)
/** 弹窗关闭时会清空 deleteTarget，所以确认时用这份快照 */
const pendingDelete = ref<Environment | null>(null)

function requestDelete(environment: Environment) {
  if (environment.isBuiltin) {
    toast.error('内置环境不可删除')
    return
  }
  const usage = catalog.environmentUsageCount(environment.id)
  if (usage > 0) {
    toast.error(`该 Environment 当前被 ${usage} 个 Adapter 使用，请先解除关联。`)
    return
  }
  pendingDelete.value = environment
  deleteTarget.value = environment
}

async function confirmDelete() {
  const target = pendingDelete.value
  if (!target) return
  // 服务端会再校验一次引用，保证并发情况下也不会误删
  const result = await catalog.deleteEnvironment(target.id)
  if (!result.ok) {
    toast.error('删除失败', { description: result.error })
    return
  }
  toast.success('已删除 Environment', { description: target.name })
  pendingDelete.value = null
  deleteTarget.value = null
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader title="Environment 管理" description="管理 AI 项目所使用的 Python 运行环境。">
      <template #actions>
        <Button variant="outline" size="sm" :disabled="refreshing" @click="refresh">
          <RefreshCwIcon :class="refreshing && 'animate-spin'" />
          刷新
        </Button>
        <Button size="sm" @click="router.push('/environments/create')">
          <PlusIcon />
          创建 Environment
        </Button>
      </template>
    </PageHeader>

    <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <StatCard title="Environment 总数" :value="catalog.environmentStats.total" :icon="ContainerIcon" />
      <StatCard title="正常" :value="catalog.environmentStats.ok" />
      <StatCard title="异常" :value="catalog.environmentStats.abnormal" />
      <StatCard title="使用中" :value="catalog.environmentStats.inUse" />
    </div>

    <SearchFilter
      v-model:keyword="keyword"
      :filters="filterDefs"
      :active-count="activeFilterCount"
      placeholder="搜索名称、路径或描述…"
      @update:filter="onFilter"
      @reset="resetFilters"
    />

    <!-- 骨架屏：首次加载或刷新中 -->
    <div v-if="!catalog.loaded || catalog.loading" class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      <div v-for="i in 6" :key="i" class="h-24 animate-pulse rounded-lg bg-muted/60" />
    </div>

    <DataTable
      v-else
      :columns="columns"
      :rows="rows"
      row-key="id"
      :page-size="8"
      empty-title="没有匹配的 Environment"
      empty-description="调整筛选条件，或注册一个新的 Python 运行环境。"
      empty-action-label="创建 Environment"
      @row-click="router.push(`/environments/${$event.id}`)"
      @empty-action="router.push('/environments/create')"
    >
      <template #cell-name="{ row }">
        <div class="min-w-0">
          <div class="flex items-center gap-1.5">
            <span class="font-medium">{{ (row as Environment).name }}</span>
            <Badge v-if="(row as Environment).isBuiltin" variant="outline">内置</Badge>
          </div>
          <div class="max-w-[240px] truncate text-xs text-muted-foreground">
            {{ (row as Environment).description }}
          </div>
        </div>
      </template>

      <template #cell-type="{ row }">
        <Badge variant="secondary">{{ row.typeLabel }}</Badge>
      </template>

      <template #cell-pythonVersion="{ row }">
        <span class="tabular text-muted-foreground">{{ (row as Environment).pythonVersion }}</span>
      </template>

      <template #cell-path="{ row }">
        <span class="block max-w-[220px] truncate font-mono text-xs text-muted-foreground">
          {{ (row as Environment).path }}
        </span>
      </template>

      <template #cell-usage="{ row }">
        <div class="flex items-center justify-center gap-1.5">
          <span class="tabular">{{ row.usage }}</span>
          <Badge v-if="row.usage > 1" variant="secondary">共享</Badge>
        </div>
      </template>

      <template #cell-status="{ row }">
        <StatusBadge :meta="ENVIRONMENT_STATUS_META[(row as Environment).status]" />
      </template>

      <template #cell-actions="{ row }">
        <div class="flex items-center justify-end gap-0.5" @click.stop>
          <Button
            variant="ghost"
            size="icon-sm"
            :disabled="detectingId === (row as Environment).id || !!detectingId"
            aria-label="检测环境"
            @click="detect(row as Environment)"
          >
            <ScanSearchIcon />
          </Button>

          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <Button variant="ghost" size="icon-sm" aria-label="更多操作">
                <MoreHorizontalIcon />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem @select="router.push(`/environments/${(row as Environment).id}`)">
                <EyeIcon />
                查看详情
              </DropdownMenuItem>
              <DropdownMenuItem @select="router.push(`/environments/${(row as Environment).id}`)">
                <PencilIcon />
                编辑
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem class="text-destructive" @select="requestDelete(row as Environment)">
                <Trash2Icon />
                删除
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </template>
    </DataTable>

    <ConfirmDialog
      :model-value="!!deleteTarget"
      title="删除 Environment"
      confirm-label="删除"
      @update:model-value="deleteTarget = null"
      @confirm="confirmDelete"
    >
      确认删除「{{ deleteTarget?.name }}」？该环境仅从 SkillHub 注册表移除，
      磁盘上的实际 Python 环境不会被删除。
    </ConfirmDialog>
  </div>
</template>

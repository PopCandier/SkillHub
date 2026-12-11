<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArchiveIcon,
  BlocksIcon,
  CircleAlertIcon,
  DownloadIcon,
  EyeIcon,
  UploadIcon,
  MoreHorizontalIcon,
  PencilIcon,
  PlayIcon,
  PlugZapIcon,
  PlusIcon,
  RefreshCwIcon,
  SquareIcon,
  Trash2Icon,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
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
import PageHeader from '@/components/common/PageHeader.vue'
import StatCard from '@/components/common/StatCard.vue'
import SearchFilter from '@/components/common/SearchFilter.vue'
import StatusBadge from '@/components/common/StatusBadge.vue'
import DataTable from '@/components/common/DataTable.vue'
import AdapterDeleteDialog from '@/components/common/AdapterDeleteDialog.vue'
import AdapterTrashSheet from '@/components/common/AdapterTrashSheet.vue'
import type { DataColumn } from '@/components/common/types'
import { useCatalogStore } from '@/stores/catalog'
import { ADAPTER_STATUS_META, RUNTIME_TYPE_LABEL, type Adapter } from '@/types'
import { formatFromNow } from '@/lib/utils'
import { exportAdapters, importAdapters, type ImportResult } from '@/lib/host-api'
import { toast } from 'vue-sonner'

const router = useRouter()
const catalog = useCatalogStore()

const keyword = ref('')
const filters = ref({ runtimeType: '', environmentId: '', status: '' })
const refreshing = ref(false)


/* ───────────────────── 导出 / 导入 ───────────────────── */

const exportOpen = ref(false)
const exportIds = ref<string[]>([])
const exporting = ref(false)

const importInput = ref<HTMLInputElement | null>(null)
const importing = ref(false)
const importResult = ref<ImportResult | null>(null)
const importError = ref('')

function openExport() {
  exportIds.value = catalog.adapters.map((a) => a.id)
  exportOpen.value = true
}

function toggleExport(id: string) {
  exportIds.value = exportIds.value.includes(id)
    ? exportIds.value.filter((x) => x !== id)
    : [...exportIds.value, id]
}

function toggleAllExport() {
  exportIds.value =
    exportIds.value.length === catalog.adapters.length ? [] : catalog.adapters.map((a) => a.id)
}

async function doExport() {
  if (!exportIds.value.length) {
    toast.error('请至少选择一个 Adapter')
    return
  }
  exporting.value = true
  try {
    const out = await exportAdapters(exportIds.value)
    if (!out) throw new Error('导出失败')
    const url = URL.createObjectURL(out.blob)
    const link = document.createElement('a')
    link.href = url
    link.download = out.filename
    link.click()
    URL.revokeObjectURL(url)
    exportOpen.value = false
    toast.success(`已导出 ${out.count} 个 Adapter`, { description: out.filename })
  } catch (e) {
    toast.error('导出失败', { description: String((e as Error).message || e) })
  } finally {
    exporting.value = false
  }
}

function pickImportFile() {
  importInput.value?.click()
}

async function onImportFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  importing.value = true
  importError.value = ''
  try {
    importResult.value = await importAdapters(file)
    await catalog.loadAll()
    toast.success(`已导入 ${importResult.value.imported.length} 个 Adapter`, {
      description: importResult.value.imported.some((i) => i.renamed)
        ? '部分重名已自动加后缀'
        : undefined,
    })
  } catch (e) {
    importError.value = String((e as Error).message || e)
    toast.error('导入失败', { description: importError.value })
  } finally {
    importing.value = false
  }
}

const columns: DataColumn[] = [
  { key: 'name', label: '名称', sortable: true },
  { key: 'runtime', label: 'Runtime' },
  { key: 'environment', label: 'Environment' },
  { key: 'skills', label: 'Skills', align: 'center', sortable: true },
  { key: 'status', label: '状态', sortable: true },
  { key: 'updatedAt', label: '更新时间', sortable: true },
  { key: 'actions', label: '', align: 'right', width: '56px' },
]

const filterDefs = computed(() => [
  {
    key: 'runtimeType',
    placeholder: 'Runtime 类型',
    value: filters.value.runtimeType,
    options: [
      { label: '全部 Runtime', value: '' },
      ...Object.entries(RUNTIME_TYPE_LABEL).map(([value, label]) => ({ label, value })),
    ],
  },
  {
    key: 'environmentId',
    placeholder: 'Environment',
    value: filters.value.environmentId,
    options: [
      { label: '全部环境', value: '' },
      ...catalog.environments.map((e) => ({ label: e.name, value: e.id })),
    ],
  },
  {
    key: 'status',
    placeholder: '运行状态',
    value: filters.value.status,
    options: [
      { label: '全部状态', value: '' },
      { label: '运行中', value: 'ready' },
      { label: '已停止', value: 'stopped' },
      { label: '启动中', value: 'starting' },
      { label: '异常', value: 'error' },
    ],
  },
])

const activeFilterCount = computed(
  () => Object.values(filters.value).filter(Boolean).length + (keyword.value ? 1 : 0),
)

const rows = computed(() =>
  catalog.adapters
    .filter((a) => {
      const kw = keyword.value.trim().toLowerCase()
      if (kw && !`${a.name} ${a.description}`.toLowerCase().includes(kw)) return false
      if (filters.value.environmentId && a.environmentId !== filters.value.environmentId) return false
      if (filters.value.status === 'error') {
        if (!['error', 'degraded'].includes(a.status)) return false
      } else if (filters.value.status && a.status !== filters.value.status) return false
      if (
        filters.value.runtimeType &&
        catalog.runtimeById(a.runtimeId)?.type !== filters.value.runtimeType
      ) {
        return false
      }
      return true
    })
    .map((a) => ({
      ...a,
      runtime: catalog.runtimeById(a.runtimeId)?.name ?? '—',
      environment: a.bound
        ? (catalog.environmentById(a.environmentId)?.name ?? '—')
        : '待绑定环境',
      skills: catalog.skillsOfAdapter(a.id).length,
    })),
)

function onFilter(key: string, value: string) {
  filters.value = { ...filters.value, [key]: value }
}

function resetFilters() {
  keyword.value = ''
  filters.value = { runtimeType: '', environmentId: '', status: '' }
}

async function refresh() {
  refreshing.value = true
  await catalog.loadAll()
  refreshing.value = false
  toast.success(catalog.lastError ? '刷新失败' : 'Adapter 列表已刷新', {
    description: catalog.lastError || '已重新扫描 plugin/ 目录',
  })
}

function isWebAdapter(adapter: Adapter) {
  // 只有「直连 SDK」才没有进程可启停；代理型 Web 与普通 Adapter 一样
  const web = adapter.runtimeType === 'web_service' || adapter.runtimeType === 'external_api'
  return web && adapter.integration !== 'adapter'
}

/** Web 接入：检测连接（不能由平台启动进程） */
async function checkConnection(adapter: Adapter) {
  toast.info('正在检测连接…', { description: adapter.name })
  const ok = await catalog.checkAdapterHealth(adapter.id)
  if (ok) toast.success('连接正常', { description: `${adapter.name} 在线` })
  else toast.error('连接失败', { description: catalog.lastError || '服务不可达' })
}

async function toggleRun(adapter: Adapter) {
  if (isWebAdapter(adapter)) {
    await checkConnection(adapter)
    return
  }
  // 只有真正需要 Python 依赖的接入方式才要求 Environment
  const needsEnv = adapter.runtimeType !== 'local_script'
  if (needsEnv && adapter.bound === false) {
    toast.error('请先绑定 Environment', { description: '打开详情页选择运行环境后再启动' })
    return
  }
  if (!catalog.backendOnline) {
    toast.error('Controller 未启动', {
      description: '请先在终端运行 python backend/main.py，再启动 Adapter',
    })
    return
  }
  if (adapter.status === 'ready') {
    const ok = await catalog.stopAdapter(adapter.id)
    if (ok) toast.success('已停止', { description: adapter.name })
    else toast.error('停止失败', { description: catalog.lastError })
    return
  }
  const ok = await catalog.startAdapter(adapter.id)
  if (ok) toast.success('启动成功', { description: `${adapter.name} 已就绪` })
  else toast.error('启动失败', { description: catalog.lastError || '请检查 Environment 与 adapter.py' })
}

const deleteTarget = ref<Adapter | null>(null)
const deleteOpen = ref(false)
const deleting = ref(false)
const trashOpen = ref(false)

function askDelete(adapter: Adapter) {
  deleteTarget.value = adapter
  deleteOpen.value = true
}

async function doDelete(mode: 'trash' | 'delete') {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  const target = deleteTarget.value
  const result = await catalog.deleteAdapter(target.id, mode)
  deleting.value = false

  if (!result.ok) {
    toast.error('删除失败', { description: result.error })
    return
  }

  deleteOpen.value = false
  deleteTarget.value = null
  toast.success(mode === 'trash' ? '已放入垃圾站' : '已彻底删除', {
    description: mode === 'trash' ? '可在 Adapter 页的「垃圾站」中恢复' : `${target.name} 已删除`,
  })
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader title="Adapter" description="管理已接入的 AI 项目及其运行状态。">
      <template #meta>
        <Badge v-if="catalog.backendChecked && !catalog.backendOnline" variant="outline" class="border-amber-500 text-amber-600 dark:text-amber-400">
          Controller 未启动，启停不可用
        </Badge>
      </template>
      <template #actions>
        <Button variant="outline" size="sm" :disabled="importing" @click="pickImportFile">
          <UploadIcon />
          {{ importing ? '导入中…' : '导入' }}
        </Button>
        <Button variant="outline" size="sm" :disabled="!catalog.adapters.length" @click="openExport">
          <DownloadIcon />
          导出
        </Button>
        <Button variant="outline" size="sm" @click="trashOpen = true">
          <ArchiveIcon />
          垃圾站
        </Button>
        <Button variant="outline" size="sm" :disabled="refreshing" @click="refresh">
          <RefreshCwIcon :class="refreshing && 'animate-spin'" />
          刷新
        </Button>
        <Button size="sm" @click="router.push('/adapters/create')">
          <PlusIcon />
          添加 Adapter
        </Button>
      </template>
    </PageHeader>

    <div v-if="catalog.backendChecked && !catalog.backendOnline" class="flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm text-amber-700 dark:text-amber-300">
      <CircleAlertIcon class="mt-0.5 size-4 shrink-0" />
      <div>
        <p class="font-medium">Controller 未启动，Adapter 无法启动或停止</p>
        <p class="mt-1 text-xs text-amber-700/80 dark:text-amber-300/80">
          请先在终端运行 <code class="font-mono">python backend/main.py</code>，页面会自动检测并恢复。
        </p>
      </div>
    </div>

    <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <StatCard title="Adapter 总数" :value="catalog.adapterStats.total" :icon="BlocksIcon" />
      <StatCard title="运行中" :value="catalog.adapterStats.running" />
      <StatCard title="已停止" :value="catalog.adapterStats.stopped" />
      <StatCard title="异常" :value="catalog.adapterStats.error" />
    </div>

    <SearchFilter
      v-model:keyword="keyword"
      :filters="filterDefs"
      :active-count="activeFilterCount"
      placeholder="搜索名称、类型或描述…"
      @update:filter="onFilter"
      @reset="resetFilters"
    />

    <!-- 骨架屏：首次加载或刷新中 -->
    <div v-if="!catalog.loaded || catalog.loading" class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <div v-for="i in 8" :key="i" class="h-24 animate-pulse rounded-lg bg-muted/60" />
    </div>

    <DataTable
      v-else
      :columns="columns"
      :rows="rows"
      row-key="id"
      :page-size="8"
      empty-title="还没有接入任何 AI 项目"
      empty-description="添加 Adapter 后，平台会生成 plugin/<名称>/adapter.py 供你实现；也可以直接拷贝现成的目录，再点「刷新」反显。"
      empty-action-label="添加 Adapter"
      @row-click="router.push(`/adapters/${$event.id}`)"
      @empty-action="router.push('/adapters/create')"
    >
      <template #cell-name="{ row }">
        <span class="flex items-center gap-2">
          <span class="font-medium">{{ row.name }}</span>
          <Badge
            v-if="(row as Adapter).bound === false && (row as Adapter).runtimeType !== 'local_script'"
            variant="outline"
            class="text-[10px]"
          >
            待绑定环境
          </Badge>
        </span>
      </template>

      <template #cell-runtime="{ row }">
        <span class="text-muted-foreground">{{ row.runtime }}</span>
      </template>

      <template #cell-environment="{ row }">
        <span class="text-muted-foreground">{{ row.environment }}</span>
      </template>

      <template #cell-skills="{ row }">
        <Badge variant="outline">{{ row.skills }}</Badge>
      </template>

      <template #cell-status="{ row }">
        <div class="flex flex-wrap items-center gap-1">
          <StatusBadge :meta="ADAPTER_STATUS_META[(row as Adapter).status]" />
          <Badge
            v-if="(row as Adapter).pending"
            variant="outline"
            class="border-amber-500 text-[10px] text-amber-600 dark:text-amber-400"
          >
            待接入
          </Badge>
          <Badge
            v-if="isWebAdapter(row as Adapter)"
            variant="outline"
            class="text-[10px]"
          >
            {{ (row as Adapter).integration === 'adapter' ? '代理' : '直连' }}
          </Badge>
        </div>
      </template>

      <template #cell-updatedAt="{ row }">
        <span class="text-muted-foreground">{{ formatFromNow((row as Adapter).updatedAt) }}</span>
      </template>

      <template #cell-actions="{ row }">
        <div class="flex items-center justify-end gap-0.5" @click.stop>
          <Button
            variant="ghost"
            size="icon-sm"
            :disabled="catalog.isTransitioning((row as Adapter).id)"
            :aria-label="isWebAdapter(row as Adapter) ? '检测连接' : (row as Adapter).status === 'ready' ? '停止' : '启动'"
            :title="isWebAdapter(row as Adapter) ? '检测连接' : (row as Adapter).status === 'ready' ? '停止' : '启动'"
            @click="toggleRun(row as Adapter)"
          >
            <RefreshCwIcon v-if="catalog.isTransitioning((row as Adapter).id)" class="animate-spin" />
            <PlugZapIcon v-else-if="isWebAdapter(row as Adapter)" />
            <SquareIcon v-else-if="(row as Adapter).status === 'ready'" />
            <PlayIcon v-else />
          </Button>

          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <Button variant="ghost" size="icon-sm" aria-label="更多操作">
                <MoreHorizontalIcon />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem @select="router.push(`/adapters/${(row as Adapter).id}`)">
                <EyeIcon />
                查看详情
              </DropdownMenuItem>
              <DropdownMenuItem @select="router.push(`/adapters/${(row as Adapter).id}`)">
                <PencilIcon />
                编辑配置
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem class="text-destructive" @select="askDelete(row as Adapter)">
                <Trash2Icon />
                删除
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </template>
    </DataTable>

    <AdapterDeleteDialog
      :open="deleteOpen"
      :name="deleteTarget?.name"
      :skill-count="deleteTarget ? catalog.skillsOfAdapter(deleteTarget.id).length : 0"
      :busy="deleting"
      @update:open="deleteOpen = $event"
      @trash="doDelete('trash')"
      @delete="doDelete('delete')"
    />


    <!-- 导出 -->
    <Dialog v-model:open="exportOpen">
      <DialogContent class="max-w-lg">
        <DialogHeader>
          <DialogTitle>导出 Adapter</DialogTitle>
          <DialogDescription>
            导出内容包含 adapter.py 与配置（不含密钥、环境绑定与本机路径），可在另一台机器导入。
          </DialogDescription>
        </DialogHeader>

        <div class="flex items-center justify-between border-b border-border pb-2 text-xs text-muted-foreground">
          <label class="flex cursor-pointer items-center gap-2">
            <Checkbox
              :model-value="exportIds.length === catalog.adapters.length"
              @update:model-value="toggleAllExport"
            />
            全选（{{ exportIds.length }} / {{ catalog.adapters.length }}）
          </label>
          <span>workspace / 日志 / 提示副本不会被导出</span>
        </div>

        <div class="max-h-72 divide-y divide-border overflow-y-auto">
          <label
            v-for="a in catalog.adapters"
            :key="a.id"
            class="flex cursor-pointer items-center gap-2 py-2"
          >
            <Checkbox
              :model-value="exportIds.includes(a.id)"
              @update:model-value="toggleExport(a.id)"
            />
            <span class="min-w-0 flex-1">
              <span class="block truncate text-sm">{{ a.name }}</span>
              <span class="block truncate font-mono text-[11px] text-muted-foreground">
                {{ a.id }} · {{ catalog.skillsOfAdapter(a.id).length }} 个 Skill
              </span>
            </span>
          </label>
        </div>

        <DialogFooter class="gap-2">
          <Button variant="outline" size="sm" @click="exportOpen = false">取消</Button>
          <Button size="sm" :disabled="exporting || !exportIds.length" @click="doExport">
            <DownloadIcon />
            {{ exporting ? '导出中…' : `导出 ${exportIds.length} 个` }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <!-- 导入结果 -->
    <Dialog :open="Boolean(importResult)" @update:open="(v: boolean) => !v && (importResult = null)">
      <DialogContent class="max-w-lg">
        <DialogHeader>
          <DialogTitle>导入结果</DialogTitle>
          <DialogDescription>
            重名的 Adapter 已自动加后缀，导入后为「待接入」状态，需要手动绑定 Environment 并启动。
          </DialogDescription>
        </DialogHeader>

        <div class="max-h-72 divide-y divide-border overflow-y-auto">
          <div v-for="item in importResult?.imported" :key="item.id" class="flex items-center gap-2 py-2">
            <span class="min-w-0 flex-1">
              <span class="block truncate text-sm">{{ item.name }}</span>
              <span class="block truncate font-mono text-[11px] text-muted-foreground">
                {{ item.originalId }}
                <template v-if="item.renamed"> → {{ item.id }}（重名改名）</template>
                · {{ item.files }} 个文件
              </span>
            </span>
            <Badge v-if="item.renamed" variant="outline" class="text-[10px]">已改名</Badge>
          </div>
          <p
            v-if="importResult?.imported.length === 0"
            class="py-4 text-center text-xs text-muted-foreground"
          >
            压缩包里没有可导入的 Adapter
          </p>
        </div>

        <p
          v-if="importResult?.skipped.length"
          class="text-xs text-amber-600 dark:text-amber-400"
        >
          跳过 {{ importResult.skipped.length }} 项：{{ importResult.skipped.map((s) => s.id).join('、') }}
        </p>

        <DialogFooter>
          <Button size="sm" @click="importResult = null">知道了</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <input
      ref="importInput"
      type="file"
      accept=".zip,application/zip"
      class="hidden"
      @change="onImportFile"
    />

    <AdapterTrashSheet :open="trashOpen" @update:open="trashOpen = $event" />
  </div>
</template>
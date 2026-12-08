<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  CircleAlertIcon,
  EyeIcon,
  LayersIcon,
  MoreHorizontalIcon,
  PencilIcon,
  PlayIcon,
  RefreshCwIcon,
  SparklesIcon,
  SquareIcon,
  Trash2Icon,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import StatusBadge from '@/components/common/StatusBadge.vue'
import SkillDisableDialog from '@/components/common/SkillDisableDialog.vue'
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
import DataTable from '@/components/common/DataTable.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import type { DataColumn } from '@/components/common/types'
import { useCatalogStore } from '@/stores/catalog'
import { SKILL_CATEGORIES, type Skill } from '@/types'
import { formatFromNow } from '@/lib/utils'
import { toast } from 'vue-sonner'

const router = useRouter()
const catalog = useCatalogStore()

const keyword = ref('')
const filters = ref({ type: '', adapterId: '', category: '', enabled: '' })
const refreshing = ref(false)

const columns: DataColumn[] = [
  { key: 'name', label: '名称', sortable: true },
  { key: 'description', label: '描述' },
  { key: 'type', label: '类型', sortable: true, align: 'center' },
  { key: 'adapter', label: 'Adapter', sortable: true },
  { key: 'category', label: '分类', sortable: true },
  { key: 'enabled', label: '状态', sortable: true },
  { key: 'updatedAt', label: '更新时间', sortable: true },
  { key: 'actions', label: '', align: 'right', width: '56px' },
]

const filterDefs = computed(() => [
  {
    key: 'type',
    placeholder: '类型',
    value: filters.value.type,
    options: [
      { label: '全部类型', value: '' },
      { label: '单点 Skill', value: 'single' },
      { label: '组合 Skill', value: 'composite' },
    ],
  },
  {
    key: 'adapterId',
    placeholder: '所属 Adapter',
    value: filters.value.adapterId,
    options: [
      { label: '全部 Adapter', value: '' },
      ...catalog.adapters.map((a) => ({ label: a.name, value: a.id })),
    ],
  },
  {
    key: 'category',
    placeholder: '分类',
    value: filters.value.category,
    options: [
      { label: '全部分类', value: '' },
      ...SKILL_CATEGORIES.map((c) => ({ label: c, value: c })),
    ],
  },
  {
    key: 'enabled',
    placeholder: '启用状态',
    value: filters.value.enabled,
    options: [
      { label: '全部状态', value: '' },
      { label: '已启用', value: 'enabled' },
      { label: '已禁用', value: 'disabled' },
    ],
  },
])

const activeFilterCount = computed(
  () => Object.values(filters.value).filter(Boolean).length + (keyword.value ? 1 : 0),
)

const compositeCount = computed(() => catalog.skills.filter((k) => k.type === 'composite').length)

const rows = computed(() =>
  catalog.skills
    .filter((k) => {
      const kw = keyword.value.trim().toLowerCase()
      if (kw && !`${k.name} ${k.key} ${k.description}`.toLowerCase().includes(kw)) return false
      if (filters.value.type && (k.type ?? 'single') !== filters.value.type) return false
      if (filters.value.adapterId && k.adapterId !== filters.value.adapterId) return false
      if (filters.value.category && k.category !== filters.value.category) return false
      if (filters.value.enabled === 'enabled' && !k.enabled) return false
      if (filters.value.enabled === 'disabled' && k.enabled) return false
      return true
    })
    .map((k) => ({
      ...k,
      adapter: k.type === 'composite' ? '平台编排' : (catalog.adapterById(k.adapterId)?.name ?? '—'),
    })),
)

function onFilter(key: string, value: string) {
  filters.value = { ...filters.value, [key]: value }
}

function resetFilters() {
  keyword.value = ''
  filters.value = { type: '', adapterId: '', category: '', enabled: '' }
}

async function refresh() {
  refreshing.value = true
  await catalog.loadAll()
  refreshing.value = false
  toast.success(catalog.lastError ? '刷新失败' : 'Skill 列表已刷新', {
    description: catalog.lastError || undefined,
  })
}

/** 检查 skill 所属 adapter 是否已停止 */
function skillAdapterStopped(skill: Skill): boolean {
  if (skill.type !== 'single') return false
  const adapter = catalog.adapters.find((a) => a.id === skill.adapterId)
  return !!adapter && adapter.status !== 'ready'
}

async function toggleEnabled(skill: Skill) {
  if (!catalog.backendOnline) {
    toast.error('Controller 未启动', {
      description: '请先在终端运行 python backend/main.py，再启用 Skill',
    })
    return
  }
  // 关闭最后一个启用的 Skill → 先确认（会导致整个 Adapter 停止）
  if (
    skill.type === 'single' &&
    skill.enabled &&
    catalog.enabledSkillCountOfAdapter(skill.adapterId) <= 1
  ) {
    lastSkillTarget.value = skill
    lastSkillOpen.value = true
    return
  }

  // 启用该 Adapter 的第一个 Skill → 顺带把 Adapter 拉起来
  if (
    skill.type === 'single' &&
    !skill.enabled &&
    catalog.enabledSkillCountOfAdapter(skill.adapterId) === 0
  ) {
    // adapter 未运行时，不允许从 skill 页面启动
    const adapter = catalog.adapters.find((a) => a.id === skill.adapterId)
    if (adapter && adapter.status !== 'ready') {
      toast.error('Adapter 未启动', {
        description: `请先到 Adapter 页面启动 ${adapter.name}，再启用 Skill`,
      })
      return
    }
    const res = await catalog.enableSkillAndStartAdapter(skill.adapterId, skill.id)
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
    toast.success('已启用 Skill 并启动 Adapter', { description: skill.name })
    return
  }

  await applyToggle(skill)
}

async function applyToggle(skill: Skill) {
  const ok = await catalog.toggleSkill(skill.id)
  if (!ok) {
    toast.error('切换失败', { description: '写入配置失败，请确认 Host API 可用' })
    return
  }
  const enabled = catalog.skillById(skill.id)?.enabled
  if (enabled === undefined) return
  if (enabled) toast.success('已启用 Skill', { description: `${skill.name} · ${skill.key}` })
  else toast.success('已禁用 Skill', { description: `${skill.name} · ${skill.key}` })
}

const lastSkillOpen = ref(false)
const lastSkillTarget = ref<Skill | null>(null)
const lastSkillBusy = ref(false)

async function confirmLastSkillOff() {
  const target = lastSkillTarget.value
  if (!target || lastSkillBusy.value) return
  lastSkillBusy.value = true
  try {
    const ok = await catalog.disableSkillAndStopAdapter(target.adapterId, target.id)
    if (!ok) {
      toast.error('关闭失败', { description: catalog.lastError || '写入配置失败' })
      return
    }
    lastSkillOpen.value = false
    lastSkillTarget.value = null
    if (catalog.lastError) {
      // skill 已禁用但 adapter 没停成功
      toast.warning('Skill 已禁用，但 Adapter 停止失败', {
        description: catalog.lastError,
      })
    } else {
      toast.success('已关闭并停止 Adapter', {
        description: `${target.name} 是该 Adapter 最后一个启用的 Skill`,
      })
    }
  } catch (err) {
    toast.error('关闭失败', { description: String(err) })
  } finally {
    lastSkillBusy.value = false
  }
}

const deleteTarget = ref<Skill | null>(null)

async function confirmDelete() {
  if (!deleteTarget.value) return
  const target = deleteTarget.value
  // 单点 Skill 由 adapter.py 定义，平台不提供删除
  if (target.type === 'single') {
    toast.info('单点 Skill 由 adapter.py 定义，平台不提供删除', {
      description: '删除代码里的 @skill 函数后，到 Adapter 详情点「刷新」',
    })
    deleteTarget.value = null
    return
  }
  await catalog.deleteSkill(target.id)
  toast.success('已删除组合 Skill', { description: target.name })
  deleteTarget.value = null
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader title="Skill" description="创建、配置和管理可供 Agent 调用的能力。">
      <template #meta>
        <Badge v-if="catalog.backendChecked && !catalog.backendOnline" variant="outline" class="border-amber-500 text-amber-600 dark:text-amber-400">
          Controller 未启动，启停/调用不可用
        </Badge>
      </template>
      <template #actions>
        <Button variant="outline" size="sm" :disabled="refreshing" @click="refresh">
          <RefreshCwIcon :class="refreshing && 'animate-spin'" />
          刷新
        </Button>
        <Button variant="outline" size="sm" @click="router.push('/skills/create-composite')">
          <LayersIcon />
          新建组合
        </Button>
      </template>
    </PageHeader>

    <div v-if="catalog.backendChecked && !catalog.backendOnline" class="flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm text-amber-700 dark:text-amber-300">
      <CircleAlertIcon class="mt-0.5 size-4 shrink-0" />
      <div>
        <p class="font-medium">Controller 未启动，Skill 的启用与调用暂不可用</p>
        <p class="mt-1 text-xs text-amber-700/80 dark:text-amber-300/80">
          请先在终端运行 <code class="font-mono">python backend/main.py</code>，页面会自动检测并恢复。
        </p>
      </div>
    </div>

    <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
      <StatCard title="Skill 总数" :value="catalog.skillStats.total" :icon="SparklesIcon" />
      <StatCard title="已启用" :value="catalog.skillStats.enabled" />
      <StatCard title="已禁用" :value="catalog.skillStats.disabled" />
      <StatCard title="所属 Adapter 数" :value="catalog.skillStats.adapterCount" />
      <StatCard title="组合 Skill" :value="compositeCount" />
    </div>

    <SearchFilter
      v-model:keyword="keyword"
      :filters="filterDefs"
      :active-count="activeFilterCount"
      placeholder="搜索名称、标识或描述…"
      @update:filter="onFilter"
      @reset="resetFilters"
    />

    <!-- 骨架屏：首次加载或刷新中 -->
    <div v-if="!catalog.loaded || catalog.loading" class="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
      <div v-for="i in 10" :key="i" class="h-20 animate-pulse rounded-lg bg-muted/60" />
    </div>

    <DataTable
      v-else
      :columns="columns"
      :rows="rows"
      row-key="id"
      :page-size="8"
      empty-title="没有匹配的 Skill"
      empty-description="调整筛选条件，或为 Adapter 创建一个新的 Skill。"
      empty-action-label="创建 Skill"
      @row-click="router.push(`/skills/${$event.id}`)"
      @empty-action="router.push('/skills/create')"
    >
      <template #cell-name="{ row }">
        <div class="min-w-0">
          <div class="font-medium">{{ (row as Skill).name }}</div>
          <div class="font-mono text-xs text-muted-foreground">{{ (row as Skill).key }}</div>
        </div>
      </template>

      <template #cell-description="{ row }">
        <span class="block max-w-[220px] truncate text-muted-foreground">{{ (row as Skill).description }}</span>
      </template>

      <template #cell-type="{ row }">
        <Badge :variant="(row as Skill).type === 'composite' ? 'default' : 'secondary'" class="text-[10px]">
          {{ (row as Skill).type === 'composite' ? '组合' : '单点' }}
        </Badge>
      </template>

      <template #cell-adapter="{ row }">
        <button
          v-if="(row as Skill).type !== 'composite'"
          type="button"
          class="text-primary hover:underline"
          @click.stop="router.push(`/adapters/${(row as Skill).adapterId}`)"
        >
          {{ row.adapter }}
        </button>
        <span v-else class="text-xs text-muted-foreground">平台编排</span>
      </template>

      <template #cell-category="{ row }">
        <Badge variant="secondary">{{ (row as Skill).category }}</Badge>
      </template>

      <template #cell-enabled="{ row }">
        <div class="flex items-center gap-1.5">
          <StatusBadge
            :meta="
              (row as Skill).enabled
                ? { label: '已启用', tone: 'running' }
                : skillAdapterStopped(row as Skill)
                  ? { label: 'Adapter 未运行', tone: 'stopped' }
                  : { label: '已禁用', tone: 'stopped' }
            "
          />
          <span v-if="skillAdapterStopped(row as Skill)" class="text-[10px] text-muted-foreground">
            启动 Adapter 后可用
          </span>
        </div>
      </template>

      <template #cell-updatedAt="{ row }">
        <span class="text-muted-foreground">{{ formatFromNow((row as Skill).updatedAt) }}</span>
      </template>

      <template #cell-actions="{ row }">
        <div class="flex items-center justify-end gap-0.5" @click.stop>
          <Button
            variant="ghost"
            size="icon-sm"
            :aria-label="(row as Skill).enabled ? '停用该 Skill' : '启用该 Skill'"
            :title="(row as Skill).enabled ? '停用该 Skill' : '启用该 Skill'"
            @click="toggleEnabled(row as Skill)"
          >
            <SquareIcon v-if="(row as Skill).enabled" />
            <PlayIcon v-else />
          </Button>

          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <Button variant="ghost" size="icon-sm" aria-label="更多操作">
                <MoreHorizontalIcon />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem @select="router.push(`/skills/${(row as Skill).id}`)">
                <EyeIcon />
                查看详情
              </DropdownMenuItem>
              <DropdownMenuItem
                v-if="(row as Skill).type === 'composite'"
                @select="router.push(`/skills/${(row as Skill).id}`)"
              >
                <PencilIcon />
                编辑
              </DropdownMenuItem>
              <DropdownMenuSeparator v-if="(row as Skill).type === 'composite'" />
              <DropdownMenuItem
                v-if="(row as Skill).type === 'composite'"
                class="text-destructive"
                @select="deleteTarget = row as Skill"
              >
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
      title="删除 Skill"
      confirm-label="删除"
      @update:model-value="deleteTarget = null"
      @confirm="confirmDelete"
    >
      确认删除「{{ deleteTarget?.name }}」？该 Skill 的标识
      <span class="font-mono text-xs text-foreground">{{ deleteTarget?.key }}</span>
      将不再可用，已生成的 SKILL.md 需重新生成。
    </ConfirmDialog>

    <SkillDisableDialog
      :open="lastSkillOpen"
      :name="lastSkillTarget?.name"
      :busy="lastSkillBusy"
      @update:open="lastSkillOpen = $event"
      @confirm="confirmLastSkillOff"
    />
  </div>
</template>

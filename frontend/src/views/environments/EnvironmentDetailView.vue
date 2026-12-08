<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  BlocksIcon,
  BoxesIcon,
  PencilIcon,
  RefreshCwIcon,
  Trash2Icon,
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
import { detectEnvironment } from '@/lib/host-api'
import { Textarea } from '@/components/ui/textarea'
import PageHeader from '@/components/common/PageHeader.vue'
import StatusBadge from '@/components/common/StatusBadge.vue'
import DataTable from '@/components/common/DataTable.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import ResourceCard from '@/components/common/ResourceCard.vue'
import PathField from '@/components/common/PathField.vue'
import type { DataColumn } from '@/components/common/types'
import { useCatalogStore } from '@/stores/catalog'
import {
  ADAPTER_STATUS_META,
  ENVIRONMENT_STATUS_META,
  ENVIRONMENT_TYPE_LABEL,
  type EnvironmentType,
} from '@/types'
import { cn, formatDateTime, formatFromNow } from '@/lib/utils'
import { toast } from 'vue-sonner'

const route = useRoute()
const router = useRouter()
const catalog = useCatalogStore()

const envId = computed(() => String(route.params.id ?? ''))
const env = computed(() => catalog.environmentById(envId.value))

const tab = ref('overview')
const detecting = ref(false)

/** 被多少个 Adapter 使用 —— Environment 可被多个 Adapter 共享 */
const usageCount = computed(() => catalog.adaptersOfEnvironment(envId.value).length)
const usedAdapters = computed(() => catalog.adaptersOfEnvironment(envId.value))

/* ───────────────────────── 类型语义说明 ───────────────────────── */

const TYPE_SEMANTIC: Record<EnvironmentType, string> = {
  conda:
    'Conda 环境由 conda 独立管理。SkillHub 只读取其 Python 版本与已安装包，不会修改环境内容；同一个 conda 环境可以被多个 Adapter 共享使用。',
  venv:
    'Python venv 是项目私有的隔离解释器。SkillHub 通过该环境下的 python 可执行文件调用脚本，不负责创建环境或安装依赖。',
  embedded:
    'Embedded Python 是随项目分发的精简解释器，通常不含完整标准库与 pip。缺少这些组件时，依赖检测与脚本调用能力会受到限制。',
  existing:
    'Existing Python 指机器上已存在的系统级解释器。SkillHub 只连接使用，不会向其中安装任何包，也不会修改其内容。',
}

/* ───────────────────────── 概览定义列表 ───────────────────────── */

interface DefItem {
  label: string
  value: string
  mono?: boolean
}

const overviewItems = computed<DefItem[]>(() => {
  const e = env.value
  if (!e) return []
  const items: DefItem[] = [
    { label: '名称', value: e.name },
    { label: '类型', value: ENVIRONMENT_TYPE_LABEL[e.type] },
    { label: '状态', value: ENVIRONMENT_STATUS_META[e.status].label },
    { label: '环境路径', value: e.path || '—', mono: true },
    { label: 'Python 版本', value: e.pythonVersion || '—', mono: true },
    { label: 'Python 可执行文件', value: e.pythonExecutable || '—', mono: true },
    { label: '被 Adapter 使用', value: `${usageCount.value} 个` },
    {
      label: '最近检测',
      value: e.lastCheckedAt ? `${formatFromNow(e.lastCheckedAt)}（${formatDateTime(e.lastCheckedAt)}）` : '—',
    },
    { label: '创建时间', value: formatDateTime(e.createdAt) },
    { label: '更新时间', value: formatDateTime(e.updatedAt) },
  ]

  if (e.type === 'conda') {
    items.push({ label: 'Conda 环境名', value: e.condaEnvName || '—', mono: true })
    items.push({ label: 'conda 可执行文件', value: e.condaExecutable || '—', mono: true })
  } else if (e.type === 'venv') {
    items.push({ label: '虚拟环境路径', value: e.path || '—', mono: true })
    items.push({ label: '解释器', value: e.pythonExecutable || '—', mono: true })
  } else if (e.type === 'embedded') {
    items.push({ label: '标准库', value: e.hasStdLib ? '已包含' : '缺失' })
    items.push({ label: 'pip', value: e.hasPip ? '可用' : '不可用' })
  } else {
    items.push({ label: '解释器路径', value: e.pythonExecutable || '—', mono: true })
    items.push({ label: '解释器版本', value: e.pythonVersion || '—', mono: true })
  }

  return items
})

const pythonItems = computed<DefItem[]>(() => {
  const e = env.value
  if (!e) return []
  return [
    { label: 'Python 版本', value: e.pythonVersion || '—', mono: true },
    { label: '解释器路径', value: e.pythonExecutable || '—', mono: true },
    { label: '环境路径', value: e.path || '—', mono: true },
    { label: '最近检测', value: `${formatFromNow(e.lastCheckedAt)}（${formatDateTime(e.lastCheckedAt)}）` },
  ]
})

/* ───────────────────────── 已安装依赖（真实检测结果） ───────────────────────── */

const packageColumns: DataColumn[] = [
  { key: 'name', label: '包名称', sortable: true, wrap: true },
  { key: 'version', label: '版本', sortable: true },
  { key: 'installed', label: '安装状态', align: 'right' },
]

const packageRows = computed(() =>
  (env.value?.packages ?? []).map((p) => ({ name: p.name, version: p.version, installed: p.installed })),
)

/* ───────────────────────── 检测（真实执行目标解释器） ───────────────────────── */

async function detect() {
  const e = env.value
  if (!e || detecting.value) return
  detecting.value = true

  const result = await detectEnvironment(e.pythonExecutable)
  detecting.value = false

  if (result === null) {
    toast.error('检测失败', { description: 'Host API 不可用，请确认 dev server 已启动。' })
    return
  }

  if (!result.ok) {
    catalog.updateEnvironment(e.id, { status: 'error' })
    toast.error('环境检测失败', { description: result.error })
    return
  }

  const packages = result.packages ?? []
  const status = result.hasPip && result.hasStdLib ? 'ok' : 'warning'
  catalog.updateEnvironment(e.id, {
    pythonVersion: result.pythonVersion ?? e.pythonVersion,
    pythonExecutable: result.pythonExecutable ?? e.pythonExecutable,
    path: result.path ?? e.path,
    hasStdLib: result.hasStdLib,
    hasPip: result.hasPip,
    packages,
    status,
  })

  toast.success('环境检测完成', {
    description: `Python ${result.pythonVersion} · ${packages.length} 个包 · ${ENVIRONMENT_STATUS_META[status].label}`,
  })
}

/* ───────────────────────── 编辑 ───────────────────────── */

const editOpen = ref(false)
const editForm = reactive({
  name: '',
  description: '',
  pythonVersion: '',
  pythonExecutable: '',
  path: '',
})
const editErrors = reactive<Record<string, string>>({})

function openEdit() {
  const e = env.value
  if (!e) return
  editForm.name = e.name
  editForm.description = e.description
  editForm.pythonVersion = e.pythonVersion
  editForm.pythonExecutable = e.pythonExecutable
  editForm.path = e.path
  for (const key of Object.keys(editErrors)) delete editErrors[key]
  editOpen.value = true
}

function saveEdit() {
  const e = env.value
  if (!e) return
  for (const key of Object.keys(editErrors)) delete editErrors[key]
  const name = editForm.name.trim()
  if (!name) editErrors.name = '请填写显示名称'
  else if (catalog.environments.some((x) => x.id !== e.id && x.name === name))
    editErrors.name = '显示名称已存在，不可重名'
  if (!editForm.pythonExecutable.trim()) editErrors.pythonExecutable = '请点击浏览选择 Python 可执行文件'
  if (!editForm.path.trim()) editErrors.path = '请点击浏览选择环境目录'
  if (Object.keys(editErrors).length) return

  catalog.updateEnvironment(e.id, {
    name: editForm.name.trim(),
    description: editForm.description.trim(),
    pythonVersion: editForm.pythonVersion.trim(),
    pythonExecutable: editForm.pythonExecutable.trim(),
    path: editForm.path.trim(),
  })
  editOpen.value = false
  toast.success('Environment 已更新', { description: editForm.name.trim() })
}

/* ───────────────────────── 删除 ───────────────────────── */

const deleteOpen = ref(false)

function requestDelete() {
  const e = env.value
  if (!e) return
  if (e.isBuiltin) {
    toast.error('内置环境不可删除', { description: 'SkillHub 自身运行环境受保护。' })
    return
  }
  if (usageCount.value > 0) {
    toast.error('无法删除该 Environment', {
      description: `该 Environment 当前被 ${usageCount.value} 个 Adapter 使用，请先解除关联。`,
    })
    return
  }
  deleteOpen.value = true
}

async function confirmDelete() {
  const e = env.value
  if (!e) return
  const result = await catalog.deleteEnvironment(e.id)
  if (!result.ok) {
    toast.error('删除失败', { description: result.error })
    return
  }
  deleteOpen.value = false
  toast.success('已删除 Environment', { description: e.name })
  router.push('/environments')
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <template v-if="!env">
      <PageHeader title="Environment 详情" description="该 Environment 不存在或已被删除。" />
      <EmptyState
        :icon="BoxesIcon"
        title="未找到该 Environment"
        description="它可能已被删除，或链接地址有误。"
        action-label="返回 Environment 列表"
        @action="router.push('/environments')"
      />
    </template>

    <template v-else>
      <PageHeader :title="env.name" :description="env.description">
        <template #meta>
          <Badge variant="secondary">{{ ENVIRONMENT_TYPE_LABEL[env.type] }}</Badge>
          <StatusBadge :meta="ENVIRONMENT_STATUS_META[env.status]" />
          <span class="text-xs text-muted-foreground">Python {{ env.pythonVersion }}</span>
          <Badge v-if="env.isBuiltin" variant="outline">内置环境</Badge>
        </template>

        <template #actions>
          <Button variant="outline" size="sm" :disabled="detecting" @click="detect">
            <RefreshCwIcon :class="detecting && 'animate-spin'" />
            重新检测
          </Button>
          <Button variant="outline" size="sm" @click="openEdit">
            <PencilIcon />
            编辑
          </Button>
          <Button variant="outline" size="sm" class="text-destructive" @click="requestDelete">
            <Trash2Icon />
            删除
          </Button>
        </template>
      </PageHeader>

      <Tabs v-model="tab">
        <TabsList variant="line">
          <TabsTrigger value="overview">概览</TabsTrigger>
          <TabsTrigger value="python">Python 信息</TabsTrigger>
          <TabsTrigger value="packages">已安装依赖</TabsTrigger>
          <TabsTrigger value="adapters">使用中的 Adapter</TabsTrigger>
        </TabsList>

        <!-- 1. 概览 -->
        <TabsContent value="overview">
          <Card>
            <CardHeader class="pb-2">
              <CardTitle>基本信息</CardTitle>
              <CardDescription>Environment 只描述「用什么 Python 环境」，可被多个 Adapter 共享。</CardDescription>
            </CardHeader>
            <CardContent>
              <dl class="grid gap-3 sm:grid-cols-2">
                <div v-for="item in overviewItems" :key="item.label" class="flex min-w-0 flex-col gap-0.5">
                  <dt class="text-xs text-muted-foreground">{{ item.label }}</dt>
                  <dd :class="cn('break-all', item.mono ? 'font-mono text-xs' : 'text-sm')">{{ item.value }}</dd>
                </div>
              </dl>
            </CardContent>
          </Card>
        </TabsContent>

        <!-- 2. Python 信息 -->
        <TabsContent value="python">
          <Card>
            <CardHeader class="pb-2">
              <CardTitle>Python 运行时信息</CardTitle>
              <CardDescription>来源为环境检测结果，仅作为调用与依赖检查依据。</CardDescription>
            </CardHeader>
            <CardContent class="flex flex-col gap-4">
              <dl class="grid gap-3 sm:grid-cols-2">
                <div v-for="item in pythonItems" :key="item.label" class="flex min-w-0 flex-col gap-0.5">
                  <dt class="text-xs text-muted-foreground">{{ item.label }}</dt>
                  <dd :class="cn('break-all', item.mono ? 'font-mono text-xs' : 'text-sm')">{{ item.value }}</dd>
                </div>
              </dl>

              <div class="rounded-lg border border-border p-3">
                <p class="mb-1 text-xs font-medium">{{ ENVIRONMENT_TYPE_LABEL[env.type] }} 语义说明</p>
                <p class="text-sm text-muted-foreground">{{ TYPE_SEMANTIC[env.type] }}</p>
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        <!-- 3. 已安装依赖 -->
        <TabsContent value="packages">
          <Card>
            <CardHeader class="flex-row items-center justify-between pb-2">
              <div>
                <CardTitle>已安装依赖</CardTitle>
                <CardDescription>依赖列表来自真实执行该 Python 解释器（importlib.metadata）读取的包清单。</CardDescription>
              </div>
              <Badge variant="outline" class="text-[10px]">真实检测</Badge>
            </CardHeader>
            <CardContent>
              <DataTable
                :columns="packageColumns"
                :rows="packageRows"
                row-key="name"
                :page-size="8"
                empty-title="暂无依赖检测结果"
                empty-description="先执行一次环境检测，即可获得依赖列表。"
              >
                <template #cell-name="{ row }">
                  <span :class="cn('font-medium', !row.installed && 'text-destructive')">{{ row.name }}</span>
                </template>

                <template #cell-version="{ row }">
                  <span :class="cn('font-mono text-xs', !row.installed && 'text-destructive')">
                    {{ row.version || '—' }}
                  </span>
                </template>

                <template #cell-installed="{ row }">
                  <Badge v-if="row.installed" variant="outline">已安装</Badge>
                  <Badge v-else variant="destructive">未安装</Badge>
                </template>
              </DataTable>
            </CardContent>
          </Card>
        </TabsContent>

        <!-- 4. 使用中的 Adapter -->
        <TabsContent value="adapters">
          <Card>
            <CardHeader class="flex-row items-center justify-between pb-2">
              <div>
                <CardTitle>使用中的 Adapter</CardTitle>
                <CardDescription>一个 Environment 可以被多个 Adapter 共享使用。</CardDescription>
              </div>
              <Badge variant="outline">{{ usedAdapters.length }} 个</Badge>
            </CardHeader>
            <CardContent class="flex flex-col gap-2">
              <p class="text-xs text-muted-foreground">
                一个 Environment 可以被多个 Adapter 共享使用；在此修改环境会影响所有关联的 Adapter。
              </p>

              <EmptyState
                v-if="!usedAdapters.length"
                :icon="BlocksIcon"
                title="还没有 Adapter 使用该 Environment"
                description="在创建或编辑 Adapter 时选择该环境，即可建立关联。"
                action-label="添加 Adapter"
                @action="router.push('/adapters/create')"
              />

              <div v-else class="flex flex-col gap-2">
                <ResourceCard
                  v-for="a in usedAdapters"
                  :key="a.id"
                  :title="a.name"
                  :description="`Python ${a.environmentId ? (catalog.environmentById(a.environmentId)?.pythonVersion ?? '—') : '—'} · ${ADAPTER_STATUS_META[a.status].label}`"
                  :icon="BlocksIcon"
                  :to="`/adapters/${a.id}`"
                />
              </div>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </template>

    <!-- 编辑对话框 -->
    <Dialog v-model:open="editOpen">
      <DialogContent class="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>编辑 Environment</DialogTitle>
          <DialogDescription>修改后会对所有使用该环境的 Adapter 生效。</DialogDescription>
        </DialogHeader>

        <div class="flex flex-col gap-3">
          <div class="grid gap-2">
            <Label for="env-edit-name">显示名称</Label>
            <Input id="env-edit-name" v-model="editForm.name" :aria-invalid="!!editErrors.name" />
            <p v-if="editErrors.name" class="text-xs text-destructive">{{ editErrors.name }}</p>
          </div>

          <div class="grid gap-2">
            <Label for="env-edit-desc">描述</Label>
            <Textarea id="env-edit-desc" v-model="editForm.description" rows="2" />
          </div>

          <div class="grid gap-2 sm:grid-cols-2">
            <div class="grid gap-2">
              <Label for="env-edit-version">Python 版本</Label>
              <Input id="env-edit-version" v-model="editForm.pythonVersion" class="font-mono" />
            </div>
            <div class="grid gap-2">
              <Label for="env-edit-path">环境路径</Label>
              <PathField
                id="env-edit-path"
                v-model="editForm.path"
                mode="directory"
                placeholder="选择环境目录"
                :aria-invalid="!!editErrors.path"
              />
            </div>
          </div>
          <p v-if="editErrors.path" class="-mt-1 text-xs text-destructive">{{ editErrors.path }}</p>

          <div class="grid gap-2">
            <Label for="env-edit-exe">Python 可执行文件</Label>
            <PathField
              id="env-edit-exe"
              v-model="editForm.pythonExecutable"
              mode="file"
              placeholder="选择 python.exe"
              :aria-invalid="!!editErrors.pythonExecutable"
            />
            <p v-if="editErrors.pythonExecutable" class="text-xs text-destructive">{{ editErrors.pythonExecutable }}</p>
          </div>
        </div>

        <DialogFooter>
          <Button class="mr-auto" variant="outline" size="sm" @click="editOpen = false"><ArrowLeftIcon /></Button>
          <Button size="sm" @click="saveEdit">保存</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <!-- 删除确认 -->
    <ConfirmDialog
      v-model="deleteOpen"
      title="删除 Environment"
      confirm-label="删除"
      @confirm="confirmDelete"
    >
      确认删除「{{ env?.name }}」？该 Environment 当前未被任何 Adapter 使用，删除后仅从注册表移除，不会影响磁盘上的 Python 环境。
    </ConfirmDialog>
  </div>
</template>

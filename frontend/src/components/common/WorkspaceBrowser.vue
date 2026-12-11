<script setup lang="ts">
/**
 * 工作区浏览：目录树、大小统计、预览（图片/音频/视频/文本/PDF）、多选删除。
 * 删除前确认；超过 previewMaxMb（平台限制）的文件不预览，只提供下载。
 */
import { computed, onMounted, ref, watch } from 'vue'
import {
  ArrowLeftIcon,
  ChevronRightIcon,
  DownloadIcon,
  EyeIcon,
  FileIcon,
  FolderIcon,
  RefreshCwIcon,
  Trash2Icon,
  UploadIcon,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Checkbox } from '@/components/ui/checkbox'
import { Progress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { listConfig, writeConfig } from '@/lib/host-api'
import {
  workspaceDelete,
  workspaceFileUrl,
  workspaceList,
  workspaceUpload,
  type WorkspaceItem,
  type WorkspaceListing,
  type WorkspaceTarget,
} from '@/lib/backend-api'
import { fileToBase64, formatDateTime } from '@/lib/utils'
import { toast } from 'vue-sonner'

/** kind：adapter 走 plugin/<id>/workspace；composite 走 plugin/composite/<id>/workspace */
const props = withDefaults(defineProps<{ id: string; kind?: WorkspaceTarget }>(), {
  kind: 'adapter',
})

const isComposite = computed(() => props.kind === 'composite')

const listing = ref<WorkspaceListing | null>(null)
const loading = ref(false)
const currentPath = ref('')
const selected = ref<string[]>([])
const deleteOpen = ref(false)
const deleting = ref(false)
const pendingDelete = ref<string[]>([])

const quotaInput = ref(0)
const savingQuota = ref(false)

/** Adapter 未单独设置配额时，输入框展示平台默认值，而不是 0 */
const isDefaultQuota = computed(() => !listing.value?.quotaMb)

watch(listing, (value) => {
  quotaInput.value = value ? value.quotaMb || value.defaultQuotaMb || 0 : 0
})

/** 配额保存在 config/adapters/<id>.json（Host API 是唯一写者） */
async function persistQuota(value: number) {
  savingQuota.value = true
  try {
    const records = (await listConfig<Record<string, unknown>>('adapters')) ?? []
    const record = records.find((r) => String(r.id) === props.id)
    if (!record) {
      toast.error('未找到 Adapter 配置')
      return
    }
    const saved = await writeConfig('adapters', props.id, {
      ...record,
      workspaceQuotaMb: value,
    })
    if (!saved) {
      toast.error('保存失败', { description: 'Host API 未连接' })
      return
    }
    toast.success(value > 0 ? '配额已保存' : '已跟随平台默认配额')
    await load()
  } catch (e) {
    toast.error('保存失败', { description: String((e as Error).message || e) })
  } finally {
    savingQuota.value = false
  }
}

function saveQuota() {
  return persistQuota(Number(quotaInput.value) || 0)
}

/** 清掉单独设置，重新跟随平台默认值（0 = 用默认） */
function followDefault() {
  return persistQuota(0)
}

const effectiveQuotaMb = computed(
  () => listing.value?.quotaMb || listing.value?.defaultQuotaMb || 0,
)

const usagePct = computed(() => {
  const used = listing.value?.usageBytes ?? 0
  const quota = effectiveQuotaMb.value * 1024 * 1024
  if (!quota) return null
  // 保留一位小数，避免刚写入几 MB 就显示 0%
  return Math.min(100, Math.round((used / quota) * 1000) / 10)
})

const usageDotClass = computed(() => {
  const pct = usagePct.value ?? 0
  if (pct < 30) return 'bg-emerald-500'
  if (pct < 60) return 'bg-amber-500'
  return 'bg-rose-500'
})

const crumbs = computed(() => {
  const parts = currentPath.value ? currentPath.value.split('/') : []
  return [{ label: 'workspace', path: '' }, ...parts.map((p, i) => ({
    label: p,
    path: parts.slice(0, i + 1).join('/'),
  }))]
})

function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MB`
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`
}

async function load(path = currentPath.value) {
  loading.value = true
  selected.value = []
  try {
    listing.value = await workspaceList(props.id, path, props.kind)
    currentPath.value = listing.value.path
  } catch (e) {
    toast.error('读取工作区失败', { description: String((e as Error).message || e) })
    listing.value = null
  } finally {
    loading.value = false
  }
}

function enter(item: WorkspaceItem) {
  if (item.dir) void load(item.path)
}

/* ───────────────── 上传 ───────────────── */

const fileInput = ref<HTMLInputElement | null>(null)
const uploading = ref(false)

/** 上传到当前所在目录，重名由后端自动加序号 */
async function onFilesPicked(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = '' // 允许连续选同一个文件
  if (!files.length) return

  uploading.value = true
  let uploaded = 0
  try {
    for (const file of files) {
      const data = await fileToBase64(file)
      await workspaceUpload(props.id, file.name, data, currentPath.value, props.kind)
      uploaded += 1
    }
    toast.success(`已上传 ${uploaded} 个文件`, { description: currentPath.value || 'workspace' })
    await load()
  } catch (e) {
    toast.error('上传失败', { description: String((e as Error).message || e) })
  } finally {
    uploading.value = false
  }
}

function toggle(path: string) {
  selected.value = selected.value.includes(path)
    ? selected.value.filter((p) => p !== path)
    : [...selected.value, path]
}

function toggleAll() {
  const all = (listing.value?.items ?? []).map((i) => i.path)
  selected.value = selected.value.length === all.length ? [] : all
}

/* ───────────────── 预览 ───────────────── */

const previewOpen = ref(false)
const previewItem = ref<WorkspaceItem | null>(null)
const zoom = ref(1)
const offsetX = ref(0)
const offsetY = ref(0)
const dragging = ref(false)
let dragStart = { x: 0, y: 0, ox: 0, oy: 0 }

function resetView() {
  zoom.value = 1
  offsetX.value = 0
  offsetY.value = 0
}

/** 滚轮缩放（1x – 5x） */
function onWheel(event: WheelEvent) {
  const next = Math.min(5, Math.max(1, zoom.value * (event.deltaY < 0 ? 1.15 : 0.87)))
  zoom.value = Math.round(next * 100) / 100
  if (zoom.value === 1) {
    offsetX.value = 0
    offsetY.value = 0
  }
}

/** 双击：在 1x 与 2.5x 之间切换 */
function toggleZoom() {
  if (zoom.value > 1) {
    resetView()
  } else {
    zoom.value = 2.5
  }
}

function startDrag(event: MouseEvent) {
  if (zoom.value <= 1) return
  dragging.value = true
  dragStart = { x: event.clientX, y: event.clientY, ox: offsetX.value, oy: offsetY.value }
}

function onDrag(event: MouseEvent) {
  if (!dragging.value) return
  offsetX.value = dragStart.ox + (event.clientX - dragStart.x)
  offsetY.value = dragStart.oy + (event.clientY - dragStart.y)
}

function endDrag() {
  dragging.value = false
}
const previewText = ref('')
const previewLoading = ref(false)

const IMAGE = ['png', 'jpg', 'jpeg', 'webp', 'gif', 'svg', 'bmp']
const AUDIO = ['mp3', 'wav', 'ogg', 'm4a', 'flac']
const VIDEO = ['mp4', 'webm', 'mov']
const TEXT = ['txt', 'md', 'json', 'py', 'log', 'csv', 'yaml', 'yml', 'ini', 'toml', 'xml', 'html', 'js', 'ts', 'vue']
const PDF = ['pdf']

function ext(name: string): string {
  return name.includes('.') ? name.split('.').pop()!.toLowerCase() : ''
}

const previewKind = computed<'image' | 'audio' | 'video' | 'text' | 'pdf' | 'none'>(() => {
  const item = previewItem.value
  if (!item) return 'none'
  const e = ext(item.name)
  if (IMAGE.includes(e)) return 'image'
  if (AUDIO.includes(e)) return 'audio'
  if (VIDEO.includes(e)) return 'video'
  if (TEXT.includes(e)) return 'text'
  if (PDF.includes(e)) return 'pdf'
  return 'none'
})

const tooLarge = computed(
  () => (previewItem.value?.size ?? 0) > previewMaxMb.value * 1024 * 1024,
)

/** 预览上限来自平台限制（config/platform.json），随工作区响应一起返回 */
const previewMaxMb = computed(() => listing.value?.previewMaxMb ?? 20)

const previewUrl = computed(() =>
  previewItem.value ? workspaceFileUrl(props.id, previewItem.value.path, props.kind) : '',
)

async function preview(item: WorkspaceItem) {
  if (item.dir) return
  previewItem.value = item
  previewText.value = ''
  resetView()
  previewOpen.value = true
  if (tooLarge.value) return

  if (previewKind.value === 'text') {
    previewLoading.value = true
    try {
      const res = await fetch(previewUrl.value)
      previewText.value = (await res.text()).slice(0, 200_000)
    } catch {
      previewText.value = '（读取失败）'
    } finally {
      previewLoading.value = false
    }
  }
}

function download(item = previewItem.value) {
  if (!item) return
  const link = document.createElement('a')
  link.href = workspaceFileUrl(props.id, item.path, props.kind)
  link.download = item.name
  link.click()
}

/* ───────────────── 删除 ───────────────── */

function askDelete(paths: string[]) {
  if (!paths.length) return
  pendingDelete.value = paths
  deleteOpen.value = true
}

async function doDelete() {
  deleting.value = true
  try {
    const result = await workspaceDelete(props.id, pendingDelete.value, props.kind)
    if (result.errors?.length) {
      toast.warning('部分删除失败', { description: result.errors.join('；').slice(0, 200) })
    } else {
      toast.success(`已删除 ${result.removed.length} 项`)
    }
    deleteOpen.value = false
    pendingDelete.value = []
    await load()
  } catch (e) {
    toast.error('删除失败', { description: String((e as Error).message || e) })
  } finally {
    deleting.value = false
  }
}

onMounted(() => void load(''))
</script>

<template>
  <div class="flex flex-col gap-3">
    <!-- 用量 -->
    <div class="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-border px-3 py-2">
      <div class="min-w-0 flex-1">
        <div class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs leading-none">
          <span class="leading-none text-muted-foreground">工作区占用</span>
          <span class="tabular font-medium leading-none">{{ formatBytes(listing?.usageBytes) }}</span>
          <span v-if="effectiveQuotaMb" class="leading-none text-muted-foreground">
            / {{ effectiveQuotaMb }} MB<template v-if="isDefaultQuota">（默认）</template>
          </span>
          <span v-if="usagePct !== null" class="inline-flex h-4 items-center gap-1.5 leading-none">
            <span class="size-2 shrink-0 rounded-full" :class="usageDotClass" />
            <span class="tabular font-medium leading-none">{{ usagePct }}%</span>
          </span>
        </div>
        <Progress
          v-if="usagePct !== null"
          :model-value="usagePct"
          class="mt-2 h-1.5"
        />
      </div>
      <div v-if="!isComposite" class="flex shrink-0 items-center gap-1.5">
        <span class="text-xs leading-none text-muted-foreground">配额</span>
        <Input v-model.number="quotaInput" type="number" min="0" class="h-7 w-24" />
        <span class="text-xs leading-none text-muted-foreground">MB</span>
        <span
          v-if="isDefaultQuota"
          class="rounded bg-muted px-1.5 py-0.5 text-[10px] leading-none text-muted-foreground"
          title="未单独设置，使用平台默认值；保存后写入本 Adapter"
        >
          默认
        </span>
        <Button v-else variant="ghost" size="sm" :disabled="savingQuota" @click="followDefault">
          跟随默认
        </Button>
        <Button variant="outline" size="sm" :disabled="savingQuota" @click="saveQuota">
          {{ savingQuota ? '保存中…' : '保存' }}
        </Button>
      </div>
      <Button variant="outline" size="sm" :disabled="loading" @click="load()">
        <RefreshCwIcon :class="loading && 'animate-spin'" />
        重新扫描
      </Button>
    </div>

    <!-- 路径 + 操作 -->
    <div class="flex flex-wrap items-center gap-2">
      <div class="flex min-w-0 flex-1 flex-wrap items-center gap-1 text-xs">
        <template v-for="(c, i) in crumbs" :key="c.path">
          <ChevronRightIcon v-if="i" class="size-3 text-muted-foreground" />
          <button
            type="button"
            class="truncate rounded px-1 py-0.5 font-mono text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            @click="load(c.path)"
          >
            {{ c.label }}
          </button>
        </template>
      </div>
      <Button
        v-if="selected.length"
        variant="destructive"
        size="sm"
        @click="askDelete(selected)"
      >
        <Trash2Icon />
        删除 {{ selected.length }} 项
      </Button>
      <Button variant="outline" size="sm" :disabled="uploading" @click="fileInput?.click()">
        <UploadIcon :class="uploading && 'animate-pulse'" />
        {{ uploading ? '上传中…' : '上传' }}
      </Button>
      <input ref="fileInput" type="file" multiple class="hidden" @change="onFilesPicked" />
    </div>

    <!-- 列表 -->
    <div class="rounded-lg border border-border">
      <div class="flex items-center gap-3 border-b border-border px-3 py-1.5 text-xs text-muted-foreground">
        <Checkbox
          :model-value="selected.length === (listing?.items.length ?? 0) && selected.length > 0"
          @update:model-value="toggleAll"
        />
        <span class="flex-1">名称</span>
        <span class="w-20 text-right">大小</span>
        <span class="w-32 text-right max-sm:hidden">修改时间</span>
        <span class="w-16" />
      </div>

      <!-- 骨架加载 -->
      <div v-if="loading" class="divide-y divide-border">
        <div v-for="n in 6" :key="n" class="flex items-center gap-3 px-3 py-2.5">
          <Skeleton class="size-4 rounded" />
          <Skeleton class="h-4 flex-1" />
          <Skeleton class="h-4 w-16" />
          <Skeleton class="h-4 w-24 max-sm:hidden" />
        </div>
      </div>

      <div v-else-if="listing?.items.length" class="divide-y divide-border">
        <div
          v-for="item in listing.items"
          :key="item.path"
          class="flex items-center gap-3 px-3 py-2 text-sm transition-colors hover:bg-muted/40"
        >
          <Checkbox :model-value="selected.includes(item.path)" @update:model-value="toggle(item.path)" />

          <button
            type="button"
            class="flex min-w-0 flex-1 items-center gap-2 text-left"
            @click="enter(item)"
          >
            <FolderIcon v-if="item.dir" class="size-4 shrink-0 text-muted-foreground" />
            <FileIcon v-else class="size-4 shrink-0 text-muted-foreground" />
            <span class="truncate" :class="item.dir && 'hover:underline'">{{ item.name }}</span>
          </button>

          <span class="tabular w-20 shrink-0 text-right text-xs text-muted-foreground">
            {{ item.dir ? '文件夹' : formatBytes(item.size) }}
          </span>
          <span class="w-32 shrink-0 text-right text-xs text-muted-foreground max-sm:hidden">
            {{ formatDateTime(item.mtime) }}
          </span>

          <span class="flex w-16 shrink-0 justify-end gap-1">
            <Button
              v-if="!item.dir"
              variant="ghost"
              size="icon-sm"
              aria-label="预览"
              @click="preview(item)"
            >
              <EyeIcon />
            </Button>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="删除"
              @click="askDelete([item.path])"
            >
              <Trash2Icon />
            </Button>
          </span>
        </div>
      </div>

      <div v-else class="flex flex-col items-center gap-1 px-3 py-8 text-center">
        <UploadIcon class="size-5 text-muted-foreground" />
        <p class="text-sm">这个目录是空的</p>
        <p class="text-xs text-muted-foreground">Skill 运行时写入的文件会出现在这里</p>
      </div>
    </div>

    <!-- 预览 -->
    <Dialog v-model:open="previewOpen">
      <DialogContent class="flex h-[92vh] w-[95vw] max-w-[95vw] flex-col overflow-hidden">
        <DialogHeader>
          <DialogTitle class="min-w-0 truncate font-mono text-sm" :title="previewItem?.name">
            {{ previewItem?.name }}
          </DialogTitle>
          <DialogDescription>
            {{ formatBytes(previewItem?.size) }} · {{ previewItem && formatDateTime(previewItem.mtime) }}
          </DialogDescription>
        </DialogHeader>

        <div v-if="tooLarge" class="rounded-lg border border-dashed border-border px-3 py-6 text-center text-sm text-muted-foreground">
          文件超过 {{ previewMaxMb }} MB，不提供预览
        </div>

        <div
          v-else-if="previewKind === 'image'"
          class="relative flex min-h-0 w-full flex-1 items-center justify-center overflow-hidden rounded-md border border-border bg-muted/30"
          @wheel.prevent="onWheel"
          @mousedown="startDrag"
          @mousemove="onDrag"
          @mouseup="endDrag"
          @mouseleave="endDrag"
          @dblclick="toggleZoom"
        >
          <img
            :src="previewUrl"
            :alt="previewItem?.name"
            draggable="false"
            class="max-h-full max-w-full select-none object-contain"
            :class="
              dragging ? 'cursor-grabbing' : zoom > 1 ? 'cursor-grab' : 'cursor-zoom-in'
            "
            :style="{
              transform: `translate(${offsetX}px, ${offsetY}px) scale(${zoom})`,
              transition: dragging ? 'none' : 'transform 120ms',
            }"
          />
          <span
            class="pointer-events-none absolute bottom-1.5 right-2 rounded bg-background/80 px-1.5 py-0.5 text-[10px] text-muted-foreground"
          >
            {{ Math.round(zoom * 100) }}% · 双击放大 · 滚轮缩放 · 拖动平移
          </span>
        </div>
        <audio v-else-if="previewKind === 'audio'" :src="previewUrl" controls class="w-full" />
        <video v-else-if="previewKind === 'video'" :src="previewUrl" controls class="max-h-[60vh] w-full rounded-md" />
        <pre
          v-else-if="previewKind === 'text'"
          class="max-h-[60vh] overflow-auto rounded-md border border-border bg-muted/40 p-3 text-xs"
        >{{ previewLoading ? '读取中…' : previewText }}</pre>
        <iframe
          v-else-if="previewKind === 'pdf'"
          :src="previewUrl"
          class="h-[60vh] w-full rounded-md border border-border"
          title="PDF 预览"
        />
        <div v-else class="rounded-lg border border-dashed border-border px-3 py-6 text-center text-sm text-muted-foreground">
          该类型不支持预览，可下载后查看
        </div>

        <DialogFooter class="gap-2">
          <Button variant="outline" size="sm" class="mr-auto" @click="previewOpen = false">
            <ArrowLeftIcon />
          </Button>
          <Button v-if="previewItem" variant="outline" size="sm" @click="download()">
            <DownloadIcon />
            下载
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <ConfirmDialog
      v-model="deleteOpen"
      title="删除这些文件？"
      :description="`将永久删除 ${pendingDelete.length} 项及其内容，无法恢复。`"
      confirm-label="删除"
      :loading="deleting"
      @confirm="doDelete"
    />
  </div>
</template>
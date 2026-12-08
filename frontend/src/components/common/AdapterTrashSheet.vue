<script setup lang="ts">
import { ref, watch } from 'vue'
import {
  ArchiveRestoreIcon,
  RefreshCwIcon,
  Trash2Icon,
} from '@lucide/vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { useCatalogStore } from '@/stores/catalog'
import { formatDateTime } from '@/lib/utils'
import type { TrashEntry } from '@/lib/host-api'
import { toast } from 'vue-sonner'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ 'update:open': [boolean] }>()

const catalog = useCatalogStore()
const entries = ref<TrashEntry[]>([])
const loading = ref(false)
const busy = ref('')
const armed = ref('')

async function load() {
  loading.value = true
  entries.value = (await catalog.loadTrash()) ?? []
  loading.value = false
}

watch(
  () => props.open,
  (open) => {
    if (open) {
      armed.value = ''
      void load()
    }
  },
)

async function restore(entry: TrashEntry) {
  busy.value = entry.entry
  const res = await catalog.restoreTrash(entry.entry)
  busy.value = ''
  if (!res.ok) {
    toast.error('恢复失败', { description: res.error })
    return
  }
  toast.success('已恢复到 plugin/', { description: entry.adapterId })
  await load()
}

async function purge(entry: TrashEntry) {
  if (armed.value !== entry.entry) {
    armed.value = entry.entry
    return
  }
  busy.value = entry.entry
  const res = await catalog.purgeTrash(entry.entry)
  busy.value = ''
  armed.value = ''
  if (!res.ok) {
    toast.error('彻底删除失败', { description: res.error })
    return
  }
  toast.success('已彻底删除', { description: entry.name })
  await load()
}
</script>

<template>
  <Sheet :open="props.open" @update:open="emit('update:open', $event)">
    <SheetContent side="right" class="w-full p-4 md:p-6 sm:max-w-xl">
      <SheetHeader>
        <SheetTitle>垃圾站</SheetTitle>
        <SheetDescription>
          放入垃圾站的 Adapter 可以恢复；彻底删除会连同代码目录一起删除，无法恢复。
        </SheetDescription>
      </SheetHeader>

      <div class="mt-4 flex items-center justify-between">
        <span class="text-xs text-muted-foreground">{{ entries.length }} 个可恢复项</span>
        <Button variant="ghost" size="sm" :disabled="loading" @click="load">
          <RefreshCwIcon :class="loading && 'animate-spin'" />
          刷新
        </Button>
      </div>

      <div v-if="!entries.length" class="mt-8 text-sm text-muted-foreground">
        {{ loading ? '读取中…' : '垃圾站是空的' }}
      </div>

      <div v-else class="mt-4 flex flex-col gap-3">
        <div
          v-for="item in entries"
          :key="item.entry"
          class="rounded-lg border border-border bg-card px-4 py-3.5"
        >
          <div class="flex flex-wrap items-center gap-2">
            <span class="text-sm font-medium">{{ item.name }}</span>
            <code class="text-[10px] text-muted-foreground">{{ item.adapterId }}</code>
            <Badge v-if="item.hasAdapterPy" variant="secondary" class="text-[10px]">含 adapter.py</Badge>
            <Badge v-else variant="outline" class="text-[10px]">目录缺失</Badge>
            <span class="ml-auto text-xs text-muted-foreground">
              {{ formatDateTime(item.movedAt) }}
            </span>
          </div>

          <div class="mt-2 flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              :disabled="!!busy || !item.hasAdapterPy"
              @click="restore(item)"
            >
              <ArchiveRestoreIcon />
              恢复
            </Button>
            <Button
              :variant="armed === item.entry ? 'destructive' : 'outline'"
              size="sm"
              :class="armed === item.entry ? '' : 'text-destructive'"
              :disabled="!!busy"
              @click="purge(item)"
            >
              <Trash2Icon />
              {{ armed === item.entry ? '确认彻底删除' : '彻底删除' }}
            </Button>
            <span class="text-xs text-muted-foreground">记录 {{ item.records }} 份</span>
          </div>
        </div>
      </div>
    </SheetContent>
  </Sheet>
</template>
<script setup lang="ts">
import { ref, watch } from 'vue'
import {
  ArchiveIcon,
  ArrowLeftIcon,
  Trash2Icon,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'

const props = defineProps<{
  open: boolean
  name?: string
  skillCount?: number
  busy?: boolean
}>()

const emit = defineEmits<{
  'update:open': [boolean]
  trash: []
  delete: []
}>()

const arming = ref(false)

watch(
  () => props.open,
  (open) => {
    if (open) arming.value = false
  },
)
</script>

<template>
  <Dialog :open="props.open" @update:open="emit('update:open', $event)">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>删除 Adapter「{{ props.name }}」</DialogTitle>
        <DialogDescription class="leading-relaxed">
          将从平台移除「{{ props.name }}」以及它展示的
          <span class="font-medium text-foreground">{{ props.skillCount ?? 0 }} 个 Skill</span>。
          <br />
          <span class="font-medium text-foreground">放入垃圾站</span> 可以随时恢复；
          <span class="font-medium text-destructive">直接删除</span> 会连同代码目录一起删除，无法恢复。
        </DialogDescription>
      </DialogHeader>

      <DialogFooter class="gap-2 sm:justify-between">
        <Button class="mr-auto" variant="ghost" size="sm" :disabled="props.busy" @click="emit('update:open', false)">
          <ArrowLeftIcon />
        </Button>

        <div class="flex flex-wrap items-center justify-end gap-2">
          <Button variant="outline" size="sm" :disabled="props.busy" @click="emit('trash')">
            <ArchiveIcon />
            放入垃圾站
          </Button>
          <Button
            :variant="arming ? 'destructive' : 'outline'"
            size="sm"
            :class="arming ? '' : 'text-destructive'"
            :disabled="props.busy"
            @click="arming ? emit('delete') : (arming = true)"
          >
            <Trash2Icon />
            {{ arming ? '确认彻底删除' : '直接删除' }}
          </Button>
        </div>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
<script setup lang="ts">
/**
 * 文件夹选择：文本输入 + 选择文件夹按钮。
 * 浏览器只能拿到文件夹名（不含完整路径），所以保留输入框允许手填完整路径。
 */
import {
  FolderOpenIcon,
} from '@lucide/vue'
import { Input } from '@/components/ui/input'

const props = defineProps<{
  modelValue: string
  placeholder?: string
  id?: string
}>()

const emit = defineEmits<{ 'update:modelValue': [string] }>()

function onPick(event: Event) {
  const input = event.target as HTMLInputElement
  const files = input.files
  if (!files?.length) return
  const rel = (files[0] as File & { webkitRelativePath?: string }).webkitRelativePath || ''
  const folder = rel.split('/')[0]
  if (folder) emit('update:modelValue', folder)
  input.value = ''
}
</script>

<template>
  <div class="flex items-center gap-2">
    <Input
      :id="props.id"
      :model-value="props.modelValue"
      class="h-8 font-mono text-xs"
      :placeholder="props.placeholder ?? '选择或填写文件夹路径'"
      @update:model-value="emit('update:modelValue', String($event))"
    />
    <label
      class="inline-flex h-8 shrink-0 cursor-pointer items-center gap-1.5 rounded-md border border-input bg-background px-2.5 text-xs shadow-sm transition-colors hover:bg-accent"
    >
      <input type="file" webkitdirectory directory class="hidden" @change="onPick" />
      <FolderOpenIcon class="size-3.5 text-muted-foreground" />
      选择
    </label>
  </div>
</template>
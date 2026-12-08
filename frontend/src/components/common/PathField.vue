<script setup lang="ts">
/**
 * 路径字段：只读展示 + 「浏览」按钮弹出系统文件/目录选择，禁止手动输入路径。
 * - mode="file"：选择单个文件（如 python.exe / conda.exe）
 * - mode="directory"：选择目录（webkitdirectory）
 * 注意：浏览器安全沙箱只能拿到文件名 / webkitRelativePath，绝对路径需桌面端或后端补齐。
 */
import { ref } from 'vue'
import {
  FolderOpenIcon,
} from '@lucide/vue'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

const props = withDefaults(
  defineProps<{
    modelValue: string
    mode?: 'file' | 'directory'
    placeholder?: string
    id?: string
    ariaInvalid?: boolean
    class?: string
  }>(),
  { mode: 'file' },
)

const emit = defineEmits<{ 'update:modelValue': [string] }>()

const fileInput = ref<HTMLInputElement | null>(null)

function browse() {
  fileInput.value?.click()
}

function onPick(event: Event) {
  const input = event.target as HTMLInputElement
  const files = input.files
  if (!files?.length) return
  const first = files[0]!
  const value =
    props.mode === 'directory'
      ? first.webkitRelativePath.split('/')[0] || first.name
      : first.webkitRelativePath || first.name
  emit('update:modelValue', value)
  // 重置以允许重复选择同一文件再次触发 change
  input.value = ''
}
</script>

<template>
  <div :class="cn('flex items-center gap-2', props.class)">
    <Input
      :id="props.id"
      :model-value="props.modelValue"
      readonly
      :placeholder="props.placeholder ?? '点击选择'"
      class="h-8 flex-1 cursor-pointer font-mono"
      :aria-invalid="props.ariaInvalid"
      @click="browse"
    />
    <Button type="button" variant="outline" size="sm" class="shrink-0" @click="browse">
      <FolderOpenIcon />
      浏览
    </Button>
    <input
      ref="fileInput"
      type="file"
      class="hidden"
      :tabindex="-1"
      v-bind="props.mode === 'directory' ? { webkitdirectory: '' } : {}"
      @change="onPick"
    />
  </div>
</template>

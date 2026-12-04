<script setup lang="ts">
/** 下拉选择：包装官方 Select，保持「options 数组 + v-model」的扁平用法 */
import { computed } from 'vue'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { cn } from '@/lib/utils'

interface Option {
  label: string
  value: string
  disabled?: boolean
}

const props = defineProps<{
  modelValue?: string
  options: Option[]
  placeholder?: string
  disabled?: boolean
  class?: string
  id?: string
}>()

const emit = defineEmits<{ 'update:modelValue': [string] }>()

/** reka-ui 的 SelectItem 不接受空串 value，用哨兵值互转 */
const EMPTY_TOKEN = '__empty__'

const value = computed(() => (props.modelValue ? props.modelValue : EMPTY_TOKEN))
const normalizedOptions = computed(() =>
  props.options.map((opt) => ({ ...opt, value: opt.value === '' ? EMPTY_TOKEN : opt.value })),
)

function onUpdate(next: unknown) {
  const raw = next == null ? '' : String(next)
  emit('update:modelValue', raw === EMPTY_TOKEN ? '' : raw)
}
</script>

<template>
  <Select :model-value="value" :disabled="props.disabled" @update:model-value="onUpdate">
    <SelectTrigger :id="props.id" :class="cn('h-8 w-full', props.class)">
      <SelectValue :placeholder="props.placeholder ?? '请选择'" />
    </SelectTrigger>
    <SelectContent>
      <SelectItem v-for="opt in normalizedOptions" :key="opt.value" :value="opt.value" :disabled="opt.disabled">
        {{ opt.label }}
      </SelectItem>
    </SelectContent>
  </Select>
</template>

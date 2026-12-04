<script setup lang="ts">
import { ref, watch } from 'vue'
import { Switch } from '@/components/ui/switch'

/**
 * Skill 启用开关：内部先本地翻转，保证点击立即有视觉反馈；
 * 持久化由父组件完成。`resetToken` 变化时把显示同步回外部状态
 * （用于“取消关闭最后一个 Skill”时回滚）。
 */
const props = defineProps<{
  modelValue: boolean
  disabled?: boolean
  ariaLabel?: string
  resetToken?: number
}>()

const emit = defineEmits<{ 'update:modelValue': [boolean] }>()

const local = ref(props.modelValue)

watch(
  () => props.modelValue,
  (value) => {
    local.value = value
  },
)

watch(
  () => props.resetToken,
  () => {
    local.value = props.modelValue
  },
)

function onChange(value: boolean) {
  local.value = value
  emit('update:modelValue', value)
}
</script>

<template>
  <Switch
    :model-value="local"
    :disabled="props.disabled"
    :aria-label="props.ariaLabel"
    @update:model-value="onChange"
  />
</template>
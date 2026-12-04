<script setup lang="ts">
import { computed } from 'vue'
import { Button } from '@/components/ui/button'

/**
 * Skill 启停按钮（方形按钮，和 Adapter 页的启停风格一致）。
 * 点击立即本地翻转，真正的持久化由父组件完成。
 */
const props = defineProps<{
  modelValue: boolean
  disabled?: boolean
}>()

const emit = defineEmits<{ 'update:modelValue': [boolean] }>()

const label = computed(() => (props.modelValue ? '已启用' : '已禁用'))

function toggle() {
  if (props.disabled) return
  emit('update:modelValue', !props.modelValue)
}
</script>

<template>
  <Button
    variant="outline"
    size="sm"
    class="h-6 gap-1.5 px-2 text-[11px]"
    :class="
      props.modelValue
        ? 'border-emerald-500/40 text-emerald-600 hover:text-emerald-700'
        : 'text-muted-foreground'
    "
    :disabled="props.disabled"
    :aria-pressed="props.modelValue"
    :aria-label="props.modelValue ? '停用该 Skill' : '启用该 Skill'"
    @click.stop="toggle"
  >
    <span
      class="size-1.5 rounded-full"
      :class="props.modelValue ? 'bg-emerald-500' : 'bg-muted-foreground/40'"
    />
    {{ label }}
  </Button>
</template>
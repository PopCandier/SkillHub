<script setup lang="ts">
import {
  PlayIcon,
  SquareIcon,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import StatusBadge from '@/components/common/StatusBadge.vue'

/**
 * Skill 状态 + 启停：与 Adapter 页保持一致 ——
 * 左边状态徽章（已启用/已禁用），右边方块图标按钮（启用/停用）。
 */
const props = defineProps<{
  enabled: boolean
  busy?: boolean
}>()

const emit = defineEmits<{ toggle: [] }>()
</script>

<template>
  <div class="flex items-center justify-end gap-1">
    <StatusBadge
      :meta="
        props.enabled
          ? { label: '已启用', tone: 'running' }
          : { label: '已禁用', tone: 'stopped' }
      "
    />
    <Button
      variant="ghost"
      size="icon-sm"
      :disabled="props.busy"
      :aria-label="props.enabled ? '停用该 Skill' : '启用该 Skill'"
      :title="props.enabled ? '停用该 Skill' : '启用该 Skill'"
      @click.stop="emit('toggle')"
    >
      <SquareIcon v-if="props.enabled" />
      <PlayIcon v-else />
    </Button>
  </div>
</template>
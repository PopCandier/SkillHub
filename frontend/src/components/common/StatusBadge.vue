<script setup lang="ts">
import { computed } from 'vue'
import { Badge } from '@/components/ui/badge'
import type { StatusMeta, StatusTone } from '@/types'
import { cn } from '@/lib/utils'

const props = withDefaults(defineProps<{ meta: StatusMeta; pulse?: boolean; class?: string }>(), {
  pulse: false,
})

const dot: Record<StatusTone, string> = {
  running: 'bg-status-running',
  stopped: 'bg-status-stopped',
  starting: 'bg-status-starting',
  error: 'bg-status-error',
  warning: 'bg-status-warning',
  info: 'bg-status-info',
}

const text: Record<StatusTone, string> = {
  running: 'text-status-running',
  stopped: 'text-muted-foreground',
  starting: 'text-status-starting',
  error: 'text-status-error',
  warning: 'text-status-warning',
  info: 'text-status-info',
}

const badgeClass = computed(() =>
  cn(
    'gap-1.5 border-transparent bg-transparent px-0 text-xs font-medium',
    text[props.meta.tone],
    props.class,
  ),
)
</script>

<template>
  <Badge variant="ghost" :class="badgeClass">
    <span :class="cn('size-1.5 shrink-0 rounded-full', dot[props.meta.tone], props.pulse && 'animate-pulse')" />
    {{ props.meta.label }}
  </Badge>
</template>

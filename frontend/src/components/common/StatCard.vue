<script setup lang="ts">
import type { Component } from 'vue'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import type { StatHint } from '@/components/common/types'

const props = defineProps<{
  title: string
  value: string | number
  icon?: Component
  hints?: StatHint[]
  suffix?: string
  class?: string
}>()

const toneClass: Record<string, string> = {
  running: 'bg-status-running',
  stopped: 'bg-status-stopped',
  starting: 'bg-status-starting',
  error: 'bg-status-error',
  muted: 'bg-muted-foreground',
}
</script>

<template>
  <Card :class="cn(props.class)">
    <CardHeader class="pb-0">
      <CardDescription class="flex items-center justify-between gap-2">
        <span>{{ props.title }}</span>
        <component :is="props.icon" v-if="props.icon" class="size-4 text-muted-foreground" />
      </CardDescription>
      <CardTitle class="tabular text-2xl font-semibold leading-8">
        {{ props.value }}
        <span v-if="props.suffix" class="text-xs font-normal text-muted-foreground">{{ props.suffix }}</span>
      </CardTitle>
    </CardHeader>

    <CardContent v-if="props.hints?.length" class="flex flex-wrap items-center gap-x-3 gap-y-1 pt-1">
      <span v-for="h in props.hints" :key="h.label" class="flex items-center gap-1.5 text-xs text-muted-foreground">
        <span :class="cn('size-1.5 rounded-full', toneClass[h.tone ?? 'muted'])" />
        {{ h.label }}
        <span class="tabular font-medium text-foreground">{{ h.value }}</span>
      </span>
    </CardContent>
  </Card>
</template>

<script setup lang="ts">
import {
  SearchIcon,
  SlidersHorizontalIcon,
  XIcon,
} from '@lucide/vue'
import { Input } from '@/components/ui/input'
import { Badge } from '@/components/ui/badge'
import SelectField from '@/components/common/SelectField.vue'
import type { FilterSelect } from '@/components/common/types'
import { cn } from '@/lib/utils'

const props = defineProps<{
  keyword: string
  placeholder?: string
  filters?: FilterSelect[]
  activeCount?: number
  class?: string
}>()

const emit = defineEmits<{
  'update:keyword': [string]
  'update:filter': [string, string]
  reset: []
}>()
</script>

<template>
  <div :class="cn('flex flex-col gap-2 sm:flex-row sm:items-center', props.class)">
    <div class="relative w-full sm:max-w-[240px]">
      <SearchIcon class="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
      <Input
        :model-value="props.keyword"
        :placeholder="props.placeholder ?? '搜索…'"
        class="h-8 pl-8"
        @update:model-value="emit('update:keyword', String($event))"
      />
    </div>

    <div class="flex flex-wrap items-center gap-2">
      <SelectField
        v-for="f in props.filters"
        :key="f.key"
        :model-value="f.value"
        :options="f.options"
        :placeholder="f.placeholder"
        class="w-[150px]"
        @update:model-value="emit('update:filter', f.key, $event)"
      />

      <button
        v-if="props.activeCount"
        type="button"
        class="flex h-8 items-center gap-1.5 rounded-lg border border-border px-2 text-xs text-muted-foreground transition-colors hover:bg-muted"
        @click="emit('reset')"
      >
        <SlidersHorizontalIcon class="size-3.5" />
        已筛选
        <Badge variant="secondary" class="h-4 px-1 text-[10px]">{{ props.activeCount }}</Badge>
        <XIcon class="size-3.5" />
      </button>
    </div>
  </div>
</template>

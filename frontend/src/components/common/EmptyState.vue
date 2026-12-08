<script setup lang="ts">
import type { Component } from 'vue'
import {
  InboxIcon,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from '@/components/ui/empty'
import { cn } from '@/lib/utils'

const props = defineProps<{
  icon?: Component
  title: string
  description?: string
  actionLabel?: string
  class?: string
}>()

const emit = defineEmits<{ action: [] }>()
</script>

<template>
  <Empty :class="cn('border-none', props.class)">
    <EmptyHeader>
      <EmptyMedia variant="icon">
        <component :is="props.icon ?? InboxIcon" />
      </EmptyMedia>
      <EmptyTitle>{{ props.title }}</EmptyTitle>
      <EmptyDescription v-if="props.description">{{ props.description }}</EmptyDescription>
    </EmptyHeader>
    <EmptyContent v-if="props.actionLabel || $slots.default">
      <slot>
        <Button v-if="props.actionLabel" size="sm" @click="emit('action')">{{ props.actionLabel }}</Button>
      </slot>
    </EmptyContent>
  </Empty>
</template>

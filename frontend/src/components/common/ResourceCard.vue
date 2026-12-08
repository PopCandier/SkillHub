<script setup lang="ts">
import type { Component } from 'vue'
import {
  ChevronRightIcon,
} from '@lucide/vue'
import { Item, ItemContent, ItemDescription, ItemMedia, ItemTitle } from '@/components/ui/item'
import { cn } from '@/lib/utils'

const props = defineProps<{
  title: string
  description?: string
  icon?: Component
  to?: string
  class?: string
}>()
</script>

<template>
  <Item
    v-if="props.to"
    as-child
    variant="outline"
    :class="cn('cursor-pointer transition-colors hover:bg-muted/50', props.class)"
  >
    <RouterLink :to="props.to">
      <ItemMedia v-if="props.icon" variant="icon">
        <component :is="props.icon" />
      </ItemMedia>
      <ItemContent>
        <ItemTitle>{{ props.title }}</ItemTitle>
        <ItemDescription v-if="props.description">{{ props.description }}</ItemDescription>
      </ItemContent>
      <ChevronRightIcon class="size-4 shrink-0 text-muted-foreground" />
    </RouterLink>
  </Item>

  <Item v-else variant="outline" :class="cn(props.class)">
    <ItemMedia v-if="props.icon" variant="icon">
      <component :is="props.icon" />
    </ItemMedia>
    <ItemContent>
      <ItemTitle>{{ props.title }}</ItemTitle>
      <ItemDescription v-if="props.description">{{ props.description }}</ItemDescription>
    </ItemContent>
  </Item>
</template>

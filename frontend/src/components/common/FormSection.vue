<script setup lang="ts">
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'

const props = defineProps<{ title?: string; description?: string; class?: string }>()
</script>

<template>
  <Card :class="cn(props.class)">
    <CardHeader v-if="props.title" class="flex-row items-center justify-between">
      <div class="min-w-0">
        <CardTitle>{{ props.title }}</CardTitle>
        <CardDescription v-if="props.description">{{ props.description }}</CardDescription>
      </div>
      <slot name="actions" />
    </CardHeader>
    <CardContent>
      <slot />
    </CardContent>
  </Card>
</template>

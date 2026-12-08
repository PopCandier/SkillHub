<script setup lang="ts">
/** 页面头部：紧凑版（标题 18px / 说明 14px），详情页自动带返回按钮 */
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowLeftIcon,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

const props = defineProps<{
  title: string
  description?: string
  back?: boolean
  class?: string
}>()

const route = useRoute()
const router = useRouter()

const crumbs = computed(() => (route.meta.breadcrumb as string[] | undefined) ?? [])
const showBack = computed(() => props.back ?? crumbs.value.length > 2)
const parentPath = computed(() => {
  const segments = route.path.split('/').filter(Boolean)
  return segments.length > 1 ? `/${segments.slice(0, -1).join('/')}` : '/dashboard'
})

function goBack() {
  const state = window.history.state as { back?: string | null } | null
  if (state?.back) router.back()
  else router.push(parentPath.value)
}
</script>

<template>
  <div :class="cn('flex flex-wrap items-start justify-between gap-3', props.class)">
    <div class="flex min-w-0 items-start gap-2">
      <Button
        v-if="showBack"
        variant="outline"
        size="icon-sm"
        class="mt-0.5"
        aria-label="返回上一级"
        @click="goBack"
      >
        <ArrowLeftIcon />
      </Button>

      <div class="min-w-0">
        <h1 class="text-lg font-semibold leading-6 tracking-tight">{{ props.title }}</h1>
        <p v-if="props.description" class="mt-0.5 text-sm text-muted-foreground">{{ props.description }}</p>
        <div v-if="$slots.meta" class="mt-2 flex flex-wrap items-center gap-2">
          <slot name="meta" />
        </div>
      </div>
    </div>

    <div v-if="$slots.actions" class="flex shrink-0 items-center gap-2">
      <slot name="actions" />
    </div>
  </div>
</template>

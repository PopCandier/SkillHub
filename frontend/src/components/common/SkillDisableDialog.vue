<script setup lang="ts">
import {
  PowerIcon,
  RefreshCwIcon,
  ArrowLeftIcon,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'

const props = defineProps<{
  open: boolean
  name?: string
  busy?: boolean
}>()

const emit = defineEmits<{
  'update:open': [boolean]
  confirm: []
}>()
</script>

<template>
  <Dialog :open="props.open" @update:open="emit('update:open', $event)">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>关闭最后一个 Skill</DialogTitle>
        <DialogDescription class="leading-relaxed">
          「{{ props.name }}」是该 Adapter 最后一个启用的 Skill。
          关闭后整个 Adapter 会被停止（不会删除，可随时重新启用并启动）。
        </DialogDescription>
      </DialogHeader>

      <DialogFooter>
        <Button class="mr-auto" variant="outline" size="sm" :disabled="props.busy" @click="emit('update:open', false)">
          <ArrowLeftIcon />
        </Button>
        <Button variant="destructive" size="sm" :disabled="props.busy" @click="emit('confirm')">
          <RefreshCwIcon v-if="props.busy" class="animate-spin" />
          <PowerIcon v-else />
          {{ props.busy ? '处理中…' : '关闭并停止 Adapter' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
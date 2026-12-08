<script setup lang="ts">
import {
  ArrowLeftIcon,
} from '@lucide/vue'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { buttonVariants } from '@/components/ui/button'
import { cn } from '@/lib/utils'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    title: string
    description?: string
    confirmLabel?: string
    cancelLabel?: string
    destructive?: boolean
    loading?: boolean
  }>(),
  { confirmLabel: '确认', cancelLabel: '取消', destructive: true, loading: false },
)

const emit = defineEmits<{ 'update:modelValue': [boolean]; confirm: [] }>()
</script>

<template>
  <AlertDialog :open="props.modelValue" @update:open="emit('update:modelValue', $event)">
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>{{ props.title }}</AlertDialogTitle>
        <AlertDialogDescription v-if="props.description || $slots.default">
          <slot>{{ props.description }}</slot>
        </AlertDialogDescription>
      </AlertDialogHeader>

      <AlertDialogFooter>
        <AlertDialogCancel
          class="mr-auto"
          :aria-label="props.cancelLabel"
          :title="props.cancelLabel"
          @click="emit('update:modelValue', false)"
        >
          <ArrowLeftIcon />
        </AlertDialogCancel>
        <AlertDialogAction
          :class="
            cn(
              props.destructive &&
                buttonVariants({ variant: 'destructive' }),
            )
          "
          :disabled="props.loading"
          @click="emit('confirm')"
        >
          {{ props.confirmLabel }}
        </AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  BellIcon,
  LogOutIcon,
  RefreshCwIcon,
  SettingsIcon,
  UserRoundIcon,
} from '@lucide/vue'
import { SidebarTrigger } from '@/components/ui/sidebar'
import { Button } from '@/components/ui/button'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Kbd } from '@/components/ui/kbd'
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from '@/components/ui/breadcrumb'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import { useCatalogStore } from '@/stores/catalog'
import { useSettingsStore } from '@/stores/settings'
import { toast } from 'vue-sonner'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const ui = useUiStore()
const catalog = useCatalogStore()
const settings = useSettingsStore()

const crumbs = computed(() => (route.meta.breadcrumb as string[]) ?? [(route.meta.title as string) ?? ''])

const notifications = computed(() => {
  const failed = catalog.tasks.filter((t) => t.status === 'failed').length
  const abnormal = catalog.adapterStats.error
  const envs = catalog.environmentStats.abnormal
  return [
    { label: `${failed} 个任务执行失败`, to: '/tasks' },
    { label: `${abnormal} 个 Adapter 状态异常`, to: '/adapters' },
    { label: `${envs} 个 Environment 需要检测`, to: '/environments' },
  ]
})

function refresh() {
  ui.refresh()
  toast.success('已刷新当前页面数据')
}
</script>

<template>
  <header class="sticky top-0 z-20 flex h-12 shrink-0 items-center gap-2 border-b border-border bg-background/95 px-4 backdrop-blur supports-[backdrop-filter]:bg-background/80">
    <SidebarTrigger class="-ml-1" />

    <Breadcrumb class="hidden sm:block">
      <BreadcrumbList class="text-[13px]">
        <template v-for="(item, i) in crumbs" :key="item + i">
          <BreadcrumbItem>
            <BreadcrumbPage v-if="i === crumbs.length - 1">{{ item }}</BreadcrumbPage>
            <span v-else class="text-muted-foreground">{{ item }}</span>
          </BreadcrumbItem>
          <BreadcrumbSeparator v-if="i < crumbs.length - 1" />
        </template>
      </BreadcrumbList>
    </Breadcrumb>

    <div class="ml-auto flex items-center gap-1">
      <Button variant="ghost" size="icon-sm" aria-label="刷新" @click="refresh">
        <RefreshCwIcon />
      </Button>

      <DropdownMenu>
        <DropdownMenuTrigger as-child>
          <Button variant="ghost" size="icon-sm" class="relative" aria-label="通知">
            <BellIcon />
            <span class="absolute right-1.5 top-1.5 size-1.5 rounded-full bg-destructive" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" class="w-56">
          <DropdownMenuLabel>待处理</DropdownMenuLabel>
          <DropdownMenuItem
            v-for="n in notifications"
            :key="n.to"
            @select="router.push(n.to)"
          >
            {{ n.label }}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <div class="ml-1 flex items-center gap-1.5 rounded-md border border-border px-2 py-1 text-xs text-muted-foreground max-md:hidden">
        <span>切换侧栏</span>
        <Kbd>Ctrl</Kbd>
        <Kbd>B</Kbd>
      </div>

      <DropdownMenu>
        <DropdownMenuTrigger as-child>
          <Button variant="ghost" size="sm" class="gap-2 pl-1">
            <Avatar class="size-6">
              <AvatarFallback class="text-[10px]">{{ auth.initials }}</AvatarFallback>
            </Avatar>
            <span class="max-sm:hidden">{{ auth.user?.displayName ?? '未登录' }}</span>
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" class="w-48">
          <DropdownMenuLabel class="font-normal text-muted-foreground">{{ settings.platformName }} v0.1.0</DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem @select="toast.info('个人资料为 Mock 页面')">
            <UserRoundIcon />
            个人资料
          </DropdownMenuItem>
          <DropdownMenuItem @select="router.push('/settings')">
            <SettingsIcon />
            系统设置
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem
            class="text-destructive"
            @select="
              () => {
                auth.logout()
                router.push('/login')
              }
            "
          >
            <LogOutIcon />
            退出登录
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  </header>
</template>

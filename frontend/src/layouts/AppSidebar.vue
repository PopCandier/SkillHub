<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import {
  SparklesIcon,
} from '@lucide/vue'
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
} from '@/components/ui/sidebar'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { navGroups, bottomItems } from '@/config/nav'
import { useSettingsStore } from '@/stores/settings'
import { useCatalogStore } from '@/stores/catalog'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const settings = useSettingsStore()
const catalog = useCatalogStore()
const auth = useAuthStore()

const isActive = (to: string) => route.path === to || route.path.startsWith(`${to}/`)

const health = computed(() => {
  const s = catalog.adapterStats
  return { label: `${s.running}/${s.total} 运行中`, ok: s.error === 0 }
})
</script>

<template>
  <Sidebar collapsible="icon">
    <SidebarHeader>
      <SidebarMenu>
        <SidebarMenuItem>
          <SidebarMenuButton size="lg" as-child>
            <RouterLink to="/dashboard">
              <div class="flex aspect-square size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                <SparklesIcon class="size-4" />
              </div>
              <div class="grid flex-1 text-left text-sm leading-tight">
                <span class="truncate font-medium">{{ settings.platformName }}</span>
                <span class="truncate text-xs text-muted-foreground">AI Skill 管理平台</span>
              </div>
            </RouterLink>
          </SidebarMenuButton>
        </SidebarMenuItem>
      </SidebarMenu>
    </SidebarHeader>

    <SidebarContent>
      <SidebarGroup v-for="group in navGroups" :key="group.label">
        <SidebarGroupLabel>{{ group.label }}</SidebarGroupLabel>
        <SidebarGroupContent>
          <SidebarMenu>
            <SidebarMenuItem v-for="item in group.items" :key="item.to">
              <SidebarMenuButton as-child :is-active="isActive(item.to)" :tooltip="item.label">
                <RouterLink :to="item.to">
                  <component :is="item.icon" />
                  <span>{{ item.label }}</span>
                </RouterLink>
              </SidebarMenuButton>
            </SidebarMenuItem>
          </SidebarMenu>
        </SidebarGroupContent>
      </SidebarGroup>
    </SidebarContent>

    <SidebarFooter>
      <SidebarMenu>
        <SidebarMenuItem>
          <SidebarMenuButton as-child :is-active="isActive(bottomItems[0].to)" :tooltip="bottomItems[0].label">
            <RouterLink :to="bottomItems[0].to">
              <component :is="bottomItems[0].icon" />
              <span>{{ bottomItems[0].label }}</span>
            </RouterLink>
          </SidebarMenuButton>
        </SidebarMenuItem>

        <SidebarMenuItem>
          <SidebarMenuButton size="lg">
            <Avatar class="size-8">
              <AvatarFallback class="text-xs">{{ auth.initials }}</AvatarFallback>
            </Avatar>
            <div class="grid flex-1 text-left text-sm leading-tight">
              <span class="truncate font-medium">{{ auth.user?.displayName ?? '未登录' }}</span>
              <span class="flex items-center gap-1 truncate text-xs text-muted-foreground">
                <span
                  :class="[
                    'size-1.5 rounded-full',
                    health.ok ? 'bg-status-running' : 'bg-status-starting',
                  ]"
                />
                {{ health.label }}
              </span>
            </div>
          </SidebarMenuButton>
        </SidebarMenuItem>
      </SidebarMenu>
    </SidebarFooter>

    <SidebarRail />
  </Sidebar>
</template>

import type { Component } from 'vue'
import {
  Blocks,
  BookOpen,
  Boxes,
  Bot,
  LayoutDashboard,
  ListTodo,
  Settings,
  Sparkles,
} from '@lucide/vue'

export interface NavItem {
  label: string
  to: string
  icon: Component
}

export interface NavGroup {
  label: string
  items: NavItem[]
}

export const navGroups: NavGroup[] = [
  {
    label: '工作台',
    items: [
      { label: '概览', to: '/dashboard', icon: LayoutDashboard },
      { label: 'Agent', to: '/agents', icon: Bot },
    ],
  },
  {
    label: '能力管理',
    items: [
      { label: 'Adapter', to: '/adapters', icon: Blocks },
      { label: 'Skill', to: '/skills', icon: Sparkles },
    ],
  },
  {
    label: '运行环境',
    items: [
      { label: 'Environment', to: '/environments', icon: Boxes },
    ],
  },
  {
    label: '系统管理',
    items: [
      { label: '任务记录', to: '/tasks', icon: ListTodo },
      { label: '平台 API', to: '/platform-api', icon: BookOpen },
    ],
  },
]

export const bottomItems: NavItem[] = [{ label: '系统设置', to: '/settings', icon: Settings }]
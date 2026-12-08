<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  EyeIcon,
  EyeOffIcon,
  LockIcon,
  SparklesIcon,
  UserIcon,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Checkbox } from '@/components/ui/checkbox'
import { useAuthStore } from '@/stores/auth'
import { useSettingsStore } from '@/stores/settings'
import { toast } from 'vue-sonner'

const auth = useAuthStore()
const settings = useSettingsStore()
const router = useRouter()
const route = useRoute()

const username = ref('admin')
const password = ref('skillhub')
const remember = ref(true)
const showPassword = ref(false)
const errors = ref<{ username?: string; password?: string }>({})

async function submit() {
  errors.value = {}
  if (!username.value.trim()) errors.value.username = '请输入用户名'
  if (!password.value.trim()) errors.value.password = '请输入密码'
  if (errors.value.username || errors.value.password) return

  const ok = await auth.login(username.value, password.value, remember.value)
  if (ok) {
    toast.success('登录成功', { description: '欢迎回到 SkillHub' })
    router.replace((route.query.redirect as string) || '/dashboard')
  } else {
    toast.error('登录失败', { description: auth.error })
  }
}
</script>

<template>
  <div class="grid min-h-svh lg:grid-cols-2">
    <!-- 品牌区 -->
    <div class="relative hidden overflow-hidden bg-foreground lg:flex lg:flex-col lg:justify-between lg:p-10">
      <div class="flex items-center gap-2 text-background">
        <div class="flex size-8 items-center justify-center rounded-lg bg-background/15">
          <SparklesIcon class="size-4" />
        </div>
        <span class="text-sm font-medium">{{ settings.platformName }}</span>
      </div>

      <div class="max-w-sm text-background">
        <h1 class="text-2xl font-semibold leading-snug">连接你的 AI 项目，赋能你的 Agent</h1>
        <p class="mt-2 text-sm text-background/70">Connect your AI projects. Empower your agents.</p>
        <div class="mt-6 flex flex-wrap gap-1.5">
          <span
            v-for="tag in ['Adapter 接入', 'Skill 元数据', '环境隔离', '任务可追踪']"
            :key="tag"
            class="rounded-md border border-background/20 px-2 py-1 text-xs text-background/80"
          >
            {{ tag }}
          </span>
        </div>
      </div>

      <p class="text-xs text-background/50">v0.1.0 · 本地部署 · 数据不出内网</p>
    </div>

    <!-- 表单区 -->
    <div class="flex items-center justify-center bg-background px-6 py-12">
      <div class="w-full max-w-[340px]">
        <div class="mb-8 flex items-center gap-2 lg:hidden">
          <div class="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <SparklesIcon class="size-4" />
          </div>
          <span class="text-sm font-medium">{{ settings.platformName }}</span>
        </div>

        <h2 class="text-xl font-semibold tracking-tight">欢迎回来</h2>
        <p class="mt-1 text-sm text-muted-foreground">登录 SkillHub，管理你的 AI 能力。</p>

        <form class="mt-6 space-y-4" @submit.prevent="submit">
          <div class="grid gap-2">
            <Label for="username">用户名</Label>
            <div class="relative">
              <UserIcon class="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                id="username"
                v-model="username"
                placeholder="请输入用户名"
                class="h-9 pl-8"
                :aria-invalid="!!errors.username"
                autocomplete="username"
              />
            </div>
            <p v-if="errors.username" class="text-xs text-destructive">{{ errors.username }}</p>
          </div>

          <div class="grid gap-2">
            <Label for="password">密码</Label>
            <div class="relative">
              <LockIcon class="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                id="password"
                v-model="password"
                :type="showPassword ? 'text' : 'password'"
                placeholder="请输入密码"
                class="h-9 pl-8 pr-9"
                :aria-invalid="!!errors.password"
                autocomplete="current-password"
              />
              <button
                type="button"
                class="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground transition-colors hover:text-foreground"
                :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                @click="showPassword = !showPassword"
              >
                <component :is="showPassword ? EyeOffIcon : EyeIcon" class="size-4" />
              </button>
            </div>
            <p v-if="errors.password" class="text-xs text-destructive">{{ errors.password }}</p>
          </div>

          <div class="flex items-center justify-between">
            <label class="flex cursor-pointer items-center gap-2 text-sm">
              <Checkbox v-model="remember" />
              记住我
            </label>
            <button
              type="button"
              class="text-xs text-muted-foreground transition-colors hover:text-foreground"
              @click="toast.info('当前阶段未接入真实认证服务')"
            >
              忘记密码？
            </button>
          </div>

          <Button type="submit" class="h-9 w-full" :disabled="auth.loading">
            {{ auth.loading ? '登录中…' : '登录' }}
          </Button>

          <p class="text-center text-xs text-muted-foreground">Mock 登录：任意用户名 + 4 位以上密码即可进入</p>
        </form>
      </div>
    </div>
  </div>
</template>

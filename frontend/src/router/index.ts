import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior: () => ({ top: 0 }),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true, title: '登录' },
    },
    {
      path: '/',
      component: () => import('@/layouts/AppLayout.vue'),
      redirect: '/dashboard',
      children: [
        {
          path: 'dashboard',
          name: 'dashboard',
          component: () => import('@/views/DashboardView.vue'),
          meta: { title: '工作台', breadcrumb: ['工作台', '概览'] },
        },
        {
          path: 'adapters',
          name: 'adapters',
          component: () => import('@/views/adapters/AdapterListView.vue'),
          meta: { title: 'Adapter', breadcrumb: ['能力管理', 'Adapter'] },
        },
        {
          path: 'adapters/create',
          name: 'adapter-create',
          component: () => import('@/views/adapters/AdapterCreateView.vue'),
          meta: { title: '新建 Adapter', breadcrumb: ['能力管理', 'Adapter', '新建'] },
        },
        {
          path: 'adapters/:id',
          name: 'adapter-detail',
          component: () => import('@/views/adapters/AdapterDetailView.vue'),
          meta: { title: 'Adapter 详情', breadcrumb: ['能力管理', 'Adapter', '详情'] },
        },
        {
          path: 'skills',
          name: 'skills',
          component: () => import('@/views/skills/SkillListView.vue'),
          meta: { title: 'Skill', breadcrumb: ['能力管理', 'Skill'] },
        },
        {
          path: 'skills/create',
          name: 'skill-create',
          component: () => import('@/views/skills/SkillCreateView.vue'),
          meta: { title: '创建 Skill', breadcrumb: ['能力管理', 'Skill', '创建'] },
        },
        {
          path: 'skills/create-composite',
          name: 'skill-create-composite',
          component: () => import('@/views/skills/SkillCompositeCreateView.vue'),
          meta: { title: '新建组合 Skill', breadcrumb: ['能力管理', 'Skill', '组合'] },
        },
        {
          path: 'skills/:id',
          name: 'skill-detail',
          component: () => import('@/views/skills/SkillDetailView.vue'),
          meta: { title: 'Skill 详情', breadcrumb: ['能力管理', 'Skill', '详情'] },
        },
        {
          path: 'environments',
          name: 'environments',
          component: () => import('@/views/environments/EnvironmentListView.vue'),
          meta: { title: 'Environment', breadcrumb: ['运行环境', 'Environment'] },
        },
        {
          path: 'environments/create',
          name: 'environment-create',
          component: () => import('@/views/environments/EnvironmentCreateView.vue'),
          meta: { title: '创建 Environment', breadcrumb: ['运行环境', 'Environment', '创建'] },
        },
        {
          path: 'environments/:id',
          name: 'environment-detail',
          component: () => import('@/views/environments/EnvironmentDetailView.vue'),
          meta: { title: 'Environment 详情', breadcrumb: ['运行环境', 'Environment', '详情'] },
        },
        {
          path: 'tasks',
          name: 'tasks',
          component: () => import('@/views/tasks/TaskListView.vue'),
          meta: { title: '任务记录', breadcrumb: ['系统管理', '任务记录'] },
        },
        {
          path: 'platform-api',
          name: 'platform-api',
          component: () => import('@/views/system/PlatformApiView.vue'),
          meta: { title: '平台 API', breadcrumb: ['系统管理', '平台 API'] },
        },
        {
          path: 'agents',
          name: 'agents',
          component: () => import('@/views/agents/AgentListView.vue'),
          meta: { title: 'Agent', breadcrumb: ['系统管理', 'Agent'] },
        },
        {
          path: 'agents/create',
          name: 'agent-create',
          component: () => import('@/views/agents/AgentCreateView.vue'),
          meta: { title: '自定义 Agent', breadcrumb: ['系统管理', 'Agent', '自定义'] },
        },
        {
          path: 'settings',
          name: 'settings',
          component: () => import('@/views/SettingsView.vue'),
          meta: { title: '系统设置', breadcrumb: ['系统管理', '系统设置'] },
        },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
  ],
})

router.beforeEach((to) => {
  const auth = useAuthStore()
  if (!to.meta.public && !auth.isAuthenticated) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (to.name === 'login' && auth.isAuthenticated) return { name: 'dashboard' }
  return true
})

router.afterEach((to) => {
  document.title = `${(to.meta.title as string) ?? 'SkillHub'} · SkillHub`
})

export default router

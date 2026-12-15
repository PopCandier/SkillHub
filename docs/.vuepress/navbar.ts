import type { ThemeNavItem } from 'vuepress-theme-plume'

const navbar: ThemeNavItem[] = [
  { text: '首页', link: '/' },
  { text: '指南', link: '/guide/quick-start/' },
  {
    text: '项目',
    items: [
      { text: '源码仓库', link: 'https://github.com/PopCandier/SkillHub' },
      { text: '问题反馈', link: 'https://github.com/PopCandier/SkillHub/issues' },
    ],
  },
]

export default navbar

import { createRouter, createWebHistory } from 'vue-router'
import { useI18n } from '@/utils/i18n'

const { t } = useI18n()

// 标题按语言实时生成；品牌名「階上悦读」不翻译。
function resolveTitle(route) {
  if (route.name === 'login') return `${t('page_login')} - 階上悦读`
  if (route.name === 'newspaper') return `${t('brand_voice_news')} · ${t('nav_newspaper')}`
  return '階上悦读'
}

const routes = [
  {
    path: '/',
    name: 'reader',
    component: () => import('@/views/ReaderView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { layout: 'flow' },
  },
  {
    path: '/newspaper',
    name: 'newspaper',
    component: () => import('@/views/NewspaperView.vue'),
    meta: { layout: 'flow' },
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach((to) => {
  const authenticated = Boolean(localStorage.getItem('rss_api_key'))
  if (to.meta.requiresAuth && !authenticated) return { name: 'login', query: { redirect: to.fullPath } }
  if (to.name === 'login' && authenticated) return { name: 'reader' }
  document.title = resolveTitle(to)
})

export default router

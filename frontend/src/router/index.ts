import { createRouter, createWebHistory } from 'vue-router'

const LoginView = () => import('../views/common/LoginView.vue')
const HomeView = () => import('../views/common/HomeView.vue')
const InterfaceAutoView = () => import('../views/interface/pages/InterfaceAutoView.vue')
const PurposeChatView = () => import('../views/chat/PurposeChatView.vue')

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/login' },
    { path: '/login', component: LoginView },
    { path: '/home', component: HomeView },
    { path: '/dashboard', redirect: '/home' },
    { path: '/chat/:purpose', component: PurposeChatView },
    { path: '/interface-auto', component: InterfaceAutoView },
    { path: '/:pathMatch(.*)*', redirect: '/home' },
  ],
})

const publicPaths = new Set(['/login'])
router.beforeEach((to) => {
  if (publicPaths.has(to.path)) return true
  if (localStorage.getItem('token')) return true
  return { path: '/login', query: { next: to.fullPath } }
})

export default router

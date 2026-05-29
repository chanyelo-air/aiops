import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/Login.vue'),
    meta: { guest: true },
  },
  {
    path: '/',
    component: () => import('../components/Layout.vue'),
    meta: { requiresAuth: true },
    children: [
      { path: '', name: 'Dashboard', component: () => import('../views/Dashboard.vue') },
      { path: 'servers', name: 'Servers', component: () => import('../views/Servers.vue') },
      { path: 'scripts', name: 'Scripts', component: () => import('../views/Scripts.vue') },
      { path: 'scripts/:id/edit', name: 'ScriptEdit', component: () => import('../views/ScriptEdit.vue') },
      { path: 'scripts/new', name: 'ScriptNew', component: () => import('../views/ScriptEdit.vue') },
      { path: 'users', name: 'Users', component: () => import('../views/Users.vue'), meta: { admin: true } },
      { path: 'roles', name: 'Roles', component: () => import('../views/Roles.vue'), meta: { admin: true } },
      { path: 'settings', name: 'Settings', component: () => import('../views/Settings.vue'), meta: { admin: true } },
      { path: 'ssl', name: 'SSL', component: () => import('../views/SSL.vue') },
    ],
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()

  if (!auth.checked) {
    await auth.fetchUser()
  }

  if (to.matched.some(r => r.meta.requiresAuth) && !auth.isLoggedIn) {
    return '/login'
  }

  if (to.meta.guest && auth.isLoggedIn) {
    return '/'
  }

  if (to.matched.some(r => r.meta.admin) && !auth.isAdmin) {
    return '/'
  }
})

export default router

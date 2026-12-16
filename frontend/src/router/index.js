import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  {
    path: '/genotypes/board/:id',
    component: () => import('@/views/GelBoard.vue'),
    meta: { title: '鼠尾鉴定画板', parent: '/genotypes', parentTitle: '剪尾与基因鉴定', managerOnly: true }
  },
  { path: '/strain-transfers', component: () => import('@/views/StrainTransfers.vue'), meta: { title: '品系间移交' } },
  {
    path: '/',
    name: 'Dashboard',
    component: () => import('@/views/Dashboard.vue'),
    meta: { title: '总览看板' }
  },
  { path: '/home', component: () => import('@/views/MyHome.vue'), meta: { title: '我的首页', managerOnly: true } },
  { path: '/duty', component: () => import('@/views/DutyRoster.vue'), meta: { title: '值班表' } },
  { path: '/emergency', component: () => import('@/views/EmergencyCenter.vue'), meta: { title: '应急系统' } },
  {
    path: '/mice',
    name: 'MiceList',
    component: () => import('@/views/QiWuLabMice.vue'),
    meta: { title: '小鼠列表' }
  },
  {
    path: '/cages',
    name: 'CageRack',
    component: () => import('@/views/QiWuLabHousing.vue'),
    meta: { title: '笼位管理' }
  },
  {
    path: '/todos',
    name: 'TodoReminders',
    component: () => import('@/views/TodoReminders.vue'),
    meta: { title: '待办提醒', adminOnly: true, parent: '/', parentTitle: '总览看板' }
  },
  {
    path: '/genotypes',
    name: 'Genotypes',
    component: () => import('@/views/GenotypingWorkspace.vue'),
    meta: { title: '剪尾与基因鉴定' }
  },
  {
    path: '/members',
    name: 'Members',
    component: () => import('@/views/Members.vue'),
    meta: { title: '课题组成员' }
  },
  { path: '/mice-archive', component: () => import('@/views/MiceList.vue'), meta: { title: '完整档案 / 批量编辑', parent: '/mice', parentTitle: '小鼠列表' } },
  { path: '/genotypes-history', component: () => import('@/views/Genotypes.vue'), meta: { title: '历史鉴定记录', parent: '/genotypes', parentTitle: '剪尾与基因鉴定' } },
  {
    path: '/claimers',
    redirect: '/members'
  },
  {
    path: '/transfers',
    name: 'Transfers',
    component: () => import('@/views/Transfers.vue'),
    meta: { title: '变动日志' }
  },
  {
    path: '/import-export',
    name: 'ImportExport',
    component: () => import('@/views/ImportExport.vue'),
    meta: { title: '数据导入导出' }
  },
  {
    path: '/admins',
    name: 'AdminUsers',
    component: () => import('@/views/AdminUsers.vue'),
    meta: { title: '管理员设置', adminOnly: true }
  },
  {
    path: '/:pathMatch(.*)*',
    redirect: '/'
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach((to, from, next) => {
  if (to.path === '/') {
    try { if (localStorage.getItem('qiwulab_token') && JSON.parse(localStorage.getItem('qiwulab_user') || 'null')?.role === 'researcher') { next('/home'); return } } catch {}
  }
  if (to.meta?.managerOnly) {
    try { if (!['admin', 'researcher'].includes(JSON.parse(localStorage.getItem('qiwulab_user') || 'null')?.role)) { next('/mice'); return } } catch { next('/mice'); return }
  }
  if (to.meta?.adminOnly) {
    const rawUser = localStorage.getItem('qiwulab_user')
    const token = localStorage.getItem('qiwulab_token')
    let user = null
    try {
      user = JSON.parse(rawUser || 'null')
    } catch {
      user = null
    }
    const isAdmin = !!token && user?.role === 'admin'
    if (!isAdmin) {
      next('/')
      return
    }
  }
  next()
})

export default router

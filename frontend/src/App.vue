<template>
  <!-- If not logged in, display the login screen -->
  <LoginView v-if="!authStore.isAuthenticated" />

  <!-- If authenticated (either admin or guest), show the system -->
  <div v-else class="app-container">
    <!-- Sidebar -->
    <aside v-if="!isMobile && !inGelBoard" id="main-navigation" class="app-sidebar" :class="{'is-collapsed':sidebarCollapsed}">
      <div class="sidebar-surface">
      <div class="sidebar-brand p-4 border-b border-gray-800 flex items-center gap-3">
        <div class="w-9 h-9 rounded-lg bg-blue-600 flex items-center justify-center text-white font-bold text-lg shadow flex-shrink-0">
          <img src="/favicon.svg" width="36" height="36" alt="" />
        </div>
        <div class="nav-caption min-w-0">
          <div class="font-bold text-white text-base leading-tight truncate">{{ settingsStore.systemName }}</div>
          <div class="text-xs text-slate-400 mt-0.5">实验室小鼠与笼位</div>
        </div>
      </div>

      <!-- Grouped Navigation Menu -->
      <div class="py-3 flex-1 flex flex-col gap-3 px-2 overflow-y-auto" style="min-height:0;overflow-y:auto">
        <div v-for="group in visibleNavGroups" :key="group.title" class="nav-group">
          <div class="nav-group-title"><span class="nav-caption">{{ group.title }}</span></div>
          <div class="flex flex-col gap-1">
            <router-link
              v-for="item in group.items"
              :key="item.path"
              :to="item.path"
              @pointerenter="warmRoute(item.path)" @focus="warmRoute(item.path)"
              class="nav-link"
              :title="sidebarCollapsed ? item.label : undefined"
              :aria-label="item.label"
              :class="{ 'active': isCurrent(item.path) }"
            >
              <el-icon class="nav-icon"><component :is="item.icon" /></el-icon>
              <span class="nav-caption flex-1 truncate">{{ item.label }}</span>
              <span v-if="item.path === '/todos' && todoCount" class="nav-caption todo-count">{{ todoCount > 99 ? '99+' : todoCount }}</span>
            </router-link>
          </div>
        </div>
      </div>
      </div>
    </aside>

    <el-drawer v-if="isMobile" v-model="sidebarOpen" direction="ltr" size="min(280px, 85vw)" title="导航菜单" class="mobile-navigation">
      <nav aria-label="主导航" class="flex flex-col gap-3">
        <div v-for="group in visibleNavGroups" :key="group.title" class="nav-group">
          <div class="nav-group-title">{{ group.title }}</div>
          <div class="flex flex-col gap-1">
            <router-link v-for="item in group.items" :key="item.path" :to="item.path"
              class="nav-link" :class="{ active: isCurrent(item.path) }" @click="sidebarOpen = false">
              <el-icon class="nav-icon"><component :is="item.icon" /></el-icon>
              <span>{{ item.label }}</span>
              <span v-if="item.path === '/todos' && todoCount" class="todo-count">{{ todoCount > 99 ? '99+' : todoCount }}</span>
            </router-link>
          </div>
        </div>
      </nav>
    </el-drawer>

    <!-- Main Section -->
    <div ref="mainPanel" class="app-main">
      <!-- Top Header -->
      <header v-if="!inGelBoard" class="app-header">
        <div class="flex items-center gap-2">
          <button v-if="isMobile" class="menu-toggle" type="button" aria-label="打开导航菜单"
            :aria-expanded="sidebarOpen" @click="sidebarOpen = true">
            <el-icon><Menu /></el-icon>
          </button>
          <button v-else class="menu-toggle" type="button" :aria-label="sidebarCollapsed ? '展开侧栏' : '收起侧栏'"
            :title="sidebarCollapsed ? '展开侧栏' : '收起侧栏'" :aria-expanded="!sidebarCollapsed" aria-controls="main-navigation" @click="toggleSidebar">
            <el-icon><Expand v-if="sidebarCollapsed" /><Fold v-else /></el-icon>
          </button>
          <button v-if="canGoBack" type="button" class="header-back-btn" @click="goBack" :title="backLabel">
            <el-icon><ArrowLeft /></el-icon>
            <span>{{ backLabel }}</span>
          </button>
          <div class="text-lg font-semibold text-gray-800">{{ currentTitle }}</div>
        </div>

        <div class="flex items-center gap-3">
          <span v-if="settingsStore.demo" class="demo-pill">临时演示 · 仅虚构数据</span>
          <a v-if="!isMobile" class="source-link" href="/api/about/source" download>源码</a>
          <PersonalAccount />
        </div>
      </header>

      <!-- Router Content -->
      <main class="app-content">
        <router-view />
      </main>
    </div>
    <WorkPlanner v-if="authStore.isAuthenticated && !inGelBoard" />
    <ArchiveDialogStack />
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch, nextTick, defineAsyncComponent } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useSettingsStore } from '@/stores/settings'
import { todosApi } from '@/api'
import LoginView from '@/components/LoginView.vue'
const ArchiveDialogStack = defineAsyncComponent(() => import('@/components/ArchiveDialogStack.vue'))
const WorkPlanner = defineAsyncComponent(() => import('@/components/WorkPlanner.vue'))
const PersonalAccount = defineAsyncComponent(() => import('@/components/PersonalAccount.vue'))
import { ElNotification } from 'element-plus'

const route = useRoute()
const router = useRouter()
function warmRoute(path) {
  if (navigator.connection?.saveData) return
  const load = router.resolve(path).matched.at(-1)?.components?.default
  if (typeof load === 'function') load().catch(() => {}) // navigation retries on failure
}
const authStore = useAuthStore()
const settingsStore = useSettingsStore()
const todoCount = ref(0)
const mobileQuery = window.matchMedia('(max-width: 767px)')
const isMobile = ref(mobileQuery.matches)
const sidebarOpen = ref(false)
const sidebarCollapsed = ref(localStorage.getItem('qiwulab-sidebar-collapsed') === 'true')
watch(sidebarCollapsed, value => localStorage.setItem('qiwulab-sidebar-collapsed', String(value)))
const mainPanel = ref(null)
let panelMotion
async function toggleSidebar() {
  // Resize the workspace just once. Only animate its visual offset, starting
  // at the current position even if the previous click is still in motion.
  const panel = mainPanel.value
  const animate = panel?.animate && !window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const previous = animate ? panel.getBoundingClientRect().left : 0
  panelMotion?.cancel()
  sidebarCollapsed.value = !sidebarCollapsed.value
  if (!animate) return
  await nextTick()
  if (panel !== mainPanel.value || isMobile.value) return
  const dx = previous - panel.getBoundingClientRect().left
  if (Math.abs(dx) < 1) return
  panelMotion = panel.animate([
    { transform: 'translateX(' + dx + 'px)' },
    { transform: 'translateX(0)' },
  ], { duration: 170, easing: 'cubic-bezier(.2,.7,.2,1)' })
}
function updateViewport(event) {
  panelMotion?.cancel()
  isMobile.value = event.matches
  sidebarOpen.value = false
}
const routeHistory = ref([])
let navigatingBack = false
const removeAfterEach = router.afterEach((to, from) => {
  if (navigatingBack) {
    navigatingBack = false
    return
  }
  if (from.matched.length && from.fullPath !== to.fullPath) {
    routeHistory.value = [...routeHistory.value.slice(-19), { fullPath: from.fullPath, title: from.meta?.title || '' }]
  }
})
const canGoBack = computed(() => Boolean(route.meta?.parent || routeHistory.value.length > 0))
const backLabel = computed(() => {
  if (route.meta?.parentTitle) return `返回${route.meta.parentTitle}`
  return '返回上一级'
})
function goBack() {
  if (routeHistory.value.length > 0) {
    const prev = routeHistory.value[routeHistory.value.length - 1]
    routeHistory.value = routeHistory.value.slice(0, -1)
    navigatingBack = true
    router.push(prev.fullPath)
    return
  }
  if (route.meta?.parent) {
    router.push(route.meta.parent)
  }
}

watch(() => route.fullPath, () => { sidebarOpen.value = false })
watch(() => authStore.isAuthenticated, () => { sidebarOpen.value = false })
let noticeRequest = 0
let activeTodoNotice
const inGelBoard = computed(() => route.path.startsWith('/genotypes/board/'))
watch(inGelBoard, (inside, wasInside) => {
  if (inside) activeTodoNotice?.close()
  else if (wasInside && authStore.isAdmin) refreshTodoNotifications()
})
async function refreshTodoNotifications(loaded) {
  const request = ++noticeRequest
  if (!authStore.isAuthenticated || !authStore.isAdmin) {
    todoCount.value = 0
    return
  }
  try {
    const todos = loaded ?? await todosApi.listTodos({ bucket: 'today' })
    if (request !== noticeRequest || !authStore.isAdmin) return
    todoCount.value = todos.length
    const notifiedKey = `qiwulab_notified_todos_${authStore.user?.id || authStore.user?.username || 'user'}`
    let notifiedIds = []
    try {
      notifiedIds = JSON.parse(sessionStorage.getItem(notifiedKey) || '[]')
    } catch {
      sessionStorage.removeItem(notifiedKey)
    }
    const notified = new Set(Array.isArray(notifiedIds) ? notifiedIds : [])
    const automatic = todos.filter(todo => todo.source !== 'manual' && !notified.has(todo.id))
    if (automatic.length && !inGelBoard.value) {
      activeTodoNotice = ElNotification({
        title: '待办自动提醒',
        message: `有 ${automatic.length} 条笼位提醒需要处理，点击查看。`,
        type: 'warning',
        duration: 8000,
        onClick: () => router.push('/todos'),
      })
      for (const todo of automatic) notified.add(todo.id)
      sessionStorage.setItem(notifiedKey, JSON.stringify([...notified]))
    }
  } catch {
    if (request === noticeRequest) todoCount.value = 0
  }
}
watch([() => authStore.isAuthenticated, () => authStore.isAdmin], ([authenticated, isAdmin]) => {
  if (authenticated && isAdmin) {
    // The dashboard publishes the list it already needs for its own table.
    router.isReady().then(() => {
      if (route.path !== '/' && authStore.isAdmin) refreshTodoNotifications()
    })
  } else {
    ++noticeRequest
    todoCount.value = 0
  }
}, { immediate: true })

const navGroups = [
  {
    title: '日常管理',
    items: [
      { path: '/', label: '总览看板', icon: 'DataAnalysis', adminOnly: true },
      { path: '/home', label: '我的首页', icon: 'House', managerOnly: true },
      { path: '/mice', label: '小鼠列表', icon: 'List' },
      { path: '/cages', label: '笼位管理', icon: 'Grid' },
      { path: '/genotypes', label: '剪尾与基因鉴定', icon: 'Aim' },
      { path: '/duty', label: '值班表', icon: 'Calendar' },
    ],
  },
  {
    title: '协作与应急',
    items: [
      { path: '/strain-transfers', label: '品系间移交', icon: 'Tickets' },
      { path: '/todos', label: '待办提醒', icon: 'Bell', adminOnly: true },
      { path: '/emergency', label: '应急系统', icon: 'Warning' },
    ],
  },
  {
    title: '记录与设置',
    items: [
      { path: '/transfers', label: '变动日志', icon: 'Sort' },
      { path: '/import-export', label: '数据导入导出', icon: 'Document' },
      { path: '/members', label: '课题组成员', icon: 'User' },
      { path: '/admins', label: '管理员设置', icon: 'Setting', adminOnly: true },
    ],
  },
]

const visibleNavGroups = computed(() => {
  return navGroups
    .map(group => ({
      title: group.title,
      items: group.items
        .filter(item => (!item.adminOnly || authStore.isAdmin) && (!item.managerOnly || authStore.canManageLab))
        .map(item => {
          if (item.path === '/import-export' && !authStore.isAdmin) {
            return { ...item, label: '数据导出' }
          }
          return item
        }),
    }))
    .filter(group => group.items.length > 0)
})

const currentTitle = computed(() => {
  if (route.path === '/import-export' && !authStore.isAdmin) {
    return '数据导出'
  }
  return route.meta?.title || settingsStore.systemName
})

function isCurrent(path) {
  if (path === '/') return route.path === '/'
  return route.path.startsWith(path)
}

let todoRefreshTimer = null
function handleUnauthorized() {
  authStore.logout()
}
const handleTodayLoaded = event => refreshTodoNotifications(event.detail)
const handleTodosUpdated = () => {
  if (authStore.isAdmin) refreshTodoNotifications()
}
onMounted(() => {
  settingsStore.load()
  mobileQuery.addEventListener('change', updateViewport)
  authStore.fetchMe()
  window.addEventListener('auth-unauthorized', handleUnauthorized)
  window.addEventListener('todos-updated', handleTodosUpdated)
  window.addEventListener('today-loaded', handleTodayLoaded)
  todoRefreshTimer = window.setInterval(() => {
    if (authStore.isAdmin) refreshTodoNotifications()
  }, 5 * 60 * 1000)
})
onUnmounted(() => {
  panelMotion?.cancel()
  removeAfterEach()
  mobileQuery.removeEventListener('change', updateViewport)
  window.removeEventListener('auth-unauthorized', handleUnauthorized)
  window.removeEventListener('todos-updated', handleTodosUpdated)
  window.removeEventListener('today-loaded', handleTodayLoaded)
  if (todoRefreshTimer) window.clearInterval(todoRefreshTimer)
})
</script>

<style scoped>
.app-container { overflow-x: clip; }
.app-sidebar { overflow: visible; background: transparent; }
.app-sidebar.is-collapsed { width: 64px; }
.sidebar-surface {
  display: flex; flex-direction: column; width: 240px; height: 100%;
  background: #0f172a; clip-path: inset(0);
}
.sidebar-brand { box-sizing: border-box; height: 74px; flex-shrink: 0; }
.sidebar-brand > :first-child { width: 28px; }
.sidebar-surface .nav-group-title { position:relative; height: 23px; box-sizing: border-box; }
.sidebar-surface .nav-link { height: 38px; box-sizing: border-box; white-space: nowrap; }
.sidebar-surface .nav-icon { width: 24px; font-size: 18px; }
.nav-caption { white-space: nowrap; }
.is-collapsed .sidebar-surface { clip-path: inset(0 176px 0 0); }
.is-collapsed .nav-link { width: 48px; }
.is-collapsed .nav-caption { opacity:0; visibility:hidden; }
.is-collapsed .nav-group-title::after {
  position:absolute; content:""; inset: 10px auto auto 8px;
  width:32px; height:1px; background:#334155;
}
@media (prefers-reduced-motion: no-preference) {
  .sidebar-surface { transition: clip-path .17s cubic-bezier(.2,.7,.2,1); }
  .nav-caption { transition: opacity .12s ease-in-out, visibility .12s; }
}
.text-slate-400 { color: #94a3b8; }
.nav-group-title {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
  color: #64748b;
  padding: 2px 12px 4px;
  text-transform: uppercase;
}
.nav-link {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 9px 12px;
  color: #94a3b8;
  text-decoration: none;
  border-radius: 8px;
  font-size: 13.5px;
  font-weight: 500;
  transition: background-color .14s ease, color .14s ease;
}
.nav-link:hover {
  background-color: #1e293b;
  color: #f8fafc;
}
.nav-link.active {
  background-color: #2563eb;
  color: #ffffff;
  box-shadow: 0 2px 6px rgba(37, 99, 235, 0.35);
}
.nav-icon {
  font-size: 16px;
  flex-shrink: 0;
}
.todo-count {
  min-width: 20px;
  height: 20px;
  padding: 0 6px;
  border-radius: 10px;
  background: #ef4444;
  color: white;
  font-size: 11px;
  line-height: 20px;
  text-align: center;
  font-weight: 700;
}
.menu-toggle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 38px;
  height: 38px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: white;
  color: #334155;
  font-size: 20px;
  cursor: pointer;
  transition: background 0.15s;
}
.menu-toggle:hover {
  background: #f8fafc;
}
.header-back-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 34px;
  padding: 0 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #f8fafc;
  color: #1e293b;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 0.16s cubic-bezier(0.22, 1, 0.36, 1), border-color 0.16s cubic-bezier(0.22, 1, 0.36, 1), color 0.16s cubic-bezier(0.22, 1, 0.36, 1);
}
.header-back-btn:hover {
  background: #eff6ff;
  border-color: #2563eb;
  color: #1d4ed8;
}
</style>

<style scoped>
.demo-pill { color:#0d665c; background:#e2f7f2; border-radius:6px; padding:4px 9px; font-size:12px; font-weight:600; }
.source-link { font-size:12px; color:#50637c; text-decoration:none; }
.source-link:hover {color:#1a55cf; text-decoration:underline}
@media(max-width:620px) { .demo-pill { font-size:0; padding:4px } .demo-pill::before {content:'演示'; font-size:11px} }
</style>

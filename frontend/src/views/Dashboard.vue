<template>
  <div class="dashboard-page">
    <!-- Top Stats Cards -->
    <div class="dashboard-metrics mb-6">
      <div class="stat-card bg-white p-4 rounded-xl shadow-sm border border-gray-200">
        <div class="text-xs text-gray-500 font-medium">总小鼠数 (档案)</div>
        <div class="text-2xl font-bold text-gray-800 mt-1">{{ stats.total_mice || 0 }}</div>
        <div class="text-xs text-blue-600 mt-1">含历史档案</div>
      </div>

      <div class="stat-card bg-white p-4 rounded-xl shadow-sm border border-gray-200">
        <div class="text-xs text-gray-500 font-medium">当前在笼小鼠</div>
        <div class="text-2xl font-bold text-blue-600 mt-1">{{ stats.in_cage_mice || 0 }}</div>
        <div class="text-xs text-gray-400 mt-1">分布在各鼠房</div>
      </div>

      <div class="stat-card bg-white p-4 rounded-xl shadow-sm border border-gray-200">
        <div class="text-xs text-gray-500 font-medium">已被领用小鼠</div>
        <div class="text-2xl font-bold text-green-600 mt-1">{{ stats.claimed_mice || 0 }}</div>
        <div class="text-xs text-gray-400 mt-1">已指定领取人</div>
      </div>

      <div class="stat-card bg-white p-4 rounded-xl shadow-sm border border-gray-200">
        <div class="text-xs text-gray-500 font-medium">可用未领用小鼠</div>
        <div class="text-2xl font-bold text-amber-600 mt-1">{{ stats.unclaimed_mice || 0 }}</div>
        <div class="text-xs text-gray-400 mt-1">在笼待分配</div>
      </div>

      <div class="stat-card bg-white p-4 rounded-xl shadow-sm border border-gray-200">
        <div class="text-xs text-gray-500 font-medium">笼位总数</div>
        <div class="text-2xl font-bold text-gray-800 mt-1">{{ stats.total_cages || 0 }}</div>
        <div class="text-xs text-gray-400 mt-1">分布在各鼠房</div>
      </div>
    </div>

    <!-- Room Breakdown Cards -->
    <div class="mb-6">
      <div class="flex items-center justify-between mb-3">
        <div class="text-base font-bold text-gray-800 flex items-center gap-2">
          <span>🏢 各鼠房笼位分布情况</span>
        </div>
        <el-button type="primary" link @click="$router.push('/cages')">
          进入鼠架笼位看板 →
        </el-button>
      </div>

      <p class="room-distribution-hint">按笼位管理中已保存的实际笼架位置统计；未放置的笼位归入待确认位置。每10秒自动更新。</p>
      <div class="room-distribution-grid">
        <div
          v-for="r in stats.rooms || []"
          :key="r.room"
          class="bg-white p-4 rounded-xl shadow-sm border border-gray-200 hover:shadow-md transition cursor-pointer"
          @click="router.push({path:'/cages',query:r.is_pending?{pending:'1'}:{room:r.room}})"
        >
          <div class="flex items-center justify-between gap-3">
            <span class="font-bold text-gray-800 text-base">{{ r.room }}</span>
            <div class="flex items-baseline gap-1 shrink-0">
              <span class="text-2xl font-bold text-blue-600">{{ r.cages }}</span>
              <span class="text-xs text-gray-500">个笼位</span>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Today's Todos -->
    <div v-if="authStore.isAdmin" class="bg-white p-5 rounded-xl shadow-sm border border-gray-200">
      <div class="flex items-center justify-between mb-4">
        <div class="flex items-center gap-2">
          <span class="font-bold text-gray-800 text-base">📅 今天待办</span>
          <el-tag v-if="todayTodos.length" size="small" type="danger" round>{{ todayTodos.length }}</el-tag>
          <el-button type="success" size="small" :disabled="!selectedTodoCount || todosLoading" :loading="completingTodos" @click="completeSelectedTodos">已完成（{{ selectedTodoCount }}）</el-button>
        </div>
        <el-button link type="primary" @click="router.push('/todos')">进入待办看板 →</el-button>
      </div>
      <p class="text-xs text-gray-500 mb-3">先勾选待办，再点击上方“已完成”确认。仅勾选不会改变状态。</p>
      <el-table
        v-loading="todosLoading"
        :data="todayTodos"
        size="small"
        stripe
        empty-text="今天没有待处理事项"
        style="width: 100%"
      >
        <el-table-column label="选择" align="center" width="64">
          <template #default="{ row }">
            <el-checkbox
              :model-value="selectedTodoIds.includes(row.id)"
              :disabled="completingTodos"
              :aria-label="`选择待办：${row.title}`"
              @change="selectTodo(row.id, $event)"
            />
          </template>
        </el-table-column>
        <el-table-column prop="title" label="待办事项" min-width="260">
          <template #default="{ row }">
            <div class="flex flex-wrap items-center gap-2">
              <span class="font-medium text-gray-800">{{ row.title }}</span>
              <el-tag size="small" :type="todoSourceTag(row.source).type" effect="plain">
                {{ todoSourceTag(row.source).label }}
              </el-tag>
              <el-tag v-if="isTodoOverdue(row)" size="small" type="danger">已逾期</el-tag>
            </div>
            <div v-if="row.notes" class="text-xs text-gray-500 mt-1 line-clamp-2">{{ row.notes }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="due_at" label="截止时间">
          <template #default="{ row }">
            <span class="text-xs" :class="isTodoOverdue(row) ? 'text-red-600 font-medium' : 'text-gray-600'">
              {{ formatTodoDueAt(row.due_at) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="关联对象" min-width="220">
          <template #default="{ row }">
            <div class="flex flex-wrap gap-1">
              <el-button
                v-for="cage in todoCages(row)"
                :key="`cage-${cage.id}`"
                type="primary"
                link
                size="small"
                title="打开笼位进行处理"
                @click="openTodoCage(cage)"
              >
                笼位：{{ cage.room }} · {{ cage.cage_code }}
              </el-button>
              <el-button
                v-for="mouse in todoMice(row)"
                :key="`mouse-${mouse.id}`"
                type="primary"
                link
                size="small"
                title="打开小鼠档案进行处理"
                @click="openTodoMouse(mouse)"
              >
                小鼠：{{ mouse.mouse_code }}
              </el-button>
              <span v-if="!todoCages(row).length && !todoMice(row).length" class="text-xs text-gray-400">-</span>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <MouseDetailModal v-if="showMouseDetail"
      v-model="showMouseDetail"
      :mouse-id="selectedMouseId"
      :mouse-code="selectedMouseCode"
      :start-in-edit-mode="true"
      @refresh="handleMouseRefresh"
    />
    <CageDetailDialog v-if="showCageDetail"
      v-model="showCageDetail"
      :cage-id="selectedCageId"
      @refresh="handleCageRefresh"
    />
  </div>
</template>

<script setup>
import { defineAsyncComponent, ref, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { statsApi, todosApi } from '@/api'
import { useAuthStore } from '@/stores/auth'
const MouseDetailModal = defineAsyncComponent(() => import('@/components/MouseDetailModal.vue'))
const CageDetailDialog = defineAsyncComponent(() => import('@/components/CageDetailDialog.vue'))
import { ElMessage } from 'element-plus'
import { useTodoCompletion } from '@/composables/useTodoCompletion'

const router = useRouter()
const authStore = useAuthStore()

const stats = ref({})
const loading = ref(false)
const todayTodos = ref([])
const todosLoading = ref(false)
const { selectedTodoIds, selectedTodoCount, completingTodos, selectTodo, completeSelectedTodos } = useTodoCompletion(todayTodos, loadTodayTodos)
const showMouseDetail = ref(false)
const selectedMouseId = ref(null)
const selectedMouseCode = ref('')
const showCageDetail = ref(false)
const selectedCageId = ref(null)

async function loadStats() {
  if (loading.value) return
  loading.value = true
  try {
    stats.value = await statsApi.getDashboardStats()
  } catch (e) {
    console.error('Failed to load dashboard stats', e)
  } finally {
    loading.value = false
  }
}

function todoSourceTag(source) {
  if (source === 'litter_weaning') return { label: '生鼠21天', type: 'warning' }
  if (source === 'mixed_aged') return { label: '混笼40周', type: 'danger' }
  return { label: '手动待办', type: 'primary' }
}

function isTodoOverdue(todo) {
  return Boolean(todo.due_at && todo.due_at.slice(0, 10) < new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' }))
}

function formatTodoDueAt(value) {
  return value ? value.replace('T', ' ') : '-'
}

function todoCages(todo) {
  return todo.cages?.length ? todo.cages : (todo.cage ? [todo.cage] : [])
}

function todoMice(todo) {
  return todo.mice?.length ? todo.mice : (todo.mouse ? [todo.mouse] : [])
}

function openTodoCage(cage) {
  selectedCageId.value = cage.id
  showCageDetail.value = true
}

function openTodoMouse(mouse) {
  selectedMouseId.value = mouse.id || null
  selectedMouseCode.value = mouse.mouse_code || ''
  showMouseDetail.value = true
}

async function handleMouseRefresh() {
  await Promise.all([loadTodayTodos(), loadStats()])
}

async function handleCageRefresh() {
  await Promise.all([loadTodayTodos(), loadStats()])
}

let todayRequest = 0
async function loadTodayTodos() {
  const request = ++todayRequest
  if (!authStore.isAdmin) return
  todosLoading.value = true
  try {
    const list = await todosApi.listTodos({ bucket: 'today' })
    if (request !== todayRequest || !authStore.isAdmin) return
    todayTodos.value = list
    window.dispatchEvent(new CustomEvent('today-loaded', { detail: list }))
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载今天待办失败')
  } finally {
    if (request === todayRequest) todosLoading.value = false
  }
}

let statsTimer = null
function refreshVisibleStats() {
  if (document.visibilityState === 'visible') loadStats()
}
onMounted(() => {
  loadStats()
  loadTodayTodos()
  statsTimer = window.setInterval(refreshVisibleStats, 10000)
  window.addEventListener('focus', refreshVisibleStats)
  document.addEventListener('visibilitychange', refreshVisibleStats)
})
onBeforeUnmount(() => {
  ++todayRequest
  window.clearInterval(statsTimer)
  window.removeEventListener('focus', refreshVisibleStats)
  document.removeEventListener('visibilitychange', refreshVisibleStats)
})
</script>

<style scoped>
.dashboard-metrics { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(175px,100%),1fr)); gap:14px; }
@media(max-width:640px) { .dashboard-metrics { grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px; } }
.room-distribution-hint { color:#64748b;font-size:12px;line-height:1.6;margin:0 0 12px; }
.room-distribution-grid { display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px; }
@media(max-width:767px) { .room-distribution-grid { grid-template-columns:1fr;gap:10px; } }
.stat-card {
  transition: border-color 0.15s;
}
.stat-card:hover {
  border-color: #b7cae5;
}
</style>

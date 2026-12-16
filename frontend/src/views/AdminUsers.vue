<template>
  <div class="admin-users-page">
    <div class="bg-white p-4 rounded-xl shadow-sm border border-gray-200 mb-4">
      <div class="text-base font-bold text-gray-800">系统名称设置</div>
      <div class="text-xs text-gray-500 mt-1 mb-4">
        可设置完整的系统名称，登录页、侧栏和浏览器标题会自动同步
      </div>
      <el-form v-if="authStore.isAdmin" inline @submit.prevent="saveSystemName">
        <el-form-item label="系统名称" class="mb-0">
          <el-input
            v-model="systemName"
            maxlength="64"
            show-word-limit
            placeholder="请输入完整的系统名称"
            style="width: 320px; max-width: 100%"
            @keyup.enter="saveSystemName"
          />
        </el-form-item>
        <el-form-item class="mb-0">
          <el-button type="primary" :loading="savingSettings" @click="saveSystemName">保存名称</el-button>
        </el-form-item>
      </el-form>
    </div>

    <StrainManagersPanel v-if="authStore.isAdmin" ref="teamPanel" :users="admins" />

    <div class="bg-white p-4 rounded-xl shadow-sm border border-gray-200 mb-4 flex flex-wrap gap-3 items-center justify-between">
      <div>
        <div class="text-base font-bold text-gray-800">用户账号设置</div>
        <div class="text-xs text-gray-500 mt-1">
          管理员可创建品系负责人账号，自主管理小鼠用途、剪尾鉴定和笼位；只读用户保留查看权限
        </div>
      </div>

      <div class="flex items-center gap-2 flex-wrap">
        <el-button v-if="authStore.isAdmin" type="primary" plain @click="openHandoff()">分配 / 交接负责记录</el-button>
          <el-button v-if="authStore.isAdmin" type="success" @click="openAddDialog('researcher')">新增品系负责人</el-button>
        <el-button v-if="authStore.isAdmin" @click="openAddDialog('guest')">新增只读用户</el-button>
        <el-button v-if="authStore.isAdmin" type="primary" @click="openAddDialog('admin')">
          <el-icon class="mr-1"><Plus /></el-icon> 新增管理员
        </el-button>
      </div>
    </div>

    <!-- Non-admin warning -->
    <div v-if="!authStore.isAdmin" class="bg-white p-12 text-center rounded-xl border border-gray-200">
      <div class="text-3xl mb-3">🔒</div>
      <div class="text-base font-bold text-gray-800 mb-1">当前处于游客访问模式</div>
      <div class="text-xs text-gray-500 mb-4">管理员账号管理需要登录后方可操作</div>
      <el-button type="primary" @click="showLoginModal = true">立即登录管理员</el-button>
    </div>

    <!-- Admin list table -->
    <div v-else class="bg-white rounded-xl shadow-sm border border-gray-200 overflow-hidden">
      <el-table v-loading="loading" :data="admins" stripe style="width: 100%">
        <el-table-column prop="id" label="ID" align="center" />

        <el-table-column prop="display_name" label="显示姓名 / 身份" min-width="160">
          <template #default="{ row }">
            <span class="font-bold text-gray-800">{{ row.display_name || row.username }}</span>
          </template>
        </el-table-column>

        <el-table-column prop="username" label="用户账号">
          <template #default="{ row }">
            <span class="font-mono text-gray-700">{{ row.username }}</span>
            <el-tag v-if="!row.is_active" size="small" type="info" class="ml-2">已停用</el-tag>
            <el-tag v-if="row.username === authStore.user.username" size="small" type="success" class="ml-2">
              当前账号
            </el-tag>
          </template>
        </el-table-column>

        <el-table-column prop="role" label="权限角色" width="170">
          <template #default="{ row }">
            <el-select :model-value="row.role" :aria-label="`${row.username} 权限角色`" :disabled="changingRole || !row.is_active" @change="value => changeRole(row, value)">
              <el-option v-for="(label, value) in roleLabels" :key="value" :label="label" :value="value"
                :disabled="row.is_active && row.role === 'admin' && activeAdminCount <= 1 && value !== 'admin'" />
            </el-select>
          </template>
        </el-table-column>

        <el-table-column prop="email" label="邮箱" min-width="180" show-overflow-tooltip />
        <el-table-column prop="phone" label="手机" min-width="145" show-overflow-tooltip />
        <el-table-column prop="created_at" label="创建时间" min-width="180">
          <template #default="{ row }">
            <span class="text-xs text-gray-500">{{ formatDate(row.created_at) }}</span>
          </template>
        </el-table-column>

        <el-table-column label="操作" fixed="right">
          <template #default="{ row }">
            <div class="flex items-center gap-1">
              <el-button size="small" type="primary" link @click="openHandoff(row.username)">交接</el-button>
              <el-button size="small" type="primary" link @click="openNameDialog(row)">
                修改名称
              </el-button>
              <el-button size="small" type="primary" link @click="openPasswordDialog(row)">
                修改密码
              </el-button>

              <el-popconfirm v-if="row.is_active"
                :title="`确认停用账号 [${row.username}] 吗？所有会话将失效，保留历史归属和用户名。`"
                @confirm="handleDeleteAdmin(row.id)"
              >
                <template #reference>
                  <el-button
                    size="small"
                    type="danger"
                    link
                    :disabled="row.id === authStore.user.id || (row.is_active && row.role === 'admin' && activeAdminCount <= 1)"
                  >
                    停用
                  </el-button>
                </template>
              </el-popconfirm>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="showHandoff" title="按品系分配 / 交接负责记录" width="min(660px, 94vw)" :close-on-click-modal="false" :before-close="closeHandoff">
      <p class="text-sm text-gray-600 mb-4">交接所选品系中原负责人名下的小鼠，可同时交接未归档鉴定草稿。其共同管理资格也将转给接收人，其他共同管理人保留。已归档结果及历史操作人保留。</p>
      <el-form label-width="100px" :disabled="handoffBusy">
        <el-form-item label="原负责人">
          <el-select v-model="handoff.source_username" aria-label="原负责人" class="w-full" filterable>
            <el-option label="未分配（首次分配）" value="" />
            <el-option v-for="user in admins" :key="user.id" :label="userLabel(user)" :value="user.username" />
          </el-select>
        </el-form-item>
        <el-form-item label="接收人" required>
          <el-select v-model="handoff.target_username" aria-label="接收人" class="w-full" filterable placeholder="选择品系负责人或管理员">
            <el-option v-for="user in receivers" :key="user.id" :label="userLabel(user)" :value="user.username" />
          </el-select>
        </el-form-item>
        <el-form-item label="交接品系" required>
          <el-select v-model="handoff.strains" aria-label="交接品系" class="w-full" multiple filterable placeholder="可选择一个或多个品系">
            <el-option v-for="strain in handoffStrains" :key="strain" :label="strain" :value="strain" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-checkbox v-model="handoff.include_drafts" :disabled="!handoff.source_username">同时交接所选品系的未归档鉴定草稿</el-checkbox>
        </el-form-item>
      </el-form>
      <div v-if="handoffPreview" class="handoff-preview bg-blue-50 p-4 rounded-lg text-sm" aria-live="polite">
        <div class="font-bold">本次交接：{{ handoffPreview.mouse_count }} 只小鼠、{{ handoffPreview.draft_count }} 份草稿</div>
        <p>小鼠包括存活 {{ handoffPreview.alive_count }} 只、死亡历史 {{ handoffPreview.dead_count }} 只。</p>
        <p v-if="handoffPreview.mouse_examples.length" class="break-words">鼠号示例（最多 20 个）：{{ handoffPreview.mouse_examples.join('、') }}</p>
        <p v-if="handoffPreview.drafts.length">草稿：{{ handoffPreview.drafts.map(d => d.title).join('、') }}</p>
        <p v-if="handoffPreview.team_changes.length">同时交接共同管理资格：{{ handoffPreview.team_changes.map(t => t.strain).join('、') }}。其余共同管理人保留。</p>
        <p class="mt-2">确认后接收人可管理这些记录。账号角色单独设置；毕业交接完成后，可将原账号改为只读用户。</p>
      </div>
      <template #footer>
        <el-button :disabled="handoffBusy" @click="showHandoff = false">取消</el-button>
        <el-button :loading="handoffBusy" @click="previewHandoff">预览交接范围</el-button>
        <el-button type="primary" :disabled="!handoffPreview || !(handoffPreview.mouse_count + handoffPreview.draft_count + handoffPreview.team_changes.length)" :loading="handoffBusy" @click="confirmHandoff">确认交接</el-button>
      </template>
    </el-dialog>

    <!-- Add Admin Dialog -->
    <el-dialog v-model="showAddDialog" :title="{admin:'添加管理员',researcher:'添加品系负责人',guest:'添加只读用户'}[addForm.role]" width="420px">
      <el-form :model="addForm" ref="addFormRef" :rules="addRules" label-width="80px">
        <el-form-item label="显示姓名" prop="display_name">
          <el-input v-model="addForm.display_name" placeholder="如 张三、管家A" />
        </el-form-item>
        <el-form-item label="账号" prop="username">
          <el-input v-model="addForm.username" placeholder="英文/数字字母账号" />
        </el-form-item>
        <el-form-item label="初始密码" prop="password">
          <el-input v-model="addForm.password" type="password" show-password placeholder="设置登录密码" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showAddDialog = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="submitAddAdmin">创建账号</el-button>
      </template>
    </el-dialog>

    <!-- Update Display Name Dialog -->
    <el-dialog v-model="showNameDialog" :title="`修改用户 [${currentAdmin?.username}] 名称`" width="400px">
      <el-form :model="nameForm" label-width="80px" @submit.prevent="submitUpdateName">
        <el-form-item label="用户名称" required>
          <el-input
            v-model="nameForm.display_name"
            maxlength="64"
            show-word-limit
            placeholder="请输入用户名称"
            @keyup.enter="submitUpdateName"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showNameDialog = false">取消</el-button>
        <el-button type="primary" :loading="updatingName" @click="submitUpdateName">确认修改</el-button>
      </template>
    </el-dialog>

    <!-- Update Password Dialog -->
    <el-dialog v-model="showPasswordDialog" :title="`修改账号 [${currentAdmin?.username}] 密码`" width="400px">
      <el-form :model="passwordForm" label-width="80px">
        <el-form-item label="新密码" required>
          <el-input v-model="passwordForm.new_password" type="password" show-password placeholder="输入新密码" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showPasswordDialog = false">取消</el-button>
        <el-button type="primary" @click="submitUpdatePassword">确认修改</el-button>
      </template>
    </el-dialog>

    <LoginDialog v-model="showLoginModal" @login-success="loadAdmins" />
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { authApi, qiwulabApi } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { useSettingsStore } from '@/stores/settings'
import LoginDialog from '@/components/LoginDialog.vue'
import StrainManagersPanel from '@/components/StrainManagersPanel.vue'
import { ElMessage, ElMessageBox } from 'element-plus'

const authStore = useAuthStore()
const router = useRouter()
const settingsStore = useSettingsStore()
const systemName = ref(settingsStore.systemName)
const savingSettings = ref(false)
watch(() => settingsStore.systemName, value => {
  if (!savingSettings.value) systemName.value = value
})

const loading = ref(false)
const admins = ref([])
const teamPanel = ref(null)
const roleLabels = { admin: '系统管理员', researcher: '品系负责人', guest: '只读用户' }
const activeAdminCount = computed(() => admins.value.filter(u => u.is_active && u.role === 'admin').length)
const changingRole = ref(false)
const showHandoff = ref(false)
const handoffBusy = ref(false)
const handoffStrains = ref([])
const handoffPreview = ref(null)
const handoff = reactive({ source_username: '', target_username: '', strains: [], include_drafts: true })
const receivers = computed(() => admins.value.filter(u => u.is_active && ['admin', 'researcher'].includes(u.role) && u.username !== handoff.source_username))
watch(handoff, () => { handoffPreview.value = null }, { deep: true, flush: 'sync' })
watch(() => handoff.source_username, source => {
  if (source === handoff.target_username) handoff.target_username = ''
})
const userLabel = user => `${user.display_name || user.username}（${user.username}）`

async function changeRole(row, role) {
  if (role === row.role || changingRole.value) return
  changingRole.value = true
  try {
    await ElMessageBox.confirm(`将 ${userLabel(row)} 从“${roleLabels[row.role]}”改为“${roleLabels[role]}”？角色变更会影响已登录会话的后续操作。小鼠负责记录需通过“分配 / 交接”单独交接。`, '修改权限角色', { confirmButtonText: '确认修改', cancelButtonText: '取消', type: 'warning' })
    await authApi.updateRole(row.id, { role, expected_role: row.role })
    if (row.id === authStore.user.id) await authStore.fetchMe()
    ElMessage.success('权限角色已更新')
    if (!authStore.isAdmin) await router.replace('/')
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.response?.data?.detail || '角色修改失败')
  } finally {
    await loadAdmins()
    changingRole.value = false
  }
}

async function openHandoff(source = '') {
  try {
    const options = await qiwulabApi.options()
    handoffStrains.value = options.strains
    Object.assign(handoff, { source_username: source, target_username: '', strains: [], include_drafts: true })
    handoffPreview.value = null
    showHandoff.value = true
  } catch (e) { ElMessage.error(e.response?.data?.detail || '加载品系失败') }
}

function closeHandoff(done) { if (!handoffBusy.value) done() }

async function previewHandoff() {
  if (handoffBusy.value) return
  if (!handoff.target_username || !handoff.strains.length) { ElMessage.warning('请选择接收人和交接品系'); return }
  handoffBusy.value = true
  handoffPreview.value = null
  try { handoffPreview.value = await qiwulabApi.previewHandoff(handoff) }
  catch (e) { ElMessage.error(e.response?.data?.detail || '预览失败') }
  finally { handoffBusy.value = false }
}

async function confirmHandoff() {
  if (!handoffPreview.value || handoffBusy.value) return
  handoffBusy.value = true
  try {
    const result = await qiwulabApi.transferResponsibility({ ...handoff, preview_token: handoffPreview.value.preview_token })
    ElMessage.success(`已交接 ${result.mouse_count} 只小鼠、${result.draft_count} 份草稿`)
    showHandoff.value = false
    await teamPanel.value?.refresh()
  } catch (e) {
    handoffPreview.value = null
    ElMessage.error(e.response?.data?.detail || '交接失败，请重新预览')
  } finally { handoffBusy.value = false }
}
const showLoginModal = ref(false)

const showAddDialog = ref(false)
const creating = ref(false)
const addFormRef = ref(null)
const addForm = reactive({
  role: 'guest',
  display_name: '',
  username: '',
  password: ''
})

const addRules = {
  username: [{ required: true, message: '请输入账号', trigger: 'blur' }],
  password: [{ required: true, message: '请输入初始密码', trigger: 'blur' }]
}

const showPasswordDialog = ref(false)
const currentAdmin = ref(null)
const showNameDialog = ref(false)
const updatingName = ref(false)
const nameForm = reactive({
  display_name: ''
})
const passwordForm = reactive({
  new_password: ''
})

function formatDate(d) {
  if (!d) return '-'
  return new Date(d).toLocaleString('zh-CN', { hour12: false })
}

async function loadAdmins() {
  if (!authStore.isAdmin) return
  loading.value = true
  try {
    admins.value = await authApi.listAdmins()
  } catch (e) {
    ElMessage.error('加载用户列表失败')
  } finally {
    loading.value = false
  }
}

async function saveSystemName() {
  const cleanName = systemName.value.trim()
  if (!cleanName) {
    ElMessage.warning('系统名称不能为空')
    return
  }
  savingSettings.value = true
  try {
    await settingsStore.update(cleanName)
    systemName.value = settingsStore.systemName
    ElMessage.success('系统名称已更新')
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '系统名称保存失败')
  } finally {
    savingSettings.value = false
  }
}

function openAddDialog(role = 'guest') {
  Object.assign(addForm, { display_name: '', username: '', password: '', role })
  showAddDialog.value = true
}

async function submitAddAdmin() {
  if (!addFormRef.value || creating.value) return
  await addFormRef.value.validate(async (valid) => {
    if (!valid || creating.value) return
    creating.value = true
    try {
      await authApi.createAdmin(addForm)
      ElMessage.success('账号添加成功')
      showAddDialog.value = false
      loadAdmins()
    } catch (e) {
      ElMessage.error(e.response?.data?.detail || '创建失败')
    } finally {
      creating.value = false
    }
  })
}

function openPasswordDialog(admin) {
  currentAdmin.value = admin
  passwordForm.new_password = ''
  showPasswordDialog.value = true
}

function openNameDialog(admin) {
  currentAdmin.value = admin
  nameForm.display_name = admin.display_name || admin.username
  showNameDialog.value = true
}

async function submitUpdateName() {
  const displayName = nameForm.display_name.trim()
  if (!displayName) {
    ElMessage.warning('用户名称不能为空')
    return
  }
  if (!currentAdmin.value || updatingName.value) return

  updatingName.value = true
  try {
    await authApi.updateAdminDisplayName(currentAdmin.value.id, { display_name: displayName })
    if (currentAdmin.value.id === authStore.user.id) {
      await authStore.fetchMe()
    }
    await loadAdmins()
    showNameDialog.value = false
    ElMessage.success('用户名称已更新')
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '用户名称修改失败')
  } finally {
    updatingName.value = false
  }
}

async function submitUpdatePassword() {
  if (!passwordForm.new_password.trim()) {
    ElMessage.warning('请输入新密码')
    return
  }
  try {
    await authApi.updateAdminPassword(currentAdmin.value.id, passwordForm)
    ElMessage.success('密码修改成功')
    showPasswordDialog.value = false
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '密码修改失败')
  }
}

async function handleDeleteAdmin(id) {
  try {
    await authApi.deleteAdmin(id)
    ElMessage.success('账号已停用，历史归属已保留')
    loadAdmins()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '停用失败')
  }
}

onMounted(() => {
  systemName.value = settingsStore.systemName
  loadAdmins()
})
</script>

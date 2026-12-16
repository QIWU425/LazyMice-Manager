<template>
  <div class="import-export-page">
    <div class="bg-white p-4 rounded-xl shadow-sm border border-gray-200 mb-6 flex items-center justify-between">
      <div>
        <div class="text-base font-bold text-gray-800">{{ authStore.isAdmin ? '数据导入与导出中心' : '数据导出中心' }}</div>
        <div class="text-xs text-gray-500 mt-1">
          {{ authStore.isAdmin ? '首次建档使用标准工作簿，日常导出和备份可按需操作。' : '数据导出范围以你的品系授权为准。' }}
        </div>
      </div>
    </div>

    <section v-if="authStore.isAdmin" class="starter">
      <div>
        <h2>首次建档 <span>标准 Excel</span></h2>
        <p>只适用于空库。下载模板，填写成员、品系、笼位、小鼠、整窝和耳标盒，再单独上传这份工作簿。</p>
        <p>演示含 3 个品系、12 个笼位和 36 只编号小鼠。全部为虚构记录，不能与正式数据混用。</p>
      </div>
      <div class="starter-actions">
        <el-button @click="downloadBook('blank')" :disabled="uploading">下载空白模板</el-button>
        <el-button @click="downloadBook('demo')" :disabled="uploading">下载演示 Excel</el-button>
        <el-button type="primary" plain :loading="starting" :disabled="uploading || restoringDatabase || !!fileList.length" @click="seedDemo">一键导入演示</el-button>
      </div>
    </section>
    <!-- Import Result Feedback (if available) -->
    <div v-if="lastImportResult && authStore.isAdmin" class="bg-white p-5 rounded-xl shadow-sm border border-green-200 mb-6 transition">
      <div class="flex items-center justify-between mb-3">
        <div class="flex items-center gap-2">
          <span class="text-green-600 text-lg">✅</span>
          <span class="font-bold text-gray-800 text-base">最近导入反馈</span>
          <el-tag size="small" type="success" effect="plain" class="font-semibold">
            {{ lastImportResult.message }}
          </el-tag>
        </div>
        <div>
          <el-button link size="small" type="primary" @click="importResultVisible = true">查看导入明细</el-button>
          <el-button link size="small" type="info" @click="lastImportResult = null">关闭反馈</el-button>
        </div>
      </div>

      <p v-if="lastImportResult.details?.created_accounts?.length" class="new-users">
        已创建 {{ lastImportResult.details.created_accounts.join('、') }}。请在“管理员设置”逐个设置初始密码。
      </p>
      <!-- Quick Metrics Grid -->
      <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-3 mb-3">
        <div class="bg-gray-50 p-2.5 rounded-lg border border-gray-100 text-center">
          <div class="text-xs text-gray-400 font-medium">新增小鼠</div>
          <div class="text-lg font-bold text-blue-600 mt-0.5">
            {{ lastImportResult.details?.mice_imported || 0 }} <span class="text-xs font-normal text-gray-500">只</span>
          </div>
        </div>
        <div class="bg-gray-50 p-2.5 rounded-lg border border-gray-100 text-center">
          <div class="text-xs text-gray-400 font-medium">新增笼位</div>
          <div class="text-lg font-bold text-green-600 mt-0.5">
            {{ lastImportResult.details?.cages_imported || 0 }} <span class="text-xs font-normal text-gray-500">个</span>
          </div>
        </div>
        <div class="bg-gray-50 p-2.5 rounded-lg border border-gray-100 text-center">
          <div class="text-xs text-gray-400 font-medium">新增基因鉴定</div>
          <div class="text-lg font-bold text-purple-600 mt-0.5">
            {{ lastImportResult.details?.genotypes_imported || 0 }} <span class="text-xs font-normal text-gray-500">条</span>
          </div>
        </div>
        <div class="bg-gray-50 p-2.5 rounded-lg border border-gray-100 text-center">
          <div class="text-xs text-gray-400 font-medium">{{ lastImportResult.standard ? '未编号整窝' : '亲本性别推断' }}</div>
          <div class="text-lg font-bold text-amber-600 mt-0.5">
            {{ lastImportResult.standard ? lastImportResult.details.litters_imported : lastImportResult.details?.inferred_genders_count || 0 }} <span class="text-xs font-normal text-gray-500">个</span>
          </div>
        </div>
        <div class="bg-gray-50 p-2.5 rounded-lg border border-gray-100 text-center">
          <div class="text-xs text-gray-400 font-medium">{{ lastImportResult.standard ? '耳标盒' : '新增引物记录' }}</div>
          <div class="text-lg font-bold text-teal-600 mt-0.5">
            {{ lastImportResult.standard ? lastImportResult.details.boxes_imported : lastImportResult.details?.primers_imported || 0 }} <span class="text-xs font-normal text-gray-500">条</span>
          </div>
        </div>
      </div>

      <!-- File breakdown if multiple files -->
      <div v-if="lastImportResult.file_summaries && lastImportResult.file_summaries.length > 1" class="mt-3">
        <div class="text-xs font-bold text-gray-600 mb-2">多文件逐一解析明细：</div>
        <div class="flex flex-col gap-1.5 max-h-40 overflow-y-auto">
          <div
            v-for="(item, idx) in lastImportResult.file_summaries"
            :key="idx"
            class="text-xs px-3 py-1.5 rounded flex items-center justify-between border"
            :class="item.success ? 'bg-emerald-50 border-emerald-100 text-emerald-800' : 'bg-red-50 border-red-100 text-red-700'"
          >
            <div class="flex items-center gap-2">
              <span>{{ item.success ? '📄' : '⚠️' }}</span>
              <span class="font-mono font-medium">{{ item.filename }}</span>
            </div>
            <div>
              <span v-if="item.success" class="font-semibold">已写入 {{ item.imported_count }} 项记录</span>
              <span v-else class="text-red-600 font-semibold">{{ item.error }}</span>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div :class="authStore.isAdmin ? 'grid grid-cols-1 md:grid-cols-2 gap-6 mb-6' : 'max-w-2xl mb-6'">
      <!-- Section 1: Upload Custom Excel -->
      <div v-if="authStore.isAdmin" class="bg-white p-5 rounded-xl shadow-sm border border-gray-200 flex flex-col justify-between">
        <div>
          <div class="flex items-center gap-2 mb-3">
            <span class="text-xl">📤</span>
            <span class="text-base font-bold text-gray-800">上传 Excel 工作簿</span>
          </div>
          <div class="text-xs text-gray-500 leading-relaxed mb-4">
            拖放 .xlsx 文件或点击选择。首次建档请单独上传一本标准工作簿。旧格式表格可多选追加，导入后可查看新增、补充和跳过记录。
          </div>

          <el-upload
            ref="uploadRef"
            drag
            action="#"
            :auto-upload="false"
            :show-file-list="true"
            multiple
            accept=".xlsx"
            v-model:file-list="fileList"
            :on-change="handleFileChange"
            :disabled="!authStore.isAdmin"
          >
            <el-icon class="el-icon--upload"><upload-filled /></el-icon>
            <div class="el-upload__text text-xs">
              将 Excel 文件拖拽到此处，或 <em>点击选择文件</em>
              <div class="text-[11px] text-gray-400 mt-1">标准工作簿请单独上传</div>
            </div>
            <template #tip>
              <div class="flex items-center justify-between mt-2 text-xs">
                <span class="text-gray-400">仅 .xlsx，每份不超过 8 MB</span>
                <span
                  v-if="fileList.length > 0"
                  class="text-blue-600 cursor-pointer hover:underline font-medium"
                  @click="clearAllFiles"
                >
                  清空待上传列表 ({{ fileList.length }})
                </span>
              </div>
            </template>
          </el-upload>
        </div>

        <div class="mt-4">
          <el-button
            type="primary"
            class="w-full"
            :loading="uploading"
            :disabled="fileList.length === 0 || !authStore.isAdmin || starting || restoringDatabase"
            @click="submitUpload"
          >
            <el-icon class="mr-1"><UploadFilled /></el-icon>
            {{ uploading ? '正在解析导入中，请稍候...' : (fileList.length > 1 ? `开始批量解析并导入 (${fileList.length} 个文件)` : '开始解析并导入') }}
          </el-button>
          <div v-if="!authStore.isAdmin" class="text-[11px] text-amber-600 mt-2 text-center">
            * 仅管理员账号可执行数据导入操作
          </div>
          <div class="mt-4 pt-4 border-t border-gray-100">
            <input ref="databaseInput" type="file" accept=".db" style="display: none" aria-hidden="true" tabindex="-1" @change="selectDatabase" />
            <el-button
              type="warning"
              plain
              class="w-full"
              :loading="restoringDatabase"
              :disabled="!authStore.isAdmin || exportingDatabase || uploading || starting"
              @click="databaseInput?.click()"
            >
              导入并恢复业务数据库 (.db)
            </el-button>
            <div class="text-xs text-gray-500 leading-relaxed mt-2">
              使用 .db 文件恢复小鼠业务数据。恢复前会备份当前业务数据库。
            </div>
          </div>
        </div>
      </div>

      <!-- Section 2: Data Export -->
      <div class="bg-white p-5 rounded-xl shadow-sm border border-gray-200 flex flex-col justify-between">
        <div>
          <div class="flex items-center gap-2 mb-3">
            <span class="text-xl">💾</span>
            <span class="text-base font-bold text-gray-800">全量数据导出与备份</span>
          </div>
          <div class="text-xs text-gray-500 leading-relaxed mb-4">
            {{ authStore.isAdmin
              ? 'Excel 用于查阅和核对。业务数据库包含小鼠档案、领用、鉴定及流转记录，可通过 .db 文件恢复。账号、密钥和附件请备份整个数据目录。'
              : '导出 Excel 文件可直接用于组会汇报、档案存档或离线备份。' }}
          </div>

          <div class="bg-blue-50 border border-blue-100 rounded-lg p-3 text-xs text-blue-800 space-y-1.5 mb-4">
            <div class="font-bold flex items-center gap-1">
              <span>ℹ️ 导出说明：</span>
            </div>
            <div>• 导出的表格包含小鼠完整系谱父母、实时周龄、当前笼位与分配人</div>
            <div>• 导出文件可直接用于组会汇报、档案存档或群晖 NAS 离线备份</div>
          </div>
        </div>

        <div class="export-actions flex flex-col gap-2">
          <div v-if="authStore.isAdmin" class="mb-2">
            <el-button type="primary" class="w-full" :loading="exportingDatabase" :disabled="restoringDatabase" @click="exportDatabase">
              导出业务数据库 (.db)
            </el-button>
            <div class="text-xs text-gray-500 leading-relaxed mt-1">
              仅管理员可导出全部业务数据。数据库恢复上传最大支持 512 MB。
            </div>
          </div>
          <div class="text-xs leading-relaxed mb-1" :class="canExport?'text-gray-500':'text-amber-700'">{{ exportScopeHint }}</div>
          <el-button type="primary" plain class="w-full" :loading="exportingMice" :disabled="!canExport" @click="exportMice">
            <el-icon class="mr-1"><Download /></el-icon>
            {{ authStore.isAdmin ? '导出小鼠全量档案 (.xlsx)' : '导出我负责品系的小鼠档案 (.xlsx)' }}
          </el-button>
          <el-button type="success" plain class="w-full" :loading="exportingCages" :disabled="!canExport" @click="exportCages">
            <el-icon class="mr-1"><Download /></el-icon>
            {{ authStore.isAdmin ? '导出鼠房笼位明细 (.xlsx)' : '导出我负责品系的笼位明细 (.xlsx)' }}
          </el-button>
        </div>
      </div>
    </div>
    <ProcessingBackupPanel v-if="authStore.isAdmin" />
    <ImportResultDialog v-model="importResultVisible" :result="lastImportResult" />
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import { importExportApi } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { ElMessage, ElMessageBox } from 'element-plus'
import ImportResultDialog from '@/components/ImportResultDialog.vue'
import ProcessingBackupPanel from '@/components/ProcessingBackupPanel.vue'

const authStore = useAuthStore()
// Administrators download everything; other accounts only their assigned strains.
const canExport = computed(() => authStore.isAdmin || authStore.user?.role === 'researcher')
const exportScopeHint = computed(() => authStore.isAdmin
  ? '管理员可下载全部品系的数据。'
  : canExport.value ? '仅包含管理员分配给你负责的品系；未分配品系时无法下载。' : '只读账号没有负责的品系，不能下载数据。')

const uploadRef = ref(null)
const fileList = ref([])
const uploading = ref(false)
const exportingMice = ref(false)
const exportingCages = ref(false)
const lastImportResult = ref(null)
const importResultVisible = ref(false)
const databaseInput = ref(null)
const exportingDatabase = ref(false)
const restoringDatabase = ref(false)

const starting = ref(false)
async function downloadBook(kind) {
  try {
    const blob = await importExportApi.standardBook(kind)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = kind === 'demo' ? 'QiWuLab-Mice-Demo.xlsx' : 'QiWuLab-Mice-Template.xlsx'
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 10000)
  } catch {
    ElMessage.error('无法下载标准工作簿，请确认账号权限后重试')
  }
}

async function seedDemo() {
  if (starting.value || uploading.value || restoringDatabase.value || !authStore.isAdmin) return
  starting.value = true
  try {
    await ElMessageBox.confirm('将在当前空库写入虚构小鼠和 3 个品系负责人账号。记录会保留，正式库请使用空白模板。', '导入演示数据', {
      type: 'warning', confirmButtonText: '确认导入', cancelButtonText: '取消'
    })
    lastImportResult.value = null
    lastImportResult.value = await importExportApi.setupDemo()
    importResultVisible.value = true
  } catch (err) {
    if (!['close', 'cancel'].includes(err)) ElMessage.error(err.response?.data?.detail || '演示导入未完成，请核对当前数据')
  } finally {
    starting.value = false
  }
}

async function exportDatabase() {
  if (exportingDatabase.value || restoringDatabase.value || !authStore.isAdmin) return
  exportingDatabase.value = true
  try {
    await importExportApi.exportDatabase()
  } finally {
    exportingDatabase.value = false
  }
}

async function selectDatabase(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || restoringDatabase.value || !authStore.isAdmin) return
  if (!file.name.toLowerCase().endsWith('.db') || file.size > 512 * 1024 * 1024) {
    return ElMessage.warning('请选择不超过 512 MB 的 .db 数据库文件')
  }
  restoringDatabase.value = true
  try {
    const data = new FormData()
    data.append('file', file)
    const result = await importExportApi.restoreDatabase(data)
    authStore.logout()
    await ElMessageBox.alert(`${result.message}。恢复前备份：data/backups/${result.safety_backup}`, '恢复成功',
      { confirmButtonText: '重新登录', showClose: false, closeOnClickModal: false, closeOnPressEscape: false })
    window.location.reload()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(error.response?.data?.detail || '数据库恢复失败，请稍后重试')
  } finally {
    restoringDatabase.value = false
  }
}

function handleFileChange(file) {
  const isExcel = file.name.toLowerCase().endsWith('.xlsx')
  if (!isExcel || file.size > 8 * 1024 * 1024) {
    ElMessage.warning(`文件 ${file.name} 请使用不超过 8 MB 的 .xlsx 文件`)
    fileList.value = fileList.value.filter(f => f.uid !== file.uid)
  }
}

function clearAllFiles() {
  fileList.value = []
  if (uploadRef.value) {
    uploadRef.value.clearFiles()
  }
}

async function submitUpload() {
  if (uploading.value || starting.value || restoringDatabase.value) return
  if (!authStore.isAdmin) {
    ElMessage.error('仅管理员可执行导入操作')
    return
  }
  if (fileList.value.length === 0) {
    ElMessage.warning('请先选择要上传的 Excel 文件')
    return
  }

  uploading.value = true
  lastImportResult.value = null

  try {
    const formData = new FormData()
    fileList.value.forEach(f => {
      const actual = f.raw || f
      if (actual) {
        formData.append('files', actual, actual.name || f.name)
      }
    })

    const res = await importExportApi.uploadExcel(formData)
    if (res.details?.errors?.length) ElMessage.warning('部分数据解析失败，请查看导入明细')
    else ElMessage.success(res.message || '上传并解析完成！')
    lastImportResult.value = res
    importResultVisible.value = true

    // Clear file list completely so user can immediately upload more files
    clearAllFiles()
  } catch (e) {
    const msg = e.response?.data?.detail || e.message || '上传解析失败'
    ElMessage.error(msg)
  } finally {
    uploading.value = false
  }
}

async function exportMice() {
  if (exportingMice.value) return
  exportingMice.value = true
  try {
    await importExportApi.exportMice()
  } finally {
    exportingMice.value = false
  }
}

async function exportCages() {
  if (exportingCages.value) return
  exportingCages.value = true
  try {
    await importExportApi.exportCages()
  } finally {
    exportingCages.value = false
  }
}
</script>

<style scoped>
.starter {
  display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:18px;
  background:#fff; border:1px solid #dae4f1; border-radius:12px; padding:20px; margin:0 0 20px;
}
.starter h2 {font-weight:650; font-size:16px; color:#172c4a; margin:0 0 7px}
.starter h2 span {font-size:12px; margin-left:6px; color:#165cc3; background:#edf5ff; padding:4px 8px; border-radius:5px}
.starter p,.new-users {font-size:13px; line-height:1.75; color:#52657a; margin:0}
.new-users {margin:12px 0; color:#194e94}
.starter-actions {display:flex; flex-wrap:wrap; gap:8px}
.starter-actions :deep(.el-button + .el-button) {margin-left:0}
.export-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}
</style>

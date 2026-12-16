<template>
  <div class="genotypes-page">
    <div class="genotype-toolbar bg-white p-4 rounded-xl shadow-sm border border-gray-200 mb-4 flex items-center justify-between">
      <div class="flex items-center gap-3">
        <el-button @click="$router.push('/genotypes')" plain>
          <el-icon class="mr-1"><ArrowLeft /></el-icon> 返回剪尾与基因鉴定
        </el-button>
        <div>
          <div class="text-base font-bold text-gray-800">小鼠基因型鉴定结果档案</div>
          <div class="text-xs text-gray-500 mt-1">
            只读档案 · 如需补充鉴定，请从小鼠列表勾选鼠号进入画板。
          </div>
        </div>
      </div>

      <div class="genotype-filters flex w-full items-center gap-3">
        <el-input
          v-model="filters.keyword"
          placeholder="搜索耳标、品系、父母系谱"
          clearable
          prefix-icon="Search"
          style="width: 240px"
          @keyup.enter="searchGenotypes"
          @clear="searchGenotypes"
        />
        <div class="flex items-center gap-2" role="group" aria-label="鉴定状态筛选">
          <Funnel class="shrink-0 text-gray-500" :size="16" aria-hidden="true" />
          <el-select v-model="filters.test_status" placeholder="全部鉴定状态" clearable style="width: 150px" aria-label="鉴定状态" @change="searchGenotypes">
            <el-option label="待鉴定" value="pending" />
            <el-option label="已鉴定" value="tested" />
          </el-select>
        </div>

        <div class="flex items-center gap-2" role="group" aria-label="基因鉴定结果排序">
          <ArrowDownWideNarrow class="shrink-0 text-gray-500" :size="16" aria-hidden="true" />
          <el-select v-model="sortBy" size="small" style="width: 140px" aria-label="排序方式" @change="searchGenotypes">
            <el-option v-for="option in genotypeSortOptions" :key="option.value" :label="option.label" :value="option.value" />
          </el-select>
          <el-select v-model="sortOrder" size="small" style="width: 85px" aria-label="排序方向" @change="searchGenotypes">
            <el-option label="升序" value="asc" />
            <el-option label="降序" value="desc" />
          </el-select>
        </div>
        <el-button v-if="authStore.canManageLab" type="primary" plain @click="$router.push('/mice')">从小鼠列表选鼠</el-button>
      </div>
    </div>

    <!-- Genotype Table -->
    <div class="bg-white rounded-xl shadow-sm border border-gray-200 overflow-hidden">
      <el-table v-loading="loading" :data="genotypes" row-key="id" stripe style="width: 100%">
        <el-table-column label="鉴定状态">
          <template #default="{ row }">
            <el-tag size="small" :type="hasGenotypeResult(row) ? 'success' : 'warning'">{{ hasGenotypeResult(row) ? '已鉴定' : '待鉴定' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column v-for="column in dateColumns" :key="column.field" :prop="column.field" :label="column.label" width="155">
          <template #default="{ row }"><span class="font-mono text-xs text-gray-600">{{ row[column.field] || '—' }}</span></template>
        </el-table-column>

        <el-table-column prop="mouse_code" label="耳标编号 (点击查档案)" width="180" fixed>
          <template #default="{ row }">
            <div
              class="inline-flex items-center gap-1.5 cursor-pointer text-blue-600 hover:text-blue-800 hover:bg-blue-50 px-2 py-1 rounded transition-colors group"
              title="点击查看小鼠详细档案、父母系谱及流转记录"
              @click="openMouseDetail(row)"
            >
              <span class="font-bold font-mono text-sm underline-offset-2 group-hover:underline">
                {{ tagAtRecord(row.mouse_code, row.current_mouse_code) }}
              </span>
            </div>
          </template>
        </el-table-column>

        <el-table-column v-for="column in mouseInfoColumns" :key="column.field" :prop="column.field" :label="column.label" :min-width="column.width">
          <template #default="{ row }">
              <span v-if="column.field === 'strain'" class="font-semibold text-blue-700">{{ row.strain || '-' }}</span>
              <template v-else-if="column.field === 'gender'">
                <el-tag v-if="row.gender === 'M'" size="small" type="primary">♂ 雄</el-tag>
                <el-tag v-else-if="row.gender === 'F'" size="small" type="danger">♀ 雌</el-tag>
                <el-tag v-else size="small" type="info">未知</el-tag>
              </template>
              <PedigreeTags v-else :parents="row.parents" @click-parent="openMouseDetail" />
          </template>
        </el-table-column>

        <el-table-column v-for="(field, index) in genotypeFields" :key="field" :prop="field" :label="`Genotype ${index + 1}`" width="175">
          <template #header>
            <GenotypeFilterHeader
              :label="`Genotype ${index + 1}`"
              :model-value="filters[field]"
              :options="existingGenotypeOptions[field]"
              :loading="optionsLoading"
              @update:model-value="values => updateGenotypeFilter(field, values)"
            />
          </template>
          <template #default="{ row }">
            <el-tag v-if="row[field]" size="small" type="info">{{ row[field] }}</el-tag>
            <span v-else>—</span>
          </template>
        </el-table-column>

        <el-table-column prop="op_record" label="操作记录/人员">
          <template #default="{ row }">
            <span class="text-xs text-gray-500">{{ row.op_record || '-' }}</span>
          </template>
        </el-table-column>

        <el-table-column prop="notes" label="备注" min-width="140">
          <template #default="{ row }">
            <span class="text-xs text-gray-500">{{ archivedGenes(row) ? Object.entries(archivedGenes(row)).map(([name, value]) => name + ' ' + value).join(' · ') : row.notes || '-' }}</span>
          </template>
        </el-table-column>

      </el-table>

      <!-- Pagination -->
      <div class="p-3 border-t border-gray-100 flex items-center justify-between">
        <div class="text-xs text-gray-500">
          共 <span class="font-bold text-gray-800">{{ total }}</span> 条基因鉴定记录
        </div>
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[20, 50, 100, 200]"
          layout="total, sizes, prev, pager, next, jumper"
          @size-change="page = 1"
        />
      </div>
    </div>

    <!-- Mouse Detail Modal -->
    <MouseDetailModal
      v-model="showMouseDetailModal"
      :mouse-code="selectedMouseCode"
      :mouse-id="selectedMouseId"
      readonly
    />
  </div>
</template>

<script setup>
import { tagAtRecord } from '@/utils/earChange'
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { ArrowDownWideNarrow, Funnel } from 'lucide-vue-next'
import { genotypesApi } from '@/api'
import { useAuthStore } from '@/stores/auth'
import MouseDetailModal from '@/components/MouseDetailModal.vue'
import PedigreeTags from '@/components/PedigreeTags.vue'
import GenotypeFilterHeader from '@/components/GenotypeFilterHeader.vue'
import { archivedGenes, hasGenotypeResult } from '@/utils/mouseDisplay'
import { ElMessage } from 'element-plus'

const authStore = useAuthStore()

const loading = ref(false)
const genotypes = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(50)
const optionsLoading = ref(false)
const genotypeOptions = reactive({ genotype_1: [], genotype_2: [], genotype_3: [] })
const genotypeFields = ['genotype_1', 'genotype_2', 'genotype_3']
const dateColumns = [
  { field: 'dob', label: '出生日期' },
  { field: 'test_date', label: '鉴定日期' },
]
const mouseInfoColumns = [
  { field: 'strain', label: '品系', width: 140 },
  { field: 'gender', label: '性别', width: 90 },
  { field: 'parents', label: '父母系谱 (M+F)', width: 200 },
]
const genotypeSortOptions = [
  { value: 'added', label: '录入顺序' },
  { value: 'test_date', label: '鉴定日期' },
]
const savedSort = localStorage.getItem('genotype_sort')
const validSavedSort = genotypeSortOptions.some(option => (
  ['asc', 'desc'].some(order => savedSort === `${option.value}_${order}`)
))
let loadRequestId = 0

const filters = reactive({
  keyword: '',
  test_status: '',
  sort: validSavedSort ? savedSort : 'added_desc',
  genotype_1: [],
  genotype_2: [],
  genotype_3: []
})
// Keep the existing storage format so the two controls retain prior preferences.
const sortBy = computed({
  get: () => filters.sort.replace(/_(asc|desc)$/, ''),
  set: value => { filters.sort = `${value}_${sortOrder.value}` },
})
const sortOrder = computed({
  get: () => filters.sort.endsWith('_asc') ? 'asc' : 'desc',
  set: value => { filters.sort = `${sortBy.value}_${value}` },
})
watch(() => filters.sort, value => localStorage.setItem('genotype_sort', value))

// Show values already visible in the table while the full option list loads.
const existingGenotypeOptions = computed(() => Object.fromEntries(
  ['genotype_1', 'genotype_2', 'genotype_3'].map(field => [field, [...new Set([
    ...genotypeOptions[field],
    ...genotypes.value.map(record => (record[field] || '').trim()),
    ...filters[field]
  ])].sort((a, b) => a.localeCompare(b, 'zh-CN'))])
))

const showMouseDetailModal = ref(false)
const selectedMouseCode = ref('')
const selectedMouseId = ref(null)

function openMouseDetail(rowOrCode) {
  if (typeof rowOrCode === 'string') {
    selectedMouseCode.value = rowOrCode
    selectedMouseId.value = null
  } else {
    selectedMouseCode.value = rowOrCode?.mouse_code || ''
    selectedMouseId.value = rowOrCode?.mouse_id || null
  }
  showMouseDetailModal.value = true
}

function searchGenotypes() {
  if (page.value === 1) loadGenotypes()
  else page.value = 1
}

function updateGenotypeFilter(field, values) {
  filters[field] = values
  searchGenotypes()
}

watch([page, pageSize], loadGenotypes)

async function loadGenotypeOptions() {
  optionsLoading.value = true
  try {
    Object.assign(genotypeOptions, await genotypesApi.getFilterOptions())
  } catch {
    ElMessage.warning('鉴定结果筛选选项加载失败')
  } finally {
    optionsLoading.value = false
  }
}

async function loadGenotypes() {
  const requestId = ++loadRequestId
  loading.value = true
  try {
    const params = {
      page: page.value,
      page_size: pageSize.value,
      keyword: filters.keyword || undefined,
      test_status: filters.test_status || undefined,
      sort_by: sortBy.value,
      sort_order: sortOrder.value,
      genotype_1_values: filters.genotype_1.length ? filters.genotype_1 : undefined,
      genotype_2_values: filters.genotype_2.length ? filters.genotype_2 : undefined,
      genotype_3_values: filters.genotype_3.length ? filters.genotype_3 : undefined
    }
    const res = await genotypesApi.listGenotypes(params)
    if (requestId !== loadRequestId) return
    if (res && res.items) {
      genotypes.value = res.items
      total.value = res.total
    } else if (Array.isArray(res)) {
      genotypes.value = res
      total.value = res.length
    }
  } catch (e) {
    if (requestId === loadRequestId) ElMessage.error('加载基因鉴定记录失败')
  } finally {
    if (requestId === loadRequestId) loading.value = false
  }
}

onMounted(() => {
  loadGenotypes()
  loadGenotypeOptions()
})
</script>

<style scoped>
.genotype-toolbar, .genotype-filters { flex-wrap: wrap; gap: 12px; }
</style>

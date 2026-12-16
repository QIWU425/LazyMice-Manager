<template>
  <section class="bg-white p-4 rounded-xl shadow-sm border border-gray-200 mb-4">
    <div class="text-base font-bold text-gray-800">品系共同管理</div>
    <p class="text-xs text-gray-500 mt-1 mb-3">一个品系可由多名成员共同管理，一个成员也可负责多个品系。共同管理人可维护该品系的小鼠及鉴定草稿，“我负责的”会包含这些品系。</p>
    <el-table :data="rows" size="small" v-loading="loading">
      <el-table-column prop="strain" label="品系" min-width="220" />
      <el-table-column label="共同管理人" min-width="240">
        <template #default="{ row }">
          <span v-if="!row.managers.length" class="text-gray-400">尚未设置，沿用个体负责人</span>
          <el-tag v-for="name in row.managers" :key="name" class="mr-2 mb-1" size="small">{{ label(name) }}{{ unavailable(name) ? '（当前无编辑权限）' : '' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作"><template #default="{ row }"><el-button link type="primary" @click="edit(row)">设置管理人</el-button></template></el-table-column>
    </el-table>
    <el-dialog v-model="opened" title="设置品系共同管理人" width="min(580px, 94vw)" :close-on-click-modal="false" :before-close="done => { if (!saving) done() }">
      <p class="font-bold mb-4">{{ selected.strain }}</p>
      <el-select v-model="selected.managers" aria-label="共同管理人" multiple filterable class="w-full" :disabled="saving" placeholder="选择一名或多名成员">
        <el-option v-for="user in eligible" :key="user.id" :value="user.username" :label="`${user.display_name || user.username}（${user.username}）`" />
      </el-select>
      <p class="text-sm text-gray-500 mt-4">记录的个体负责人和历史操作人会保留。毕业交接请使用“分配 / 交接负责记录”，将其名下记录及所选品系的共同管理资格一并交给接收人。清空名单将恢复按个体负责人管理。</p>
      <template #footer><el-button :disabled="saving" @click="opened = false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存共同管理人</el-button></template>
    </el-dialog>
  </section>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { qiwulabApi } from '@/api'
const props = defineProps({ users: { type: Array, default: () => [] } })
const rows = ref([]), loading = ref(false), opened = ref(false), saving = ref(false)
const selected = reactive({ strain: '', managers: [], expected_managers: [] })
const eligible = computed(() => props.users.filter(u => u.is_active && ['admin', 'researcher'].includes(u.role)))
const label = name => props.users.find(u => u.username === name)?.display_name || name
const unavailable = name => !eligible.value.some(u => u.username === name)
async function refresh() {
  loading.value = true
  try { const o = await qiwulabApi.options(); rows.value = o.strains.map(strain => ({ strain, managers: o.strain_managers[strain] || [] })) }
  catch (e) { ElMessage.error(e.response?.data?.detail || '加载共同管理名单失败') }
  finally { loading.value = false }
}
function edit(row) { Object.assign(selected, { strain: row.strain, managers: [...row.managers], expected_managers: [...row.managers] }); opened.value = true }
async function save() {
  if (saving.value) return
  saving.value = true
  try { await qiwulabApi.saveStrainManagers(selected); opened.value = false; await refresh(); ElMessage.success('共同管理人已保存') }
  catch (e) { ElMessage.error(e.response?.data?.detail || '保存失败'); if (e.response?.status === 409) { opened.value = false; await refresh() } }
  finally { saving.value = false }
}
onMounted(refresh)
defineExpose({ refresh })
</script>

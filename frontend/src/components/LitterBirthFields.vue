<template>
  <div class="birth-fields">
    <el-form-item label="繁殖笼" required>
      <el-select v-model="draft.cage_id" filterable aria-label="出生笼位" placeholder="选择出生笼位">
        <el-option v-for="cage in cages" :key="cage.id" :value="cage.id" :label="`${cage.cage_code} · ${cage.room} · ${cage.strain}`" />
      </el-select>
    </el-form-item>
    <el-form-item label="出生日期" required>
      <el-date-picker v-model="draft.birth_date" type="date" value-format="YYYY-MM-DD" :disabled-date="date=>date>new Date()" aria-label="出生日期" />
    </el-form-item>
    <el-form-item label="整窝数量（只）">
      <el-input-number v-model="draft.count" :min="1" :max="maxCount" :precision="0" placeholder="留空为若干" aria-label="整窝数量" />
    </el-form-item>
    <el-form-item label="亲本">
      <el-input :model-value="draft.parents" @update:model-value="setParents" :disabled="!draft.cage_id" maxlength="256" aria-label="亲本" placeholder="例如 父本：F101；母本：F102" />
    </el-form-item>
    <el-form-item label="代数">
      <el-input v-model="draft.generation" @input="draft.generationEdited=true" :disabled="!draft.cage_id" maxlength="64" aria-label="代数" placeholder="按实际代数填写" />
    </el-form-item>
    <p v-if="draft.loading || hint" class="birth-hint" role="status">{{ draft.loading ? '正在读取配对与亲本档案…' : hint }}</p>
    <el-form-item label="备注" class="birth-notes">
      <el-input v-model="draft.notes" type="textarea" :rows="2" maxlength="5000" aria-label="新生备注" />
    </el-form-item>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { qiwulabApi } from '@/api'

const props = defineProps({draft:{type:Object, required:true}, cages:{type:Array, required:true}, maxCount:{type:Number, default:100}})
const defaults = ref(null), error = ref('')
const hint = computed(()=>error.value || (props.draft.parentsEdited && defaults.value && props.draft.parents !== defaults.value.parents
  ? '亲本已手动调整，请核对代数。' : defaults.value?.hint))
let request = 0

function allowAutomaticGeneration() {
  return !props.draft.parentsEdited || props.draft.parents === defaults.value?.parents
}

function setParents(value) {
  props.draft.parents = value
  props.draft.parentsEdited = true
  if (!props.draft.generationEdited) {
    props.draft.generation = allowAutomaticGeneration() ? defaults.value?.generation || '' : ''
  }
}

watch([()=>props.draft.cage_id,()=>props.draft.birth_date], async ([cageId,date], [previousCage]) => {
  const current = ++request, draft = props.draft
  if (previousCage !== undefined && previousCage !== cageId) {
    draft.parentsEdited = draft.generationEdited = false
  }
  if (!draft.parentsEdited) draft.parents = ''
  if (!draft.generationEdited) draft.generation = ''
  draft.expected_pair = null
  defaults.value = null
  error.value = ''
  draft.loading = Boolean(cageId && date)
  if (!draft.loading) return
  try {
    const result = await qiwulabApi.litterDefaults(cageId,date)
    if (current !== request) return
    defaults.value = result
    draft.expected_pair = result.expected_pair
    if (!draft.parentsEdited) draft.parents = result.parents
    if (!draft.generationEdited && allowAutomaticGeneration()) draft.generation = result.generation
  } catch (e) {
    if (current === request) error.value = typeof e.response?.data?.detail === 'string'
      ? e.response.data.detail : '亲本和代数暂时无法预填，可手动填写。'
  } finally {
    if (current === request) draft.loading = false
  }
}, {immediate:true})

onBeforeUnmount(()=>{request++;props.draft.loading=false})
</script>

<style scoped>
.birth-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 12px}
.birth-fields :deep(.el-select),.birth-fields :deep(.el-date-editor){width:100%}
.birth-fields .birth-notes,.birth-hint{grid-column:1/-1}
.birth-hint{margin:0 0 12px;color:#475569;font-size:13px}
@media(max-width:520px){.birth-fields{grid-template-columns:1fr}}
</style>

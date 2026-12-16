<template>
  <el-dialog v-model="open" :title="litter ? '登记本窝已剪尾小鼠' : '批量录入小鼠'"
    width="min(690px, 96vw)" :top="litter ? '5vh' : '15vh'" :close-on-click-modal="false" :before-close="beforeClose" @open="reset">
    <el-form label-position="top" :class="{ 'intake-litter': litter }" @submit.prevent>
      <template v-if="litter">
        <p class="intake-summary">{{ litter.cage_code }} · {{ litter.strain }} · {{ litter.dob }} 出生 · {{ litter.count ?? '若干' }} 只未编号</p>
        <p class="lab-muted">用实际耳标建档，原记录数量仅供核对。</p>
      </template>
      <template v-else>
        <div class="intake-fields">
          <el-form-item label="品系" required>
            <el-select v-model="form.strain" filterable @change="form.cage_id=null">
              <el-option v-for="strain in strains" :key="strain" :value="strain" />
            </el-select>
          </el-form-item>
          <el-form-item label="笼位">
            <el-select v-model="form.cage_id" filterable clearable placeholder="未入笼可留空" :disabled="!form.strain">
              <el-option v-for="cage in strainCages" :key="cage.id" :value="cage.id" :label="`${cage.room} · ${cage.cage_code}`" />
            </el-select>
          </el-form-item>
          <el-form-item label="共同出生日期" required><el-date-picker v-model="form.dob" type="date" value-format="YYYY-MM-DD" /></el-form-item>
          <el-form-item label="亲本"><el-input v-model="form.parents" maxlength="128" /></el-form-item>
          <el-form-item label="代数"><el-input v-model="form.generation" maxlength="64" /></el-form-item>
        </div>
      </template>
      <el-form-item :label="litter ? '实际剪尾日期' : '实际剪尾日期（已剪尾时填写）'" :required="!!litter">
        <el-date-picker v-model="form.sampled_on" type="date" value-format="YYYY-MM-DD" />
      </el-form-item>
      <el-form-item label="鼠号" required>
        <el-input v-model="pasted" type="textarea" :rows="3" aria-label="实际鼠号" @input="tagPage=1;error=''"
          :placeholder="litter ? '可粘贴多个耳标或号段，如 K27，K28-K37' : '可粘贴多个真实耳标，以换行、空格或逗号分隔'" />
      </el-form-item>
      <TailRemainder v-if="litter" v-model="remaining" :actual="codes.length" :previous="litter.count" :tagged="litter.tagged_count" />
      <div v-if="codes.length" class="intake-actions">
        <span>{{ codes.length }} 只</span>
        <el-select v-model="defaultSex" aria-label="批量设置性别" placeholder="批量设置性别" @change="setAllSexes">
          <el-option v-for="sex in sexes" :key="sex.value" v-bind="sex" />
        </el-select>
      </div>
      <el-table v-if="codes.length && (litter || codes.length<=100)" :data="displayCodes" max-height="220" size="small" border>
        <el-table-column label="鼠号"><template #default="{row}">{{ row }}</template></el-table-column>
        <el-table-column label="性别"><template #default="{row}">
          <el-select :model-value="genderByCode[row] || '未知'" :aria-label="`${row} 性别`" size="small" @change="genderByCode[row]=$event">
            <el-option v-for="sex in sexes" :key="sex.value" v-bind="sex" />
          </el-select>
        </template></el-table-column>
      </el-table>
      <el-pagination v-if="litter && codes.length>pageSize" v-model:current-page="tagPage" :page-size="pageSize"
        small layout="prev, pager, next" :total="codes.length" :pager-count="5" />
      <p v-if="problem || error" class="intake-error" role="alert">{{ problem || error }}</p>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="open=false">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="!ready" @click="save">保存到小鼠列表</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { qiwulabApi } from '@/api'
import { apiErrorMessage } from '@/utils/apiError'
import { expandEarTags, earTagProblem } from '@/utils/earTags'
import TailRemainder from './TailRemainder.vue'

const open = defineModel({ type: Boolean, required: true })
const props = defineProps({ litter: Object, cages: Array, strains: Array, currentCage: Number })
const emit = defineEmits(['saved'])
const sexes = [{ value: 'M', label: '雄' }, { value: 'F', label: '雌' }, { value: '未知', label: '未知' }]
const form = reactive({})
const pasted = ref('')
const defaultSex = ref('')
const genderByCode = ref({})
const saving = ref(false)
const error = ref('')
const strainCages = computed(() => props.cages.filter(cage => cage.strain === form.strain))
const remaining = ref(0), tagPage = ref(1)
const pageSize = 50
const codes = computed(() => props.litter ? expandEarTags(pasted.value) : pasted.value.split(/[\s,，、;；]+/u).filter(Boolean))
const displayCodes = computed(() => props.litter
  ? codes.value.slice((tagPage.value-1)*pageSize, tagPage.value*pageSize) : codes.value)
const problem = computed(() => {
  if (props.litter) return earTagProblem(codes.value)
  if (codes.value.length > 100) return '一次最多录入 100 只。'
  if (new Set(codes.value).size !== codes.value.length) return '有重复耳标，请核对。'
  if (codes.value.some(code => code.length > 64)) return '每个鼠号最多 64 个字符。'
  return ''
})
const ready = computed(() => codes.value.length > 0 && !problem.value &&
  (props.litter ? !!form.sampled_on && Number.isSafeInteger(remaining.value) && remaining.value>=0 : !!(form.strain && form.dob)))

function reset() {
  const cage = props.cages.find(cage => cage.id === props.currentCage)
  Object.assign(form, { strain: cage?.strain || (props.strains.length === 1 ? props.strains[0] : ''),
    cage_id: cage?.id || null, dob: null, sampled_on: null, parents: '', generation: '' })
  pasted.value = ''
  remaining.value = 0
  tagPage.value = 1
  error.value = ''
  defaultSex.value = ''
  genderByCode.value = Object.create(null)
}
function setAllSexes(sex) {
  for (const code of codes.value) genderByCode.value[code] = sex
  defaultSex.value = ''
}
function beforeClose(done) {
  if (!saving.value) done()
}
async function save() {
  if (!ready.value || saving.value) return
  error.value = ''
  saving.value = true
  try {
    const source = props.litter ? { litter_id: props.litter.id, expected_count: props.litter.total_count,
      expected_tagged_count: props.litter.tagged_count, sampled_on: form.sampled_on, remaining_count: remaining.value } : form
    const result = await qiwulabApi.intakeMice({ ...source, mice: codes.value.map(code => ({ code, gender: genderByCode.value[code] || '未知' })) })
    ElMessage.success(`已将 ${result.count} 只小鼠录入列表`)
    if (result.ear_tag_notice) ElMessage.warning({ message: result.ear_tag_notice, duration: 8500, showClose: true })
    open.value = false
    emit('saved', result)
  } catch (e) {
    error.value = apiErrorMessage(e, '录入失败，请刷新后重试')
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.intake-fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:0 16px}
.intake-fields .el-select{width:100%}
.intake-litter{max-height:calc(90vh - 112px);overflow:auto;padding:1px 5px;overscroll-behavior:contain}
.intake-summary{font-weight:600;margin:0 0 4px}
.intake-litter .lab-muted{margin:0 0 12px}
.intake-actions{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px}
.intake-actions .el-select{width:145px}
.intake-error{color:var(--el-color-danger);margin:8px 0 0}
</style>
